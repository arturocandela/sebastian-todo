import agenda, asyncio, sys, os, tempfile, json
from pathlib import Path
from unittest.mock import patch
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def block(a, b):
    return dict(
        start=f"2032-02-20T{a}:00Z", end=f"2032-02-20T{b}:00Z", summary="PRIVATE"
    )


data = {
    "calendars": {
        "id1": {"busy": [block("08:00", "10:00")]},
        "id2": {"busy": [block("09:00", "11:00")]},
    }
}
c = {"personal": "id1", "familiar": "id2"}
with patch.object(agenda, "api", return_value=data):
    out = agenda.slots("2032-02-20", 1, c)
    assert out["ocupat"] == [["2032-02-20T09:00:00+01:00", "2032-02-20T12:00:00+01:00"]]
    assert all(x not in json.dumps(out) for x in ("PRIVATE", "id1", "id2"))
    assert "error" in agenda.slots("2032-02-20", 1, dict(c, laboral="absent"))
    data["calendars"]["id2"] = {"errors": [{"reason": "notFound"}], "busy": []}
    assert "error" in agenda.slots("2032-02-20", 1, c)
    data["calendars"]["id1"] = {"busy": []}
    out = agenda.slots("2027-03-28", 1, {"personal": "id1"})
    assert agenda.parse(out["fi_exclusiu"]) - agenda.parse(out["inici"]) == 23 * 3600


async def test():
    with tempfile.TemporaryDirectory() as home:
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(Path(agenda.__file__)), "serve"],
            env={"HOME": home},
        )
        async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
            await s.initialize()
            assert [t.name for t in (await s.list_tools()).tools] == [
                "calendar_busy",
                "calendar_free",
                "calendar_propose",
                "calendar_confirm",
            ]
            out = await s.call_tool("calendar_busy", {})
            assert "error" in out.content[0].text


asyncio.run(test())
print("OK · intervals, privacitat, errors, horari estival i MCP stdio")

from plan import day_plan
from datetime import date, datetime


def example():
    import tomllib

    def load(name):
        return tomllib.loads(
            Path(__file__).with_name(name + ".example.toml").read_text()
        )

    return dict(load("planning"), cal=load("calendari_escolar"))


def check(d, work, c):
    return day_plan(
        d, {"personal": [], "laboral": work, "familiar": []}, c, datetime(2029, 1, 1)
    )


cfg = example()
cfg.update(portar=[1], arreplegar=[1])
cfg["cal"].update(actiu=True, filtrar_horari=True)
d = date(2030, 4, 1)
assert d.weekday() == 0
assert check(d, [], cfg)["marges_estimats"]
for key in ("nadal", "pasqua"):
    for dt in cfg["cal"][key]:
        assert not check(dt, [], cfg)["marges_estimats"]
holiday = date(2030, 4, 22)
work = [(600, 720)]
assert check(holiday, work, cfg)["centre_omes_per_coincidencia"]
assert check(holiday, work + [(735, 750)], cfg)["ocupat"]["laboral"]
assert check(d, [(515, 550)], cfg)["avisos"]
assert check(date(2030, 4, 6), [], cfg)["finestres_gimnas"]
print("OK · trajectes, conflictes i excepcions")


def blocked(fn, *args):
    try:
        fn(*args)
    except SystemExit:
        return
    raise AssertionError("operació no bloquejada")


with (
    patch("builtins.print"),
    tempfile.TemporaryDirectory() as home,
    patch.object(agenda, "ROOT", Path(home)),
    patch.object(agenda.sys.stdin, "isatty", return_value=True),
    patch("builtins.input", return_value="APROVE") as answer,
):
    ids = dict(personal="p", laboral="l", familiar="f")
    agenda.save("selected.json", ids)
    table = {k: {"busy": []} for k in ("p", "l", "f", "dest@group")}
    inserted = []

    def fake(route, body=None, params=None, writing=False):
        assert writing
        if route == "users/me/calendarList/primary":
            return {"id": "p"}
        if route == "calendars":
            return {"id": "dest@group"}
        if route == "freeBusy":
            assert len(body["items"]) == 4
            return {"calendars": table}
        assert route == "calendars/dest%40group/events"
        inserted.append(body)
        return body

    with patch.object(agenda, "api", side_effect=fake):
        answer.return_value = "CREA"
        agenda.setup()
        agenda.setup()
        day = "2090-02-01"

        def new():
            return agenda.calendar_propose("Prova", day, "11:00", 30)["codi"]

        code = new()
        answer.return_value = "NO"
        agenda.approve(code)
        answer.return_value = "APROVE"
        table["f"]["busy"] = [
            dict(start=day + "T11:10:00+01:00", end=day + "T11:40:00+01:00")
        ]
        blocked(agenda.approve, code)
        assert not inserted
        table["f"]["busy"] = []
        agenda.approve(code)
        blocked(agenda.approve, code)
        assert len(inserted) == 1 and inserted[0]["visibility"] == "private"
        assert "attendees" not in inserted[0]
        code = new()
        p = agenda.read(agenda.path(code).name)
        agenda.save(agenda.path(code).name, dict(p, expires=0))
        blocked(agenda.approve, code)
        code = new()
        agenda.reject(code)
        blocked(agenda.approve, code)
        assert len(inserted) == 1
        assert "error" in agenda.calendar_propose("a\nb", day, "11:00", 30)
        assert "error" in agenda.calendar_propose("prova", day, "01:00", 30)
print(
    "OK · destí fix, proposta, aprovació, rebuig, caducitat, revalidació, repetició i escriptura simulada"
)

from mcp.types import ElicitResult
from types import SimpleNamespace


async def simulate():
    decisions = iter(["decline", "accept", "cancel"])

    async def callback(context, params):
        assert params.requestedSchema == {"type": "object", "properties": {}}
        action = next(decisions)
        return ElicitResult(action=action, content={} if action == "accept" else None)

    with tempfile.TemporaryDirectory() as home:
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(Path(agenda.__file__)), "serve"],
            env={"HOME": home},
        )
        async with (
            stdio_client(params) as (r, w),
            ClientSession(r, w, elicitation_callback=callback) as s,
        ):
            await s.initialize()
            for a in ("decline", "accept", "cancel"):
                res = await s.call_tool("calendar_confirm", {"codi": "PROVA"})
                assert not res.isError, res
                assert json.loads(res.content[0].text) == {
                    "estat": "simulació", "resposta": a, "escriptura": False
                }, res
            assert not (
                Path(home) / ".local/share/sebastian-suite/agenda/target.json"
            ).exists()
    with (
        tempfile.TemporaryDirectory() as home,
        patch.object(agenda, "ROOT", Path(home)),
        patch.object(agenda, "api", side_effect=fake),
    ):
        agenda.save("selected.json", ids)
        agenda.save("target.json", dict(owner="p", id="dest@group"))

        async def elicit(**kw):
            assert "11:00–11:30" in kw["message"]
            if action == "conflict":
                table["f"]["busy"] = [
                    dict(start=day + "T11:00:00+01:00", end=day + "T12:00:00+01:00")
                ]
            if action == "timeout":
                raise TimeoutError
            return ElicitResult(
                action="accept" if action == "conflict" else action, content={}
            )

        ctx = SimpleNamespace(session=SimpleNamespace(elicit_form=elicit), request_id=1)
        n = len(inserted)
        for action in ("cancel", "decline", "timeout", "conflict", "accept"):
            code = new()
            res = await agenda.calendar_confirm(code, ctx)
            table["f"]["busy"] = []
            assert len(inserted) == n + int(action == "accept"), res
            if action == "accept":
                assert res["estat"] == "guardat", res
                assert res["aprovacio_humana"] == "acceptada"
                assert res["escriptura"] is True
                assert "error" in await agenda.calendar_confirm(code, ctx)
            elif action == "decline":
                assert not agenda.path(code).exists()
                assert res["estat"] == "denegat"
                assert res["aprovacio_humana"] == "denegada"
                assert res["escriptura"] is False
            elif action == "conflict":
                assert res["estat"] == "sense verificar"
                assert res["aprovacio_humana"] == "acceptada"
                assert res["escriptura"] is None
            else:
                assert res["aprovacio_humana"] == "no_confirmada"
                assert res["escriptura"] is False


asyncio.run(simulate())
print(
    "OK · MCP stdio amb resposta humana simulada, rebuig, cancel·lació, espera, conflicte i reserva única"
)

from resum import briefing

d = date(2031, 2, 3)
assert not briefing("nit", d, ["(A) Exemple +Prova", "Un dia +AlgunDia"], {})
assert "vençuda" in briefing("nit", d, ["Exemple due:2031-02-02"], {})
assert "demà" in briefing("nit", d, ["Notes plan:2031-02-04"], {})
assert "Exemple" in briefing("setmana", d, ["Exemple due:2031-02-10"], {"dies": {}})
assert "10:00" in briefing(
    "mati",
    d,
    [],
    {"dies": {str(d): {"ocupat": {"pla": ["10:00–11:00"]}, "avisos": []}}},
)
with (
    tempfile.TemporaryDirectory() as home,
    patch.object(agenda, "ROOT", Path(home)),
    patch.object(agenda.Credentials, "from_authorized_user_file") as load,
):
    creds = load.return_value
    creds.valid = False
    creds.to_json.return_value = '{"token":"test"}'
    (agenda.ROOT / "target.json").touch()
    agenda.credentials()
    assert agenda.read("writer.json")["token"] == "test"
    creds.refresh.assert_called_once()
    creds.valid = True
    agenda.credentials()
    creds.refresh.assert_called_once()
print("OK · resums, silenci i renovació OAuth simulada")

with patch.object(agenda, "calendars", return_value={}):
    result = agenda.calendar_propose("Exemple", "2090-02-01", "11:00", 30)
    assert "agenda.py init-plan" in result["error"]

for mode in ("mati", "nit", "setmana"):
    first = "2031-02-10" if mode == "setmana" else str(d)
    info = {
        "dies": {
            first: {
                "ocupat": {"laboral": ["08:00–09:00", "17:00–18:00"]},
                "avisos": [],
            }
        }
    }
    summary = briefing(
        mode,
        d,
        [
            "Una due:2031-02-31 plan:2031-02-03",
            "Dos plan:incorrecte due:2031-02-03",
            "Tres due:2031-02-03",
            "x Arxivada due:2031-02-30",
            "Test +Prova plan:2031-02-30",
        ],
        info,
    )
    assert "ignorades en Todo.txt (2)" in summary
    assert "Una · prevista 03/02" in summary and "Dos · venç 03/02" in summary
    assert "Tres · venç 03/02" in summary
    if mode != "nit":
        assert "laboral 08:00–09:00, 17:00–18:00" in summary
        assert "08:00–18:00" not in summary
assert "ignorades" in briefing("nit", d, ["Exemple due:2031-02-29"], {})
assert not briefing("nit", d, ["Exemple due:2032-02-29"], {})
print("OK · dates invàlides aïllades i intervals laborals separats")
