"""Offline tests. There are no real accounts, tokens or messages here."""
import asyncio
import base64
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import mail as m


def encoded(s):
    return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")


def test():
    graph = {"id": "demo-id", "subject": "Demo", "from": {"emailAddress": {"address": "sender@example.invalid"}},
             "isRead": False, "categories": ["Demo"], "body": {"contentType": "html", "content": "<p>Text</p><script>SECRET</script>"},
             "bodyPreview": "NO_RETURN", "attachments": [{"contentBytes": "NO_RETURN"}]}
    with patch.object(m, "api", return_value={"value": [graph], "@odata.nextLink": "never-follow"}) as api:
        out = m.mail_unread("outlook")
        assert out["correus"][0]["llegit"] is False and out["mes_resultats"]
        assert "NO_RETURN" not in json.dumps(out) and "SECRET" not in json.dumps(out)
        assert api.call_args.args[1] == "mailFolders/inbox/messages"
        assert "isRead eq false" in api.call_args.args[2]["$filter"]
        assert api.call_count == 1
    with patch.object(m, "api", return_value=graph) as api:
        out = m.mail_read("outlook", "demo/id")
        assert out["cos"] == "Text" and "SECRET" not in json.dumps(out)
        assert api.call_args.args[1] == "messages/demo%2Fid"
    with patch.object(m, "api") as api:
        assert "error" in m.mail_list("outlook", 21)
        assert "error" in m.mail_read("gmail", "..")
        assert "error" in m.mail_search("outlook", '"bad"')
        assert "error" in m.mail_list("bad")
        api.assert_not_called()
    payload = {"mimeType": "multipart/mixed", "headers": [{"name": "Subject", "value": "Demo"}], "parts": [
        {"mimeType": "text/plain", "body": {"data": encoded("Bon dia")}},
        {"mimeType": "text/plain", "filename": "private.txt", "body": {"data": encoded("ATTACHMENT")}},
        {"mimeType": "text/html", "body": {"data": encoded("<p>Duplicate</p>")}},
    ]}
    gmail = {"id": "demo", "labelIds": ["INBOX", "UNREAD"], "payload": payload}
    with patch.object(m, "api", side_effect=[{"messages": [{"id": "demo"}]}, gmail]) as api:
        out = m.mail_list("gmail")
        assert out["correus"][0]["llegit"] is False
        assert "Bon dia" not in json.dumps(out) and "ATTACHMENT" not in json.dumps(out)
        assert api.call_args.args[2]["format"] == "metadata"
    with patch.object(m, "api", return_value=gmail) as api:
        out = m.mail_read("gmail", "demo")
        assert out["cos"] == "Bon dia" and not out["truncat"]
        assert api.call_count == 1
    with patch.object(m, "api", return_value={"value": [{"id": "cat", "displayName": "Demo", "color": "preset1"}]}) as api:
        assert m.mail_categories()["categories"][0]["nom"] == "Demo"
        assert api.call_args.args[1] == "outlook/masterCategories"
    with patch.object(m, "api", return_value={"value": [{"id": "folder", "displayName": "Demo", "childFolderCount": 2}]}) as api:
        assert m.mail_folders()["carpetes"][0]["subcarpetes"] == 2
        assert m.mail_folders("folder")["carpetes"]
        assert api.call_args.args[1] == "mailFolders/folder/childFolders"
    long = dict(graph, body={"contentType": "text", "content": "x" * (m.MAX_BODY + 1)})
    with patch.object(m, "api", return_value=long):
        assert m.mail_read("outlook", "demo")["truncat"]
    with patch.object(m, "api", side_effect=RuntimeError("secret test")):
        assert "secret" not in json.dumps(m.mail_list("outlook"))
    with tempfile.TemporaryDirectory() as tmp:
        with patch.object(m, "ROOT", Path(tmp) / "state"):
            with m.lock():
                m.save("test.json", {"x": 1})
            assert m.read("test.json") == {"x": 1}
            assert (m.ROOT.stat().st_mode & 0o777) == 0o700
            with patch.object(m, "api") as api:
                assert "error" in m.mail_read("outlook", "\n")
                api.assert_not_called()


async def test_mcp():
    params = StdioServerParameters(command=sys.executable,
                                   args=[str(Path(m.__file__).resolve()), "serve"])
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            assert {t.name for t in tools} == {f.__name__ for f in m.TOOLS}
            assert all(t.annotations and t.annotations.readOnlyHint for t in tools)
            result = await session.call_tool("mail_list", {"proveidor": "outlook", "limit": 0})
            assert "Límit" in str(result)


if __name__ == "__main__":
    import os
    os.umask(0o077)
    test()
    asyncio.run(test_mcp())
    print("OK: proves de Mail i MCP sense comptes reals.")
