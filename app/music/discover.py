"""„entdecken“ am PC (schlanke Fassung von Discover.kt am Handy): Radios deiner meistgehörten Titel der letzten Wochen
zusammengeworfen – was in mehreren vorkommt, passt am besten. Nur Titel, die du noch nie richtig gehört hast; früh
weggeskippte fliegen raus. Ergebnis bleibt 6 h (Datei), „neu“ rechnet neu.
shortcut: ohne ähnliche Künstler·innen/Neuerscheinungen wie am Handy – nachziehen, wenn der PC sie zeigen soll."""
import json, os, time
from concurrent.futures import ThreadPoolExecutor

import engine

FILE = os.path.join(engine.DATA, "entdecken.json")
TTL = 6 * 3600


def _norm(t):
    title = (t.get("title") or t.get("t") or "").lower()
    for cut in (" (", " [", " - "):
        title = title.split(cut)[0]
    return title.strip() + "|" + (t.get("artist") or t.get("a") or "").lower().split(",")[0].strip()


def seeds_of(rows, now=None, n=6):
    """Top-Titel der letzten Wochen (halbiert sich alle 14 Tage), höchstens 2 je Künstler·in → [(id, titel, künstler)]."""
    now = now or time.time()
    score, info = {}, {}
    for e in rows:
        vid, p, d = e.get("id") or "", e.get("p") or 0, e.get("d") or 0
        if len(vid) != 11 or not (e.get("alt") == 1 or p >= 30 or (d and p >= d / 2)):
            continue
        score[vid] = score.get(vid, 0) + 0.5 ** ((now - (e.get("at") or now)) / 86400 / 14)
        info[vid] = (vid, e.get("t") or "", e.get("a") or "")
    per, out = {}, []
    for vid in sorted(score, key=score.get, reverse=True):
        if score[vid] <= 0.2:
            break
        a = info[vid][2].lower()
        per[a] = per.get(a, 0) + 1
        if per[a] <= 2:
            out.append(info[vid])
        if len(out) >= n:
            break
    return out


def rank(radios, rows, n=40):
    """Stimmen aus mehreren Radios zusammenzählen; Bekanntes und Weggeskipptes raus."""
    heard, skips, known = set(), {}, set()
    for e in rows:
        vid, p, d = e.get("id") or "", e.get("p") or 0, e.get("d") or 0
        if e.get("alt") == 1 or p >= 30 or (d and p >= d / 2):
            heard.add(vid)
            known.add(_norm(e))
        elif e.get("why") == "skip" and p < 20:
            skips[vid] = skips.get(vid, 0) + 1
            known.add(_norm(e))
    votes = {}
    for k, lst in enumerate(radios):
        for pos, t in enumerate(lst):
            vid = t.get("videoId")
            if not vid or vid in heard or skips.get(vid, 0) >= 2 or _norm(t) in known:
                continue
            w = (1 - pos / 60) * (1 - k * 0.08)          # vorn im Radio + wichtiger Startpunkt = passender
            old = votes.get(vid)
            votes[vid] = (t, (old[1] + w + 0.6) if old else w)
    seen, out = set(), []
    for t, _v in sorted(votes.values(), key=lambda x: x[1], reverse=True):
        if _norm(t) not in seen:
            seen.add(_norm(t))
            out.append(t)
    return out[:n]


def fresh(music, rows, force=False):
    """„neu für dich“ (blockierend, Netz) – aus der Datei, solange sie jünger als 6 h ist."""
    try:
        c = json.load(open(FILE))
        if not force and time.time() - c["at"] < TTL:
            return c["tracks"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    seeds = seeds_of(rows)

    def radio(s):
        try:
            return music.radio(s[0])
        except Exception:  # noqa: BLE001
            return []
    with ThreadPoolExecutor(3) as ex:
        out = rank(list(ex.map(radio, seeds)), rows)
    try:
        with open(FILE + ".tmp", "w") as f:
            json.dump({"at": time.time(), "tracks": out}, f)
        os.replace(FILE + ".tmp", FILE)
    except OSError:
        pass
    return out


if __name__ == "__main__":      # Selbsttest: python3 discover.py
    now = 1_800_000_000
    rows = [{"id": "aaaaaaaaaaa", "t": "Eins", "a": "X", "p": 200, "d": 200, "at": now}] * 3 + \
           [{"id": "bbbbbbbbbbb", "t": "Zwei", "a": "Y", "p": 5, "d": 200, "at": now, "why": "skip"}] * 2
    assert seeds_of(rows, now) == [("aaaaaaaaaaa", "Eins", "X")]
    r = rank([[{"videoId": "aaaaaaaaaaa", "title": "Eins", "artist": "X"}, {"videoId": "ccccccccccc", "title": "Drei", "artist": "Z"},
               {"videoId": "bbbbbbbbbbb", "title": "Zwei", "artist": "Y"}],
              [{"videoId": "ccccccccccc", "title": "Drei", "artist": "Z"}, {"videoId": "ddddddddddd", "title": "Vier", "artist": "Z"}]], rows)
    assert [t["videoId"] for t in r] == ["ccccccccccc", "ddddddddddd"], r
    print("ok")
