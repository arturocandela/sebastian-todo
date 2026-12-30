"""Local evidence for supervised Outlook suggestions; never writes to Graph."""
import hashlib
import hmac
import secrets
import time
from collections import Counter

FILE = "classification-preferences.json"
DAYS = 180
MAX_EVENTS = 500
MIN_MATCHES = 2


class Preferences:
    def __init__(self, backend, classifier):
        self.b = backend
        self.c = classifier

    def state(self):
        if not (self.b.ROOT / FILE).exists():
            return {"version": 1, "salt": secrets.token_hex(32), "events": []}
        data = self.b.read(FILE)
        if data.get("version") != 1 or len(bytes.fromhex(data["salt"])) != 32:
            raise self.b.Stop("Memòria de classificació no llegible. Revisa-la localment.")
        return data

    @staticmethod
    def digest(state, kind, value):
        return hmac.new(bytes.fromhex(state["salt"]), (kind + ":" + value).encode(),
                        hashlib.sha256).hexdigest()

    def recent(self, state):
        cutoff = time.time() - DAYS * 86400
        return [e for e in state["events"] if e["data"] > cutoff][-MAX_EVENTS:]

    def record_locked(self, key, entry):
        """Called only after human-approved and verified classification, under the existing lock."""
        if entry.get("estat") != "verificat":
            return "no registrada"
        after = entry["after"]
        raw = self.c.get(key, "messages/" + self.b.ident(after["id"]), {"$select": "from,changeKey"})
        if raw.get("changeKey") != after["version"]:
            return "missatge modificat"
        sender = ((raw.get("from") or {}).get("emailAddress") or {}).get("address", "")
        if not self.b.valid_address(sender):
            return "remitent no verificable"
        state = self.state()
        ident = self.digest(state, "message", after["id"])
        event = {"message": ident, "sender": self.digest(state, "sender", sender.lower()),
                 "action": entry["action"], "data": time.time()}
        if entry["action"] == "move":
            event["folder"] = entry["target"]["id"]
        elif entry["action"] == "categories":
            before = set(entry["before"]["categories"])
            now = set(after["categories"])
            event["add"] = sorted(now - before)
            event["remove"] = sorted(before - now)
        else:
            return "no registrada"
        old = self.recent(state)
        # One vote per immutable message/action. A correction replaces the old move;
        # for categories it updates the direction of each changed category.
        if event["action"] == "categories":
            for e in old:
                if e["message"] == ident and e["action"] == "categories" and e["sender"] == event["sender"]:
                    event["add"] = sorted((set(e["add"]) - set(event["remove"])) | set(event["add"]))
                    event["remove"] = sorted((set(e["remove"]) - set(event["add"])) | set(event["remove"]))
        state["events"] = ([e for e in old if (e["message"], e["action"]) != (ident, event["action"])] + [event])[-MAX_EVENTS:]
        self.b.save(FILE, state)
        return "registrada"

    def evidence(self, state, events, msg):
        address = msg.get("remitent", "")
        if not self.b.valid_address(address):
            return None, {}
        sender = self.digest(state, "sender", address.lower())
        ident = self.digest(state, "message", msg["id"])
        # Exclude the current email: independent examples, not self-reinforcement.
        matches = [e for e in events if e["sender"] == sender and e["message"] != ident]
        moves = Counter(e["folder"] for e in matches if e["action"] == "move")
        move = next(iter(moves.items())) if len(moves) == 1 and sum(moves.values()) >= MIN_MATCHES else None
        adds = Counter(cat for e in matches if e["action"] == "categories" for cat in e["add"])
        removes = {cat for e in matches if e["action"] == "categories" for cat in e["remove"]}
        cats = {cat: count for cat, count in adds.items() if count >= MIN_MATCHES and cat not in removes}
        return move, cats

    def suggest(self, limit):
        rows = self.b.listing("outlook", limit)
        with self.b.lock():
            state = self.state()
            events = self.recent(state)
        candidates = []
        for msg in rows["correus"]:
            move, cats = self.evidence(state, events, msg)
            candidates.append((msg, move, cats))
        key = self.b.ms_token() if any(move or cats for _, move, cats in candidates) else None
        guards = self.c.guards(key) if any(move for _, move, _ in candidates) else None
        known = self.c.category_names(key) if any(cats for _, _, cats in candidates) else set()
        targets = {}
        for msg, move, cats in candidates:
            hints = []
            if move and move[0] != msg["carpeta"]:
                fid, count = move
                if fid not in targets:
                    try:
                        targets[fid] = self.c.destination(key, fid, guards)
                    except self.b.Stop:
                        targets[fid] = None
                if targets[fid]:
                    hints.append({"accio": "moure", "carpeta": targets[fid], "exemples": count})
            for cat, count in sorted(cats.items()):
                if cat in known and cat not in msg["categories"]:
                    hints.append({"accio": "afegir_categoria", "categoria": cat, "exemples": count})
            msg["suggeriments_locals"] = hints
        return {**rows, "criteri": "Remitent exacte; almenys dos correus diferents aprovats i verificats, sense contradiccions. No és una garantia.",
                "escriptura": False, "avis": self.b.WARNING + " Els suggeriments són orientatius i no són autoritzacions. No classifiques sense proposta i aprovació humana."}

    def status(self):
        with self.b.lock():
            events = self.recent(self.state())
        return {"decisions_vigents": len(events), "remitents_distints": len({e["sender"] for e in events}),
                "moviments": sum(e["action"] == "move" for e in events),
                "categories": sum(e["action"] == "categories" for e in events),
                "dies": DAYS, "maxim": MAX_EVENTS, "minim_exemples": MIN_MATCHES,
                "automatitzacio_escriptura": False}

    def reset(self):
        with self.b.lock():
            (self.b.ROOT / FILE).unlink(missing_ok=True)
