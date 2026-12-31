"""Offline tests. There are no real accounts, tokens or messages here."""
import asyncio
import base64
from email import policy
from email.parser import BytesParser
from types import SimpleNamespace
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import ElicitResult

import mail as m


def test():
    graph = {"id": "demo-id", "subject": "Demo", "from": {"emailAddress": {"address": "sender@example.invalid"}},
             "isRead": False, "categories": ["Demo"], "body": {"contentType": "html", "content": "<p>Text</p><script>SECRET</script>"},
             "bodyPreview": "NO_RETURN", "attachments": [{"contentBytes": "NO_RETURN"}]}
    with patch.object(m, "api", return_value={"value": [graph], "@odata.nextLink": "never-follow"}) as api:
        out = m.mail_unread()
        assert out["correus"][0]["llegit"] is False and out["mes_resultats"]
        assert "NO_RETURN" not in json.dumps(out) and "SECRET" not in json.dumps(out)
        assert api.call_args.args[1] == "mailFolders/inbox/messages"
        assert "isRead eq false" in api.call_args.args[2]["$filter"]
        assert api.call_count == 1
    with patch.object(m, "api", return_value=graph) as api:
        out = m.mail_read("demo/id")
        assert out["cos"] == "Text" and "SECRET" not in json.dumps(out)
        assert api.call_args.args[1] == "messages/demo%2Fid"
    with patch.object(m, "api") as api:
        assert "error" in m.mail_list(21)
        assert "error" in m.mail_read("..")
        assert "error" in m.mail_search('"bad"')
        assert "error" in m.mail_list("bad")
        api.assert_not_called()
    with patch.object(m, "HTTP") as http:
        try:
            m.request(m.GMAIL, "messages", "demo")
        except m.Stop:
            pass
        else:
            raise AssertionError("Gmail GET no bloquejat")
        http.get.assert_not_called()
    assert m.GOOGLE_SCOPES == ["https://www.googleapis.com/auth/gmail.send"]
    with patch.object(m, "api", return_value={"value": [{"id": "cat", "displayName": "Demo", "color": "preset1"}]}) as api:
        assert m.mail_categories()["categories"][0]["nom"] == "Demo"
        assert api.call_args.args[1] == "outlook/masterCategories"
    with patch.object(m, "api", return_value={"value": [{"id": "folder", "displayName": "Demo", "childFolderCount": 2}]}) as api:
        assert m.mail_folders()["carpetes"][0]["subcarpetes"] == 2
        assert m.mail_folders("folder")["carpetes"]
        assert api.call_args.args[1] == "mailFolders/folder/childFolders"
    long = dict(graph, body={"contentType": "text", "content": "x" * (m.MAX_BODY + 1)})
    with patch.object(m, "api", return_value=long):
        assert m.mail_read("demo")["truncat"]
    with patch.object(m, "api", side_effect=RuntimeError("secret test")):
        assert "secret" not in json.dumps(m.mail_list())
    with tempfile.TemporaryDirectory() as tmp:
        with patch.object(m, "ROOT", Path(tmp) / "state"):
            with m.lock():
                m.save("test.json", {"x": 1})
            assert m.read("test.json") == {"x": 1}
            assert (m.ROOT.stat().st_mode & 0o777) == 0o700
            with patch.object(m, "api") as api:
                assert "error" in m.mail_read("\n")
                api.assert_not_called()


async def test_send():
    with tempfile.TemporaryDirectory() as tmp, patch.object(m, "ROOT", Path(tmp) / "state"), \
            patch.object(m, "ms_token", return_value="demo-ms") as ms, \
            patch.object(m, "google_token", return_value="demo-google") as google, \
            patch.object(m, "send_http") as send:
        async def elicit(**kw):
            assert "demo@example.invalid" in kw["message"]
            assert "Text exact" in kw["message"]
            return ElicitResult(action=action, content={} if action == "accept" else None)
        ctx = SimpleNamespace(session=SimpleNamespace(elicit_form=elicit), request_id=1)
        assert "error" in m.mail_propose_send("demo@example.invalid,other@example.invalid", "Demo", "Text")
        assert "error" in m.mail_propose_send("demo@example.invalid", "Demo\nBcc: other@example.invalid", "Text")
        for action in ("decline", "cancel", "accept"):
            p = m.mail_propose_send("demo@example.invalid", "Demo", "Text exact")
            assert p["proveidor"] == "outlook" and p["enviat"] is False
            r = await m.mail_confirm_send(p["codi"], ctx)
            assert r["enviat"] == (action == "accept")
            assert "error" in await m.mail_confirm_send(p["codi"], ctx)
        assert send.call_count == 1 and ms.call_count == 1 and not google.called
        assert "error" in m.mail_propose_send_gmail("demo@example.invalid", "Demo", "Text exact")
        with m.lock():
            m.save(m.GMAIL_FROM, {"address": "sender@example.invalid"})
        p = m.mail_propose_send_gmail("demo@example.invalid", "Demo", "Text exact")
        assert p["proveidor"] == "gmail" and p["remitent"] == "sender@example.invalid"
        r = await m.mail_confirm_send(p["codi"], ctx)
        assert r["enviat"] is True and send.call_args.args[1] == "demo-google"
        assert google.call_count == 1 and ms.call_count == 1
        send.side_effect = TimeoutError
        p = m.mail_propose_send("demo@example.invalid", "Demo", "Text exact")
        r = await m.mail_confirm_send(p["codi"], ctx)
        assert r["enviat"] is None
        assert "error" in await m.mail_confirm_send(p["codi"], ctx)
        assert send.call_count == 3
        send.side_effect = m.SendHTTPError(403, "PERMISSION_DENIED")
        p = m.mail_propose_send_gmail("demo@example.invalid", "Demo", "Text exact")
        r = await m.mail_confirm_send(p["codi"], ctx)
        assert r["enviat"] is False and r["http"] == 403 and r["motiu_api"] == "PERMISSION_DENIED"
        assert "error" in await m.mail_confirm_send(p["codi"], ctx)
        send.side_effect = None
        p = m.mail_propose_send_gmail("demo@example.invalid", "Demo", "Text exact")
        with m.lock():
            m.save(m.GMAIL_FROM, {"address": "changed@example.invalid"})
        r = await m.mail_confirm_send(p["codi"], ctx)
        assert r["enviat"] is False and send.call_count == 4
    for provider, status in (("outlook", 202), ("gmail", 200)):
        with patch.object(m.HTTP, "post") as post:
            res = post.return_value.__enter__.return_value
            res.status_code = status
            res.json.return_value = {"id": "demo"}
            p = {"proveidor": provider, "remitent": "sender@example.invalid", "destinatari": "demo@example.invalid", "assumpte": "Demo", "cos": "Text exact"}
            m.send_http(p, "demo-token")
            assert post.call_count == 1 and post.call_args.kwargs["allow_redirects"] is False
            payload = post.call_args.kwargs["json"]
            if provider == "outlook":
                assert post.call_args.args[0] == m.GRAPH + "sendMail"
                assert payload["message"]["toRecipients"][0]["emailAddress"]["address"] == p["destinatari"]
            else:
                assert post.call_args.args[0] == m.GMAIL + "messages/send"
                msg = BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(payload["raw"]))
                assert msg["To"] == p["destinatari"] and msg["Subject"] == "Demo"
                assert msg["From"] == p["remitent"] and msg["Date"]
                assert msg.get_content().strip() == "Text exact"


async def test_classify():
    with tempfile.TemporaryDirectory() as tmp, patch.object(m, "ROOT", Path(tmp) / "state"), patch.object(m, "ms_token", return_value="demo"):
        msg = {"id": "msg", "parentFolderId": "inbox", "categories": ["Keep"], "changeKey": "v1", "subject": "Demo", "isDraft": False}
        fs = {x: {"id": x, "displayName": x, "parentFolderId": "msgfolderroot", "isHidden": False} for x in ("msgfolderroot", "inbox", "archive", "deleteditems", "junkemail", "drafts", "outbox", "sentitems")}
        fs["trashchild"] = {"id": "trashchild", "displayName": "Sub", "parentFolderId": "deleteditems", "isHidden": False}
        def request(base, route, key, params=None):
            assert base == m.GRAPH
            if route.startswith("messages/"):
                return dict(msg)
            if route.startswith("mailFolders/"):
                return dict(fs[route.split("/")[1]])
            if route == "outlook/masterCategories":
                return {"value": [{"displayName": x} for x in ("Keep", "Demo")]}
            raise AssertionError(route)
        calls = []
        def write(key, p):
            calls.append(p["action"])
            msg["changeKey"] += "x"
            if p["action"] in ("move", "trash"):
                msg["parentFolderId"] = p["target"]["id"]
            else:
                msg["categories"] = p["target"]
            return m.CLASSIFY.message(key, "msg")
        async def elicit(**kw):
            assert "Demo" in kw["message"]
            return ElicitResult(action=action, content={} if action == "accept" else None)
        ctx = SimpleNamespace(session=SimpleNamespace(elicit_form=elicit), request_id=1)
        with patch.object(m, "request", side_effect=request), patch.object(m.CLASSIFY, "write", side_effect=write):
            assert "error" in m.mail_propose_move("msg", "deleteditems")
            assert "error" in m.mail_propose_move("msg", "trashchild")
            assert "error" in m.mail_propose_categories("msg", ["Unknown"])
            for action in ("decline", "cancel", "accept"):
                p = m.mail_propose_categories("msg", ["Demo"])
                assert p["escriptura"] is False
                r = await m.mail_confirm_change(p["codi"], ctx)
                assert r["escriptura"] == (action == "accept"), r
            assert msg["categories"] == ["Keep", "Demo"] and calls == ["categories"]
            p = m.mail_propose_move("msg", "archive")
            msg["changeKey"] = "edited"
            r = await m.mail_confirm_change(p["codi"], ctx)
            assert r["estat"] == "conflicte" and calls == ["categories"]
            p = m.mail_propose_move("msg", "archive")
            r = await m.mail_confirm_change(p["codi"], ctx)
            assert r["escriptura"] is True and msg["parentFolderId"] == "archive"
            r = await m.mail_confirm_change(p["codi"], ctx)
            assert r["escriptura"] is False and calls == ["categories", "move"]
            assert len(m.mail_change_history()["canvis"]) == 2
            p = m.mail_propose_categories("msg", retirar=["Demo"])
            with patch.object(m.CLASSIFY, "write", side_effect=TimeoutError) as err:
                r = await m.mail_confirm_change(p["codi"], ctx)
                assert r["escriptura"] is None
                await m.mail_confirm_change(p["codi"], ctx)
                assert err.call_count == 1
            assert m.mail_change_history()["canvis"][0]["estat"] == "incert"
            for action in ("decline", "cancel"):
                p = m.mail_propose_trash("msg")
                assert "paperera" in p["proposta"].lower() and p["escriptura"] is False
                assert (await m.mail_confirm_change(p["codi"], ctx))["escriptura"] is False
                assert msg["parentFolderId"] == "archive"
            action = "accept"
            p = m.mail_propose_trash("msg")
            msg["changeKey"] += "edit"
            assert (await m.mail_confirm_change(p["codi"], ctx))["estat"] == "conflicte"
            p = m.mail_propose_trash("msg")
            fs["deleteditems"]["id"] = "changed"
            assert (await m.mail_confirm_change(p["codi"], ctx))["escriptura"] is False
            fs["deleteditems"]["id"] = "deleteditems"
            p = m.mail_propose_trash("msg")
            with patch.object(m.PREFERENCES, "record_locked") as learn:
                r = await m.mail_confirm_change(p["codi"], ctx)
                assert r["estat"] == "verificat" and r["escriptura"] is True
                assert r["aprenentatge"] == "no registrada"
                learn.assert_not_called()
            assert msg["parentFolderId"] == "deleteditems" and msg["categories"] == ["Keep", "Demo"]
            assert m.mail_change_history()["canvis"][0]["action"] == "trash"
            assert "error" in m.mail_propose_trash("msg")
            assert (await m.mail_confirm_change(p["codi"], ctx))["escriptura"] is False
            msg["parentFolderId"] = "trashchild"
            assert "error" in m.mail_propose_trash("msg")
        for action in ("move", "trash", "categories"):
            p = {"action": action, "before": {"id": "msg"}, "target": {"id": "deleteditems" if action == "trash" else "archive"} if action in ("move", "trash") else ["Keep"]}
            with patch.object(m.HTTP, "request") as req, patch.object(m.CLASSIFY, "message", return_value={"id": "msg"}):
                res = req.return_value.__enter__.return_value
                res.status_code = 201 if action in ("move", "trash") else 200
                res.json.return_value = {"id": "msg"}
                m.CLASSIFY.write("demo", p)
                assert req.call_args.args[0] == ("POST" if action in ("move", "trash") else "PATCH")
                if action == "trash":
                    assert req.call_args.args[1] == m.GRAPH + "messages/msg/move"
                    assert req.call_args.kwargs["json"] == {"destinationId": "deleteditems"}
                assert req.call_args.kwargs["allow_redirects"] is False


async def test_read_state():
    from contextlib import nullcontext
    with tempfile.TemporaryDirectory() as tmp, patch.object(m, "ROOT", Path(tmp) / "state"), patch.object(m, "ms_token", return_value="demo"):
        msgs = {mid: {"id": mid, "parentFolderId": "inbox", "categories": ["Keep"], "changeKey": "v1",
                      "subject": "Demo", "isDraft": False, "isRead": True} for mid in ("one", "two", "three")}
        def request(base, route, key, params=None):
            if route.startswith("messages/"):
                return dict(msgs[route.split("/")[1]])
            if route.startswith("mailFolders/"):
                fid = route.split("/")[1]
                return {"id": fid, "displayName": fid, "parentFolderId": "msgfolderroot", "isHidden": False}
            raise AssertionError(route)
        calls = []
        fail_patch = False
        def http(method, url, **kw):
            mid = url.removeprefix(m.GRAPH + "messages/").split("/")[0]
            payload = kw["json"]
            calls.append((method, mid, payload))
            if method == "POST":
                assert url.endswith("/move") and set(payload) == {"destinationId"}
                msgs[mid]["parentFolderId"] = payload["destinationId"]
            else:
                assert method == "PATCH" and set(payload) == {"isRead"}
                if fail_patch:
                    raise TimeoutError
                msgs[mid]["isRead"] = payload["isRead"]
            msgs[mid]["changeKey"] += "x"
            return nullcontext(SimpleNamespace(status_code=201 if method == "POST" else 200, json=lambda: {"id": mid}))
        action = "decline"
        async def elicit(**kw):
            assert "no llegit" in kw["message"] or "llegit" in kw["message"]
            return ElicitResult(action=action, content={} if action == "accept" else None)
        ctx = SimpleNamespace(session=SimpleNamespace(elicit_form=elicit), request_id=1)
        with patch.object(m, "request", side_effect=request), patch.object(m.HTTP, "request", side_effect=http), patch.object(m.PREFERENCES, "record_locked", return_value="registrada") as learn:
            p = m.mail_propose_read_state("one", False)
            assert p["escriptura"] is False
            assert (await m.mail_confirm_change(p["codi"], ctx))["escriptura"] is False and not calls
            action = "accept"
            p = m.mail_propose_read_state("one", False)
            r = await m.mail_confirm_change(p["codi"], ctx)
            assert r["estat"] == "verificat" and msgs["one"]["isRead"] is False
            learn.assert_not_called()
            assert "error" in m.mail_propose_read_state("one", False)
            p = m.mail_propose_read_state("one", True)
            assert (await m.mail_confirm_change(p["codi"], ctx))["escriptura"] is True
            assert msgs["one"]["isRead"] is True
            p = m.mail_propose_move("one", "actionable", False)
            assert "actionable" in p["proposta"] and "no llegit" in p["proposta"]
            msgs["one"]["changeKey"] += "edit"
            assert (await m.mail_confirm_change(p["codi"], ctx))["estat"] == "conflicte"
            p = m.mail_propose_move("one", "actionable", False)
            q = m.mail_propose_read_state("two", False)
            lot = m.mail_propose_batch([p["codi"], q["codi"]])
            assert (await m.mail_confirm_batch(lot["codi"], ctx))["verificats"] == 2
            assert msgs["one"]["parentFolderId"] == "actionable" and msgs["one"]["isRead"] is False
            assert msgs["two"]["isRead"] is False and msgs["two"]["parentFolderId"] == "inbox"
            assert calls[-3:] == [("POST", "one", {"destinationId": "actionable"}), ("PATCH", "one", {"isRead": False}), ("PATCH", "two", {"isRead": False})]
            assert learn.call_count == 1
            p = m.mail_propose_move("three", "actionable", False)
            fail_patch = True
            r = await m.mail_confirm_change(p["codi"], ctx)
            assert r["escriptura"] is None and msgs["three"]["parentFolderId"] == "actionable"
            assert msgs["three"]["isRead"] is True
            n = len(calls)
            await m.mail_confirm_change(p["codi"], ctx)
            assert len(calls) == n
            assert m.mail_change_history()["canvis"][0]["estat"] == "incert"


async def test_batch():
    with tempfile.TemporaryDirectory() as tmp, patch.object(m, "ROOT", Path(tmp) / "state"), patch.object(m, "ms_token", return_value="demo"):
        messages = {f"m{i}": {"id": f"m{i}", "parentFolderId": "inbox", "categories": [], "changeKey": "v1", "subject": f"Demo {i}", "isDraft": False} for i in range(1, 5)}
        def request(base, route, key, params=None):
            if route.startswith("messages/"):
                return dict(messages[route.split("/")[1]])
            if route.startswith("mailFolders/"):
                fid = route.split("/")[1]
                return {"id": fid, "displayName": fid, "parentFolderId": "msgfolderroot", "isHidden": False}
            if route == "outlook/masterCategories":
                return {"value": [{"displayName": "Demo"}]}
            raise AssertionError(route)
        writes = []
        fail = None
        def write(key, p):
            mid = p["before"]["id"]
            writes.append(mid)
            if mid == fail:
                raise TimeoutError
            if p["action"] == "trash":
                messages[mid]["parentFolderId"] = p["target"]["id"]
            else:
                messages[mid]["categories"] = p["target"]
            messages[mid]["changeKey"] += "x"
            return m.CLASSIFY.message(key, mid)
        async def elicit(**kw):
            assert "CLASSIFICAR" in kw["message"]
            return ElicitResult(action=action, content={} if action == "accept" else None)
        ctx = SimpleNamespace(session=SimpleNamespace(elicit_form=elicit), request_id=1)
        with patch.object(m, "request", side_effect=request), patch.object(m.CLASSIFY, "write", side_effect=write):
            def batch(*ids):
                codes = [m.mail_propose_categories(mid, ["Demo"])["codi"] for mid in ids]
                return codes, m.mail_propose_batch(codes)["codi"]
            codes, b = batch("m1", "m2")
            assert "error" in m.mail_propose_batch(codes)
            assert (await m.mail_confirm_change(codes[0], ctx))["escriptura"] is False
            action = "decline"
            assert (await m.mail_confirm_batch(b, ctx))["escriptura"] is False and not writes
            assert not m.CLASSIFY.path(codes[0]).exists()
            codes, b = batch("m1", "m2")
            messages["m2"]["changeKey"] = "edited"
            action = "accept"
            assert (await m.mail_confirm_batch(b, ctx))["escriptura"] is False and not writes
            codes, b = batch("m1", "m2")
            result = await m.mail_confirm_batch(b, ctx)
            assert result["verificats"] == 2 and writes == ["m1", "m2"], result
            assert (await m.mail_confirm_batch(b, ctx))["escriptura"] is False
            assert len(m.mail_change_history()["canvis"]) == 2
            # A duplicate message cannot be approved twice in one batch.
            q1 = m.mail_propose_categories("m3", ["Demo"])["codi"]
            q2 = m.mail_propose_categories("m3", ["Demo"])["codi"]
            assert "error" in m.mail_propose_batch([q1, q2])
            # A timeout stops the batch, leaving a journal for the uncertain item.
            messages["m1"]["categories"] = []
            messages["m1"]["changeKey"] += "y"
            codes, b = batch("m1", "m3", "m4")
            fail = "m3"
            result = await m.mail_confirm_batch(b, ctx)
            assert result["verificats"] == 1 and result["incerts"] == 1 and result["no_executats"] == 1, result
            assert writes == ["m1", "m2", "m1", "m3"] and messages["m4"]["categories"] == []
            assert not m.CLASSIFY.path(codes[2]).exists()
            assert (await m.mail_confirm_batch(b, ctx))["escriptura"] is False


            # Mixed batch: explicit trash and classification, one approval.
            fail = None
            trash = m.mail_propose_trash("m2")["codi"]
            category = m.mail_propose_categories("m4", ["Demo"])["codi"]
            p = m.mail_propose_batch([trash, category])
            assert "paperera" in p["proposta"].lower()
            result = await m.mail_confirm_batch(p["codi"], ctx)
            assert result["verificats"] == 2, result
            assert messages["m2"]["parentFolderId"] == "deleteditems"
            assert messages["m4"]["categories"] == ["Demo"]


async def test_structure():
    with tempfile.TemporaryDirectory() as tmp, patch.object(m, "ROOT", Path(tmp) / "state"), patch.object(m, "ms_token", return_value="demo"):
        folders = {"root": {"id": "root", "displayName": "Root", "parentFolderId": "", "isHidden": False}}
        cats = {"old": {"id": "old", "displayName": "Existing", "color": "preset0"}}
        def request(base, route, key, params=None):
            assert base == m.GRAPH
            if route == "mailFolders":
                return {"value": [v for v in folders.values() if v["parentFolderId"] == "root"]}
            if route == "mailFolders/msgfolderroot":
                return folders["root"]
            if route == "outlook/masterCategories":
                return {"value": list(cats.values())}
            if route.startswith("outlook/masterCategories/"):
                return cats[route.split("/")[-1]]
            if route.startswith("mailFolders/"):
                return folders[route.split("/")[-1]]
            raise AssertionError(route)
        writes = []
        def write(key, p):
            writes.append(p["action"])
            if p["action"] == "folder":
                folders["new"] = {"id": "new", "displayName": p["name"], "parentFolderId": p["parent"]["id"], "isHidden": False}
            else:
                cats["cat"] = {"id": "cat", "displayName": p["name"], "color": p["color"]}
            return {"id": "new" if p["action"] == "folder" else "cat", "nom": p["name"]}
        async def elicit(**kw):
            assert "CREAR" in kw["message"]
            return ElicitResult(action=action, content={} if action == "accept" else None)
        ctx = SimpleNamespace(session=SimpleNamespace(elicit_form=elicit), request_id=1)
        with patch.object(m, "request", side_effect=request), patch.object(m.STRUCTURE, "write", side_effect=write):
            assert "error" in m.mail_propose_category("existing")
            assert "error" in m.mail_propose_category("Demo", "bad")
            assert "error" in m.mail_propose_folder("Demo\n")
            for action in ("decline", "cancel", "accept"):
                p = m.mail_propose_folder("Demo")
                assert p["escriptura"] is False
                r = await m.mail_confirm_structure(p["codi"], ctx)
                assert r["escriptura"] == (action == "accept"), r
            assert writes == ["folder"]
            assert "error" in m.mail_propose_folder("demo")
            p = m.mail_propose_category("Demo", "preset5")
            cats["other"] = {"id": "other", "displayName": "Demo", "color": "preset5"}
            r = await m.mail_confirm_structure(p["codi"], ctx)
            assert r["escriptura"] is False and writes == ["folder"]
            del cats["other"]
            p = m.mail_propose_category("Demo", "preset5")
            assert (await m.mail_confirm_structure(p["codi"], ctx))["escriptura"] is True
            assert (await m.mail_confirm_structure(p["codi"], ctx))["escriptura"] is False
            assert writes == ["folder", "category"]
            assert len(m.mail_structure_history()["canvis"]) == 2
            p = m.mail_propose_category("Another")
            with patch.object(m.STRUCTURE, "write", side_effect=TimeoutError) as err:
                assert (await m.mail_confirm_structure(p["codi"], ctx))["escriptura"] is None
                await m.mail_confirm_structure(p["codi"], ctx)
                assert err.call_count == 1
        for action in ("folder", "category"):
            p = {"action": action, "name": "Demo", "parent": {"id": "root", "root": True}, "color": "preset0"}
            with patch.object(m.HTTP, "post") as post, patch.object(m.STRUCTURE, "get", return_value={"id": "created", "displayName": "Demo", "color": "preset0"}), patch.object(m.CLASSIFY, "folder", return_value={"id": "created", "displayName": "Demo", "parentFolderId": "root", "isHidden": False}):
                res = post.return_value.__enter__.return_value
                res.status_code = 201
                res.json.return_value = {"id": "created"}
                assert m.STRUCTURE.write("demo", p)["id"] == "created"
                assert post.call_args.args[0] == m.GRAPH + ("mailFolders" if action == "folder" else "outlook/masterCategories")
                assert post.call_args.kwargs["allow_redirects"] is False
        # A subfolder uses the explicit parent route, never an arbitrary URL.
        assert m.STRUCTURE.route({"action": "folder", "parent": {"id": "parent/id", "root": False}}) == "mailFolders/parent%2Fid/childFolders"


async def test_preferences():
    from preferences import FILE
    import time
    with tempfile.TemporaryDirectory() as tmp, patch.object(m, "ROOT", Path(tmp) / "state"), patch.object(m, "ms_token", return_value="demo"):
        fs = {x: {"id": x, "displayName": x, "parentFolderId": "msgfolderroot", "isHidden": False}
              for x in ("msgfolderroot", "inbox", "archive", "other", "deleteditems", "junkemail", "drafts", "outbox", "sentitems")}
        address = "sender@example.invalid"
        messages = {x: {"id": x, "subject": "PRIVATE SUBJECT", "parentFolderId": "inbox", "categories": [],
                        "changeKey": "v1", "isDraft": False, "from": {"emailAddress": {"address": address}}}
                    for x in ("one", "two", "three", "four", "five", "six")}
        messages["six"]["from"] = {"emailAddress": {"address": "different@example.invalid"}}
        messages["two"]["from"] = {"emailAddress": {"address": address.upper()}}
        known = ["Demo"]
        def request(base, route, key, params=None):
            assert base == m.GRAPH
            if route == "mailFolders/inbox/messages":
                return {"value": [x.copy() for x in messages.values() if x["parentFolderId"] == "inbox"]}
            if route.startswith("messages/"):
                return messages[route.split("/")[1]].copy()
            if route.startswith("mailFolders/"):
                if route.split("/")[1] not in fs:
                    raise m.Stop("Carpeta desconeguda")
                return fs[route.split("/")[1]].copy()
            if route == "outlook/masterCategories":
                return {"value": [{"displayName": x} for x in known]}
            raise AssertionError(route)
        def write(key, p):
            msg = messages[p["before"]["id"]]
            msg["changeKey"] += "x"
            if p["action"] == "move":
                msg["parentFolderId"] = p["target"]["id"]
            else:
                msg["categories"] = p["target"]
            return m.CLASSIFY.message(key, msg["id"])
        async def elicit(**kw):
            return ElicitResult(action=action, content={} if action == "accept" else None)
        ctx = SimpleNamespace(session=SimpleNamespace(elicit_form=elicit), request_id=1)
        def suggests(mid):
            rows = m.mail_suggest_classification()["correus"]
            return next(x["suggeriments_locals"] for x in rows if x["id"] == mid)
        with patch.object(m, "request", side_effect=request), patch.object(m.CLASSIFY, "write", side_effect=write) as writes:
            assert m.mail_classification_preferences()["decisions_vigents"] == 0
            assert suggests("three") == []
            p = m.mail_propose_move("one", "archive")
            action = "decline"
            assert (await m.mail_confirm_change(p["codi"], ctx))["escriptura"] is False
            assert m.mail_classification_preferences()["decisions_vigents"] == 0
            action = "accept"
            p = m.mail_propose_move("one", "archive")
            assert (await m.mail_confirm_change(p["codi"], ctx))["aprenentatge"] == "registrada"
            assert suggests("three") == []
            p = m.mail_propose_move("two", "archive")
            assert (await m.mail_confirm_change(p["codi"], ctx))["aprenentatge"] == "registrada"
            assert suggests("three") == [{"accio": "moure", "carpeta": {"id": "archive", "name": "archive"}, "exemples": 2}]
            assert suggests("six") == []
            # Two distinct category changes in an approved batch are learned.
            pairs = [m.mail_propose_categories(mid, ["Demo"])["codi"] for mid in ("one", "two")]
            lot = m.mail_propose_batch(pairs)
            assert (await m.mail_confirm_batch(lot["codi"], ctx))["verificats"] == 2
            assert {"accio": "afegir_categoria", "categoria": "Demo", "exemples": 2} in suggests("three")
            # Read-only suggestions don't issue writes or create proposals.
            before = writes.call_count
            suggests("three")
            assert writes.call_count == before and not list(m.ROOT.glob("classify-*.json"))
            # Conflicting paths suppress move suggestions.
            p = m.mail_propose_move("four", "other")
            await m.mail_confirm_change(p["codi"], ctx)
            assert all(x["accio"] != "moure" for x in suggests("three"))
            # Correction of a category on the same message replaces the earlier vote.
            p = m.mail_propose_categories("one", retirar=["Demo"])
            await m.mail_confirm_change(p["codi"], ctx)
            assert suggests("three") == []
            assert m.mail_classification_preferences()["decisions_vigents"] == 5
            raw = (m.ROOT / FILE).read_text()
            assert address not in raw and "PRIVATE SUBJECT" not in raw and '"one"' not in raw
            # A failed write is never learned.
            with patch.object(m.CLASSIFY, "write", side_effect=TimeoutError):
                p = m.mail_propose_move("five", "archive")
                assert (await m.mail_confirm_change(p["codi"], ctx))["escriptura"] is None
            assert m.mail_classification_preferences()["decisions_vigents"] == 5
            # Learning errors don't change verified outcome.
            with patch.object(m.PREFERENCES, "record_locked", side_effect=OSError):
                p = m.mail_propose_categories("five", ["Demo"])
                r = await m.mail_confirm_change(p["codi"], ctx)
                assert r["escriptura"] is True and r["aprenentatge"] == "no disponible"
            with m.lock():
                state = m.PREFERENCES.state()
                for e in state["events"]:
                    e["data"] = time.time() - 181 * 86400
                m.save(FILE, state)
            assert m.mail_classification_preferences()["decisions_vigents"] == 0
            assert suggests("three") == []
            m.PREFERENCES.reset()
            assert not (m.ROOT / FILE).exists()


async def test_mcp():
    decisions = iter(("decline", "accept", "cancel") * 4)
    async def callback(context, params):
        assert params.requestedSchema == {"type": "object", "properties": {}}
        action = next(decisions)
        return ElicitResult(action=action, content={} if action == "accept" else None)
    with tempfile.TemporaryDirectory() as home:
        params = StdioServerParameters(command=sys.executable,
            args=[str(Path(m.__file__).resolve()), "serve"], env={"HOME": home})
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w, elicitation_callback=callback) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                assert {t.name for t in tools} == {f.__name__ for f in m.TOOLS} | {"mail_propose_send", "mail_propose_send_gmail", "mail_confirm_send", "mail_propose_move", "mail_propose_read_state", "mail_propose_trash", "mail_propose_categories", "mail_confirm_change", "mail_propose_batch", "mail_confirm_batch", "mail_propose_folder", "mail_propose_category", "mail_confirm_structure"}
                for t in tools:
                    assert "proveidor" not in t.inputSchema.get("properties", {})
                    if t.name in {f.__name__ for f in m.TOOLS}:
                        assert t.annotations.readOnlyHint
                result = await session.call_tool("mail_list", {"limit": 0})
                assert "Límit" in str(result)
                for action in ("decline", "accept", "cancel"):
                    result = await session.call_tool("mail_confirm_send", {"codi": "PROVA"})
                    assert json.loads(result.content[0].text) == {"estat": "simulació", "resposta": action, "enviat": False}
                for action in ("decline", "accept", "cancel"):
                    result = await session.call_tool("mail_confirm_change", {"codi": "PROVA"})
                    assert json.loads(result.content[0].text) == {"estat": "simulació", "resposta": action, "escriptura": False}
                for action in ("decline", "accept", "cancel"):
                    result = await session.call_tool("mail_confirm_batch", {"codi": "PROVA"})
                    assert json.loads(result.content[0].text) == {"estat": "simulació", "resposta": action, "escriptura": False}
                for action in ("decline", "accept", "cancel"):
                    result = await session.call_tool("mail_confirm_structure", {"codi": "PROVA"})
                    assert json.loads(result.content[0].text) == {"estat": "simulació", "resposta": action, "escriptura": False}


if __name__ == "__main__":
    import os
    os.umask(0o077)
    test()
    asyncio.run(test_send())
    asyncio.run(test_classify())
    asyncio.run(test_read_state())
    asyncio.run(test_batch())
    asyncio.run(test_structure())
    asyncio.run(test_preferences())
    asyncio.run(test_mcp())
    print("OK: proves de Mail i MCP sense comptes reals.")
