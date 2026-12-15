"""Nutzungsdaten (Opt-in, standardmäßig aus, je Konto): nur Zähler, ein Paket pro Tag und Gerät – gleiches Format wie
Usage.kt am Handy. Nie dabei: Titel, Künstler, Suchbegriffe, Namen; Knopftexte zählen nur, wenn sie fest im Code stehen."""
import ast, datetime, glob, json, os, re, time

import engine

PATH = os.path.join(engine.DATA, "usage.json")
_state = None
_labels = None
_screen, _since = "?", 0.0
_taps = {}


def state():
    global _state
    if _state is None:
        try:
            with open(PATH, encoding="utf-8") as f:
                _state = json.load(f)
        except (OSError, ValueError):
            _state = {"on": False, "days": {}}
    return _state


def save():
    try:
        with open(PATH + ".tmp", "w", encoding="utf-8") as f:
            json.dump(state(), f, ensure_ascii=False)
        os.replace(PATH + ".tmp", PATH)
    except OSError:
        pass


def on():
    return bool(state().get("on"))


def set_on(v):
    global _state
    _state = {"on": bool(v), "days": {}}          # aus = gesammelte Zähler sofort weg
    save()


def words(s):
    return " ".join("".join(c if c.isalpha() else " " for c in str(s).lower()).split())


def labels():
    """Alle festen Texte aus dem Quelltext – die Erlaubnisliste."""
    global _labels
    if _labels is None:
        _labels = set()
        here = os.path.dirname(os.path.abspath(__file__))
        for path in (p for p in glob.glob(os.path.join(here, "*.py")) if os.path.basename(p) not in ("usage.py", "test_queue.py")):
            try:
                with open(path, encoding="utf-8") as f:
                    tree = ast.parse(f.read())
            except (OSError, SyntaxError):
                continue
            _labels.update(words(n.value) for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                           and len(n.value) <= 80)
        _labels.discard("")
    return _labels


def key(text):
    glyph = next((c for c in text if "" <= c <= "" or ord(c) >= 0xF0000), "")
    w = words(text)
    return f"{glyph} {w if w in labels() else ''}".strip() or "sonstiges"


def _add(group, k, by=1):
    if not on():
        return
    day = state()["days"].setdefault(datetime.date.today().isoformat(), {})
    g = day.setdefault(group, {})
    g[k] = g.get(k, 0) + by
    save()


def tap(text):
    if not on():
        return
    k = f"{_screen}|{key(text)}"
    _add("n", k)
    now = time.monotonic()                        # „greift nicht“: derselbe Knopf 4× in 3 s
    since, n = _taps.get(k, (now, 0))
    if now - since >= 3:
        since, n = now, 0
    _taps[k] = (since, n + 1)
    if n + 1 == 4:
        _add("frust", k)


def shortcut(name):
    _add("n", f"{_screen}|taste {name}")


def error(what):
    _add("err", words(what))


def latency(seconds):
    _add("lat", "<0,5 s" if seconds < .5 else "<1 s" if seconds < 1 else "<2 s" if seconds < 2 else "<5 s" if seconds < 5 else "≥5 s")


def page(name):
    """Seite gewechselt (None = Fenster zu)."""
    global _screen, _since
    if name == _screen and _since:
        return
    now = time.monotonic()
    if _since:
        _add("s", _screen, int(min(now - _since, 3600)))
    _since = 0.0
    if name:
        _screen, _since = name, now
        _add("seite", name)


def listening(rows):
    """Aus dem Hörprotokoll eines Tages: wie Titel starten, was übersprungen wird, wann gehört wird."""
    out = {"start": {}, "skip": {}, "skipfrueh": {}, "ganz": {}, "ende": {}, "stunde": [0] * 24, "sek": [0] * 24}

    def inc(g, k):
        out[g][k] = out[g].get(k, 0) + 1
    for e in rows:
        src, why = e.get("src") or "sonst", e.get("why") or ""
        inc("start", src), inc("ende", why)
        if why in ("skip", "wechsel"):
            inc("skip", src)
            if e.get("p", 0) < 30:
                inc("skipfrueh", src)
        if why == "ende":
            inc("ganz", src)
        h = time.localtime(e.get("at", 0)).tm_hour
        out["stunde"][h] += 1
        out["sek"][h] += int(e.get("p", 0))
    return out


def package(journal_rows, version, day=None):
    day = day or datetime.date.today().isoformat()
    me = engine.device_id()[:8]
    rows = [e for e in journal_rows if e.get("dev") == me and datetime.date.fromtimestamp(e.get("at", 0)).isoformat() == day]
    p = json.loads(json.dumps(state()["days"].get(day, {})))
    p.update(listening(rows))
    p.update(d=day, dev=me, info={"plat": "windows" if engine.IS_WIN else "linux", "v": version})
    return p


def send(journal_rows, version, put):
    """Offene Tage hochladen; vergangene danach lokal löschen, den heutigen ersetzt das nächste Mal."""
    if not on():
        return
    today = datetime.date.today().isoformat()
    for d in sorted(set(state()["days"]) | {today}):
        put(package(journal_rows, version, d))
        if d < today:
            state()["days"].pop(d, None)
            save()


if __name__ == "__main__":      # Selbsttest (mit MUSICALIST_DATA auf einen leeren Ordner): venv/bin/python usage.py
    assert key("Mein Lieblingssong von Anna") == "sonstiges"
    assert key("󰐊 zu „annas liste“") == "󰐊"
    o = listening([{"src": "radio", "why": "skip", "p": 5}, {"src": "radio", "why": "ende", "p": 200}, {"src": "suche", "why": "wechsel", "p": 90}])
    assert o["start"]["radio"] == 2 and o["skipfrueh"]["radio"] == 1 and o["skip"]["suche"] == 1
    print("ok")
