"""Reiter „start“: Startseite im Stil von YT Music.
Oben Stimmungs-Chips (filtern die ganze Seite), darunter die Schnellauswahl als Raster zum Durchblättern (‹ › oder seitlich
wischen/scrollen), dann Regale zum seitlichen Blättern wie in der Handy-App: eigene (zuletzt gehört, entdecken, Freund·innen,
Neuerscheinungen, ähnliche Künstler·innen) und danach die von YT Music."""
import crowns
import json, os, time
from concurrent.futures import ThreadPoolExecutor

from gi.repository import GLib, Gtk

import tui
import engine
from tui import label, hbox, vbox
from widgets import big_thumb, fetch_pixbuf, DotThumb

GRID = 27           # Titel in der Schnellauswahl
# ytmusicapi bleibt auf Englisch (sonst findet die Suche nichts) → Chip-Namen nur für die Anzeige übersetzen
CHIP_DE = {"relax": "entspannen", "workout": "workout", "energize": "power", "feel good": "gute laune", "party": "party",
           "romance": "romantik", "commute": "unterwegs", "sad": "traurig", "focus": "konzentration", "sleep": "einschlafen"}


def chip_name(name):
    return CHIP_DE.get(name.lower(), name.lower())


def own_home(rec, disc, again, mix, live=(), releases=(), artists=()):
    """Eigene Regale der Startseite: entdecken weit oben (nach „zuletzt gehört“), aber nicht ganz oben."""
    own = []
    if rec:
        own.append(("󰋚 zuletzt gehört", [("song", t) for t in rec]))
    pick = list({t["videoId"]: t for t in disc + again}.values())[:15]
    if pick:
        own.append((DISC[0], [("song", t) for t in pick]))
    if live:
        own.append(("󰀄 freund·innen hören", [("song", t) for t in live]))
    if len(mix) >= 5:
        own.append(("󰡉 freund·innen-mix der woche", [("song", t) for t in mix]))
    if releases:
        own.append(("󰎈 neu von deinen künstler·innen", list(releases)))
    if artists:
        own.append(("󰠃 künstler·innen, die zu dir passen", list(artists)))
    return own
TILE = 92           # kleinstes Kästchen im Raster (px)
PICS = ThreadPoolExecutor(4)     # lädt die Titelbilder der Kacheln
SHELF = 12          # Kacheln je Regal
SHELVES_YT = 6      # so viele Regale von YT Music nach den eigenen (wie am Handy)
DISC = ("󰒊 entdecken", "__disc__")   # eigener Chip: „entdecken“ im Stil der Startseite (Raster + Regale)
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
    return [_jt(s[2]) for s in sorted(old, key=lambda s: -s[0])[:n]]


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


class StartMixin:
    def build_start(self):
        page = vbox(spacing=10)
        page.set_margin_top(6)
        self.st_sel = None                 # (name, params) der gewählten Stimmung, None = für dich
        self.st_chips = []
        self.st_moods = {}                 # name → (zeit, regale)
        self.st_home = None                # (zeit, regale) „für dich“
        self.st_pics = {}
        self.st_gen = 0
        self.st_chip_box = hbox(spacing=6)
        sc = Gtk.ScrolledWindow(vscrollbar_policy=Gtk.PolicyType.NEVER, hscrollbar_policy=Gtk.PolicyType.AUTOMATIC, child=self.st_chip_box)
        page.append(sc)

        self.st_quick = tui.Panel("󰝚 schnellauswahl")
        self.st_info = label("lädt …", "dim", hexpand=True, ellipsize=True)
        self.st_info.set_max_width_chars(16)          # Breite gibt das Raster vor, nicht der Hinweistext
        self.st_dots = label("", "accent")
        self.st_new = tui.Button("󰑐 neu", self.st_renew, tooltip="Neue Auswahl")
        self.st_quick.body.append(hbox(self.st_info, tui.Button("‹", lambda: self.st_page(-1), tooltip="vorige Seite"), self.st_dots,
                                       tui.Button("›", lambda: self.st_page(1), tooltip="nächste Seite"), self.st_new, spacing=6))
        self.st_stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT, transition_duration=180, hhomogeneous=True,
                                  vhomogeneous=True, halign=Gtk.Align.START)
        self.st_side, self.st_cells, self.st_cols = TILE, [], 3
        self.st_pool = []                  # Reihenfolge der Schnellauswahl (discover.quick_order)
        # Touchpad/Maus: seitlich scrollen = blättern; senkrecht geht an die Seite weiter (Raster blockiert das Scrollen nicht)
        self._st_dx = 0.0
        scroll = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES)
        scroll.connect("scroll", self._st_scroll)
        scroll.connect("scroll-end", lambda *_: setattr(self, "_st_dx", 0.0))
        self.st_stack.add_controller(scroll)
        swipe = Gtk.GestureSwipe()
        swipe.connect("swipe", lambda _g, vx, vy: self.st_page(1 if vx < 0 else -1) if abs(vx) > abs(vy) and abs(vx) > 300 else None)
        self.st_stack.add_controller(swipe)
        self.st_quick.body.append(self.st_stack)
        page.append(self.st_quick)
        self.st_djs = vbox(spacing=6)
        self.st_djs.set_visible(False)
        page.append(self.st_djs)
        ac = getattr(self.p, "account", None)
        if ac is not None:
            ac.listeners.append(lambda: GLib.idle_add(lambda: (crowns.dj_cards(self, self.st_djs), False)[1]))
            crowns.dj_cards(self, self.st_djs)
        self.st_shelves = vbox(spacing=10)
        page.append(self.st_shelves)
        self.st_grid_tracks, self.st_pages = [], 0
        self.add_page("start", page)
        try:                                   # zuletzt gezeigte Startseite sofort (Bilder kommen beim Laden nach)
            c = json.load(open(CACHE))
            self.st_chips = [tuple(x) for x in c.get("chips") or []]
            self.st_fill_chips()
            self.st_fill_grid(c.get("grid") or [])
            self.st_fill_shelves([(n, [tuple(x) for x in items]) for n, items in c.get("shelves") or []])
        except (OSError, ValueError, TypeError, KeyError):
            pass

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
            if sel == DISC:                    # entdecken: Raster aus „neu für dich“, darunter mehr + wiederentdecken
                with ThreadPoolExecutor(2) as ex:
                    f_more = ex.submit(discover.more, music, rows, force)
                    fresh = discover.fresh(music, rows, force=force)
                    releases, artists = f_more.result()
                again = again_tracks(rows)
                engine.fix_covers(music, again[:SHELF])
                own = [s for s in (("󰒊 mehr für dich", [("song", t) for t in fresh[27:]]), ("󰑖 wiederentdecken", [("song", t) for t in again]),
                                   ("󰎈 neu von deinen künstler·innen", releases), ("󰠃 künstler·innen, die zu dir passen", artists)) if s[1]]
                return [], None, fresh[:GRID], own, [], {}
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
            live, mix = self._st_live(fr), (fr.weekly_mix() if fr is not None else [])
            f_disc, f_more = ex.submit(discover.fresh, music, rows), ex.submit(discover.more, music, rows)
            engine.fix_covers(music, rec + again[:15] + live + mix[:SHELF])
            disc, (releases, artists) = safe(f_disc, []), safe(f_more, ([], []))
            return own_home(rec, disc, again, mix, live, releases, artists), disc, again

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
            self.st_quick.set_title("󰒊 neu für dich" if sel == DISC else f"󰝚 {chip_name(sel[0])}" if sel else "󰝚 schnellauswahl")
            self.st_info.set_label("antippen = radio · rechtsklick = menü" if grid else "nichts da")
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
        self.st_info.set_label("antippen = radio · rechtsklick = menü")
        self.st_fill_grid(grid)

    @staticmethod
    def _st_shown(grid):
        engine.set_setting("quick_shown", ((engine.setting("quick_shown") or []) + [t["videoId"] for t in grid])[-90:])

    def _st_pic(self, pic, key, url):
        """Titelbild einer Kachel: aus dem Speicher, sonst im Hintergrund, sobald die Kachel zum ersten Mal zu sehen ist."""
        pic.set_data(self.st_pics.get(key))
        if key in self.st_pics or not url:
            return

        def work():
            try:
                pb = fetch_pixbuf(big_thumb(url, 226))
                grid = pic.prepare(pb)
            except Exception:  # noqa: BLE001 – kein Bild: Platzhalter bleibt
                return
            GLib.idle_add(lambda: (self._st_keep(key, pb), pic.set_data(pb, grid)) and False)

        def shown(*_):
            pic.disconnect(hid)
            PICS.submit(work)
        hid = pic.connect("map", shown)

    def _st_keep(self, key, pb):
        if len(self.st_pics) > 300:              # älteste vergessen – „neu“ soll den Speicher nicht immer weiter füllen
            self.st_pics.pop(next(iter(self.st_pics)))
        self.st_pics[key] = pb

    def _st_link(self, panel, title, fn):
        """Überschrift antippen → passende Seite („›“ als Hinweis)."""
        panel.set_title(f"{title}  ›")
        panel.head.set_cursor_from_name("pointer")
        g = Gtk.GestureClick()
        g.connect("released", lambda *_: fn())
        panel.head.add_controller(g)

    def _st_target(self, title):
        if title.startswith("󰋚"):
            return lambda: self.open_detail("history", "")
        if title == DISC[0]:
            return lambda: self.st_pick(DISC)
        if title[:1] in "󰀄󰡉":
            return lambda: self.show_tab("friends")
        return None

    # ----- Chips -----
    def st_fill_chips(self):
        tui.clear(self.st_chip_box)
        sel = self.st_sel[0] if self.st_sel else None
        b = tui.Button(("■ " if sel is None else "") + "󰋜 für dich", lambda: self.st_pick(None))
        if sel is None:
            b.add_css_class("active")
        self.st_chip_box.append(b)
        for name, params in [DISC] + list(self.st_chips):
            b = tui.Button(("■ " if sel == name else "") + chip_name(name), lambda c=(name, params): self.st_pick(None if self.st_sel and self.st_sel[0] == c[0] else c))
            if sel == name:
                b.add_css_class("active")
            self.st_chip_box.append(b)

    def st_pick(self, chip):
        self.st_sel = chip
        self.st_fill_chips()
        self.st_load()

    # ----- 3×3-Raster -----
    def st_fit(self, width):
        """Raster füllt seinen Kasten: schmal 3×3 wie am Handy, breiter mehr Spalten in zwei Reihen."""
        cols = max(3, min(8, int(width) // 150))
        side = max(TILE, int((width - 60 - 8 * (cols - 1)) / cols - 8))
        if cols != self.st_cols and self.st_grid_tracks:
            self.st_cols, self.st_side = cols, side
            self.st_fill_grid(self.st_grid_tracks)
            return
        self.st_cols = cols
        if side == self.st_side:
            return
        self.st_side = side
        for cell in self.st_cells:
            cell._pic.side = side
            cell._pic.set_content_width(side)
            cell._pic.set_content_height(side)
            for lb in cell._lbls:
                lb.set_size_request(side + 8, -1)
                lb.set_max_width_chars(max(6, side // 8))

    def st_fill_grid(self, tracks):
        self.st_grid_tracks = []
        if self.get_width() > 0:
            self.st_fit(self.page_w())
        for c in list(self._children_of(self.st_stack)):
            self.st_stack.remove(c)
        cols = self.st_cols
        page = cols * (3 if cols == 3 else 2)
        self.st_grid_tracks = tracks
        self.st_pages = (len(tracks) + page - 1) // page
        self.st_cells = []
        for p in range(self.st_pages):
            grid = Gtk.Grid(column_spacing=8, row_spacing=6)
            for i, t in enumerate(tracks[p * page:(p + 1) * page]):
                cell = self._st_tile(t, lambda t=t: self._st_radio(t), self.st_side)
                self.st_cells.append(cell)
                grid.attach(cell, i % cols, i // cols, 1, 1)
            self.st_stack.add_named(grid, f"p{p}")
        self.st_page(0, absolute=True)

    def _st_scroll(self, _c, dx, dy):
        if abs(dx) <= abs(dy):
            return False                    # senkrecht: Seite scrollt weiter
        self._st_dx += dx
        if abs(self._st_dx) >= 1.0:         # Mausrad seitlich = 1 Raste, Touchpad sammelt etwa eine Fingerbreite
            self.st_page(1 if self._st_dx > 0 else -1)
            self._st_dx = 0.0
        return True

    @staticmethod
    def _st_live(fr):
        """Was Freund·innen gerade hören (bzw. zuletzt) als Titel; _who = Unterzeile."""
        rows = []
        for f in list(getattr(fr, "friends", None) or []):
            now = (f.get("prof") or {}).get("now") or {}
            if len(now.get("id") or "") == 11:
                rows.append((not fr.live(f), -(f.get("at") or 0), f.get("name") or "?", now))
        return [{"videoId": n["id"], "title": n.get("t") or "?", "artist": n.get("a") or "", "duration": 0, "album": "",
                 "thumb": f"https://i.ytimg.com/vi/{n['id']}/hqdefault.jpg", "_who": ("● " if not off else "") + name}
                for off, _at, name, n in sorted(rows, key=lambda r: r[:2])][:SHELF]

    def st_fill_live(self):
        """Regal „freund·innen hören“ aktuell halten (friends_page ruft bei jeder Änderung)."""
        old = getattr(self, "_st_live_panel", None)
        if old is None or old.get_parent() is None:
            return                              # kein Regal da → kommt beim nächsten Laden
        live = self._st_live(getattr(self, "fr", None))
        sig = [(t["videoId"], t["_who"]) for t in live]
        if not live or sig == self._st_live_sig:
            return
        self._st_live_sig = sig
        items = [("song", t) for t in live]

        def done(res):
            if isinstance(res, Exception) or old.get_parent() is None:
                return
            self.st_shelves.insert_child_after(self._st_shelf("󰀄 freund·innen hören", items), old)
            self.st_shelves.remove(old)
        tui.background(engine.fix_covers, self.p.music, live, done=done)

    def st_page(self, d, absolute=False):
        if not self.st_pages:
            self.st_dots.set_label("")
            return
        cur = 0 if absolute else int((self.st_stack.get_visible_child_name() or "p0")[1:]) + d
        cur = max(0, min(self.st_pages - 1, cur))
        self.st_stack.set_visible_child_name(f"p{cur}")
        self.st_dots.set_label(" ".join("●" if i == cur else "○" for i in range(self.st_pages)))

    def _st_radio(self, t):
        self.p.play_tracks([t], src=("start", chip_name(self.st_sel[0]) if self.st_sel else "schnellauswahl"))
        self.p.start_radio(t)

    # ----- Regale -----
    def st_fill_shelves(self, shelves):
        tui.clear(self.st_shelves)
        if not shelves:
            self.st_shelves.append(label("keine regale", "empty"))
            return
        self._st_sgen = gen = getattr(self, "_st_sgen", 0) + 1
        todo = list(shelves)

        def step():                          # Regal für Regal – alle auf einmal hielten die Oberfläche spürbar an
            if gen != self._st_sgen or not todo:
                return False
            self.st_shelves.append(self._st_shelf(*todo.pop(0)))
            return bool(todo)
        step()
        GLib.timeout_add(30, step)

    def _st_shelf(self, title, items):
        panel = tui.Panel(title.lower())
        if title[:1] == "󰀄":
            self._st_live_panel, self._st_live_sig = panel, [(x[1]["videoId"], x[1].get("_who")) for x in items]
        fn = self._st_target(title)
        if fn is not None:
            self._st_link(panel, title.lower(), fn)
        songs = [x[1] for x in items if x[0] == "song"]
        src = ("entdecken" if title[:1] in "󰒊󰑖" and self.st_sel == DISC or title == DISC[0] else "start",
               title.split(" ", 1)[-1] if title[:1] in "󰋚󰀄󰑖󰒊󰡉" else title)
        row = hbox(spacing=10)
        row.set_halign(Gtk.Align.START)
        for x in items[:SHELF]:
            if x[0] == "song":
                t = x[1]
                i = songs.index(t)
                row.append(self._st_tile(t, lambda i=i: self.p.play_tracks(songs, start=i, src=src), 110, sub=t.get("_who")))
            else:
                kind, ident, name, sub, th = x
                row.append(self._st_tile({"videoId": ident, "title": name, "artist": sub, "thumb": th}, lambda k=kind, i=ident: self.open_detail(k, i),
                                         110, menu=False))
        sw = Gtk.ScrolledWindow(vscrollbar_policy=Gtk.PolicyType.NEVER, hscrollbar_policy=Gtk.PolicyType.EXTERNAL, child=row)
        self._pass_vertical(sw)
        panel.body.append(sw)
        adj = sw.get_hadjustment()

        def turn(d):                         # eine Breite weiterblättern
            adj.set_value(adj.get_value() + d * max(120, adj.get_page_size() - 120))
        prev, nxt = (tui.Button(g, lambda d=d: turn(d), tooltip=tip) for g, d, tip in (("‹", -1, "zurückblättern"), ("›", 1, "weiterblättern")))

        def ends(*_):
            prev.set_sensitive(adj.get_value() > 1)
            nxt.set_sensitive(adj.get_value() < adj.get_upper() - adj.get_page_size() - 1)
        adj.connect("value-changed", ends)
        adj.connect("changed", ends)
        bar = hbox(spacing=8)
        if songs:
            bar.append(tui.Button("󰐊 alle", lambda: self.p.play_tracks(songs, src=src)))
            bar.append(tui.Button("󰒝 mischen", lambda: self.p.play_tracks(songs, shuffle=True, src=src)))
        bar.append(label("", hexpand=True))
        bar.append(prev)
        bar.append(nxt)
        panel.body.append(bar)
        return panel

    @staticmethod
    def _pass_vertical(sw):
        """Waagrechtes Regal: das Mausrad (senkrecht) scrollt die Seite statt das Regal (GTK lenkt es sonst seitlich um)."""
        sc = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES)
        sc.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)

        def on(_c, dx, dy):
            if abs(dy) <= abs(dx):
                return False
            outer = sw.get_parent().get_ancestor(Gtk.ScrolledWindow) if sw.get_parent() else None
            if outer is None:
                return False
            adj = outer.get_vadjustment()
            adj.set_value(adj.get_value() + dy * 50)
            return True
        sc.connect("scroll", on)
        sw.add_controller(sc)

    def _st_tile(self, t, on_click, side, sub=None, menu=True):
        pic = DotThumb(side)
        self._st_pic(pic, t["videoId"], t.get("thumb"))
        b = Gtk.Button(child=pic, focus_on_click=False, halign=Gtk.Align.START, hexpand=False)
        b.add_css_class("qtile")
        b.set_tooltip_text(f"{t['title']} · {t.get('artist', '')}")
        b.connect("clicked", lambda *_: on_click())
        if menu:
            rc = Gtk.GestureClick(button=3)
            rc.connect("pressed", lambda g, n, x, y, b=b, t=t: self.songs.menu(b, x, y, t))
            b.add_controller(rc)
        cell = vbox(b, spacing=2)
        cell.set_halign(Gtk.Align.START)
        cell._pic, cell._lbls = pic, []
        for txt, cls in ((t["title"], ""), ((f"{sub} · " if sub else "") + (t.get("artist") or ""), "dim")):
            lb = label(txt, *([cls] if cls else []), ellipsize=True, xalign=0)
            lb.set_max_width_chars(max(6, side // 8))
            lb.set_size_request(side + 8, -1)
            cell.append(lb)
            cell._lbls.append(lb)
        return cell

    @staticmethod
    def _children_of(w):
        c = w.get_first_child()
        while c is not None:
            nxt = c.get_next_sibling()
            yield c
            c = nxt
