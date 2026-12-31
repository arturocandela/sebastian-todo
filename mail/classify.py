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
                     {"$select": "id,subject,parentFolderId,categories,changeKey,isDraft,isRead"})
        if m.get("isDraft") or not m.get("id") or not m.get("parentFolderId") or not m.get("changeKey"):
            raise self.b.Stop("Missatge no admés o sense versió verificable.")
        return {"id": m["id"], "folder": m["parentFolderId"], "categories": m.get("categories", []),
                "version": m["changeKey"], "llegit": m.get("isRead"), "subject": (m.get("subject") or "")[:180]}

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

    def trash_folders(self, key):
        # Resolve the canonical folder, never a user-supplied destination or display name.
        root = self.folder(key, "msgfolderroot")["id"]
        trash = self.folder(key, "deleteditems")
        if trash["id"] == root or trash.get("parentFolderId") != root or trash.get("isHidden"):
            raise self.b.Stop("Paperera d’Outlook no verificable.")
        forbidden = {trash["id"], self.folder(key, "drafts")["id"], self.folder(key, "outbox")["id"]}
        return {"id": trash["id"], "name": "Paperera d’Outlook"}, (root, forbidden)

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
        for pattern in ("classify-*.json", "batch-*.json"):
            for p in self.b.ROOT.glob(pattern):
                if self.b.read(p.name)["expires"] <= now:
                    p.unlink()
        for p in self.b.ROOT.glob("change-*.json"):
            if self.b.read(p.name)["data"] + 30 * 86400 <= now:
                p.unlink()

    def preview(self, p, code):
        before = p["before"]
        heading = "ENVIAR A LA PAPERERA D’OUTLOOK?" if p["action"] == "trash" else "MODIFICAR CORREU D’OUTLOOK?"
        msg = f"{heading}\nCodi: {code}\nAssumpte: {before['subject']}\n"
        if p["action"] in ("move", "trash"):
            msg += f"Carpeta actual: {p['source_name']}\nDestinació: {p['target']['name']}"
            if p["action"] == "trash":
                msg += "\nTrasllat a la paperera, no eliminació permanent."
        elif p["action"] == "read":
            msg += f"Carpeta actual: {p['source_name']}"
        else:
            msg += f"Categories actuals: {', '.join(before['categories']) or '(cap)'}\nCategories noves: {', '.join(p['target']) or '(cap)'}"
        if p["action"] == "read" or "llegit" in p:
            old = "llegit" if before["llegit"] else "no llegit"
            new = "llegit" if p["llegit"] else "no llegit"
            msg += f"\nEstat de lectura: {old} → {new}"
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

    def propose_move(self, message_id, folder_id, llegit=None):
        key = self.b.ms_token()
        before = self.message(key, message_id)
        # Reversible moves only: both source and destination must be safe.
        guards = self.guards(key)
        source = self.destination(key, before["folder"], guards)
        target = self.destination(key, folder_id, guards)
        if before["folder"] == target["id"]:
            raise self.b.Stop("El correu ja està en eixa carpeta.")
        p = {"action": "move", "before": before, "source_name": source["name"], "target": target}
        if llegit is not None:
            if type(llegit) is not bool or type(before["llegit"]) is not bool:
                raise self.b.Stop("Estat de lectura no verificable.")
            p["llegit"] = llegit
        return self.make(p)

    def propose_read_state(self, message_id, llegit):
        key = self.b.ms_token()
        before = self.message(key, message_id)
        if type(llegit) is not bool or type(before["llegit"]) is not bool:
            raise self.b.Stop("Estat de lectura no verificable.")
        if llegit == before["llegit"]:
            raise self.b.Stop("El correu ja té eixe estat de lectura.")
        _, guards = self.trash_folders(key)
        source = self.destination(key, before["folder"], guards)
        return self.make({"action": "read", "before": before, "source_name": source["name"],
                          "target": llegit, "llegit": llegit})

    def propose_trash(self, message_id):
        key = self.b.ms_token()
        before = self.message(key, message_id)
        target, guards = self.trash_folders(key)
        source = self.destination(key, before["folder"], guards)
        return self.make({"action": "trash", "before": before, "source_name": source["name"], "target": target})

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
        if p["action"] in ("move", "trash"):
            url += "/move"
            method, payload, expected = "POST", {"destinationId": p["target"]["id"]}, 201
        elif p["action"] == "read":
            method, payload, expected = "PATCH", {"isRead": p["llegit"]}, 200
        elif p["action"] == "categories":
            method, payload, expected = "PATCH", {"categories": p["target"]}, 200
        else:
            raise self.b.Stop("Operació incorrecta.")
        with self.b.HTTP.request(method, url, headers=headers, json=payload, timeout=25,
                                 allow_redirects=False) as r:
            if r.status_code != expected:
                raise self.b.SendHTTPError(r.status_code, self.b.error_reason(r))
            after_id = r.json()["id"]
        after = self.message(key, after_id)
        if p["action"] == "move" and "llegit" in p:
            if after["folder"] != p["target"]["id"] or sorted(after["categories"]) != sorted(p["before"]["categories"]):
                raise self.b.Stop("Trasllat no verificat.")
            if type(after["llegit"]) is not bool:
                raise self.b.Stop("Estat de lectura no verificable.")
            if after["llegit"] != p["llegit"]:
                after = self.write(key, {"action": "read", "before": after, "llegit": p["llegit"]})
        return after

    def preflight(self, key, path, p, code):
        if p.get("expires", 0) <= time.time() or not path.exists() or self.b.read(path.name) != p:
            return None, {"estat": "caducat o consumit", "escriptura": False}
        current = self.message(key, p["before"]["id"])
        if current != p["before"]:
            return None, {"estat": "conflicte", "escriptura": False, "missatge": "El correu ha canviat. No repetisques automàticament."}
        if p["action"] == "move":
            guards = self.guards(key)
            if self.destination(key, p["target"]["id"], guards) != p["target"] or self.destination(key, current["folder"], guards)["name"] != p["source_name"]:
                return None, {"estat": "carpeta modificada", "escriptura": False}
        elif p["action"] == "trash":
            target, guards = self.trash_folders(key)
            if target != p["target"] or self.destination(key, current["folder"], guards)["name"] != p["source_name"]:
                return None, {"estat": "carpeta modificada", "escriptura": False}
        elif p["action"] == "read":
            _, guards = self.trash_folders(key)
            if self.destination(key, current["folder"], guards)["name"] != p["source_name"]:
                return None, {"estat": "carpeta modificada", "escriptura": False}
        elif p["action"] == "categories":
            new = set(p["target"]) - set(current["categories"])
            if not new <= self.category_names(key):
                return None, {"estat": "categories modificades", "escriptura": False}
        else:
            return None, {"error": "Operació incorrecta", "escriptura": False}
        if self.path(code, "change").exists():
            return None, {"estat": "intent anterior", "escriptura": None, "missatge": "Revisa Outlook. No reintentes."}
        return current, None

    def commit_locked(self, key, path, p, code):
        current, error = self.preflight(key, path, p, code)
        if error:
            return error
        # Persist an attempt before issuing the write; never repeat after uncertainty.
        hist = self.path(code, "change")
        entry = {"codi": code, "data": time.time(), "estat": "incert", "action": p["action"],
                 "before": current, "target": p["target"]}
        if "llegit" in p:
            entry["llegit"] = p["llegit"]
        self.b.save(hist.name, entry)
        path.unlink()
        fd = os.open(self.b.ROOT, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        try:
            after = self.write(key, p)
            if p["action"] in ("move", "trash"):
                valid = after["folder"] == p["target"]["id"] and sorted(after["categories"]) == sorted(current["categories"])
            elif p["action"] == "read":
                valid = after["folder"] == current["folder"] and sorted(after["categories"]) == sorted(current["categories"])
            else:
                valid = after["folder"] == current["folder"] and sorted(after["categories"]) == sorted(p["target"])
            if "llegit" in p:
                valid = valid and after["llegit"] is p["llegit"]
            if not valid:
                raise self.b.Stop("Canvi no verificat.")
            entry.update(estat="verificat", after=after)
            self.b.save(hist.name, entry)
            # Learning is optional and cannot turn a verified Outlook write into an uncertain one.
            learning = "no registrada"
            if p["action"] in ("move", "categories"):
                try:
                    learning = self.b.PREFERENCES.record_locked(key, entry)
                except Exception:
                    learning = "no disponible"
            return {"estat": "verificat", "codi": code, "escriptura": True, "aprovacio_humana": "acceptada", "id": after["id"], "aprenentatge": learning}
        except self.b.SendHTTPError as e:
            return {"estat": "incert", "http": e.status, "escriptura": None, "missatge": "Revisa Outlook abans de repetir."}
        except Exception:
            return {"estat": "incert", "escriptura": None, "missatge": "Revisa Outlook abans de repetir."}


    def commit(self, path, p, code):
        key = self.b.ms_token()
        with self.b.lock():
            self.clean()
            if self.reserved(code):
                return {"estat": "reservat en un lot", "escriptura": False}
            return self.commit_locked(key, path, p, code)

    async def confirm(self, code, ctx):
        trial = code == "PROVA"
        try:
            if trial:
                preview = "PROVA de classificació d’Outlook. No es modificarà cap correu."
            else:
                with self.b.lock():
                    self.clean()
                    if self.reserved(code):
                        raise self.b.Stop("Proposta reservada en un lot.")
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
                if not self.reserved(code) and path.exists() and self.b.read(path.name) == p:
                    path.unlink()
            return {"estat": "denegat o cancel·lat", "escriptura": False}
        try:
            return await anyio.to_thread.run_sync(self.commit, path, p, code)
        except Exception:
            return {"estat": "incert", "escriptura": None, "missatge": "Revisa Outlook abans de repetir."}

    def reserved(self, code):
        return any(code in self.b.read(f.name).get("codes", []) for f in self.b.ROOT.glob("batch-*.json"))

    def batch_preview(self, b, code):
        lines = [f"CLASSIFICAR {len(b['codes'])} CORREUS D’OUTLOOK? Lot {code}",
                 "S’aplicaran en ordre. En cas d’error, es detindrà el lot."]
        for n, (item_code, p) in enumerate(zip(b["codes"], b["items"]), 1):
            lines.append(f"\n{n}. " + self.preview(p, item_code).split("\n", 2)[2])
        result = "\n".join(lines)
        if len(result) > 2800:
            raise self.b.Stop("La proposta no cap en una aprovació segura. Reduïx el lot.")
        return result

    def propose_batch(self, codes):
        if not isinstance(codes, list) or not 2 <= len(codes) <= 5 or any(not isinstance(c, str) for c in codes) or len(set(codes)) != len(codes):
            raise self.b.Stop("Indica de dos a cinc codis de classificació diferents.")
        with self.b.lock():
            self.clean()
            if len(list(self.b.ROOT.glob("batch-*.json"))) >= 5:
                raise self.b.Stop("Massa lots pendents.")
            items = []
            for code in codes:
                if self.reserved(code):
                    raise self.b.Stop("Una proposta ja pertany a un altre lot.")
                path = self.path(code)
                if not path.exists() or self.path(code, "change").exists():
                    raise self.b.Stop("Una proposta no està pendent o ja s’ha intentat.")
                items.append(self.b.read(path.name))
            if len({p["before"]["id"] for p in items}) != len(items):
                raise self.b.Stop("Un lot només admet una operació per correu.")
            b = {"codes": codes, "items": items, "expires": min(p["expires"] for p in items), "state": "pending"}
            code = secrets.token_hex(8)
            path = self.path(code, "batch")
            if path.exists():
                raise self.b.Stop("Codi repetit.")
            preview = self.batch_preview(b, code)
            self.b.save(path.name, b)
        return {"estat": "pendent", "codi": code, "proposta": preview, "escriptura": False}

    def discard_batch_items(self, b):
        for code, p in zip(b["codes"], b["items"]):
            path = self.path(code)
            if path.exists() and self.b.read(path.name) == p:
                path.unlink()

    def commit_batch(self, path, b):
        key = self.b.ms_token()
        with self.b.lock():
            self.clean()
            if not path.exists() or self.b.read(path.name) != b or b.get("state") != "pending":
                return {"estat": "lot caducat o consumit", "escriptura": False}
            # Preflight ALL messages before the first write.
            for code, p in zip(b["codes"], b["items"]):
                _, error = self.preflight(key, self.path(code), p, code)
                if error:
                    path.unlink()
                    self.discard_batch_items(b)
                    return {"estat": "lot cancel·lat abans d’escriure", "escriptura": False, "codi_conflicte": code, "detall": error}
            # Claim the batch before writes; a crash leaves its items reserved until expiry.
            self.b.save(path.name, {**b, "state": "executing"})
            fd = os.open(self.b.ROOT, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
            results = []
            for code, p in zip(b["codes"], b["items"]):
                try:
                    result = self.commit_locked(key, self.path(code), p, code)
                except Exception:
                    result = {"estat": "incert", "escriptura": None}
                results.append({"codi": code, **result})
                if result.get("escriptura") is not True:
                    break
            # Remaining items are no longer approved; new proposals are required.
            self.discard_batch_items(b)
            path.unlink()
            verified = sum(r.get("escriptura") is True for r in results)
            uncertain = sum(r.get("escriptura") is None for r in results)
            not_executed = len(b["codes"]) - len(results)
            failed = sum(r.get("escriptura") is False for r in results)
            return {"estat": "verificat" if verified == len(b["codes"]) else "lot detingut",
                    "aprovacio_humana": "acceptada", "verificats": verified,
                    "incerts": uncertain, "fallits": failed, "no_executats": not_executed,
                    "resultats": results, "missatge": "No reintentes ni desfàs automàticament; revisa els canvis en Outlook."}

    async def confirm_batch(self, code, ctx):
        trial = code == "PROVA"
        try:
            if trial:
                preview = "PROVA de lot d’Outlook. No es modificarà cap correu."
            else:
                with self.b.lock():
                    self.clean()
                    path = self.path(code, "batch")
                    b = self.b.read(path.name)
                    if b.get("state") != "pending":
                        raise self.b.Stop("Lot ja iniciat. Revisa l’historial.")
                preview = self.batch_preview(b, code)
            with anyio.fail_after(120):
                result = await ctx.session.elicit_form(message=preview, requestedSchema={"type": "object", "properties": {}}, related_request_id=ctx.request_id)
        except Exception:
            return {"estat": "sense confirmació", "escriptura": False, "missatge": "No reintentes automàticament."}
        if trial:
            return {"estat": "simulació", "resposta": result.action, "escriptura": False}
        if result.action != "accept" or result.content not in (None, {}):
            with self.b.lock():
                if path.exists() and self.b.read(path.name) == b:
                    path.unlink()
                    self.discard_batch_items(b)
            return {"estat": "denegat o cancel·lat", "escriptura": False}
        try:
            return await anyio.to_thread.run_sync(self.commit_batch, path, b)
        except Exception:
            return {"estat": "incert", "escriptura": None, "missatge": "Revisa Outlook i l’historial abans de repetir."}

    def history(self, limit):
        if type(limit) is not int or not 1 <= limit <= 20:
            raise self.b.Stop("Límit entre 1 i 20.")
        with self.b.lock():
            self.clean()
            paths = sorted(self.b.ROOT.glob("change-*.json"), key=lambda x: x.stat().st_mtime, reverse=True)
            rows = [self.b.read(x.name) for x in paths[:limit]]
        return {"canvis": rows, "mes_resultats": len(paths) > limit}
