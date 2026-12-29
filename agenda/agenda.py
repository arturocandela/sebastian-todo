import os, sys, json, tempfile, anyio
from typing import Any
from pathlib import Path
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import AuthorizedSession

ROOT = Path.home() / ".local/share/sebastian-suite/agenda"
TZ = ZoneInfo("Europe/Madrid")
SCOPES = [
    "https://www.googleapis.com/auth/calendar." + s
    for s in ("calendarlist.readonly", "events.freebusy")
]
BASE = "https://www.googleapis.com/calendar/v3/"


def save(name, data):
    with tempfile.NamedTemporaryFile(dir=ROOT, mode="w", delete=False) as f:
        json.dump(data, f)
    os.replace(f.name, ROOT / name)


WRITE = SCOPES + ["https://www.googleapis.com/auth/calendar.app.created"]
NAME = "🦀 Sebastian"


def login(path, write=False):
    client = json.loads(Path(path).read_text())["installed"]
    flow = InstalledAppFlow.from_client_config(
        {
            "installed": dict(
                client,
                auth_uri="https://accounts.google.com/o/oauth2/auth",
                token_uri="https://oauth2.googleapis.com/token",
            )
        },
        WRITE if write else SCOPES,
        autogenerate_code_verifier=True,
    )
    creds = flow.run_local_server(
        host="127.0.0.1",
        port=8765,
        open_browser=False,
        prompt="consent",
        access_type="offline",
        timeout_seconds=300,
        authorization_prompt_message="Obri en el navegador privat del teu equip {url}",
    )
    if not creds.refresh_token:
        raise ValueError("Falta el permís per a renovar la sessió")
    if write:
        if not creds.has_scopes(WRITE) or (
            creds.granted_scopes and set(creds.granted_scopes) != set(WRITE)
        ):
            raise ValueError("Revisa permisos")
        current = read("selected.json")
        with AuthorizedSession(creds) as session:
            r = session.get(BASE + "users/me/calendarList/primary", timeout=15)
            r.raise_for_status()
            if r.json()["id"] != current["personal"]:
                sys.exit(
                    "El compte no coincidix amb el personal principal seleccionat."
                )
        save("writer.json", json.loads(creds.to_json()))
        print(
            "Autorització renovada."
            if (ROOT / "target.json").exists()
            else "Permís guardat. Executa init-plan."
        )
        return
    save("token.json", json.loads(creds.to_json()))
    # Keep existing account selection until the user runs select.
    print("Autorització guardada. Ara executa select.")


def read(name):
    return json.loads((ROOT / name).read_text())


def credentials(writing=False, force=False):
    from google.auth.transport.requests import Request

    writer = writing or (ROOT / "target.json").exists()
    filename = "writer.json" if writer else "token.json"
    with (ROOT / "oauth.lock").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        creds = Credentials.from_authorized_user_file(
            ROOT / filename, WRITE if writer else SCOPES
        )
        if force or not creds.valid:
            creds.refresh(Request())
            save(filename, json.loads(creds.to_json()))
        return creds


def verify():
    if not (ROOT / "target.json").exists():
        sys.exit("Falta el calendari de la 0.3.")
    credentials(True, True)
    check = calendar_busy()
    if "error" in check or not {"pla", "personal", "laboral", "familiar"} <= set(
        check["calendaris"]
    ):
        sys.exit("Revisa autorització i calendaris")
    print(
        f"OK · renovació OAuth i lectura de {len(check['calendaris'])} calendaris. No s’ha escrit cap cita."
    )


def api(route, body=None, params=None, writing=False):
    creds = credentials(writing)
    with AuthorizedSession(creds) as session:
        r = session.request(
            "POST" if body else "GET",
            BASE + route,
            json=body,
            params=params,
            timeout=15,
            allow_redirects=False,
        )
        if r.status_code not in (200, 201):
            raise RuntimeError(f"Google HTTP {r.status_code}")
        return r.json()


def select():
    page = None
    items = []
    while True:
        response = api(
            "users/me/calendarList",
            params={
                "fields": "nextPageToken,items(id,summary,summaryOverride,primary,accessRole)",
                "pageToken": page,
                "showHidden": "true",
            },
        )
        items.extend(response.get("items", []))
        page = response.get("nextPageToken")
        if not page:
            break
    for i, c in enumerate(items, 1):
        print(
            i,
            repr(c.get("summaryOverride") or c.get("summary", "?")),
            c.get("accessRole"),
            "*" if c.get("primary") else "",
        )
    chosen = {}
    for role in ["personal", "familiar", "laboral", "sebastian"]:
        n = input(f"{role} (número o Enter per a ometre) ").strip()
        if not n:
            continue
        if not 1 <= int(n) <= len(items):
            raise ValueError()
        key = items[int(n) - 1]["id"]
        if key in chosen.values():
            raise ValueError()
        chosen[role] = key
    if not chosen:
        raise ValueError()
    save("selected.json", chosen)
    print("Seleccionats", *chosen)


def parse(s):
    t = datetime.fromisoformat(s)
    if t.tzinfo is None:
        raise ValueError()
    return t.timestamp()


def slots(day, days, calendars):
    if not 1 <= days <= 7 or not calendars:
        raise ValueError()
    d = date.fromisoformat(day) if day else datetime.now(TZ).date()

    def midnight(n):
        return datetime.combine(d + timedelta(days=n), time(), TZ)

    data = api(
        "freeBusy",
        {
            "timeMin": midnight(0).isoformat(),
            "timeMax": midnight(days).isoformat(),
            "timeZone": TZ.key,
            "items": [{"id": i} for i in calendars.values()],
        },
        writing="pla" in calendars,
    )
    sources = {role: [] for role in calendars}
    occupied = []
    errors = []
    for role, key in calendars.items():
        entry = data["calendars"].get(key, {})
        if entry.get("errors") or not isinstance(entry.get("busy"), list):
            errors.append(role)
            continue
        for b in entry["busy"]:
            a, z = parse(b["start"]), parse(b["end"])
            if z <= a:
                raise ValueError()
            sources[role].append(
                [
                    datetime.fromtimestamp(a, TZ).isoformat(),
                    datetime.fromtimestamp(z, TZ).isoformat(),
                ]
            )
            occupied.append((a, z))
    if errors:
        return {
            "error": "Disponibilitat incompleta. No planifiques.",
            "revisar": errors,
        }
    merged = []
    lo, hi = midnight(0).timestamp(), midnight(days).timestamp()
    for a, z in sorted(occupied):
        a, z = max(lo, a), min(hi, z)
        if z <= a:
            continue
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(z, merged[-1][1])
        else:
            merged.append([a, z])

    def iso(t):
        return datetime.fromtimestamp(t, TZ).isoformat()

    return {
        "zona": TZ.key,
        "per_origen": sources,
        "calendaris": list(calendars),
        "inici": iso(lo),
        "fi_exclusiu": iso(hi),
        "ocupat": [[iso(a), iso(z)] for a, z in merged],
    }


def calendar_busy(inici: str = "", dies: int = 1) -> dict:
    """Consulta intervals ocupats conjunts, Europe/Madrid. Inici AAAA-MM-DD (hui per defecte), 1-7 dies. Només cobreix els calendaris indicats. No assumisques disponibilitat laboral si falta laboral."""
    try:
        return slots(inici, dies, calendars())
    except Exception:
        return {
            "error": "Consulta fallida. No pressuposes cap hora lliure. Revisa dates, connexió i autorització."
        }


def calendar_free(inici: str = "", dies: int = 1) -> dict:
    """Consulta buits, ocupació per origen, trajectes, escola i finestres opcionals de gimnàs. Inici AAAA-MM-DD i 1-7 dies. Respecta els avisos, dinar, pauses i família. No reserves res."""
    from plan import build

    try:
        return build(calendar_busy(inici, dies), datetime.now(TZ))
    except Exception:
        return {
            "error": "Revisa planning.toml i les dades del calendari. No planifiques."
        }


import re, secrets, fcntl
from urllib.parse import quote
from contextlib import contextmanager


@contextmanager
def lock():
    with (ROOT / "plan.lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def calendars():
    c = read("selected.json")
    if (ROOT / "target.json").exists():
        target = read("target.json")
        if target["owner"] != c["personal"] or target["id"] in [
            c.get(i) for i in ("personal", "laboral", "familiar")
        ]:
            raise ValueError()
        if c.get("sebastian") == target["id"]:
            del c["sebastian"]
        c["pla"] = target["id"]
    return c


def setup():
    with lock():
        c = calendars()
        if "pla" in c:
            print("Ja configurat. No es crea cap altre calendari.")
            return
        if not {"personal", "laboral", "familiar"} <= c.keys():
            sys.exit("Revisa select.")
        primary = api("users/me/calendarList/primary", writing=True)
        if primary["id"] != c["personal"]:
            sys.exit("Compte diferent")
        if (
            input(f"Crear el calendari nou {NAME}? Escriu CREA per a continuar. ")
            != "CREA"
        ):
            return
        result = api("calendars", {"summary": NAME, "timeZone": TZ.key}, writing=True)
        if not result.get("id") or result["id"] in c.values():
            raise ValueError()
        save("target.json", {"owner": c["personal"], "id": result["id"]})
        print("Creat", NAME)


def details(title, day, hour, minutes):
    if not 1 <= len(title) <= 100 or not title.isprintable() or not title.strip():
        raise ValueError()
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", day) or not re.fullmatch(
        r"\d\d:\d\d", hour
    ):
        raise ValueError()
    start = datetime.fromisoformat(day + "T" + hour).replace(tzinfo=TZ)
    if type(minutes) != int or not 5 <= minutes <= 240:
        raise ValueError()
    end = start + timedelta(minutes=minutes)
    if (
        start <= datetime.now(TZ)
        or start.date() != end.date()
        or start.hour < 6
        or end.time() > time(21)
    ):
        raise ValueError()
    return start, end


def available(start, end, target):
    if calendars().get("pla") != target or not target:
        return False
    d = start.date().isoformat()
    result = calendar_free(d, 1)
    if "error" in result:
        return False
    for span in result["dies"][d]["buits_possibles"]:
        lo, hi = span.split("–")
        if lo <= start.strftime("%H:%M") and end.strftime("%H:%M") <= hi:
            return True
    return False


def calendar_propose(titol: str, data: str, hora: str, minuts: int) -> dict:
    """Prepara un únic bloc pendent d'aprovació humana. Data AAAA-MM-DD, hora HH:MM de Madrid. Mostra el codi. No confirmes cap reserva, no s'ha escrit en Google."""
    try:
        start, end = details(titol, data, hora, minuts)
        target = calendars().get("pla")
        if not target:
            return {"error": "Executa agenda.py init-plan en l’equip on està instal·lat el servidor d’agenda."}
        if not available(start, end, target):
            return {"error": "Buit no disponible o consulta fallida."}
        with lock():
            cleanup()
            if len(list(ROOT.glob("proposal-*.json"))) >= 20:
                return {"error": "Revisa les propostes pendents."}
            event = secrets.token_hex(16)
            code = event[:10]
            if path(code).exists():
                raise ValueError()
            save(
                path(code).name,
                dict(
                    title=titol,
                    day=data,
                    hour=hora,
                    minutes=minuts,
                    event=event,
                    target=target,
                    expires=datetime.now(TZ).timestamp() + 86400,
                ),
            )
        return dict(
            estat="Pendent. Per a reservar, demana aprovació amb calendar_confirm si ho demana la persona usuària.",
            codi=code,
            data=data,
            hora=hora,
            fi=end.strftime("%H:%M"),
            titol=titol,
        )
    except Exception:
        return {
            "error": "Revisa permisos, títol, data futura i duració de 5 a 240 minuts, entre 06 i 21 h."
        }


def path(code):
    if not re.fullmatch("[a-f0-9]{10}", code):
        raise ValueError()
    return ROOT / f"proposal-{code}.json"


def cleanup():
    for p in ROOT.glob("proposal-*.json"):
        if read(p.name)["expires"] <= datetime.now(TZ).timestamp():
            p.unlink()


def describe(code, p):
    print(code, p["day"], p["hour"], p["minutes"], "min", repr(p["title"]))


def pending():
    with lock():
        cleanup()
        for p in sorted(ROOT.glob("proposal-*.json")):
            describe(p.stem.split("-")[1], read(p.name))


def reject(code):
    with lock():
        path(code).unlink()
        print("Proposta descartada.")


def approve(code):
    if not sys.stdin.isatty():
        sys.exit("Cal un terminal interactiu.")
    file = path(code)
    with lock():
        cleanup()
        if not file.exists():
            sys.exit("Codi desconegut o caducat.")
        p = read(file.name)
    start, end = details(p["title"], p["day"], p["hour"], p["minutes"])
    describe(code, p)
    print(NAME, start.strftime("%H:%M"), "–", end.strftime("%H:%M"), TZ.key)
    if input("Escriu APROVE per a guardar este bloc. ").strip().upper() != "APROVE":
        print("Operació cancel·lada. La proposta continua pendent.")
        return
    try:
        commit(file, p, start, end)
    except CommitError as exc:
        sys.exit(str(exc))
    print("Bloc guardat en", NAME)


class CommitError(Exception):
    pass


def commit(file, p, start, end):
    with lock():
        cleanup()
        if not file.exists() or read(file.name) != p:
            raise CommitError("Proposta modificada o caducada.")
        if not available(start, end, p["target"]):
            raise CommitError("Disponibilitat no confirmada. No s’ha enviat.")

        def stamp(t):
            return dict(dateTime=t.isoformat(), timeZone=TZ.key)

        body = dict(
            id=p["event"],
            summary=p["title"],
            start=stamp(start),
            end=stamp(end),
            visibility="private",
            transparency="opaque",
            reminders={"useDefault": False},
        )
        try:
            result = api(
                "calendars/" + quote(p["target"], safe="") + "/events",
                body,
                writing=True,
            )
            if result.get("id") != p["event"]:
                raise ValueError()
        except Exception:
            raise CommitError(
                "Resultat incert. Revisa Google Calendar abans de repetir. No crees una altra proposta."
            )
        file.unlink()


async def calendar_confirm(codi: str, ctx: Any) -> dict:
    """Demana una única aprovació humana MCP per a un codi de calendar_propose. No demanes confirmació prèvia redundant. PROVA simula sense Google. No reintentes si es denega o falla. L’estat guardat acredita aprovació humana i escriptura."""
    trial = codi == "PROVA"
    if trial:
        message = "PROVA sense escriptura · 10:00–11:00 · Europe/Madrid · Simular aprovació? No es crearà cap esdeveniment."
    else:
        try:
            file = path(codi)
            with lock():
                cleanup()
                p = read(file.name)
            start, end = details(p["title"], p["day"], p["hour"], p["minutes"])
            if calendars().get("pla") != p["target"]:
                raise ValueError()
        except Exception:
            return {"error": "Codi desconegut, caducat o no vàlid. No s’ha escrit res."}
        message = f"Crear un bloc en {NAME}? {p['day']} · {p['hour']}–{end:%H:%M} Europe/Madrid · {codi} · Títol «{p['title']}»"
    try:
        with anyio.fail_after(120):
            result = await ctx.session.elicit_form(
                message=message,
                requestedSchema={"type": "object", "properties": {}},
                related_request_id=ctx.request_id,
            )
    except Exception:
        return {
            "estat": "sense confirmació",
            "aprovacio_humana": "no_confirmada",
            "escriptura": False,
            "missatge": "No s’ha escrit res. Revisa el suport MCP o usa el terminal. No reintentes automàticament.",
        }
    if trial:
        return {"estat": "simulació", "resposta": result.action, "escriptura": False}
    if result.action != "accept" or result.content not in (None, {}):
        if result.action == "decline":
            with lock():
                if file.exists() and read(file.name) == p:
                    file.unlink()
            return {
                "estat": "denegat",
                "aprovacio_humana": "denegada",
                "escriptura": False,
                "missatge": "Sense reserva. No tornes a preguntar.",
            }
        return {
            "estat": "cancel·lat",
            "aprovacio_humana": "no_confirmada",
            "escriptura": False,
            "missatge": "No s’ha escrit res. La proposta pot continuar pendent. No reintentes.",
        }
    try:
        await anyio.to_thread.run_sync(commit, file, p, start, end)
    except CommitError as exc:
        return {
            "estat": "sense verificar",
            "aprovacio_humana": "acceptada",
            "escriptura": None,
            "missatge": str(exc),
        }
    except Exception:
        return {
            "estat": "incert",
            "aprovacio_humana": "acceptada",
            "escriptura": None,
            "missatge": "Comprova el calendari abans de repetir.",
        }
    return {
        "estat": "guardat",
        "aprovacio_humana": "acceptada",
        "escriptura": True,
        "codi": codi,
        "data": p["day"],
        "hora": p["hour"],
        "minuts": p["minutes"],
    }


def serve():
    from mcp.server.fastmcp import FastMCP
    from mcp.server.fastmcp.server import Settings

    Settings.model_rebuild()
    m = FastMCP("sebastian_calendar")
    m.tool()(calendar_busy)
    m.tool()(calendar_free)
    m.tool()(calendar_propose)
    from mcp.server.fastmcp import Context

    calendar_confirm.__annotations__["ctx"] = Context
    m.tool()(calendar_confirm)
    m.run(transport="stdio")


if __name__ == "__main__":
    os.umask(0o077)
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    ROOT.chmod(0o700)
    try:
        match sys.argv[1:]:
            case ["verify"]:
                verify()
            case ["login", path]:
                login(path)
            case ["login-plan", path]:
                login(path, True)
            case ["init-plan"]:
                setup()
            case ["pending"]:
                pending()
            case ["approve", code]:
                approve(code)
            case ["reject", code]:
                reject(code)
            case ["select"]:
                select()
            case [("busy" | "free") as mode, *args]:
                result = (calendar_busy if mode == "busy" else calendar_free)(
                    args[0] if args else "", int(args[1]) if len(args) > 1 else 1
                )
                print(json.dumps(result, ensure_ascii=False, indent=2))
                sys.exit(int("error" in result))
            case ["serve"]:
                serve()
            case _:
                sys.exit(
                    "agenda.py login fitxer.json | login-plan fitxer.json | init-plan | pending | approve CODI | reject CODI | select | busy/free [AAAA-MM-DD [dies]] | serve"
                )
    except Exception as exc:
        sys.exit(
            f"Error {type(exc).__name__}. Revisa el client OAuth, la connexió, la selecció i els permisos."
            + (
                str(exc)
                if type(exc) == RuntimeError and str(exc).startswith("Google HTTP ")
                else ""
            )
        )
