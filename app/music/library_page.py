# musicalist – Bibliothek (alles in einem Raster), Listen-Seiten (Playlist, Album, Ordner …), Künstlerseite, Anmeldung bei
# YouTube Music und lokale Musik (Teil von MusicWindow, siehe ui.py). Methoden greifen auf self (das Hauptfenster) zu.
import json
import os
import random
import time

from gi.repository import Gdk, GLib, Gtk

import tui
from tui import label, hbox, vbox
import engine
import searchrank
import sharedlist
from parts import flow, Pic, Sec, Shelf, btn, card, chips, cls, grid, item
from rows import track_head, track_row

FILTERS = [("", "alles"), ("playlist", "playlists"), ("album", "alben"), ("artist", "künstler"), ("podcast", "podcasts"), ("mark", "gemerkt"),
           ("shared", "gemeinsam"), ("offline", "offline"), ("local", "lokal")]
SORTS = {"last": "zuletzt gehört", "name": "name", "kind": "art", "yt": "wie bei youtube"}
TSORTS = {"": "reihenfolge", "title": "titel", "artist": "künstler·in", "album": "album", "duration": "dauer", "rev": "neueste zuerst"}
LIB_ITEMS = os.path.join(engine.DATA, "bibliothek.json")       # Alben, Abos, Podcasts vom letzten Mal: erscheinen sofort
GLYPH = {"playlist": "󰲸", "locallikes": "󰋑", "album": "󰀥", "artist": "󰠃", "podcast": "󰦖", "shared": "󰡉", "offline": "󰇚", "local": "󰉋"}


def last_played(rows):
    """Wann lief zuletzt etwas aus welcher Sammlung: {name der quelle / album-id / künstler-id: zeit}. rows: Hörprotokoll, alt → neu."""
    out = {}
    for e in rows:
        for k in ((e.get("sn") or "").lower(), e.get("alid"), e.get("aid")):
            if k:
                out[k] = e.get("at") or 0
    return out


def lib_view(items, flt, q, sort, last):
    """Gefilterte, sortierte Bibliothek. items: [{kind, id, title, sub, badge, mark}] in YouTube-Reihenfolge."""
    show = [x for x in items if not flt or (x.get("mark") if flt == "mark" else x["kind"] == flt)]
    if q:
        show = [x for x in show if searchrank.name_match(q, x["title"]) >= 0.45 or q.lower() in (x["title"] + " " + (x.get("sub") or "")).lower()]
    if sort == "name":
        show.sort(key=lambda x: x["title"].lower())
    elif sort == "kind":
        show.sort(key=lambda x: (list(GLYPH).index(x["kind"]), x["title"].lower()))
    elif sort == "last":
        show.sort(key=lambda x: -(last.get(x["id"]) or last.get(x["title"].lower()) or 0))
    return show


def listened(rows, name, since):
    """(wie oft gehört, Platz) einer Künstler·in seit since – nach erstem Namen im Hörprotokoll."""
    n = {}
    for e in rows:
        p, d = e.get("p") or 0, e.get("d") or 0
        if (e.get("at") or 0) >= since and (p >= 30 or e.get("alt") or (d and p >= d / 2)):
            a = (e.get("a") or "").lower().split(",")[0].strip()
            n[a] = n.get(a, 0) + 1
    me = n.get(name.lower())
    return (me, 1 + sum(1 for v in n.values() if v > me)) if me else (0, 0)


def span(sec):
    h, m = divmod(int(sec) // 60, 60)
    return f"{h} std {m} min" if h else f"{m} min"


class LibraryMixin:
    details, detail_wait, artist_ids = {}, {}, {}        # gemerkte Seiteninhalte {(art, id): (zeit, inhalt)} · laufende Anfragen · name → id
    editable_ids, lib_playlists, lib_more, lib_last = set(), [], [], {}

    # ---------- Übersicht ----------
    def build_lib(self):
        self.lib_stack = Gtk.Stack(vhomogeneous=False)         # ohne Überblenden: beide Seiten teilen sich eine Scrollfläche
        new = btn("󰐒 neue playlist", None, tip="leere playlist bei youtube music anlegen")
        new.connect("clicked", lambda *_: self.new_playlist_popover(new) if self.account else self.say("dafür erst bei youtube music anmelden"))
        shared = btn("󰡉 gemeinsame anlegen", None, tip="liste, in die auch freund·innen titel legen")
        shared.connect("clicked", lambda *_: self.shared_popover(shared, False))
        code = btn("󰌹 code eingeben", None, tip="einer gemeinsamen playlist beitreten")
        code.connect("clicked", lambda *_: self.shared_popover(code, True))
        self.lib_note = label("", "m", wrap=True, hexpand=True)
        self.lib_login = cls(hbox(self.lib_note, btn("󰈹 mit zen/firefox anmelden", self.login, "on"), spacing=12, visible=False), "box")
        self.lib_filter = ""
        self.lib_chips = chips(FILTERS, "", self.set_lib_filter)
        self.lib_q = tui.Entry("in der bibliothek filtern")
        self.lib_q.connect("changed", lambda *_: self.render_lib())
        self.lib_sort = btn("", None, tip="sortieren")
        self.lib_sort.connect("clicked", lambda *_: self.sort_menu(self.lib_sort, SORTS, engine.setting("lib_sort") or "last",
                                                                  lambda k: (engine.set_setting("lib_sort", k), self.render_lib())))
        self.lib_modes = [btn("󰕮", lambda: self.set_lib_view("raster"), tip="raster"), btn("󰍜", lambda: self.set_lib_view("liste"), tip="liste")]
        self.lib_box = vbox(spacing=0)
        self.lib_stack.add_named(self.page_box(self.page_head("bibliothek", new, shared, code), self.lib_login, self.lib_chips,
                                               hbox(self.lib_q, self.lib_sort, *self.lib_modes, spacing=7), self.lib_box), "home")
        self.build_detail()
        self.add_page("lib", self.lib_stack)
        try:
            with open(LIB_ITEMS) as f:
                self.lib_more = json.load(f)
        except (OSError, ValueError):
            pass
        self.lib_playlists = self.p.music.library_cached() or []
        self.render_lib()

    def set_lib_filter(self, f):
        self.lib_filter = f
        self.render_lib()

    def set_lib_view(self, v):
        engine.set_setting("lib_view", v)
        self.render_lib()

    def sort_menu(self, anchor, names, cur, pick):
        pop = self.songs._popover(anchor)
        box = vbox(label("sortieren", "kp-head"), spacing=1)
        pop.set_child(box)
        for k, n in names.items():
            self.songs._item(box, pop, "󰄬" if k == cur else " ", n, lambda k=k: pick(k))
        pop.popup()

    def lib_items(self):
        """Alles auf einem Haufen: Playlists, Alben, Künstler·innen, Podcasts, gemeinsame Listen, Offline, Ordner."""
        out, seen = [], set()

        def put(kind, ident, title, sub="", badge="", thumb="", mark=False):
            if (kind, ident) not in seen:
                seen.add((kind, ident))
                out.append({"kind": kind, "id": ident, "title": title, "sub": sub, "badge": badge, "thumb": thumb, "mark": mark})
        off = self.p.offline
        if self.account is None:
            likes = engine.local_likes()
            put("locallikes", "", "lieblingssongs", f"󰋑 {len(likes)} titel" if likes else "herz drücken zum merken", "nur hier", likes[0].get("thumb") if likes else "")
        else:
            for p in self.lib_playlists:
                put("playlist", p["id"], p["title"], f"{'󰋑 ' if p['id'] == 'LM' else ''}{p['count']} titel" if p.get("count") else "playlist", "youtube", p.get("thumb"))
        names = {"album": "album", "playlist": "playlist", "artist": "künstler·in"}
        for x in engine.sammlung():
            sub = " · ".join(y for y in (names.get(x.get("kind")), x.get("sub")) if y)
            put(x.get("kind"), x["id"], x["title"], sub, "󰋕 gemerkt", x.get("thumb") or next((y.get("thumb") for y in self.lib_more if y["id"] == x["id"]), ""), True)
        for x in sharedlist.mine():
            put("shared", x["code"], x["name"], "󰡉 gemeinsame liste", "gemeinsam")
        if self.account is not None:
            for x in self.lib_more:
                put(x["kind"], x["id"], x["title"], " · ".join(y for y in (names.get(x["kind"], "󰦖"), x.get("sub")) if y),
                    {"artist": "abonniert", "podcast": "podcast"}.get(x["kind"], "youtube"), x.get("thumb"))
        n = len(off.index)
        if n or off.pins or engine.setting("offline"):
            top = off.want_all()
            put("offline", "", "offline", f"{n} titel · {off.size() // 1000000} mb", "󰇚 offline", top[0].get("thumb") if top else "")
        if engine.setting("local"):
            lib = self.p.locallib
            put("local", "", os.path.basename((lib.root or "").rstrip("/")) or "meine dateien", f"󰉋 {len(lib.tracks)} titel" if self.local_scanned else "󰉋 liest ein …", "lokal")
        return out

    def render_lib(self):
        if not hasattr(self, "lib_box"):
            return
        sort, flat = engine.setting("lib_sort") or "last", engine.setting("lib_view") == "liste"
        self.lib_sort.set_label(f"{SORTS.get(sort, sort)} ▾")
        for b, on in zip(self.lib_modes, (not flat, flat)):
            cls(b, "on", on=on)
        show = lib_view(self.lib_items(), self.lib_filter, self.lib_q.get_text().strip(), sort, self.lib_last)
        tui.clear(self.lib_box)
        if not show:
            self.lib_box.append(label({"artist": "noch niemand abonniert oder gemerkt", "shared": "noch keine gemeinsame liste. oben anlegen oder einen code eingeben",
                                       "local": "ordner unter einstellungen → klang & qualität wählen"}.get(self.lib_filter, "nichts da"), "empty", wrap=True))
            return
        if flat:
            self.rows_chunked(self.lib_box, show, lambda _i, x: self._lib_row(x))
            return
        g = grid(5, 18)
        self.lib_box.append(g)
        self.fill_grid(g, self.lib_box, show, self._lib_card)

    def fill_grid(self, g, box, items, make, first=60):
        """Karten portionsweise in ein Raster legen, der Rest auf Wunsch."""
        for x in items[:first]:
            g.append(Gtk.FlowBoxChild(focusable=False, child=make(x)))
        rest = items[first:]
        if rest:
            b = btn(f"{len(rest)} weitere anzeigen", None, "q")
            b.connect("clicked", lambda *_: (box.remove(b), self.fill_grid(g, box, rest, make)))
            box.append(b)

    def _lib_card(self, x):
        return card(x["title"], x["sub"], x["thumb"], lambda: self.open_detail(x["kind"], x["id"]), GLYPH[x["kind"]], x["badge"],
                    menu=lambda w, px, py: self.item_menu(w, px, py, x), round_=x["kind"] == "artist",
                    warm=(lambda: self.warm_artist(x["id"])) if x["kind"] == "artist" else None)

    def _lib_row(self, x):
        r = cls(item(Pic(38, x["thumb"], GLYPH[x["kind"]], x["kind"] == "artist"), x["title"], x["sub"], x["badge"], lambda: self.open_detail(x["kind"], x["id"]), height=48), "rule")
        g = Gtk.GestureClick(button=3)
        g.connect("pressed", lambda _g, _n, px, py: self.item_menu(r, px, py, x))
        r.add_controller(g)
        return r

    def item_menu(self, w, x, y, it):
        """Rechtsklick auf eine Karte."""
        pop = self.songs._popover(w, x, y)
        box = vbox(label(it["title"], "kp-title", ellipsize=True), spacing=1)
        pop.set_child(box)
        kind, ident = it["kind"], it["id"]
        add = lambda *a, **k: self.songs._item(box, pop, *a, **k)
        add("󰏌", "öffnen", lambda: self.open_detail(kind, ident))
        if kind in ("playlist", "album"):
            def tracks(shuffle):
                tui.background(getattr(self.p.music, kind), ident,
                               done=lambda r: self.say("ließ sich nicht laden", error=True) if isinstance(r, Exception) else self.p.play_tracks(r[1], shuffle=shuffle, src=(kind, it["title"])))
            add("󰐊", "abspielen", lambda: tracks(False))
            add("󰒝", "zufällig", lambda: tracks(True))
        self._pin_item(add, kind, ident, it["title"])
        if kind in ("playlist", "album", "artist") and ident != "LM":
            self._mark_item(add, kind, ident, it["title"], "", it.get("thumb") or "")
        url = self.detail_url(kind, ident)
        if url:
            add("󰆏", "link kopieren", lambda: self.copy_text(url))
        pop.popup()

    def _pin_item(self, add, kind, ident, title):
        on = self.pinned(kind, ident)
        add("󰐄" if on else "󰐃", "lösen" if on else "anheften", lambda: self.set_pin(kind, ident, title, not on))

    def _mark_item(self, add, kind, ident, title, sub, thumb):
        on = engine.sammlung_has(kind, ident)
        add("󰋑" if on else "󰋕", "aus der bibliothek nehmen" if on else "in bibliothek merken", lambda: self.mark_item(kind, ident, title, sub, thumb, not on))

    def mark_item(self, kind, ident, title, sub, thumb, on):
        """Merken: immer lokal; angemeldet auch bei YouTube Music."""
        engine.sammlung_set(kind, ident, title, sub, on, thumb)
        self.update_sammlung()
        self.say(f"„{title}“ ist jetzt in deiner bibliothek" if on else f"„{title}“ aus der bibliothek genommen")
        if self.account is not None:
            tui.background(self.p.music.collection_sync, kind, ident, on,
                           done=lambda r: self.say(f"bei youtube music nicht gespeichert: {engine.explain(r)}", error=True) if isinstance(r, Exception) else None)

    def update_sammlung(self):
        self.render_lib()

    def load_library(self):
        """Playlists, Alben, Abos und Podcasts frisch holen (blockiert nicht); bis dahin steht der letzte Stand da."""
        if self.account is None:
            self.render_lib()
            return
        music, journal = self.p.music, self.p.journal

        def more():
            out = []
            for kind, fn in (("album", music.library_albums), ("artist", music.subscriptions), ("podcast", music.podcast_library)):
                try:
                    out += [{"kind": kind, **x} for x in fn()]
                except Exception as e:  # noqa: BLE001 – eine Art fehlt: die anderen trotzdem zeigen
                    engine.log(f"bibliothek {kind}: {e!r}")
                    out += [x for x in self.lib_more if x["kind"] == kind]
            return out, last_played(journal.load())

        def got_more(res):
            if isinstance(res, Exception):
                return
            self.lib_more, self.lib_last = res
            try:
                with open(LIB_ITEMS, "w") as f:
                    json.dump(self.lib_more, f, ensure_ascii=False)
            except OSError:
                pass
            self.render_lib()

        def done(res):
            if isinstance(res, Exception):
                self.say(f"bibliothek: {engine.explain(res)}", error=True)
                return
            self.editable_ids = {p["id"] for p in res if p["id"] not in ("LM", "SE")}
            if res != self.lib_playlists:
                self.lib_playlists = res
                self.render_lib()
        self.editable_ids = {p["id"] for p in self.lib_playlists if p["id"] not in ("LM", "SE")}
        tui.background(music.library, done=done)
        tui.background(more, done=got_more)

    def shared_popover(self, anchor, join):
        """Gemeinsame Playlist anlegen oder per Code beitreten: wer den Code hat, kann Titel dazulegen."""
        pop = self.songs._popover(anchor)
        e = tui.Entry("code der liste" if join else "name der liste")

        def done(r):
            if isinstance(r, Exception):
                self.say(str(r), error=True)
                return
            if join:
                self.say(f"„{r[1]}“ beigetreten")
            else:
                self.copy_text(r)
                self.say(f"liste angelegt. code {r} kopiert, schick ihn deinen freund·innen")
            self.render_lib()

        def go(*_):
            pop.popdown()
            if join:
                tui.background(sharedlist.join, e.get_text(), done=done)
            else:
                tui.background(sharedlist.create, e.get_text() or "gemeinsame playlist", self.my_name(), done=done)
        e.connect("activate", go)
        pop.set_child(vbox(label("gemeinsamer playlist beitreten" if join else "gemeinsame playlist", "kp-head"),
                           label("wer den code hat, kann titel dazulegen", "kp-sub"), hbox(e, btn("beitreten" if join else "anlegen", go, "on"), spacing=6), spacing=4))
        pop.popup()
        e.grab_focus()

    def my_name(self):
        return (self.fr.name if self.fr is not None else "") or "ich"

    # ---------- Anmeldung bei YouTube Music ----------
    def refresh_account(self):
        self.p.music.reset()
        if not os.path.exists(engine.BROWSER_JSON):
            self.account = None
            self.fill_login()
            self.load_library()
            return
        tui.background(engine.account_name, done=self.account_done)

    def account_done(self, res):
        if isinstance(res, Exception):
            self.account = None
            if not self.login_expired and time.time() - getattr(self, "_relogin_tried", 0) > 600:
                # abgelaufen: leise im Browser-Profil nachsehen – ist man dort noch angemeldet, geht es von allein weiter
                self._relogin_tried = time.time()
                self.login_expired = True
                tui.background(engine._login_once, done=lambda r: self.account_done(r))
                return
            self.login_expired = True
            self.say("anmeldung abgelaufen – einstellungen (,) → anmeldung neu einlesen, "
                     "vorher in zen/firefox bei music.youtube.com einloggen", error=True, seconds=20)
        else:
            self.account = res
            self.login_expired = False
            self._relogin_tried = 0
        self.fill_login()
        if self.account:
            if engine.local_likes():
                tui.background(engine.push_local_likes, self.p.music,
                               done=lambda n: isinstance(n, int) and n and self.say(f"{n} lokale herzen zu youtube music übernommen"))
            self.load_library()

    def auto_relogin(self):
        """Alle 30 min: hat der Browser neuere YouTube-Cookies, still übernehmen (keine Meldung, kein Browserfenster)."""
        if os.path.exists(engine.BROWSER_JSON) or self.login_expired:
            def work():
                if not (self.login_expired or engine.browser_login_newer()):
                    return None
                return engine._login_once()

            def done(r):
                if r is not None and not isinstance(r, Exception):
                    self.p.music.reset()
                    self.p.resolver.reset()
                    self.account_done(r)
            tui.background(work, done=done)
        return True

    def fill_login(self):
        """Stand der Anmeldung in Bibliothek und Einstellungen (Kontoname wird bewusst nirgends angezeigt)."""
        self.fill_settings_account()
        self.lib_login.set_visible(self.account is None)
        self.lib_note.set_label("die anmeldung bei youtube music ist abgelaufen. in zen oder firefox bei music.youtube.com einloggen, dann hier neu einlesen."
                                if self.login_expired else
                                "nicht bei youtube music angemeldet. mit anmeldung stehen hier auch deine playlists, alben und abos. "
                                "musicalist übernimmt sie aus zen oder firefox, dein passwort sieht es nie.")

    def login(self):
        self.say("lese anmeldung aus dem browser … (falls nötig öffnet sich der browser zum einloggen)", seconds=240)

        def done(res):
            if isinstance(res, Exception):
                self.say(str(res), error=True, seconds=15)
                return
            self.say("angemeldet")
            self.p.music.reset()
            self.p.resolver.reset()
            self.account_done(res)
        tui.background(lambda: engine.login_from_browser(
            progress=lambda t: GLib.idle_add(lambda: self.say(t, seconds=240) and False)), done=done)

    def do_logout(self):
        self.details.clear()
        engine.logout()
        self.login_expired = False
        self.p.music.reset()
        self.p.resolver.reset()
        self.account = None
        self.fill_login()
        self.load_library()
        self.say("abgemeldet")

    def new_playlist_popover(self, anchor):
        pop = self.songs._popover(anchor)
        box = vbox(spacing=4)
        pop.set_child(box)
        box.append(label("󰐒  neue playlist", "kp-head"))
        entry = tui.Entry("name …")
        box.append(entry)

        def create():
            name = entry.get_text().strip()
            if not name:
                return
            pop.popdown()
            self.say(f"lege „{name}“ an …")

            def done(res):
                if isinstance(res, Exception):
                    self.say(f"playlist anlegen: {engine.explain(res)}", error=True)
                    return
                self.say(f"playlist „{name}“ angelegt")
                self.load_library()
            tui.background(self.p.music.create_playlist, name, [], done=done)
        entry.connect("activate", lambda *_: create())
        pop.popup()
        entry.grab_focus()

    def open_artist(self, t):
        """Künstlerseite zum Titel t – ohne gespeicherte ID per Suche nach dem Namen."""
        if not t:
            return
        if t.get("podcastId"):            # Podcast-Folge: der „Künstler“ ist der Podcast (Kanal-Seiten gibt es nicht)
            self.open_detail("podcast", t["podcastId"])
            return
        if t.get("artistId") or not t.get("videoId") and self.artist_ids.get(t["artist"]):
            self.open_detail("artist", t.get("artistId") or self.artist_ids[t["artist"]])
            return
        self.say(f"suche künstler {t['artist']} …")

        def done(res):
            if isinstance(res, Exception) or not res:
                self.say(f"künstler nicht gefunden: {t['artist']}", error=True)
                return
            t["artistId"] = self.artist_ids[t["artist"]] = res
            self.open_detail("artist", res)
        tui.background(self.p.music.artist_id, t["artist"], t.get("videoId"), done=done)

    # ---------- Seite einer Liste / Künstler·in ----------
    def build_detail(self):
        self.detail_all, self.detail_sort, self.detail_row = [], "", None
        self.d_kind, self.d_title, self.d_sub = label("", "m", ellipsize=True), label("", "h0", wrap=True), label("", "m", ellipsize=True)
        self.d_title.set_lines(2)
        self.d_title.set_ellipsize(3)
        self.d_btns = flow(7)
        self.d_btns.set_margin_top(8)
        self.d_pic = vbox(valign=Gtk.Align.END)
        text = vbox(self.d_kind, self.d_title, self.d_sub, self.d_btns, spacing=4, hexpand=True, valign=Gtk.Align.END)
        self.d_close = self.page_head("")                          # nur schmal zu sehen: läuft gerade, ✕
        self.d_head = hbox(self.d_pic, text, spacing=22)
        self.d_q = tui.Entry("in dieser liste suchen")
        self.d_q.connect("changed", lambda *_: self.render_detail())
        self.d_sort = btn("", None, tip="sortieren")
        self.d_sort.connect("clicked", lambda *_: self.sort_menu(self.d_sort, TSORTS, self.detail_sort, lambda k: (setattr(self, "detail_sort", k), self.render_detail())))
        self.d_bar = hbox(self.d_q, self.d_sort, spacing=7)
        self.detail_box = vbox(spacing=0)
        self.lib_stack.add_named(self.page_box(self.d_close, self.d_head, self.d_bar, self.detail_box), "detail")

    def set_detail_head(self, kind, title, sub, thumb, glyph, *btns, round_=False):
        self.d_kind.set_label(kind)
        self.d_title.set_label(title)
        self.d_sub.set_label(sub)
        self.d_sub.set_visible(bool(sub))
        tui.clear(self.d_pic)
        side = 96 if self.tile else 120 if not self.two else 168 if round_ else 196
        self.d_pic.append(Pic(side, thumb, glyph, round_))
        tui.clear(self.d_btns)
        for b in btns:
            if b is not None:
                self.d_btns.append(b)
        self.d_btns.set_visible(any(b is not None for b in btns))

    def play_artist(self, cid, vid=None, shuffle=False):
        """Alle Titel der Künstler:in als Warteschlange, ab vid – nichts Fremdes dahinter."""
        def done(res):
            if isinstance(res, Exception) or not res[1]:
                self.say("künstler-titel ließen sich nicht laden", error=True)
                return
            name, tracks = res
            start = next((i for i, t in enumerate(tracks) if t["videoId"] == vid), 0)
            self.p.play_tracks([dict(t) for t in tracks], start=start, shuffle=shuffle, src=("künstler", name))
        tui.background(self.p.music.artist_all, cid, done=done)

    def play_playlist_id(self, pid, name):
        def done(res):
            if isinstance(res, Exception) or not res[1]:
                self.say(f"{name}: nichts gefunden", error=True)
                return
            self.p.play_tracks(res[1], start=0)
        tui.background(self.p.music.watch_list, pid, done=done)

    KINDS = {"playlist": "󰲸 playlist · youtube music", "album": "󰀥 album", "podcast": "󰦖 podcast", "shared": "󰡉 gemeinsame playlist", "locallikes": "󰋑 nur auf diesem rechner",
             "history": "󰋚 youtube music", "offline": "󰇚 ohne internet", "local": "󰉋 ordner auf diesem rechner"}
    COLL_KINDS = {"m_album": ("gemerkte alben", "album"), "m_playlist": ("gemerkte playlists", "playlist"), "m_artist": ("gemerkte künstler·innen", "artist"),
                  "subs": ("abonnierte künstler·innen", "artist"), "podlib": ("podcasts", "podcast"), "new": ("neu von deinen künstler·innen", "album")}
    DETAIL_NAMES = {"album": "album", "artist": "künstler", "artist_songs": "alle titel", "history": "verlauf", "podcast": "podcast", "offline": "offline",
                    "subs": "abos", "podlib": "podcasts", "new": "neu", "local": "lokal", "stats": "rückblick"}
    LOCAL_QUEUE = 300

    def _merged(self, kind):
        """Gemerkte (lokal) plus – angemeldet – die der YouTube-Music-Bibliothek, ohne Doppelte."""
        mine = [{"id": x["id"], "title": x["title"], "sub": x.get("sub", "")} for x in engine.sammlung(kind)]
        if self.account is not None and kind == "album":
            try:
                mine += [a for a in self.p.music.library_albums() if a["id"] not in {m["id"] for m in mine}]
            except Exception:  # noqa: BLE001 – Netz weg: wenigstens die lokalen
                pass
        elif self.account is not None and kind == "artist":
            try:
                mine += [a for a in self.p.music.subscriptions() if a["id"] not in {m["id"] for m in mine}]
            except Exception:  # noqa: BLE001
                pass
        return mine

    def detail_shuffle(self):
        pool = self.detail_tracks
        if len(pool) > self.LOCAL_QUEUE:
            pool = random.sample(pool, self.LOCAL_QUEUE)
        self.p.play_tracks(pool, shuffle=True)

    def copy_text(self, text, msg="link kopiert"):
        Gdk.Display.get_default().get_clipboard().set_content(Gdk.ContentProvider.new_for_value(text))
        self.say(msg)

    @staticmethod
    def detail_url(kind, ident):
        base = "https://music.youtube.com/"
        if kind == "playlist":
            return f"{base}playlist?list={ident}"
        if kind == "podcast":
            return f"{base}playlist?list={ident[4:] if ident.startswith('MPSP') else ident}"
        if kind in ("artist", "artist_songs"):
            return f"{base}channel/{ident}"
        if kind == "album":
            return f"{base}browse/{ident}"
        return None

    def open_detail(self, kind, ident):
        if kind == "stats":            # alter Rückblick (z. B. aus dem 2fz-Verlauf) → Seite „hörverhalten“
            return self.show_tab("stats")
        again = self.detail_key == (kind, ident)
        self.detail_key = (kind, ident)
        self.show_tab("lib")
        self.lib_stack.set_visible_child_name("detail")
        self.nav_note()
        self.mark_nav()
        tui.clear(self.detail_box)
        self.detail_tracks, self.detail_all = [], []
        if not again:
            self.detail_sort = ""
            self.d_q.set_text("")
        self._nav_restore(("detail", kind, ident)) if again else self.scroll_to(self._page_scroller("lib"), 0.0)
        self.d_bar.set_visible(False)
        self.set_detail_head("", self.detail_names.get((kind, ident)) or "lädt …", "", None, "")
        if kind == "local" and not self.local_scanned:
            self.set_detail_head(self.KINDS["local"], "lokale musik", "liest ein …", None, "󰉋")
            self.rescan_local()
            return

        def done(res):
            if self.detail_key != (kind, ident):     # inzwischen woanders hin
                return
            if isinstance(res, Exception):
                self.say(f"laden: {engine.explain(res)}", error=True)
                self.set_detail_head("", "ließ sich nicht laden", engine.explain(res), None, "󰀦", btn("󰑐 nochmal", lambda: self.open_detail(kind, ident)))
            elif kind in ("artist", "artist_songs"):
                self.fill_artist(ident, res, "songs" if kind == "artist_songs" else "")
            elif kind in self.COLL_KINDS:
                self.fill_coll(kind, ident, res)
            else:
                self.fill_tracks(kind, ident, *res)
        at, res = self.details.get((kind, ident), (0, None))
        age = time.time() - at
        art = kind in ("artist", "artist_songs")
        if res is not None and not again and (art or age < (1800 if self.nav_opening else 600 if kind == "album" else 0)):
            done(res)
            if not art or age < 600:
                return
            done = None                              # Künstler·in: alten Stand sofort zeigen, für das nächste Mal auffrischen
        self.load_detail(kind, ident, done)

    def load_detail(self, kind, ident, done=None):
        """Inhalt einer Sammlung holen und merken (self.details). Läuft dieselbe Anfrage schon, wird nur auf sie gewartet."""
        key = (kind, ident)
        wait = self.detail_wait.get(key)
        if wait is not None:
            wait.append(done)
            return
        self.detail_wait[key] = [done]
        m, off = self.p.music, self.p.offline
        fn = {"playlist": m.playlist, "album": m.album, "podcast": m.podcast, "artist": m.artist, "artist_songs": m.artist,
              "history": lambda _i: ("verlauf", m.history()), "subs": lambda _i: m.subscriptions(), "podlib": lambda _i: m.podcast_library(),
              "new": lambda _i: m.new_releases(), "m_album": lambda _i: self._merged("album"), "m_playlist": lambda _i: self._merged("playlist"),
              "m_artist": lambda _i: self._merged("artist"), "locallikes": lambda _i: ("lieblingssongs", engine.local_likes()),
              "offline": lambda _i: ("offline", [dict(t) for t in off.want_all()]),
              "local": lambda _i: (os.path.basename((self.p.locallib.root or "").rstrip("/")) or "lokale musik", list(self.p.locallib.tracks)),
              "shared": lambda i: (lambda r: (r[0] or "gemeinsame playlist", r[1]))(sharedlist.load(i))}[kind]

        def got(res):
            if not isinstance(res, Exception):
                self.details.pop(key, None)
                self.details[key] = (time.time(), res)
                while len(self.details) > 40:
                    self.details.pop(next(iter(self.details)))
            for f in self.detail_wait.pop(key, []):
                if f:
                    f(res)
        tui.background(fn, ident, done=got)

    def warm_artist(self, ident):
        """Maus auf einem Künstlernamen oder -bild: Seite schon holen, damit sie beim Klick da ist."""
        if ident and time.time() - self.details.get(("artist", ident), (0, None))[0] > 600:
            self.load_detail("artist", ident)

    def fill_coll(self, kind, ident, res):
        title, opens = self.COLL_KINDS[kind]
        self.detail_names[(kind, ident)] = title
        self.set_detail_head("", title, f"{len(res)}", res[0].get("thumb") if res else None, GLYPH[opens], round_=opens == "artist")
        if not res:
            self.detail_box.append(label("nichts da" + (". abonniere erst künstler·innen auf ihrer seite" if kind == "new" else ""), "empty", wrap=True))
            return
        g = grid(5, 18)
        self.detail_box.append(g)
        self.fill_grid(g, self.detail_box, res, lambda c: self._lib_card({**c, "kind": opens, "badge": ""}))

    def fill_tracks(self, kind, ident, title, tracks):
        """Kopf und Titelliste einer Playlist, eines Albums, Ordners …"""
        self.detail_names[(kind, ident)] = title
        self.detail_all = tracks
        off = self.p.offline
        n = sum(1 for t in tracks if off.has(t.get("videoId")))
        sub = " · ".join(x for x in (f"{len(tracks)} titel", span(sum(t["duration"] or 0 for t in tracks)), f"󰇚 {n} offline" if n and kind != "local" else "",
                                     f"code {ident}" if kind == "shared" else "") if x)
        thumb = next((p.get("thumb") for p in self.lib_items() if (p["kind"], p["id"]) == (kind, ident) and p.get("thumb")), None) or (tracks[0].get("thumb") if tracks else None)
        k = self.KINDS.get(kind, "")
        if kind == "album" and tracks:
            k += f" · {tracks[0]['artist']}"
        more = btn("⋮", None, tip="mehr")
        more.connect("clicked", lambda *_: self.detail_menu(more, kind, ident, title, thumb))
        play = lambda shuffle=False: self.detail_shuffle() if shuffle else self.p.play_tracks(self.detail_tracks[:self.LOCAL_QUEUE] if kind == "local" else self.detail_tracks)
        self.set_detail_head(k, title, sub, thumb, GLYPH.get(kind, "󰲸"), *([
            btn("󰐊 abspielen", play, "on"), btn("󰒝 zufällig", lambda: play(True)),
            btn("+", lambda: ([self.p.add(dict(t)) for t in self.detail_tracks[:self.LOCAL_QUEUE]], self.say(f"{len(self.detail_tracks[:self.LOCAL_QUEUE])} titel angehängt")), tip="alle anhängen"),
            btn("󰐹", lambda: (self.p.play_tracks([random.choice(self.detail_tracks)], src=("radio", title)), self.p.start_radio()), tip="radio aus dieser liste") if kind != "local" else None,
            self.offline_tool(tracks) if kind not in ("history", "local", "offline") else None] if tracks else []), more)
        self.d_bar.set_visible(bool(tracks))
        self.render_detail()

    def render_detail(self):
        """Liste mit Filter und Sortierung zeigen; abgespielt wird genau, was da steht."""
        if not self.detail_key or not self.detail_all:
            if self.detail_key and self.detail_key[0] in self.KINDS:
                tui.clear(self.detail_box)
                self.detail_box.append(label("leer" if self.detail_key[0] != "local" else f"keine musikdateien in {self.p.locallib.root}. den ordner änderst du in den einstellungen", "empty", wrap=True))
            return
        kind, ident = self.detail_key
        q, s = self.d_q.get_text().strip(), self.detail_sort
        self.d_sort.set_label(f"{TSORTS[s]} ▾")
        tr = list(self.detail_all)
        if q:
            tr = self.p.locallib.search(q) if kind == "local" else [t for t in tr if all(w in f"{t['title']} {t['artist']} {t.get('album') or ''}".lower() for w in q.lower().split())]
        if s == "rev":
            tr.reverse()
        elif s:
            tr.sort(key=lambda t: t.get(s) or 0 if s == "duration" else str(t.get(s) or "").lower())
        self.detail_tracks = tr
        editable, me = kind == "playlist" and ident in self.editable_ids, self.my_name()
        rm = editable or kind == "shared"
        tui.clear(self.detail_box)
        self.detail_box.append(track_head(acts=4 if rm else 3))

        def make(i, t):
            acts = [("+", "anhängen", lambda: (self.p.add(t), self.say(f"+ {t['title']}"))), ("»", "als nächstes", lambda: (self.p.add(t, next_=True), self.say(f"» {t['title']}")))]
            if kind == "shared":
                acts.append(("✕", f"entfernen (hinzugefügt von {t.get('by') or '?'})",
                             lambda: tui.background(sharedlist.remove, ident, t["videoId"], me, done=lambda _r: self.open_detail("shared", ident))))
            elif editable:
                acts.append(("✕", "aus der playlist entfernen", lambda: self.remove_from_playlist(ident, t, row) if t.get("setVideoId") else None))
            row = track_row(t, lambda: self.p.play_tracks(tr[i:i + self.LOCAL_QUEUE]) if kind == "local" else self.p.play_tracks(tr, start=i), acts, menus=self.songs)
            return row
        self.rows_chunked(self.detail_box, tr, make)
        if not tr:
            self.detail_box.append(label("nichts gefunden", "empty"))

    def detail_menu(self, anchor, kind, ident, title, thumb):
        pop = self.songs._popover(anchor)
        stack = Gtk.Stack(vhomogeneous=False)
        box, share = vbox(label(title, "kp-title", ellipsize=True), spacing=1), vbox(spacing=1)
        stack.add_named(box, "main")
        stack.add_named(share, "share")
        pop.set_child(stack)
        add = lambda *a, **k: self.songs._item(box, pop, *a, **k)
        if kind in ("playlist", "album", "podcast", "shared", "offline", "local", "locallikes"):
            self._pin_item(add, kind, ident, title)
        if kind in ("album", "playlist") and ident != "LM":
            self._mark_item(add, kind, ident, title, self.detail_all[0]["artist"] if kind == "album" and self.detail_all else "", thumb or "")
        url = self.detail_url(kind, ident)
        if url and ident != "LM":
            add("󰆏", "link kopieren", lambda: self.copy_text(url))
        if kind == "shared":
            add("󰆏", "code kopieren", lambda: (self.copy_text(ident), self.say(f"code {ident} kopiert")))
        if self.fr is not None and kind in ("album", "playlist", "shared") and ident != "LM":
            alb = {"browseId": ident if kind == "album" else "VL" + ident, "title": title, "artist": self.detail_all[0]["artist"] if kind == "album" and self.detail_all else "", "thumb": thumb}
            text = f"leg titel in unsere playlist „{title}“: code {ident}" if kind == "shared" else ""

            def to_all():
                if kind == "shared":
                    [self.fr.send_msg(f, text) for f in self.fr.friends]
                    self.say("code an alle freund·innen geschickt")
                elif self.fr.recommend_album(alb):
                    self.say("deine freund·innen sehen: empfohlen")

            def to_one(f):
                self.fr.send_msg(f, text) if kind == "shared" else self.fr.send_msg(f, "", alb=alb)
                self.say(f"an {f.get('name') or 'freund·in'} geschickt")
            add("󰡉", "an freund·in teilen", lambda: self.songs._show_share(stack, share, pop, to_all, to_one, f"„{title}“"), "›", close=False)
        if kind == "album":
            add("󰋽", "info", lambda: self.songs.info_popup(anchor, 0, 0, "album", ident, title, ""))
        if kind == "playlist" and ident in self.editable_ids:
            self.songs._rub(box)
            add("✎", "umbenennen", lambda: self.rename_playlist(anchor, ident, title))
            add("󰆴", "löschen", lambda: self.delete_playlist(anchor, ident, title), danger=True)
        if kind == "shared":
            self.songs._rub(box)
            add("󰗼", "verlassen (die anderen behalten sie)", lambda: (sharedlist.forget(ident), self.set_pin(kind, ident, title, False), self.lib_home(), self.render_lib()), danger=True)
        pop.popup()

    def offline_tool(self, tracks):
        """󰇚 für die ganze Liste; ist schon alles gemerkt, gibt der Knopf sie wieder frei."""
        off = self.p.offline
        shown = tracks[:off.PIN_MAX]
        b = btn("󰇚", None)
        full = lambda: all(off.is_pinned(t["videoId"]) for t in shown)

        def paint():
            cls(b, "on", on=full())
            b.set_tooltip_text("offline gespeichert, klick gibt sie wieder frei" if full() else f"{len(shown)} titel offline speichern")
        paint()

        def click(*_):
            if full():
                off.unpin([t["videoId"] for t in shown])
                self.say("offline: freigegeben")
            else:
                n = off.pin(shown)
                self.say(f"offline: {n} titel werden geladen …" if n else f"offline: voll, höchstens {off.PIN_MAX} titel")
            paint()
            self.update_offline()
        b.connect("clicked", click)
        return b

    # ---------- Künstlerseite ----------
    artist_sort = "plays"

    def fill_artist(self, ident, d, tab=""):
        name = d["name"]
        self.detail_names[("artist", ident)] = self.detail_names[("artist_songs", ident)] = name
        self.art_all = None
        sub = None
        if d.get("channelId") and self.account is not None:
            sub, state = btn("", None), {"on": d.get("subscribed")}
            paint = lambda: sub.set_label("󰄬 abonniert" if state["on"] else "󰐕 abonnieren")
            paint()

            def toggle(*_):
                want = not state["on"]
                sub.set_sensitive(False)

                def done(res):
                    sub.set_sensitive(True)
                    if isinstance(res, Exception):
                        self.say(f"abonnieren: {engine.explain(res)}", error=True)
                        return
                    state["on"] = d["subscribed"] = want
                    paint()
                    self.say(("abonniert: " if want else "abo beendet: ") + name)
                tui.background(self.p.music.subscribe, d["channelId"], want, done=done)
            sub.connect("clicked", toggle)
        more = btn("⋮", None, tip="mehr")

        def menu(*_):
            pop = self.songs._popover(more)
            box = vbox(label(name, "kp-title"), spacing=1)
            pop.set_child(box)
            add = lambda *a, **k: self.songs._item(box, pop, *a, **k)
            self._pin_item(add, "artist", ident, name)
            self._mark_item(add, "artist", ident, name, "", d.get("thumb") or "")
            add("󰆏", "link kopieren", lambda: self.copy_text(self.detail_url("artist", ident)))
            pop.popup()
        more.connect("clicked", menu)
        play = (lambda sh: self.play_artist(ident, shuffle=sh)) if d.get("all_songs") else (lambda sh: self.p.play_tracks(d["tracks"], shuffle=sh, src=("künstler", name)))
        self.set_detail_head("󰠃 künstler·in" + (f" · {d['subscribers']} abos" if d["subscribers"] else ""), name, "", d.get("thumb"), "󰠃",
                             btn("󰐊 abspielen", lambda: play(False), "on"), btn("󰒝 zufällig", lambda: play(True)),
                             btn("󰐹 radio", lambda: (setattr(self.p, "ctx_once", ("radio", name)), self.play_playlist_id(d["radio"], "radio")),
                                 tip="mix aus dieser und ähnlicher musik") if d.get("radio") else None,
                             sub, btn("↗", lambda: engine.open_url(self.detail_url("artist", ident)), tip="im browser öffnen"), more, round_=True)
        year = time.mktime((time.localtime().tm_year, 1, 1, 0, 0, 0, 0, 0, -1))

        def heard(res):
            if self.detail_key[1] == ident and not isinstance(res, Exception) and res[0]:
                self.d_sub.set_label(f"du: {res[0]}× gehört, platz {res[1]} in diesem jahr")
                self.d_sub.set_visible(True)
        tui.background(lambda: listened(self.p.journal.load(), name, year), done=heard)
        tabs = [("", "überblick")] + ([("songs", "alle titel")] if d.get("all_songs") else []) + \
            [(k, n) for k, n in (("albums", "alben"), ("singles", "singles"), ("videos", "videos"), ("related", "ähnliche")) if d.get(k)]
        tui.clear(self.detail_box)
        self.art_chips = chips(tabs, tab, lambda t: self.show_artist(ident, d, t))
        self.art_box = vbox(spacing=20)
        self.art_box.set_margin_top(20)
        self.detail_box.append(self.art_chips)
        self.detail_box.append(self.art_box)
        self.show_artist(ident, d, tab)
        if d.get("all_songs") and not any(t.get("plays") for t in d["tracks"]):     # Aufrufe kosten eine eigene Anfrage: nachreichen
            def plays(res):
                if isinstance(res, Exception):
                    return
                for t in d["tracks"]:
                    t["plays"] = res.get(t["videoId"], "")
                if self.detail_key[1] == ident:
                    for t, lb in self.art_right:
                        lb.set_label(self._right(t))
                        lb.set_visible(True)
            tui.background(self.p.music.play_counts, d["all_songs"], 1, done=plays)

    @staticmethod
    def _right(t, year=True):
        return "   ".join(x for x in ((t.get("plays") or "").replace(" Wiedergaben", ""), str(t.get("year") or "") if year else "") if x) or " "

    def show_artist(self, ident, d, tab):
        box, name = self.art_box, d["name"]
        tui.clear(box)
        self.art_chips.set(tab)
        opens = lambda k, c: card(c["title"], {"albums": "album · ", "singles": "single · "}.get(k, "") + c["sub"] if c["sub"] else "", c.get("thumb"),
                                  lambda: self.open_detail("artist" if k == "related" else "album", c["id"]), "󰠃" if k == "related" else "󰀥", round_=k == "related",
                                  warm=(lambda: self.warm_artist(c["id"])) if k == "related" else None,
                                  menu=None if k == "related" else lambda w, x, y: self.songs.album_menu(w, x, y, {"browseId": c["id"], "title": c["title"], "artist": name, "thumb": c.get("thumb")}))
        if tab in ("albums", "singles", "related"):
            g = grid(6)
            box.append(g)
            self.fill_grid(g, box, d[tab], lambda c: opens(tab, c))
            return
        if tab == "videos":
            box.append(self.artist_table(d["videos"], lambda i, t: self.p.play_tracks(d["videos"], start=i, src=("künstler", name)), year=False))
            return
        sort = lambda k: (setattr(self, "artist_sort", k), self.show_artist(ident, d, tab))
        acts = [btn(n, lambda k=k: sort(k), *(("on",) if self.artist_sort == k else ())) for k, n in (("plays", "aufrufe"), ("year", "chronologisch"))] if d.get("all_songs") else []
        if tab == "songs":
            if self.art_all is None:
                box.append(label("lädt …", "empty"))

                def done(res):
                    if self.detail_key[1] != ident:
                        return
                    if isinstance(res, Exception):
                        self.say(f"laden: {engine.explain(res)}", error=True)
                        return
                    self.art_all = res[1]
                    self.show_artist(ident, d, "songs")
                tui.background(self.p.music.artist_all, ident, done=done)
                return
            tr = sorted(self.art_all, key=lambda t: -int(t.get("year") or 0)) if self.artist_sort == "year" else self.art_all
            self.detail_tracks = tr
            box.append(Sec("alle titel", self.artist_table(tr, lambda i, t: self.p.play_tracks([dict(x) for x in tr], start=i, src=("künstler", name))), acts, f"{len(tr)}"))
            return
        tr = d["tracks"]
        self.detail_tracks = tr
        if tr:
            if self.artist_sort == "year":
                tr = sorted(tr, key=lambda t: -int(t.get("year") or 0))
            if d.get("all_songs"):
                acts.append(btn("alle ›", lambda: self.show_artist(ident, d, "songs"), "q"))
            box.append(Sec("top-titel", self.artist_table(tr, lambda i, t: self.play_artist(ident, t["videoId"]) if d.get("all_songs") else
                                                          self.p.play_tracks(tr, start=i, src=("künstler", name))), acts))
        rel = [("albums", c) for c in d.get("albums") or []] + [("singles", c) for c in d.get("singles") or []]
        if rel:
            box.append(Shelf("alben & singles", [lambda x=x: opens(*x) for x in rel]))
        if d.get("related"):
            box.append(Shelf("ähnliche", [lambda c=c: opens("related", c) for c in d["related"]]))

    def artist_table(self, tracks, play, year=True):
        """Titelliste einer Künstler·in: titel, album, aufrufe, jahr, dauer."""
        box = vbox(spacing=0)
        W = (40, 0.01, 26, 28, 0, 0)
        self.art_right = []
        box.append(track_head("aufrufe · jahr" if year else "aufrufe", 3, W))

        def make(i, t):
            row = track_row(t, lambda: play(i, t), [("+", "anhängen", lambda: self.p.add(t)), ("»", "als nächstes", lambda: self.p.add(t, next_=True))], menus=self.songs,
                            right=self._right(t, year), weights=W)
            self.art_right.append((t, row.right))
            return row
        self.rows_chunked(box, tracks, make)
        return box

    # ---------- Playlists ändern ----------
    def rename_playlist(self, anchor, pid, old):
        pop = self.songs._popover(anchor)
        box = vbox(spacing=4)
        pop.set_child(box)
        box.append(label("✎  umbenennen", "kp-head"))
        entry = tui.Entry("neuer name …")
        entry.set_text(old)
        box.append(entry)

        def go():
            name = entry.get_text().strip()
            if not name or name == old:
                pop.popdown()
                return
            pop.popdown()

            def done(res):
                if isinstance(res, Exception):
                    self.say(f"umbenennen: {engine.explain(res)}", error=True)
                    return
                self.say(f"umbenannt: {name}")
                self.detail_names[("playlist", pid)] = name
                if self.detail_key == ("playlist", pid):
                    self.open_detail("playlist", pid)
                self.load_library()
            tui.background(self.p.music.rename_playlist, pid, name, done=done)
        entry.connect("activate", lambda *_: go())
        pop.popup()
        entry.grab_focus()
        entry.select_region(0, -1)

    def delete_playlist(self, anchor, pid, title):
        pop = self.songs._popover(anchor)
        box = vbox(spacing=4)
        pop.set_child(box)
        box.append(label("󰆴  playlist löschen?", "kp-head"))
        t = label(f"„{title}“ wird bei youtube music gelöscht – das geht nicht rückgängig.", "kp-sub", wrap=True)
        t.set_max_width_chars(34)
        box.append(t)
        self.songs._item(box, pop, "󰆴", "ja, löschen", lambda: self._do_delete_playlist(pid, title), danger=True)
        self.songs._item(box, pop, "‹", "abbrechen", lambda: None)
        pop.popup()

    def _do_delete_playlist(self, pid, title):
        def done(res):
            if isinstance(res, Exception):
                self.say(f"löschen: {engine.explain(res)}", error=True)
                return
            self.say(f"„{title}“ gelöscht")
            if self.detail_key == ("playlist", pid):
                self.lib_home()
            self.load_library()
        tui.background(self.p.music.delete_playlist, pid, done=done)

    def remove_from_playlist(self, pid, t, row):
        def done(res):
            if isinstance(res, Exception):
                self.say(f"entfernen: {engine.explain(res)}", error=True)
                return
            self.say(f"entfernt: {t['title']}")
            if t in self.detail_tracks:
                self.detail_tracks.remove(t)
            if t in self.detail_all:
                self.detail_all.remove(t)
            if row.get_parent() is not None:
                row.get_parent().remove(row)
        tui.background(self.p.music.remove_from_playlist, pid, [t], done=done)

    # ---------- lokale Musik ----------
    def rescan_local(self, say_done=False):
        if not engine.setting("local"):
            self.render_lib()
            return

        def done(res):
            self.local_scanned = True
            if isinstance(res, Exception):
                self.say(f"lokale musik: {res}", error=True)
            elif say_done:
                self.say(f"lokale musik: {len(res)} titel in {self.p.locallib.root}")
            self.render_lib()
            if hasattr(self, "local_info"):
                self.update_local_info()
            if self.detail_key == ("local", "") and self.lib_stack.get_visible_child_name() == "detail":
                self.open_detail("local", "")
        self.p.scan_local(done)
        return False
