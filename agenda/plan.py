from datetime import datetime, date, time, timedelta
from pathlib import Path
import tomllib, math


def load(name):
    base = Path(__file__).resolve().parent
    f = base / (name + ".toml")
    if not f.exists():
        f = base / (name + ".example.toml")
    return tomllib.loads(f.read_text(encoding="utf-8"))


def config():
    c = load("planning")
    c["cal"] = load("calendari_escolar")
    return c


def reason(d, cal):
    if not cal.get("actiu", False):
        return "Cap de setmana" if d.weekday() >= 5 else ""
    if not cal["inici"] <= d <= cal["fi"]:
        return None
    for key, label in (("nadal", "Nadal"), ("pasqua", "Pasqua")):
        a, b = cal[key]
        if a <= d <= b:
            return label
    for key, label in (
        ("festius", "Festiu"),
        ("local", "Festa local"),
        ("locals_escolars", "Festa local escolar"),
    ):
        if d in cal[key]:
            return label
    return "Cap de setmana" if d.weekday() >= 5 else ""


def minute(s):
    t = time.fromisoformat(s)
    return 60 * t.hour + t.minute


def fmt(n):
    return f"{n // 60:02}:{n % 60:02}"


def window(a, b):
    return f"{fmt(a)}–{fmt(b)}"


def merge(intervals, gap=0):
    out = []
    for a, b in sorted(intervals, key=tuple):
        if out and a <= out[-1][1] + gap:
            out[-1][1] = max(b, out[-1][1])
        else:
            out.append([a, b])
    return out


def excluded(d, items):
    for x in items:
        a, _, b = x.partition("/")
        if date.fromisoformat(a) <= d <= date.fromisoformat(b or a):
            return True
    return False


def day_plan(d, sources, c, now):
    weekday = d.isoweekday()
    cal = c["cal"]
    why = reason(d, cal)
    ignored = []
    notice = []
    if why is None:
        notice.append("Fora del curs configurat. Confirma el calendari escolar.")
    elif why and sources["laboral"]:
        raw = [window(a, b) for a, b in sources["laboral"]]
        if (
            cal["filtrar_horari"]
            and d not in cal["conservar_centre"]
            and raw == cal["horari"].get(str(weekday))
        ):
            ignored = raw
            sources = dict(sources, laboral=[])
        else:
            notice.append("Dia no lectiu amb ocupació de centre conservada")
    work = merge(sources["laboral"], c["descans_entre_classes"])
    blocks = [pair for v in sources.values() for pair in v]
    reserved = []
    notices = notice

    def reserve(a, b, label):
        a, b = max(0, a), min(1440, b)
        if b <= a:
            return
        if any(a < z and x < b for x, z in blocks):
            notices.append(f"Revisa coincidència {label} {window(a, b)}")
        reserved.append([a, b, label])

    school = why == "" and not excluded(d, c["sense_escola"])
    start = minute(c["entrada"])
    end = minute(c["eixida"])
    hs, hw, sw = c["casa_escola"], c["casa_centre"], c["escola_centre"]
    margin = c["marge_escola"]
    drop = school and weekday in c["portar"]
    pick = school and weekday in c["arreplegar"]
    direct_in = drop and work and 0 <= work[0][0] - start < hs + hw + c["minim_buit"]
    direct_out = pick and work and 0 <= end - work[-1][1] < hs + hw + c["minim_buit"]
    if drop:
        reserve(
            start - hs - margin,
            start + (sw if direct_in else hs),
            "escola → centre" if direct_in else "portar i tornar",
        )
        if direct_in and start + sw < work[0][0]:
            reserve(start + sw, work[0][0], "marge al centre")
    if pick:
        if direct_out:
            reserve(
                work[-1][1],
                max(end + hs, work[-1][1] + sw + hs),
                "centre → escola i tornar",
            )
            if work[-1][1] + sw + margin > end:
                notices.append("Marge insuficient per a arreplegar")
        else:
            reserve(end - hs - margin, end + hs, "arreplegar i tornar")
    for i, (a, b) in enumerate(work):
        if not (i == 0 and direct_in):
            reserve(a - hw, a, "anar a centre")
        if not (i == len(work) - 1 and direct_out):
            reserve(b, b + hw, "tornar de centre")
    busy = merge(blocks + work + [(a, b) for a, b, _ in reserved])
    lo, hi = map(minute, c["finestra_propostes"])
    if d < now.date():
        lo = 1440
    if d == now.date():
        lo = max(lo, now.hour * 60 + now.minute + 1)
    free = []
    for a, b in busy + [[1440, 1440]]:
        if min(hi, a) - lo >= c["minim_buit"]:
            free.append((lo, min(hi, a)))
        lo = max(lo, b)
    ga, gb = map(
        minute, c["gimnas_laborables" if weekday <= 5 else "gimnas_cap_setmana"]
    )
    gym = [
        window(max(x, ga), min(z, gb))
        for x, z in free
        if min(z, gb) - max(x, ga) >= c["bloc_gimnas"]
    ]
    return {
        "dia_escolar": why
        if why
        else (
            "fora de curs"
            if why is None
            else "lectiu"
            if school
            else "excepció escolar"
        ),
        "centre_omes_per_coincidencia": ignored,
        "ocupat": {k: [window(*p) for p in v] for k, v in sources.items()},
        "marges_estimats": [
            window(a, b) + " " + label for a, b, label in sorted(reserved)
        ],
        "buits_possibles": [window(*p) for p in free],
        "finestres_gimnas": gym,
        "avisos": notices,
    }


def build(out, now):
    if "error" in out:
        return out
    missing = {"personal", "laboral", "familiar"} - set(out["calendaris"])
    if missing:
        return {"error": "Falten calendaris", "revisar": sorted(missing)}
    c = config()
    d = date.fromisoformat(out["inici"][:10])
    result = {}
    while d < date.fromisoformat(out["fi_exclusiu"][:10]):
        start = datetime.combine(d, time())
        sources = {}
        for k, ranges in out["per_origen"].items():
            v = []
            for pair in ranges:
                a, b = [
                    (
                        datetime.fromisoformat(t).replace(tzinfo=None) - start
                    ).total_seconds()
                    / 60
                    for t in pair
                ]
                a, b = max(0, math.floor(a)), min(1440, math.ceil(b))
                if a < b:
                    v.append((a, b))
            sources[k] = merge(v)
        result[str(d)] = day_plan(d, sources, c, now)
        d += timedelta(days=1)
    return {
        "zona": out["zona"],
        "bloc_gimnas_min": c["bloc_gimnas"],
        "dies": result,
        "criteri": "Buits orientatius. Si un bloc proposat coincidix amb centre_omes_per_coincidencia, avisa la persona usuària abans de reservar. No pressuposes vacances docents fora del curs. Confirma dies lectius, dinar, temps familiar i descans. No proposes faena el cap de setmana per defecte. El gimnàs és opcional. Proposa pauses de 10 min cada 50 min de faena. No assumisques activitat real.",
    }
