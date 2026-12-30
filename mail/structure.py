"""Approved creation of visible Outlook folders and global categories. No deletion."""

import os
import re
import secrets
import time
import unicodedata
import anyio


class Structure:
    def __init__(self, backend, classifier):
        self.b = backend
        self.c = classifier

    def path(self, code, prefix="structure"):
        if not isinstance(code, str) or not re.fullmatch(r"[a-f0-9]{16}", code):
            raise self.b.Stop("Codi incorrecte.")
        return self.b.ROOT / f"{prefix}-{code}.json"

    def clean(self):
        now = time.time()
        for path in self.b.ROOT.glob("structure-*.json"):
            if path.name.startswith("structure-change-"):
                if self.b.read(path.name)["data"] + 30 * 86400 <= now:
                    path.unlink()
            elif self.b.read(path.name)["expires"] <= now:
                path.unlink()

    def name(self, value):
        if not isinstance(value, str) or not value or value != value.strip() or len(value) > 80 or any(unicodedata.category(x).startswith("C") for x in value):
            raise self.b.Stop("Nom obligatori, màxim 80 caràcters, sense controls ni espais als extrems.")
        return value

    def color(self, value):
        if value != "none" and (not isinstance(value, str) or not re.fullmatch(r"preset(?:[0-9]|1[0-9]|2[0-4])", value)):
            raise self.b.Stop("Color incorrecte. Usa none o preset0–preset24.")
        return value

    def get(self, key, route, params=None):
        return self.c.get(key, route, params)

    def parent(self, key, parent_id):
        if not parent_id:
            root = self.c.folder(key, "msgfolderroot")
            return {"id": root["id"], "name": "Arrel d’Outlook", "root": True}
        p = self.c.destination(key, parent_id, self.c.guards(key))
        return {**p, "root": False}

    def route(self, p):
        if p["action"] == "folder":
            return "mailFolders" if p["parent"]["root"] else "mailFolders/" + self.b.ident(p["parent"]["id"]) + "/childFolders"
        if p["action"] == "category":
            return "outlook/masterCategories"
        raise self.b.Stop("Operació no admesa.")

    def distinct(self, key, p):
        route = self.route(p)
        params = {"$select": "id,displayName"}
        if p["action"] == "folder":
            params.update({"$top": 100, "includeHiddenFolders": "true"})
        data = self.get(key, route, params)
        if data.get("@odata.nextLink"):
            raise self.b.Stop("Llista incompleta. No es pot comprovar si el nom ja existix.")
        wanted = unicodedata.normalize("NFC", p["name"]).casefold()
        for x in data.get("value", []):
            name = x.get("displayName") or ""
            if unicodedata.normalize("NFC", name).casefold() == wanted:
                raise self.b.Stop("Ja existix un nom igual en eixa ubicació. No es duplicarà.")

    def preview(self, p, code):
        if p["action"] == "folder":
            line = f"CREAR CARPETA VISIBLE D’OUTLOOK?\nNom: {p['name']}\nUbicació: {p['parent']['name']}"
        elif p["action"] == "category":
            line = f"CREAR CATEGORIA GLOBAL D’OUTLOOK?\nNom: {p['name']}\nColor: {p['color']}"
        else:
            raise self.b.Stop("Operació desconeguda.")
        result = f"{line}\nCodi: {code}\nNo es mourà ni modificarà cap correu."
        if len(result) > 2800:
            raise self.b.Stop("Proposta massa llarga per a l’aprovació.")
        return result

    def make(self, p, key):
        self.distinct(key, p)
        with self.b.lock():
            self.clean()
            if len([f for f in self.b.ROOT.glob("structure-*.json") if not f.name.startswith("structure-change-")]) >= 20:
                raise self.b.Stop("Massa propostes pendents.")
            code = secrets.token_hex(8)
            path = self.path(code)
            if path.exists():
                raise self.b.Stop("Codi repetit.")
            preview = self.preview(p, code)
            self.b.save(path.name, {**p, "expires": time.time() + 1800})
        return {"estat": "pendent", "codi": code, "proposta": preview, "escriptura": False}

    def propose_folder(self, name, parent_id):
        name = self.name(name)
        key = self.b.ms_token()
        return self.make({"action": "folder", "name": name, "parent": self.parent(key, parent_id)}, key)

    def propose_category(self, name, color):
        name, color = self.name(name), self.color(color)
        key = self.b.ms_token()
        return self.make({"action": "category", "name": name, "color": color}, key)

    def write(self, key, p):
        payload = {"displayName": p["name"]}
        if p["action"] == "folder":
            payload["isHidden"] = False
        else:
            payload["color"] = p["color"]
        with self.b.HTTP.post(self.b.GRAPH + self.route(p),
                              headers={"Authorization": "Bearer " + key}, json=payload,
                              timeout=25, allow_redirects=False) as response:
            if response.status_code != 201:
                raise self.b.SendHTTPError(response.status_code, self.b.error_reason(response))
            new_id = response.json()["id"]
        if p["action"] == "folder":
            after = self.c.folder(key, new_id)
            if after.get("parentFolderId") != p["parent"]["id"] or after.get("isHidden"):
                raise self.b.Stop("Carpeta no verificada.")
        else:
            after = self.get(key, "outlook/masterCategories/" + self.b.ident(new_id), {"$select": "id,displayName,color"})
            if after.get("color") != p["color"]:
                raise self.b.Stop("Color no verificat.")
        if after.get("displayName") != p["name"] or after.get("id") != new_id:
            raise self.b.Stop("Creació no verificada.")
        return {"id": new_id, "nom": p["name"]}

    def commit(self, path, p, code):
        try:
            key = self.b.ms_token()
        except Exception:
            return {"estat": "sense autorització", "escriptura": False}
        with self.b.lock():
            self.clean()
            if not path.exists() or self.b.read(path.name) != p or self.path(code, "structure-change").exists():
                return {"estat": "caducat o consumit", "escriptura": False}
            try:
                self.name(p["name"])
                if p["action"] == "folder":
                    current = self.parent(key, "" if p["parent"]["root"] else p["parent"]["id"])
                    if current != p["parent"]:
                        raise self.b.Stop("La carpeta pare ha canviat.")
                else:
                    self.color(p["color"])
                self.distinct(key, p)
            except Exception:
                path.unlink()
                return {"estat": "precondició no confirmada", "escriptura": False,
                        "missatge": "No s’ha creat res. Revisa noms, ubicació i connectivitat."}
            hist = self.path(code, "structure-change")
            entry = {"codi": code, "data": time.time(), "estat": "incert", **p}
            self.b.save(hist.name, entry)
            path.unlink()
            fd = os.open(self.b.ROOT, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
            try:
                after = self.write(key, p)
                entry.update(estat="verificat", after=after)
                self.b.save(hist.name, entry)
                return {"estat": "verificat", "escriptura": True, "aprovacio_humana": "acceptada", "codi": code, **after}
            except self.b.SendHTTPError as e:
                return {"estat": "incert", "http": e.status, "escriptura": None, "missatge": "Consulta Outlook abans de repetir."}
            except Exception:
                return {"estat": "incert", "escriptura": None, "missatge": "Consulta Outlook abans de repetir."}

    async def confirm(self, code, ctx):
        trial = code == "PROVA"
        try:
            if trial:
                message = "PROVA d’estructura d’Outlook. No es crearà cap carpeta ni categoria."
            else:
                with self.b.lock():
                    self.clean()
                    path = self.path(code)
                    p = self.b.read(path.name)
                message = self.preview(p, code)
            with anyio.fail_after(120):
                response = await ctx.session.elicit_form(message=message, requestedSchema={"type": "object", "properties": {}}, related_request_id=ctx.request_id)
        except Exception:
            return {"estat": "sense confirmació", "escriptura": False}
        if trial:
            return {"estat": "simulació", "resposta": response.action, "escriptura": False}
        if response.action != "accept" or response.content not in (None, {}):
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
            paths = sorted(self.b.ROOT.glob("structure-change-*.json"), key=lambda x: x.stat().st_mtime, reverse=True)
            return {"canvis": [self.b.read(f.name) for f in paths[:limit]], "mes_resultats": len(paths) > limit}
