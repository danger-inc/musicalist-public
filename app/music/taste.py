"""Geschmack aus dem Überspringverhalten (Gegenstück zu Taste.kt am Handy): Radio/Autoplay schlagen nichts vor, was du bei
dieser Künstler·in oder diesem Titel zuletzt oft übersprungen hast, und bevorzugen, was du oft zu Ende hörst. Reine Rechnung.
Kein einzelnes Überspringen zählt (man ist manchmal nur nicht in Stimmung): erst ab 2 Skips mit hoher Quote wird abgewertet,
ab 3 ausgelassen. Mit „genre“ hat das nichts zu tun – die Ähnlichkeit kommt vom Radio, das Hörverhalten sortiert nur aus."""
import random
import re
import time

WINDOW = 30 * 86400          # so weit zurück zählt das Hörprotokoll
AHEAD = 5                    # so viele Radio-/Autoplay-Titel liegen voraus (kurze Warteschlange)
BATCH = 8                    # höchstens so viele werden beim Nachfüllen übernommen


def akey(t):
    """Künstler·in eines Titels (erster Name, klein – Protokoll und Vorschläge haben nicht immer dieselbe Kennung)."""
    return (t.get("artist") or t.get("a") or "").split(",")[0].strip().lower()


def _is_skip(e):
    if e.get("why") == "skip":
        d = e.get("d") or 0
        return (e.get("p") or 0) < 30 and (not d or (e.get("p") or 0) < d * 0.6)
    return False


def _is_full(e):
    d = e.get("d") or 0
    return e.get("why") == "ende" or (d > 0 and (e.get("p") or 0) >= d * 0.85)


def heard(e):
    """Wie sehr ein Protokoll-Eintrag als gehört zählt: ganz = 1, halb = 0,6, angehört = 0,3, weggeskippt = 0."""
    d, p = e.get("d") or 0, e.get("p") or 0
    if e.get("alt") == 1 or e.get("why") == "ende" or (d and p >= d * 0.85):
        return 1.0
    if d and p >= d / 2:
        return 0.6
    return 0.3 if p >= 30 else 0.0


def favorites(rows, now):
    """All-time-Favoriten nach dem Gedächtnis-Modell (ACT-R, wie in Deezers Forschung): jede Hörung zählt mit Alter^-0,5.
    Mindestens 4 ganze Hörungen (geliked zählt 2), seit 7 Tagen nicht gelaufen; beste zuerst."""
    st = {}                                   # id → [hörungen, aktivierung, zuletzt, geliked, eintrag]
    for e in rows:
        vid, w = e.get("id") or "", heard(e)
        if len(vid) != 11 or not w:
            continue
        s = st.setdefault(vid, [0.0, 0.0, 0, False, e])
        at = e.get("at") or 0
        s[0] += w
        s[1] += w * max((now - at) / 86400, 1) ** -0.5
        s[2] = max(s[2], at)
        s[3] = s[3] or bool(e.get("lk"))
        s[4] = e
    due = sorted((s for s in st.values() if s[0] + 2 * s[3] >= 4 and now - s[2] > 7 * 86400), key=lambda s: -s[1])[:40]
    return [{"videoId": e["id"], "title": e.get("t") or "?", "artist": e.get("a") or "", "artistId": e.get("aid"), "albumId": None,
             "album": e.get("al") or "", "duration": int(e.get("d") or 0), "liked": liked, "setVideoId": None,
             "thumb": f"https://i.ytimg.com/vi/{e['id']}/hqdefault.jpg"} for _n, _a, _l, liked, e in due]


class Taste:
    def __init__(self, rows=(), now=None):
        now = now or time.time()
        self.favs = favorites(rows, now)
        self.just = {e.get("id") for e in rows if now - e.get("at", 0) < 2 * 86400 and heard(e)}     # letzte 48 h
        self.art = {}                # Künstler → [Skips, ganz gehört]
        self.trk = {}                # Titel-ID → Skips
        self.sess = {}               # Künstler → Skips in dieser Sitzung
        for e in rows:
            if now - e.get("at", 0) > WINDOW:
                continue
            k = akey(e)
            if not k:
                continue
            a = self.art.setdefault(k, [0, 0])
            if _is_skip(e):
                a[0] += 1
                self.trk[e.get("id")] = self.trk.get(e.get("id"), 0) + 1
            elif _is_full(e):
                a[1] += 1

    def skipped(self, t):
        """Gerade übersprungen (Live-Anpassung, vor dem Schreiben ins Protokoll)."""
        k = akey(t)
        if k:
            self.sess[k] = self.sess.get(k, 0) + 1
        vid = t.get("videoId")
        if vid:
            self.trk[vid] = self.trk.get(vid, 0) + 1

    def score(self, t):
        """< 0 abwerten, 0 neutral, > 0 bevorzugen; None = auslassen."""
        if self.trk.get(t.get("videoId"), 0) >= 2:
            return None
        k = akey(t)
        sk, full = self.art.get(k, [0, 0])
        sk += self.sess.get(k, 0)
        tot = sk + full
        rate = sk / tot if tot else 0
        if sk >= 3 and rate >= 0.75:
            return None
        if sk >= 2 and rate >= 0.6:
            return -1.0
        if full >= 2 and rate <= 0.2:
            return 1.0
        return 0.0

    def rank(self, cands):
        """Kandidaten sortieren (Bevorzugte nach vorn, Abgewertete nach hinten, Ausgelassene weg); sonst Reihenfolge des Radios."""
        scored = [(self.score(t), i, t) for i, t in enumerate(cands)]
        scored = [x for x in scored if x[0] is not None]
        scored.sort(key=lambda x: (-x[0], x[1]))
        return [t for _s, _i, t in scored]


JUNK = re.compile(r"slowed|sped up|speed up|nightcore|8d audio|reverb|karaoke|tiktok|bass boosted|lofi remix|1 hour|1 stunde|compilation|full album|"
                  r"mashup|playlist|\bmix\b", re.I)


def refine(seed, lst, tt):
    """Radio-Liste nachschärfen (wie RadioFilter.kt): Mixe/Bearbeitungen/Langversionen und Weggeskipptes raus, gern Gehörtes höchstens
    zwei Plätze vor, nie mehr als zwei Titel derselben Person in Folge. Die Reihenfolge von YouTube bleibt die Grundlage."""
    if len(lst) < 4:
        return lst
    junk, long = bool(JUNK.search(seed.get("title") or "")), (seed.get("duration") or 0) > 600
    kept = [t for t in lst if (long or (t.get("duration") or 0) <= 600) and (junk or not JUNK.search(t.get("title") or ""))
            and tt.score(t) is not None] or lst
    rest = [t for _k, t in sorted(((i + 10 * (t.get("videoId") in tt.just) - 2 * (tt.score(t) or 0), t) for i, t in enumerate(kept)), key=lambda x: x[0])]
    out = []
    while rest:
        last = [akey(x) for x in out[-2:]]
        i = next((i for i, t in enumerate(rest) if not (len(last) == 2 and last[0] == last[1] == akey(t))), 0)
        out.append(rest.pop(i))
    return out


class RadioPool:
    """Radio wie in YT Music: die Liste wird der Reihe nach abgearbeitet; was schon einmal angeboten wurde, kommt in dieser Sitzung
    nicht wieder (auch nicht, wenn man es aus der Warteschlange nimmt)."""

    def __init__(self):
        self.pool, self.offered = [], []
        self.since = 3                      # Titel seit dem letzten Favoriten

    def start(self, lst):
        self.pool, self.since = list(lst), 3

    def _favorite(self, favs, taken, ok, drop_dupes):
        """Ein fälliger Favorit: nach 6 Titeln einer von Künstler·innen aus diesem Radio, nach 14 irgendeiner."""
        if self.since < 6:
            return None
        artists = {akey(t) for t in self.pool + taken}
        free = [t for t in favs if ok(t) and drop_dupes([t], taken)]
        near = [t for t in free if akey(t) in artists] or (free if self.since >= 14 else [])
        return dict(random.choice(near[:10])) if near else None

    def take(self, n, have, ok, drop_dupes, favs=()):
        out = []
        while len(out) < n and self.pool:
            t = self.pool.pop(0)
            if ok(t) and drop_dupes([t], have + self.offered + out):
                out.append(t)
                self.since += 1
                fav = self._favorite(favs, have + self.offered + out, ok, drop_dupes) if len(out) < n else None
                if fav:
                    out.append(fav)
                    self.since = 0
        self.offered = (self.offered + out)[-500:]
        return out


if __name__ == "__main__":      # Selbsttest: python3 taste.py
    T = lambda i, a, t="x", d=200: {"videoId": i, "artist": a, "title": t + i, "duration": d}
    tt = Taste(())
    r = refine(T("s", "S"), [T("1", "A"), T("2", "A"), T("3", "A"), T("4", "B"), T("5", "C", "nightcore "), T("6", "C", d=4000)], tt)
    assert [t["videoId"] for t in r] == ["1", "2", "4", "3"], r
    p = RadioPool()
    p.start(r)
    dd = lambda more, have: [m for m in more if m["videoId"] not in {h["videoId"] for h in have}]
    assert [t["videoId"] for t in p.take(2, [T("1", "A")], lambda t: True, dd)] == ["2", "4"]
    p.start(r)
    assert [t["videoId"] for t in p.take(9, [], lambda t: True, dd)] == ["1", "3"]
    now = 1_800_000_000
    row = lambda i, days, **k: {"id": i, "t": i, "a": "A", "p": 200, "d": 200, "at": now - days * 86400, **k}
    rows = [row("f" * 11, 30)] * 4 + [row("n" * 11, 1)] * 9 + [row("l" * 11, 90, lk=1)] * 2 + [row("o" * 11, 30)]
    assert [t["videoId"] for t in favorites(rows, now)] == ["f" * 11, "l" * 11]       # oft+länger her, geliked; nicht: gerade erst / selten
    p = RadioPool()
    p.start([T(str(i), "A" if i == 0 else f"B{i}") for i in range(10)])
    got = [t["videoId"] for t in p.take(8, [], lambda t: True, dd, favorites(rows, now))]
    assert got[3] in ("f" * 11, "l" * 11) and len(got) == 8, got                       # nach 3 Titeln ein Favorit
    print("ok")
