"""Supervised Outlook-only classification. No DELETE or Gmail operations."""

import re
import os
import secrets
import time
import anyio


class Classifier:
    def __init__(self, backend):
        self.b = backend

    def get(self, key, route, params=None):
        return self.b.request(self.b.GRAPH, route, key, params)

    def message(self, key, mid):
        m = self.get(key, "messages/" + self.b.ident(mid),
                     {"$select": "id,subject,parentFolderId,categories,changeKey,isDraft"})
        if m.get("isDraft") or not m.get("id") or not m.get("parentFolderId") or not m.get("changeKey"):
            raise self.b.Stop("Missatge no admés o sense versió verificable.")
        return {"id": m["id"], "folder": m["parentFolderId"], "categories": m.get("categories", []),
                "version": m["changeKey"], "subject": (m.get("subject") or "")[:180]}

    def folder(self, key, fid):
        f = self.get(key, "mailFolders/" + self.b.ident(fid),
                     {"$select": "id,displayName,parentFolderId,isHidden"})
        if not f.get("id"):
            raise self.b.Stop("Carpeta desconeguda.")
        return f

    def guards(self, key):
        return self.folder(key, "msgfolderroot")["id"], {self.folder(key, x)["id"] for x in
                       ("deleteditems", "junkemail", "drafts", "outbox", "sentitems")}

    def destination(self, key, fid, guards):
        # Never move to the trash, junk, or folders reserved for sending/drafts.
        root, forbidden = guards
        f = self.folder(key, fid)
        target = f
        visited = set()
        names = []
        for _ in range(20):
            if f["id"] in forbidden or f.get("isHidden") or f["id"] in visited or f["id"] == root:
                raise self.b.Stop("Carpeta de destinació no admesa.")
            visited.add(f["id"])
            name = f.get("displayName", "")
            if not name or len(name) > 180:
                raise self.b.Stop("Nom de carpeta no verificable.")
            names.append(name)
            if f.get("parentFolderId") == root:
                return {"id": target["id"], "name": " / ".join(reversed(names))}
            if not f.get("parentFolderId"):
                break
            f = self.folder(key, f["parentFolderId"])
        raise self.b.Stop("No es pot verificar l’origen de la carpeta de destinació.")

    def category_names(self, key):
        data = self.get(key, "outlook/masterCategories", {"$select": "displayName"})
        if data.get("@odata.nextLink"):
            raise self.b.Stop("Llista de categories incompleta. No es modifica res.")
        return {x["displayName"] for x in data.get("value", [])}

    def path(self, code, prefix="classify"):
        if not isinstance(code, str) or not re.fullmatch(r"[a-f0-9]{16}", code):
            raise self.b.Stop("Codi incorrecte.")
        return self.b.ROOT / f"{prefix}-{code}.json"

    def clean(self):
        now = time.time()
        for p in self.b.ROOT.glob("classify-*.json"):
            if self.b.read(p.name)["expires"] <= now:
                p.unlink()
        for p in self.b.ROOT.glob("change-*.json"):
            if self.b.read(p.name)["data"] + 30 * 86400 <= now:
                p.unlink()

    def preview(self, p, code):
        before = p["before"]
        msg = f"MODIFICAR CORREU D’OUTLOOK?\nCodi: {code}\nAssumpte: {before['subject']}\n"
        if p["action"] == "move":
            msg += f"Carpeta actual: {p['source_name']}\nDestinació: {p['target']['name']}"
        else:
            msg += f"Categories actuals: {', '.join(before['categories']) or '(cap)'}\nCategories noves: {', '.join(p['target']) or '(cap)'}"
        if len(msg) > 2800:
            raise self.b.Stop("La proposta és massa llarga per a confirmar-la de manera segura.")
        return msg

    def make(self, p):
        with self.b.lock():
            self.clean()
            if len(list(self.b.ROOT.glob("classify-*.json"))) >= 20:
                raise self.b.Stop("Massa propostes pendents.")
            code = secrets.token_hex(8)
            f = self.path(code)
            if f.exists():
                raise self.b.Stop("Codi repetit.")
            preview = self.preview(p, code)
            p["expires"] = time.time() + 1800
            self.b.save(f.name, p)
        return {"estat": "pendent", "codi": code, "proposta": preview, "escriptura": False}

    def propose_move(self, message_id, folder_id):
        key = self.b.ms_token()
        before = self.message(key, message_id)
        # Reversible moves only: both source and destination must be safe.
        guards = self.guards(key)
        source = self.destination(key, before["folder"], guards)
        target = self.destination(key, folder_id, guards)
        if before["folder"] == target["id"]:
            raise self.b.Stop("El correu ja està en eixa carpeta.")
        return self.make({"action": "move", "before": before, "source_name": source["name"], "target": target})

    def propose_categories(self, message_id, add, remove):
        if not isinstance(add, list) or not isinstance(remove, list) or len(add) + len(remove) > 10:
            raise self.b.Stop("Indica fins a deu categories concretes.")
        if any(not isinstance(x, str) or not x or len(x) > 180 for x in add + remove) or set(add) & set(remove):
            raise self.b.Stop("Categories incorrectes o contradictòries.")
        key = self.b.ms_token()
        before = self.message(key, message_id)
        known = self.category_names(key)
        if not set(add) <= known or not set(remove) <= set(before["categories"]):
            raise self.b.Stop("Només es poden afegir categories existents i retirar categories del mateix correu.")
        target = [x for x in before["categories"] if x not in remove]
        target += [x for x in dict.fromkeys(add) if x not in target]
        if sorted(target) == sorted(before["categories"]):
            raise self.b.Stop("No hi ha canvis.")
        return self.make({"action": "categories", "before": before, "target": target})

    def write(self, key, p):
        mid = self.b.ident(p["before"]["id"])
        url = self.b.GRAPH + "messages/" + mid
        headers = {"Authorization": "Bearer " + key, "Prefer": 'IdType="ImmutableId"'}
        if p["action"] == "move":
            url += "/move"
            method, payload, expected = "POST", {"destinationId": p["target"]["id"]}, 201
        else:
            method, payload, expected = "PATCH", {"categories": p["target"]}, 200
        with self.b.HTTP.request(method, url, headers=headers, json=payload, timeout=25,
                                 allow_redirects=False) as r:
            if r.status_code != expected:
                raise self.b.SendHTTPError(r.status_code, self.b.error_reason(r))
            after_id = r.json()["id"]
        return self.message(key, after_id)

    def commit(self, path, p, code):
        key = self.b.ms_token()
        with self.b.lock():
            self.clean()
            if not path.exists() or self.b.read(path.name) != p:
                return {"estat": "caducat o consumit", "escriptura": False}
            current = self.message(key, p["before"]["id"])
            if current != p["before"]:
                return {"estat": "conflicte", "escriptura": False, "missatge": "El correu ha canviat. No repetisques automàticament."}
            if p["action"] == "move":
                guards = self.guards(key)
                if self.destination(key, p["target"]["id"], guards) != p["target"] or self.destination(key, current["folder"], guards)["name"] != p["source_name"]:
                    return {"estat": "carpeta modificada", "escriptura": False}
            elif p["action"] == "categories":
                new = set(p["target"]) - set(current["categories"])
                if not new <= self.category_names(key):
                    return {"estat": "categories modificades", "escriptura": False}
            else:
                return {"error": "Operació incorrecta", "escriptura": False}
            # Persist an attempt before issuing the write; never repeat after uncertainty.
            hist = self.path(code, "change")
            if hist.exists():
                return {"estat": "intent anterior", "escriptura": None, "missatge": "Revisa Outlook. No reintentes."}
            entry = {"codi": code, "data": time.time(), "estat": "incert", "action": p["action"],
                     "before": current, "target": p["target"]}
            self.b.save(hist.name, entry)
            path.unlink()
            fd = os.open(self.b.ROOT, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
            try:
                after = self.write(key, p)
                if p["action"] == "move":
                    valid = after["folder"] == p["target"]["id"] and sorted(after["categories"]) == sorted(current["categories"])
                else:
                    valid = after["folder"] == current["folder"] and sorted(after["categories"]) == sorted(p["target"])
                if not valid:
                    raise self.b.Stop("Canvi no verificat.")
                entry.update(estat="verificat", after=after)
                self.b.save(hist.name, entry)
                return {"estat": "verificat", "codi": code, "escriptura": True, "aprovacio_humana": "acceptada", "id": after["id"]}
            except self.b.SendHTTPError as e:
                return {"estat": "incert", "http": e.status, "escriptura": None, "missatge": "Revisa Outlook abans de repetir."}
            except Exception:
                return {"estat": "incert", "escriptura": None, "missatge": "Revisa Outlook abans de repetir."}

    async def confirm(self, code, ctx):
        trial = code == "PROVA"
        try:
            if trial:
                preview = "PROVA de classificació d’Outlook. No es modificarà cap correu."
            else:
                with self.b.lock():
                    self.clean()
                    path = self.path(code)
                    p = self.b.read(path.name)
                preview = self.preview(p, code)
            with anyio.fail_after(120):
                result = await ctx.session.elicit_form(message=preview, requestedSchema={"type": "object", "properties": {}}, related_request_id=ctx.request_id)
        except Exception:
            return {"estat": "sense confirmació", "escriptura": False, "missatge": "No reintentes automàticament."}
        if trial:
            return {"estat": "simulació", "resposta": result.action, "escriptura": False}
        if result.action != "accept" or result.content not in (None, {}):
            with self.b.lock():
                if path.exists() and self.b.read(path.name) == p:
                    path.unlink()
            return {"estat": "denegat o cancel·lat", "escriptura": False}
        try:
            return await anyio.to_thread.run_sync(self.commit, path, p, code)
        except Exception:
            return {"estat": "incert", "escriptura": None, "missatge": "Revisa Outlook abans de repetir."}

    def history(self, limit):
        if type(limit) is not int or not 1 <= limit <= 20:
            raise self.b.Stop("Límit entre 1 i 20.")
        with self.b.lock():
            self.clean()
            paths = sorted(self.b.ROOT.glob("change-*.json"), key=lambda x: x.stat().st_mtime, reverse=True)
            rows = [self.b.read(x.name) for x in paths[:limit]]
        return {"canvis": rows, "mes_resultats": len(paths) > limit}
