"""Offline regression and MCP tests. No real OneDrive credentials are used."""

import asyncio
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import sebastian as s


class Remote:
    def __init__(self):
        self.raw = b"(B) Revisar +Demo due:2032-05-25\r\n"
        self.etag = 1
        self.calls = []
        self.conflict = False

    def __call__(self, k, path, body=None, etag=None):
        self.calls.append(path)
        if path.endswith("/content"):
            if body is None:
                return self.raw
            if self.conflict or etag != str(self.etag):
                raise s.Stop("Conflicte")
            self.raw = body
            self.etag += 1
        return dict(file={}, id="abc", eTag=str(self.etag), size=len(self.raw))


async def test():
    with tempfile.TemporaryDirectory() as d:
        s.HOME = Path(d) / "state"
        raw = b"\xef\xbb\xbf(A) Tasca +Demo\r\nx 2030-02-02 Fet\r\n"
        assert s.change(raw, "list", "demo") == ["(A) Tasca +Demo"]
        assert s.change(raw, "add", "Test") == raw + b"Test\r\n"
        assert b"Tasca +Demo pri:A\r\n" in s.change(raw, "complete", "(A) Tasca +Demo")
        assert s.change(
            raw, "update", "(A) Tasca +Demo", "(B) Tasca +Demo"
        ) == raw.replace(b"(A)", b"(B)")
        assert s.change(b"A\nB", "update", "B", "C") == b"A\nC"
        for args in [
            ("add", "A"),
            ("add", "a\nb"),
            ("complete", "A"),
            ("update", "A", "C"),
            ("update", "B", "A"),
            ("update", "B", "x fet"),
            ("update", "B", ""),
            ("update", "B", "dos\nlínies"),
            ("update", "C", "D"),
            ("update", "B", "B"),
            ("update", "x fet", "pendent"),
        ]:
            try:
                s.change(b"A\nA\nB\nx fet", *args)
            except s.Stop:
                continue
            raise AssertionError(args)
        assert "lectura" in s.safe("add", "Prova")["error"]
        assert "lectura" in s.todo_update("A", "B")["error"]
        s.save("write", b"yes")
        r = Remote()
        with patch.object(s, "token", return_value="fake"), patch.object(s, "graph", r):
            old = r.raw
            task = s.todo_list()["pendents"][0]
            assert len(r.calls) == 3
            r.calls.clear()
            assert s.todo_list()["pendents"] == [task] and len(r.calls) == 1
            r.etag += 1
            r.raw += b"Extern\n"
            assert s.todo_list()["pendents"] == [task, "Extern"]
            new = task + " plan:2032-05-21 est:120m"
            assert "estat" in s.todo_update(task, new)
            assert r.raw == new.encode() + b"\r\nExtern\n"
            assert (s.HOME / "anterior.txt").read_bytes() == old + b"Extern\n"
            assert "error" in s.todo_update(task, "stale")
            r.conflict = True
            assert "Conflicte" in s.todo_update(new, task)["error"]
            r.conflict = False
            assert "estat" in s.todo_complete(new)
            assert s.run("list", "", refresh=True) == ["Extern"]
            (s.HOME / s.SNAP).write_bytes(b"bad")
            assert s.run("list", "") == ["Extern"]
            with patch.object(s, "meta", side_effect=s.Stop("offline")):
                assert "error" in s.todo_list()
            with patch.object(
                s,
                "meta",
                side_effect=[
                    (("abc", "2", len(r.raw)), None),
                    (("abc", "3", len(r.raw)), None),
                ],
            ):
                assert "canviat" in s.todo_update("Extern", "Edit")["error"]
        with patch.object(s.HTTP, "request") as req, patch.object(s.HTTP, "get") as get:
            req.return_value.status_code = 302
            req.return_value.headers = {"Location": "https://example.org/fake"}
            resp = get.return_value.__enter__.return_value
            resp.status_code = 200
            resp.iter_content.return_value = [b"abc"]
            assert s.graph("fake", "/items/test/content") == b"abc"
            assert "headers" not in get.call_args.kwargs
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(Path(s.__file__).resolve()), "serve"],
            env={
                "PYTHONPATH": os.pathsep.join(sys.path),
                "HOME": d,
                "PATH": os.environ["PATH"],
                "PYTHONWARNINGS": "error",
            },
        )
        async with stdio_client(params) as (rd, w):
            async with ClientSession(rd, w) as c:
                await c.initialize()
                assert {t.name for t in (await c.list_tools()).tools} == {
                    "todo_list",
                    "todo_add",
                    "todo_complete",
                    "todo_update",
                }
                result = await c.call_tool(
                    "todo_update", {"line": "Test", "new_line": "Nova"}
                )
                assert "lectura" in result.content[0].text
        print(
            "OK · edició, format, duplicats, conflictes, memòria cau, escriptura simulada i MCP stdio (4 ferramentes)"
        )


if __name__ == "__main__":
    asyncio.run(test())

with tempfile.TemporaryDirectory() as home, patch.object(s, "HOME", Path(home)):
    try:
        s.token()
    except s.Stop as exc:
        assert "sebastian.py login" in str(exc)
    else:
        raise AssertionError("Falta l’avís de configuració inicial")
