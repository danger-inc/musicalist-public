"""„entdecken“ am PC (schlanke Fassung von Discover.kt am Handy): Radios deiner meistgehörten Titel der letzten Wochen
zusammengeworfen – was in mehreren vorkommt, passt am besten. Nur Titel, die du noch nie richtig gehört hast; früh
weggeskippte fliegen raus. Dazu Neuerscheinungen deiner Künstler·innen und ähnliche Künstler·innen (more) und die gemischte
Schnellauswahl (quick_order/quick_pick, wie QuickMix.kt). Ergebnisse bleiben 6 h (Datei), „neu“ rechnet neu."""
import json, os, random, time
from concurrent.futures import ThreadPoolExecutor

import engine
import taste

FILE = os.path.join(engine.DATA, "entdecken.json")
TTL = 6 * 3600


def _norm(t):
    title = (t.get("title") or t.get("t") or "").lower()
    for cut in (" (", " [", " - "):
        title = title.split(cut)[0]
    return title.strip() + "|" + (t.get("artist") or t.get("a") or "").lower().split(",")[0].strip()


def _artist(t):
    return (t.get("artist") or t.get("a") or "").lower().split(",")[0].strip()


def seeds_of(rows, now=None, n=6):
    """Top-Titel der letzten Wochen (halbiert sich alle 14 Tage), höchstens 2 je Künstler·in → [(id, titel, künstler)]."""
    now = now or time.time()
    score, info = {}, {}
    for e in rows:
        vid, w = e.get("id") or "", taste.heard(e)
        if len(vid) != 11 or not w:
            continue
        score[vid] = score.get(vid, 0) + w * 0.5 ** ((now - (e.get("at") or now)) / 86400 / 14)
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
    # dazu 3 wechselnde All-time-Favoriten statt der letzten 2 aktuellen: breiter, sonst dreht sich alles um die letzten Wochen
    old = [t for t in taste.favorites(rows, now) if not engine.is_disliked(t["videoId"])][:30]
    if old:
        out = out[:n - 2]
        used = {s[2].lower() for s in out}
        for t in random.sample(old, len(old)):
            if len(out) < n + 1 and t["artist"].lower() not in used:
                used.add(t["artist"].lower())
                out.append((t["videoId"], t["title"], t["artist"]))
    return out


def rank(radios, rows, n=40):
    """Stimmen aus mehreren Radios zusammenzählen; Bekanntes und Weggeskipptes raus."""
    heard, skips, known, artists = set(), {}, set(), set()
    for e in rows:
        vid, p, d = e.get("id") or "", e.get("p") or 0, e.get("d") or 0
        if e.get("alt") == 1 or p >= 30 or (d and p >= d / 2):
            heard.add(vid)
            known.add(_norm(e))
            artists.add(_artist(e))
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
            if _artist(t) in artists:
                w *= 0.85                                # neue Künstler·innen etwas nach vorn
            old = votes.get(vid)
            votes[vid] = (t, (old[1] + w + 0.6) if old else w)
    seen, out, per = set(), [], {}
    for t, _v in sorted(votes.values(), key=lambda x: x[1], reverse=True):
        a = _artist(t)
        if _norm(t) not in seen and per.get(a, 0) < 3:          # höchstens 3 je Künstler·in
            per[a] = per.get(a, 0) + 1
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


MORE_FILE = os.path.join(engine.DATA, "entdecken-mehr.json")


def more(music, rows, force=False, now=None):
    """(neuerscheinungen, ähnliche künstler·innen) deiner vier meistgehörten Künstler·innen – Kacheln wie start_page.item_of;
    blockierend (Netz), 6 h aus der Datei."""
    now = now or time.time()
    try:
        c = json.load(open(MORE_FILE))
        if not force and now - c["at"] < TTL:
            return [tuple(x) for x in c["releases"]], [tuple(x) for x in c["artists"]]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    score, ids, names = {}, {}, {}
    for e in rows:
        a, p, d = _artist(e), e.get("p") or 0, e.get("d") or 0
        if not a or not (e.get("alt") == 1 or p >= 30 or (d and p >= d / 2)):
            continue
        score[a] = score.get(a, 0) + 0.5 ** ((now - (e.get("at") or now)) / 86400 / 14)
        names[a] = (e.get("a") or "").split(",")[0].strip()
        if e.get("aid"):
            ids[a] = e["aid"]

    def page(a):
        try:
            aid = ids.get(a) or music.artist_id(names[a])
            return names[a], (music.yt.get_artist(aid) if aid else {})
        except Exception:  # noqa: BLE001
            return names[a], {}
    with ThreadPoolExecutor(4) as ex:
        pages = list(ex.map(page, sorted(score, key=score.get, reverse=True)[:4]))
    year = time.localtime(now).tm_year
    th = lambda r: (r.get("thumbnails") or [{}])[-1].get("url", "")
    rel, sim = {}, {}
    for name, d in pages:
        for key in ("albums", "singles"):
            for r in (d.get(key) or {}).get("results") or []:
                if r.get("browseId") and str(r.get("year")) in (str(year), str(year - 1)):
                    rel[r["browseId"]] = ("album", r["browseId"], r.get("title") or "", f"{name} · {r['year']}", th(r))
        for r in (d.get("related") or {}).get("results") or []:
            if r.get("browseId") and (r.get("title") or "").lower() not in score:
                old = sim.get(r["browseId"])
                sim[r["browseId"]] = (("artist", r["browseId"], r.get("title") or "", "", th(r)), (old[1] if old else 0) + 1)
    releases = sorted(rel.values(), key=lambda x: x[3][-4:], reverse=True)[:15]
    artists = [x for x, _n in sorted(sim.values(), key=lambda v: -v[1])][:15]
    if releases or artists:                  # nichts bekommen (Netz) → nicht 6 h lang merken
        try:
            with open(MORE_FILE + ".tmp", "w") as f:
                json.dump({"at": now, "releases": releases, "artists": artists}, f)
            os.replace(MORE_FILE + ".tmp", MORE_FILE)
        except OSError:
            pass
    return releases, artists


def quick_radios(music, quick):
    """Radios der ersten drei YT-Schnellauswahl-Titel, abwechselnd verzahnt (blockierend, Netz)."""
    def radio(t):
        try:
            return music.radio(t["videoId"])[:20]
        except Exception:  # noqa: BLE001
            return []
    with ThreadPoolExecutor(3) as ex:
        lists = list(ex.map(radio, quick[:3]))
    return [lst[i] for i in range(20) for lst in lists if i < len(lst)]


def quick_order(quick, radios, fallback):
    """Reihenfolge der Schnellauswahl wie bei YT Music: erst deren Titel in deren Reihenfolge, dann Radios davon.
    Nur ohne YT-Schnellauswahl der Ersatz aus anderen Regalen und „entdecken“."""
    out, seen = [], set()
    for t in (quick + radios if quick else fallback):
        v = t.get("videoId")
        if v and v not in seen and not engine.is_disliked(v):
            seen.add(v)
            out.append(t)
    return out


def quick_pick(order, shown, n=27):
    """Die nächsten n in der Reihenfolge; zuletzt gezeigte erst, wenn sonst nicht genug da sind."""
    avoid = set(shown)
    return ([t for t in order if t["videoId"] not in avoid] + [t for t in order if t["videoId"] in avoid])[:n]


if __name__ == "__main__":      # Selbsttest: python3 discover.py
    now = 1_800_000_000
    rows = [{"id": "aaaaaaaaaaa", "t": "Eins", "a": "X", "p": 200, "d": 200, "at": now}] * 3 + \
           [{"id": "bbbbbbbbbbb", "t": "Zwei", "a": "Y", "p": 5, "d": 200, "at": now, "why": "skip"}] * 2
    assert seeds_of(rows, now) == [("aaaaaaaaaaa", "Eins", "X")]
    r = rank([[{"videoId": "aaaaaaaaaaa", "title": "Eins", "artist": "X"}, {"videoId": "ccccccccccc", "title": "Drei", "artist": "Z"},
               {"videoId": "bbbbbbbbbbb", "title": "Zwei", "artist": "Y"}],
              [{"videoId": "ccccccccccc", "title": "Drei", "artist": "Z"}, {"videoId": "ddddddddddd", "title": "Vier", "artist": "Z"}]], rows)
    assert [t["videoId"] for t in r] == ["ccccccccccc", "ddddddddddd"], r
    order = quick_order([{"videoId": "a"}, {"videoId": "b"}], [{"videoId": "b"}, {"videoId": "c"}], [{"videoId": "z"}])
    assert [t["videoId"] for t in order] == ["a", "b", "c"]
    assert [t["videoId"] for t in quick_pick(order, ["a"], 3)] == ["b", "c", "a"]
    print("ok")
