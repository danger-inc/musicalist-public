# musicalist – Seiten „start“ und „entdecken“. Start: Stimmungs-Chips, Schnellauswahl neben „hören gerade“, darunter Regale
# (eigene, dann die von YT Music); Reihenfolge und Auswahl unter „anordnen“. Entdecken: neu für dich, wiederentdecken, Künstler·innen.
import json, os, time
from concurrent.futures import ThreadPoolExecutor

from gi.repository import GLib, Gtk

import crowns
import tui
import engine
from parts import Pic, Sec, Shelf, Switch, btn, card, chips, cls, dialog, fit_cols, grid, grow, item, split, two
from tui import label, hbox, vbox

GRID = 27           # Titel in der Schnellauswahl
# ytmusicapi bleibt auf Englisch (sonst findet die Suche nichts) → Chip-Namen nur für die Anzeige übersetzen
CHIP_DE = {"relax": "entspannen", "workout": "workout", "energize": "power", "feel good": "gute laune", "party": "party",
           "romance": "romantik", "commute": "unterwegs", "sad": "traurig", "focus": "konzentration", "sleep": "einschlafen"}


def chip_name(name):
    return CHIP_DE.get(name.lower(), name.lower())


REC, FIND, MIX, NEW, ART, YT = "zuletzt gehört", "entdecken", "freund·innen-mix der woche", "neu von deinen künstler·innen", "künstler·innen, die zu dir passen", "regale von youtube music"
PARTS = ["schnellauswahl", "hören gerade", REC, FIND, MIX, NEW, ART, YT]          # alles, was „anordnen“ kennt
FIXED = 2                                                                           # die ersten zwei stehen immer oben


def own_home(rec, disc, again, mix, releases=(), artists=()):
    """Eigene Regale der Startseite: [(name, einträge)], leere fallen weg."""
    pick = list({t["videoId"]: t for t in disc + again}.values())[:15]
    songs = lambda ts: [("song", t) for t in ts]
    own = [(REC, songs(rec)), (FIND, songs(pick)), (MIX, songs(mix) if len(mix) >= 5 else []), (NEW, list(releases)), (ART, list(artists))]
    return [s for s in own if s[1]]


def order_of(saved):
    """Gespeicherte Reihenfolge, ergänzt um Neues (an seinem üblichen Platz am Ende); Unbekanntes fällt weg."""
    tail = PARTS[FIXED:]
    keep = [x for x in dict.fromkeys(saved or []) if x in tail]
    return keep + [x for x in tail if x not in keep]


def arrange(shelves, order, hidden):
    """Regale nach „anordnen“ sortieren; was keinen eigenen Namen hat, kommt von YouTube Music."""
    name = lambda s: s[0] if s[0] in order else YT
    return sorted((s for s in shelves if name(s) not in hidden), key=lambda s: order.index(name(s)))


SHELF = 18          # Karten je Regal
SHELVES_YT = 6      # so viele Regale von YT Music nach den eigenen (wie am Handy)
CACHE = os.path.join(engine.DATA, "start-cache.json")      # letzte Startseite: erscheint sofort, statt ~15 s leer


def recent_tracks(rows, n=20):
    """Zuletzt wirklich gehörte Titel (nicht übersprungen), neueste zuerst, jeder einmal."""
    seen, out = set(), []
    for e in reversed(rows):
        vid, p, d = e.get("id") or "", e.get("p") or 0, e.get("d") or 0
        if len(vid) != 11 or vid in seen or not (p >= 30 or (d and p >= d / 2)):
            continue
        seen.add(vid)
        out.append(_jt(e))
        if len(out) >= n:
            break
    return out


def again_tracks(rows, now=None, n=20):
    """Wiederentdecken: oft gehört (≥ 4×), aber seit 45 Tagen nicht mehr."""
    now = now or time.time()
    st = {}
    for e in rows:
        vid, p, d = e.get("id") or "", e.get("p") or 0, e.get("d") or 0
        if len(vid) != 11 or not (e.get("alt") == 1 or p >= 30 or (d and p >= d / 2)):
            continue
        s = st.setdefault(vid, [0, 0, e])
        s[0] += 1
        s[1] = max(s[1], e.get("at") or 0)
        s[2] = e
    old = [s for s in st.values() if s[0] >= 4 and now - s[1] > 45 * 86400]
    return [{**_jt(s[2]), "_last": s[1]} for s in sorted(old, key=lambda s: -s[0])[:n]]


def _jt(e):
    vid = e["id"]
    return {"videoId": vid, "title": e.get("t") or "?", "artist": e.get("a") or "", "artistId": e.get("aid"), "album": e.get("al") or "",
            "albumId": e.get("alid"), "duration": e.get("d") or 0, "thumb": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"}


def item_of(d):
    """Eintrag eines YT-Regals → ("song", track) | ("album"|"artist"|"playlist", id, titel, untertitel, bild)."""
    if d.get("videoId"):
        t = engine.track(d)
        return ("song", t) if t else None
    thumbs = d.get("thumbnails") or []
    th = thumbs[-1]["url"] if thumbs else ""
    bid = d.get("browseId") or ""
    sub = d.get("description") or d.get("subscribers") or d.get("year") or ""
    if bid.startswith("MPRE"):
        return ("album", bid, d.get("title") or "", str(sub), th)
    if bid.startswith("UC"):
        return ("artist", bid, d.get("title") or "", str(sub), th)
    if d.get("playlistId"):
        return ("playlist", d["playlistId"], d.get("title") or "", str(sub), th)
    return None


MONTHS = ["januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september", "oktober", "november", "dezember"]


class StartMixin:
    def build_start(self):
        self.st_sel = None                 # (name, params) der gewählten Stimmung, None = für dich
        self.st_chips = []
        self.st_moods = {}                 # name → (zeit, regale)
        self.st_home = None                # (zeit, regale) „für dich“
        self.st_gen = 0
        self.st_pool = []                  # Reihenfolge der Schnellauswahl (discover.quick_order)
        self.st_tracks, self.st_all, self._st_dx, self._st_live_sig = [], [], 0.0, None
        edit = btn("󰏫 anordnen", lambda: self.arrange_start(), "q", tip="regale ein- und ausblenden, verschieben")
        self.st_info = label("lädt …", "m", "sm", ellipsize=True)
        self.st_chip_box = vbox()
        self.st_dots = label("", "m", "sm")
        self.st_grid = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT, transition_duration=180)
        self.st_prev, self.st_next = btn("‹", lambda: self.st_page(-1), "q", tip="vorige seite"), btn("›", lambda: self.st_page(1), "q", tip="nächste seite")
        self.st_quick = Sec("schnellauswahl", self.st_grid, [self.st_dots, self.st_prev, self.st_next, btn("󰑐 neu", self.st_renew, tip="neue auswahl")])
        # Touchpad/Maus: seitlich scrollen = blättern; senkrecht geht an die Seite weiter
        scroll = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES)
        scroll.connect("scroll", self._st_scroll)
        scroll.connect("scroll-end", lambda *_: setattr(self, "_st_dx", 0.0))
        self.st_grid.add_controller(scroll)
        self.st_live = Sec("hören gerade", spacing=6)
        self.st_live.set_visible(False)
        self.st_top = split(self.st_quick, self.st_live, weights=(1.75, 1), narrow=720)
        self.st_shelves = vbox(spacing=20)
        ac = getattr(self.p, "account", None)
        if ac is not None:
            ac.listeners.append(lambda: GLib.idle_add(self.st_fill_live))
        self.add_page("start", self.page_box(self.page_head("start", self.st_info, edit), self.st_chip_box, self.st_top, self.st_shelves))
        try:                                   # zuletzt gezeigte Startseite sofort (Bilder kommen beim Laden nach)
            with open(CACHE) as f:
                c = json.load(f)
            self.st_chips = [tuple(x) for x in c.get("chips") or []]
            self.st_fill_grid(c.get("grid") or [])
            self.st_fill_shelves([(n.split(" ", 1)[-1] if n[:1] in "󰋚󰒊󰀄󰡉󰎈󰠃" else n, [tuple(x) for x in items]) for n, items in c.get("shelves") or []])
        except (OSError, ValueError, TypeError, KeyError):
            pass
        self.st_fill_chips()
        self.st_fill_live()

    def start_shown(self):
        sel = self.st_sel
        cache = self.st_moods.get(sel[0]) if sel else self.st_home
        if cache is None or time.time() - cache[0] > 30 * 60:
            self.st_load()

    # ----- Laden -----
    def st_load(self, force=False):
        self.st_gen += 1
        gen, sel = self.st_gen, self.st_sel
        self.st_info.set_label("lädt …")
        music, journal, fr = self.p.music, self.p.journal, getattr(self, "fr", None)
        # beim Laden die Reihenfolge von YT Music von vorn; „neu“ blättert darin weiter (st_renew)
        shown = list(engine.setting("quick_shown") or []) if force else []
        cache = self.st_moods.get(sel[0]) if sel else self.st_home

        def work():
            import discover
            rows = list(journal.load())
            with ThreadPoolExecutor(5) as ex:            # alles gleichzeitig holen
                f_home = None
                if cache is None or force or time.time() - cache[0] >= 30 * 60:
                    f_home = ex.submit(music.home_full, sel[1] if sel else None, 8 if sel is None else 6)
                f_own = ex.submit(own_work, rows, ex) if sel is None else None
                shelves, chips = f_home.result() if f_home else (cache[1], None)
                yt = []
                for sh in shelves:
                    items = [x for x in map(item_of, sh.get("contents") or []) if x]
                    if items:
                        yt.append((sh.get("title") or "", items))
                quick = next((s for s in yt if any(w in s[0].lower() for w in ("schnell", "quick"))), None)
                grid = [x[1] for s in ([quick] if quick else yt) for x in s[1] if x[0] == "song"]
                own, disc, again = f_own.result() if f_own else ([], [], [])
            pool = []
            if sel is None:                      # wie am Handy: YT-Schnellauswahl in YT-Reihenfolge, dahinter Radios davon
                picks = [x[1] for x in quick[1] if x[0] == "song"] if quick else []
                others = [x[1] for s in yt for x in s[1] if x[0] == "song"]
                pool = discover.quick_order(picks, discover.quick_radios(music, picks), others + disc + again)
                grid = discover.quick_pick(pool, shown, GRID)
            if len(grid) < 9:
                # Stimmungsseiten (und YT ohne Anmeldung) liefern oft nur Playlists → Raster aus der ersten Playlist füllen
                pl = next((x[1] for s in yt for x in s[1] if x[0] == "playlist"), None)
                if pl:
                    try:
                        grid += music.playlist(pl)[1][:GRID]
                    except Exception:  # noqa: BLE001
                        pass
            seen = set()
            grid = [t for t in grid if not (t["videoId"] in seen or seen.add(t["videoId"]))][:GRID]
            rest = [s for s in yt if s is not quick]
            return shelves, chips, grid, own, rest, pool

        def own_work(rows, ex):
            """Eigene Regale + Ersatz für die Schnellauswahl → (regale, entdecken, wiederentdecken)."""
            import discover

            def safe(f, dflt):
                try:
                    return f.result()
                except Exception:  # noqa: BLE001 – Startseite kommt trotzdem
                    return dflt
            rec, again = recent_tracks(rows), again_tracks(rows)
            mix = fr.weekly_mix() if fr is not None else []
            f_disc, f_more = ex.submit(discover.fresh, music, rows), ex.submit(discover.more, music, rows)
            engine.fix_covers(music, rec + again[:15] + mix[:SHELF])
            disc, (releases, artists) = safe(f_disc, []), safe(f_more, ([], []))
            return own_home(rec, disc, again, mix, releases, artists), disc, again

        def done(res):
            if gen != self.st_gen:
                return
            if isinstance(res, Exception):
                self.st_info.set_label(f"startseite: {engine.explain(res)}")
                return
            shelves, chips, grid, own, rest, pool = res
            if sel is None:
                self.st_home = (time.time() if chips is not None or self.st_home is None else self.st_home[0], shelves)
            else:
                self.st_moods[sel[0]] = (time.time() if chips is not None else self.st_moods.get(sel[0], (time.time(),))[0], shelves)
            if chips:
                self.st_chips = chips
            self.st_fill_chips()
            self.st_quick.set_title(chip_name(sel[0]) if sel else "schnellauswahl")
            self.st_info.set_label("" if grid or own or rest else "nichts da")
            self.st_fill_grid(grid)
            self.st_fill_shelves(own + rest[:SHELVES_YT] if sel is None else own + rest)
            if sel is None:
                self.st_pool = pool
                self._st_shown(grid)
                try:
                    with open(CACHE + ".tmp", "w") as f:
                        json.dump({"chips": self.st_chips, "grid": grid, "shelves": own + rest[:SHELVES_YT]}, f)
                    os.replace(CACHE + ".tmp", CACHE)
                except (OSError, TypeError, ValueError):
                    pass
        tui.background(work, done=done)

    def st_renew(self):
        """„neu“: sofort eine frische Auswahl aus dem Topf; nur wenn der zu klein ist (oder eine Stimmung gewählt ist), neu laden."""
        shown = list(engine.setting("quick_shown") or [])
        if self.st_sel is not None or len({t["videoId"] for t in self.st_pool} - set(shown)) < GRID:
            self.st_load(force=True)
            return
        import discover
        grid = discover.quick_pick(self.st_pool, shown, GRID)
        self._st_shown(grid)
        self.st_gen += 1
        self.st_info.set_label("")
        self.st_fill_grid(grid)

    @staticmethod
    def _st_shown(grid):
        engine.set_setting("quick_shown", ((engine.setting("quick_shown") or []) + [t["videoId"] for t in grid])[-90:])

    def _st_target(self, title):
        return {REC: lambda: self.open_detail("history", ""), FIND: lambda: self.show_tab("discover"), MIX: lambda: self.show_tab("friends"),
                NEW: lambda: self.open_detail("new", "")}.get(title)

    # ----- Chips -----
    def st_fill_chips(self):
        tui.clear(self.st_chip_box)
        by = {name: (name, params) for name, params in self.st_chips}
        self.st_chip_box.append(chips([("", "für dich")] + [(n, chip_name(n)) for n in by], self.st_sel[0] if self.st_sel else "",
                                      lambda n: GLib.idle_add(lambda: self.st_pick(by.get(n)) and False)))

    def st_pick(self, chip):
        self.st_sel = chip
        self.st_load()

    # ----- Schnellauswahl -----
    def st_fit(self, width):
        """Neue Breite der Mitte: Karten je Reihe und Spalten der Schnellauswahl."""
        fit_cols(width)
        n = 2 if width < 520 else 3
        if n != getattr(self, "_st_cols", 3):
            self._st_cols = n
            self.st_fill_grid(self.st_tracks)

    def st_fill_grid(self, tracks):
        self.st_tracks = tracks
        tui.clear(self.st_grid)
        cols, page = getattr(self, "_st_cols", 3), engine.setting("quick_page") or 9
        self.st_pages = -(-len(tracks) // page)
        for p in range(self.st_pages):
            g = Gtk.Grid(column_spacing=9, row_spacing=9, column_homogeneous=True)
            part = tracks[p * page:(p + 1) * page]
            for i in range(max(len(part), cols)):
                g.attach(self._st_cell(part[i]) if i < len(part) else Gtk.Box(hexpand=True), i % cols, i // cols, 1, 1)
            self.st_grid.add_named(g, f"p{p}")
        self.st_quick.set_visible(bool(tracks) and "schnellauswahl" not in (engine.setting("start_hide") or []))
        self.st_page(0, absolute=True)

    def _st_cell(self, t):
        b = cls(Gtk.Button(focus_on_click=False, hexpand=True, tooltip_text=f"{t['title']} · {t.get('artist') or ''}\nklick: abspielen + radio"), "plain", "cell")
        b.set_child(hbox(Pic(58, t.get("thumb"), "󰝚"), two(t["title"], t.get("artist") or ""), spacing=10))
        b.connect("clicked", lambda *_: self._st_radio(t))
        self._st_menu(b, t)
        return b

    def _st_menu(self, w, t):
        rc = Gtk.GestureClick(button=3)
        rc.connect("pressed", lambda _g, _n, x, y: self.songs.menu(w, x, y, t))
        w.add_controller(rc)

    def _st_scroll(self, _c, dx, dy):
        if abs(dx) <= abs(dy):
            return False                    # senkrecht: Seite scrollt weiter
        self._st_dx += dx
        if abs(self._st_dx) >= 1.0:         # Mausrad seitlich = 1 Raste, Touchpad sammelt etwa eine Fingerbreite
            self.st_page(1 if self._st_dx > 0 else -1)
            self._st_dx = 0.0
        return True

    def st_page(self, d, absolute=False):
        n = self.st_pages
        cur = 0 if absolute or not n else int((self.st_grid.get_visible_child_name() or "p0")[1:]) + d
        cur = max(0, min(n - 1, cur))
        if n:
            self.st_grid.set_visible_child_name(f"p{cur}")
        self.st_dots.set_label(" ".join("●" if i == cur else "○" for i in range(n)) if n > 1 else "")
        self.st_prev.set_sensitive(cur > 0)
        self.st_next.set_sensitive(cur < n - 1)

    def _st_radio(self, t):
        self.p.play_tracks([t], src=("start", chip_name(self.st_sel[0]) if self.st_sel else "schnellauswahl"))
        self.p.start_radio(t)

    # ----- hören gerade -----
    @staticmethod
    def _st_live(fr):
        """[(live?, name, person, titel)]: wer gerade hört zuerst, dann nach letzter Meldung."""
        rows = []
        for f in list(getattr(fr, "friends", None) or []):
            now = (f.get("prof") or {}).get("now") or {}
            if len(now.get("id") or "") == 11:
                rows.append((not fr.live(f), -(f.get("at") or 0), f.get("name") or "?", f, {
                    "videoId": now["id"], "title": now.get("t") or "?", "artist": now.get("a") or "", "duration": 0, "album": "",
                    "thumb": now.get("th") or f"https://i.ytimg.com/vi/{now['id']}/hqdefault.jpg"}))
        return [(not off, name, f, t) for off, _at, name, f, t in sorted(rows, key=lambda r: r[:3])]

    def st_fill_live(self):
        """„hören gerade“ und Wochen-DJs aktuell halten (Freund·innen, Konto und Titelwechsel melden sich hier)."""
        fr, ac = self.fr, getattr(self.p, "account", None)
        rows = self._st_live(fr)
        rows = [r for r in rows if r[0]][:4] or rows[:3]
        same = [fr.same_as_me(f, self.p.current) for _on, _n, f, _t in rows]
        sig = ([(on, n, t["videoId"], s) for (on, n, _f, t), s in zip(rows, same)], ac is not None and ac.on and json.dumps(ac.dj, default=str))
        if sig == self._st_live_sig:
            return False
        self._st_live_sig = sig
        box = self.st_live.body
        tui.clear(box)
        self.st_live.set_title("hören gerade" if any(r[0] for r in rows) else "zuletzt gehört" if rows else "djs")
        for (on, name, _f, t), eq in zip(rows, same):
            play = lambda t=t, name=name: self.p.play_tracks([dict(t)], src=("freunde", name))
            r = item(Pic(40, t["thumb"], "󰝚"), name, f"{t['title']} · {t['artist']}", fn=play, height=52,
                     acts=[label("dasselbe!", "accent") if eq else btn("mithören" if on else "󰐊", play, "q", "lit", tip="diesen titel abspielen")])
            self._st_menu(r, t)
            box.append(r)
        for r in crowns.dj_rows(self):
            box.append(r)
        self.st_live.set_visible(box.get_first_child() is not None and "hören gerade" not in (engine.setting("start_hide") or []))
        return False

    # ----- Regale -----
    def st_fill_shelves(self, shelves):
        self.st_all = shelves
        tui.clear(self.st_shelves)
        self._st_sgen = gen = getattr(self, "_st_sgen", 0) + 1
        todo = arrange(shelves, order_of(engine.setting("start_order")), engine.setting("start_hide") or [])

        def step():                          # Regal für Regal – alle auf einmal hielten die Oberfläche spürbar an
            if gen != self._st_sgen or not todo:
                return False
            self.st_shelves.append(self._st_shelf(*todo.pop(0)))
            return bool(todo)
        step()
        GLib.timeout_add(30, step)

    def _st_shelf(self, title, items):
        items = items[:SHELF]
        songs = [x[1] for x in items if x[0] == "song"]
        src = ("entdecken" if title == FIND else "start", title.lower())

        def make(x):
            if x[0] == "song":
                t = x[1]
                return card(t["title"], t.get("artist") or "", t.get("thumb"), lambda: self.p.play_tracks(songs, start=songs.index(t), src=src), "󰝚",
                            menu=lambda w, px, py: self.songs.menu(w, px, py, t))
            kind, ident, name, sub, th = x
            return card(name, sub, th, lambda: self.open_detail(kind, ident), {"artist": "󰠃", "album": "󰀥"}.get(kind, "󰲸"), round_=kind == "artist",
                        warm=(lambda: self.warm_artist(ident)) if kind == "artist" else None)
        acts = [btn("󰐊 alle", lambda: self.p.play_tracks(songs, src=src), "q"),
                btn("󰒝", lambda: self.p.play_tracks(songs, shuffle=True, src=src), "q", tip="mischen")] if songs else []
        s = Shelf(title.lower(), [lambda x=x: make(x) for x in items], acts, "aus dem, was alle hören" if title == MIX else "")
        fn = self._st_target(title)
        if fn is not None:
            s.on_title(fn)
        return s

    def arrange_start(self, anchor=None):
        """„anordnen“: Regale ein- und ausblenden, verschieben. Wirkt sofort."""
        lst = vbox(spacing=0)
        d = dialog(self, "startseite anordnen", lst, hbox(btn("standard", lambda: save([], [])), grow(), btn("fertig", lambda: d.close(), "on"), spacing=8), width=460)

        def save(order, hide):
            engine.set_setting("start_order", order)
            engine.set_setting("start_hide", hide)
            self._st_live_sig = None
            self.st_fill_live()
            self.st_quick.set_visible(bool(self.st_tracks) and "schnellauswahl" not in hide)
            self.st_fill_shelves(self.st_all)
            GLib.idle_add(lambda: fill() and False)

        def fill():
            tui.clear(lst)
            order, hide = order_of(engine.setting("start_order")), list(engine.setting("start_hide") or [])

            def move(n, k):
                i = order.index(n)
                order.insert(max(0, i + k), order.pop(i))
                save(order, hide)
            for i, n in enumerate(PARTS[:FIXED] + order):
                up, down = btn("↑", lambda n=n: move(n, -1), "q", tip="nach oben"), btn("↓", lambda n=n: move(n, 1), "q", tip="nach unten")
                for b, ok in ((up, i > FIXED), (down, FIXED <= i < len(PARTS) - 1)):
                    b.set_sensitive(ok)
                    b.set_opacity(1 if i >= FIXED else 0)
                r = cls(hbox(label(n, hexpand=True, ellipsize=True), up, down,
                             Switch(n not in hide, lambda on, n=n: save(order, [x for x in hide if x != n] + ([] if on else [n])), n), spacing=8), "rule")
                r.set_size_request(-1, 42)
                lst.append(r)
        fill()
        d.present()
        return d

    # ---------- Seite „entdecken“ ----------
    def build_discover(self):
        self.di_at, self.di_gen, self.di_tracks, self.di_n = 0, 0, [], 12
        src = ("entdecken", "neu für dich")
        play = btn("󰐊 alle", lambda: self.di_tracks and self.p.play_tracks(self.di_tracks, src=src), "on")
        mix = btn("󰒝 mischen", lambda: self.di_tracks and self.p.play_tracks(self.di_tracks, shuffle=True, src=src))
        self.di_head = self.page_head("entdecken", play, mix, btn("󰑐 neu", lambda: self.di_load(True), tip="neue auswahl"), sub="passt zu dir, kennst du noch nicht")
        self.di_box = vbox(label("lädt …", "empty"), spacing=20)
        self.add_page("discover", self.page_box(self.di_head, self.di_box))

    def discover_shown(self):
        if time.time() - self.di_at > 30 * 60:
            self.di_load()

    def di_load(self, force=False):
        self.di_gen += 1
        gen, music, journal = self.di_gen, self.p.music, self.p.journal
        self.di_head.sub.set_label("lädt …")

        def work():
            import discover
            rows = list(journal.load())
            with ThreadPoolExecutor(2) as ex:
                f_more = ex.submit(discover.more, music, rows, force)
                fresh = discover.fresh(music, rows, force=force)
                releases, artists = f_more.result()
            again = again_tracks(rows)
            engine.fix_covers(music, again)
            return fresh, again, releases, artists

        def done(res):
            if gen != self.di_gen:
                return
            self.di_head.sub.set_label("passt zu dir, kennst du noch nicht")
            if isinstance(res, Exception):
                tui.clear(self.di_box)
                self.di_box.append(label(engine.explain(res), "err", wrap=True))
                return
            self.di_at = time.time()
            self.di_fill(*res)
        tui.background(work, done=done)

    def di_fill(self, fresh, again, releases, artists):
        self.di_tracks = fresh
        box = self.di_box
        tui.clear(box)
        src = ("entdecken", "neu für dich")
        g = grid(6)
        more = btn("mehr zeigen", None, "q")
        more.set_halign(Gtk.Align.START)

        def add(a, b):
            for t in fresh[a:b]:
                g.append(Gtk.FlowBoxChild(focusable=False, child=card(
                    t["title"], t.get("artist") or "", t.get("thumb"), lambda t=t: self.p.play_tracks(fresh, start=fresh.index(t), src=src), "󰝚",
                    menu=lambda w, px, py, t=t: self.songs.menu(w, px, py, t))))
            more.set_visible(b < len(fresh))
        more.connect("clicked", lambda *_: add(12, len(fresh)))
        add(0, 12)
        if fresh:
            box.append(vbox(g, more, spacing=8))
        else:
            box.append(label("noch nichts da. hör ein paar titel, dann findet musicalist passendes.", "empty", wrap=True))
        left = right = None
        if again:
            left = Sec("wiederentdecken", None, [btn("󰐊 alle", lambda: self.p.play_tracks(again, src=("entdecken", "wiederentdecken")), "q")], spacing=2)
            for i, t in enumerate(again[:6]):
                r = item(Pic(34, t["thumb"], "󰝚"), t["title"], t["artist"], f"zuletzt im {MONTHS[time.localtime(t['_last']).tm_mon - 1]}",
                         lambda i=i: self.p.play_tracks(again, start=i, src=("entdecken", "wiederentdecken")))
                self._st_menu(r, t)
                left.body.append(r)
        if artists:
            right = Shelf("künstler·innen, die passen", [lambda x=x: card(x[2], x[3], x[4], lambda: self.open_detail("artist", x[1]), "󰠃", round_=True,
                                                                             warm=lambda: self.warm_artist(x[1])) for x in artists], cap=4)
        if left or right:
            box.append(split(*[x for x in (left, right) if x]))
        if releases:
            s = Shelf(NEW, [lambda x=x: card(x[2], x[3], x[4], lambda: self.open_detail("album", x[1]), "󰀥") for x in releases])
            s.on_title(lambda: self.open_detail("new", ""))
            box.append(s)
