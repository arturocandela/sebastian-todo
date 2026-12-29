import os, sys, subprocess, re
from datetime import datetime, date, timedelta
from pathlib import Path
from agenda import calendar_free, TZ


def first_day(today, weekly):
    return today + timedelta(days=7 - today.weekday()) if weekly else today


def briefing(mode, today, lines, info):
    weekly = mode == "setmana"
    evening = mode == "nit"
    first = first_day(today, weekly)
    last = first + timedelta(days=6 if weekly else 1 if evening else 0)
    tasks = []
    invalid = 0
    for line in lines:
        if not line.strip() or line.startswith("x ") or "+Prova" in line.split():
            continue
        dates = {}
        for key, value in re.findall(r"(?:^|\s)(due|plan):(\S*)", line):
            try:
                parsed = date.fromisoformat(value)
                if parsed.isoformat() != value:
                    raise ValueError
            except ValueError:
                invalid += 1
                continue
            dates[key] = parsed
        due, plan = dates.get("due"), dates.get("plan")
        urgent = due and due <= last
        active = plan and plan <= last
        if not (
            active
            or urgent
            or (
                weekly
                and line.startswith("(A) ")
                and "+AlgunDia" not in line.split()
                and not due
                and not plan
            )
        ):
            continue
        when = due if urgent else plan
        labels = []
        if plan:
            labels.append(f"prevista {plan:%d/%m}")
        if due:
            labels.append(("vençuda" if due < today else "venç") + f" {due:%d/%m}")
        duration = re.search(r"(?:^|\s)est:(\d+(?:h|m))(?:\s|$)", line)
        if duration:
            labels.append(duration[1])
        title = " ".join(
            x
            for x in line.split()
            if not x.startswith(("due:", "plan:", "est:", "@", "+"))
        )
        tasks.append(
            (
                0 if urgent else 1,
                when or date.max,
                " · ".join([f"• {title[:75]}"] + labels),
            )
        )
    items = []
    seen = set()
    if not evening:
        for d, day in info["dies"].items():
            parts = []
            why = day.get("dia_escolar")
            if why and why not in ("lectiu", "Cap de setmana", "fora de curs"):
                parts.append(
                    why
                    + (
                        " · sense classes"
                        if day.get("centre_omes_per_coincidencia")
                        else ""
                    )
                )
            for key, slots in day["ocupat"].items():
                if slots:
                    parts.append(key + " " + ", ".join(slots))
            if (
                parts
                and (
                    len(parts) > 1
                    or any(day["ocupat"].values())
                    or not weekly
                    or why not in seen
                    or why not in ("Nadal", "Pasqua")
                )
            ) or day["avisos"]:
                seen.add(why)
                items.append(
                    date.fromisoformat(d).strftime("%d/%m")
                    + " · "
                    + " · ".join(parts + day["avisos"])
                )
    if invalid:
        items.append(
            f"⚠️ Dates invàlides ignorades en Todo.txt ({invalid}). "
            "Revisa due i plan (AAAA-MM-DD)."
        )
    if not tasks and not items:
        return ""
    head = {
        "mati": "🦀 Bon dia",
        "nit": "🦀 Tancament · pendents fins demà",
        "setmana": f"🦀 Setmana del {first:%d/%m} al {last:%d/%m}",
    }[mode]
    result = [head] + items + [v for _, _, v in sorted(tasks)[:3]]
    if len(tasks) > 3:
        result.append(f"I {len(tasks) - 3} pendents més. Revisem què pot esperar?")
    if evening:
        result.append("Ho revisem demà? Ara pots desconnectar.")
    return "\n".join(result)


def main(mode):
    today = datetime.now(TZ).date()
    weekly = mode == "setmana"
    first = first_day(today, weekly)
    todo = Path(__file__).resolve().parents[1] / "todo"
    try:
        lines = subprocess.run(
            [todo / ".venv/bin/python", todo / "sebastian.py", "list"],
            capture_output=True,
            check=True,
            text=True,
            timeout=40,
        ).stdout.splitlines()
    except Exception:
        return "🦀 No he pogut llegir OneDrive. Revisa Sebastian Todo."
    info = {} if mode == "nit" else calendar_free(str(first), 7 if weekly else 1)
    if "error" in info:
        return "🦀 No he pogut consultar Calendar. Comprova la connexió i executa agenda.py verify."
    return briefing(mode, today, lines, info)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        out = main(sys.argv[1])
    except Exception:
        out = "🦀 No he pogut generar el resum. Revisa les dates de les tasques i la configuració."
    if out:
        print(out)
