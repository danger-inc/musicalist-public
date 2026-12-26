# musicalist – Rahmen des Fensters ab 3.0 (Teil von MusicWindow, siehe ui.py): Seitenleiste links, Seite in der Mitte,
# Spalte rechts („läuft gerade“ mit fünf Ansichten), Spieler unten.
# Drei Breiten: ab COL_W mit Spalte und Spieler, darunter Mini-Spieler und die Spalte wird zur Seite „now“, unter TILE_W kleine Kachel.
import os
import time

from gi.repository import GLib, Gtk, Pango

import engine
import rows
import glass
import sources
import swipe
import tui
import usage
import verlauf
from engine import fmt
from parts import Bar, Pic, Sec, btn, cls, dialog, flow, grow, margins
from tui import label, hbox, vbox
from widgets import pixel_on, set_pixel, PIXEL_LISTENERS

NAV = [("start", "󰋜", "start"), ("discover", "󰒊", "entdecken"), ("lib", "󰋑", "bibliothek"), ("stats", "󰄨", "hörverhalten"),
       ("friends", "󰡉", "freund·innen"), ("jam", "󰀂", "marmelade")]
VIEWS = [("now", "󰝚", "titel"), ("queue", "󰲸", "danach"), ("lyrics", "󰍰", "text"), ("visuals", "󱑽", "visuals"), ("history", "󰋚", "verlauf")]
VIEW_IDS = tuple(v for v, _g, _n in VIEWS)
KIND_ICON = {"playlist": "󰲸", "shared": "󰡉", "album": "󰀥", "artist": "󰠃", "podcast": "󰦖", "offline": "󰇚", "local": "󰉋"}
PINS = [{"kind": "playlist", "id": "LM", "title": "lieblingssongs"}, {"kind": "offline", "id": "", "title": "offline"}]
COL_W, RAIL_W, TILE_W = 980, 1180, 560
SIDE_W = 344
PLAYER_NAMES = {"radio": "󰐹 radio zum titel", "autoplay": "󰑐 autoplay", "sleep": "󰒲 schlaf-timer", "mixer": "󰓃 klang", "volume": "󰕾 lautstärke",
                "tv": "󰔂 kino-modus", "pixel": "󱗼 raster / foto", "lyrics": "󰍰 text", "recommend": "󰡉 empfehlen", "web": "↗ im browser öffnen"}
PLAYER_DEFAULT = ["radio", "autoplay", "sleep", "mixer", "volume", "tv"]
KEYS = [("überall", [("/", "suchen"), ("t", "kino-modus"), ("leertaste", "play / pause"), ("n · p", "weiter / zurück"), ("← →", "5 s spulen"),
                     ("+ −", "lauter / leiser"), ("alt+1–6", "seite wechseln"), (",", "einstellungen"), ("?", "diese liste"), ("q", "schließen")]),
        ("titel", [("l", "gefällt mir"), ("d", "gefällt mir nicht"), ("a", "zu playlist"), ("rechtsklick", "alles zum titel"), ("e", "klang"),
                   ("s", "schlaf-timer")]),
        ("ansichten", [("h", "verlauf in der spalte"), ("k", "karaoke"), ("[ ]", "text früher / später"), ("v", "visuals: modus"),
                       ("f", "visuals: vollbild"), ("esc", "zurück")]),
        ("hörverhalten", [("w m j g", "woche, monat, jahr, gesamt"), ("bild ↑ ↓", "früher / später")]),
        ("auch wenn zu", [("super+alt+n / p", "weiter / zurück"), ("super+alt+leer", "play / pause")])]


def get_pins():
    p = engine.setting("pins")
    return [dict(x) for x in p] if isinstance(p, list) else [dict(x) for x in PINS]


def layout(width):
    """(Spalte rechts?, nur Symbole links?, kleine Kachel?) für eine Fensterbreite."""
    return width >= COL_W, width < RAIL_W, width < TILE_W


class ShellMixin:
    two, tile, view = False, False, "now"

    # ---------- Aufbau ----------
    def build_shell(self):
        """Fenster neu zusammensetzen: tui.TuiWindow liefert Stack, Statuszeile und Tasten, das Gerüst kommt von hier."""
        cls(self, "mus")
        old = self.topbar.get_child()
        self.glass_btn = next(w for w in self._children(old) if isinstance(w, glass.GlassToggle))
        self.glass_btn.unparent()
        self.glass_btn.set_margin_start(0)
        self.glass_btn.set_tooltip_text("glas ein/aus")
        self.header_extra.unparent()
        self.status.unparent()
        self.content.remove(self.stack)
        for w in (self.topbar, self.content, self.statusbar):
            self.root.remove(w)
        self.content.set_margin_start(0)
        self.content.set_margin_end(0)
        self.heads, self.navs, self.tab_cur = [], {}, None
        self.build_nav()
        self.build_side()
        self.build_player()
        self.swipe = swipe.SwipeBack(self.stack, self.nav_can_back, self.nav_go_back, blocked=lambda w: isinstance(w, tui.Meter),
                                     where=self.nav_where, target=self.nav_target, goto=self.nav_goto,
                                     ready=lambda: time.monotonic() > self._scroll_hold)
        self.swipe.widget.set_hexpand(True)
        self.side_slot = Gtk.Box()
        self.now_slot = Gtk.Box()
        self.now_slot.append(self.side)
        self.stack.add_named(self.now_slot, "now")
        self.body = hbox(self.nav, self.swipe.widget, self.side_slot, spacing=0, vexpand=True)
        self.status.set_hexpand(False)
        self.status.set_ellipsize(Pango.EllipsizeMode.NONE)
        self.status.set_wrap(True)
        self.status.set_focusable(False)
        self.status.set_max_width_chars(90)
        self.toast = cls(Gtk.Box(halign=Gtk.Align.CENTER, valign=Gtk.Align.END, margin_bottom=14, visible=False), "toast")
        self.toast.append(self.status)
        self.status.connect("notify::label", self._toast)
        over = Gtk.Overlay(child=self.body, vexpand=True)
        over.add_overlay(self.toast)
        self.root.append(over)
        self.statusbar = vbox(self.player_bar, self.mini, spacing=0)          # Anker für Menüs ohne sichtbaren Knopf
        self.root.append(self.statusbar)

    def _toast(self, *_):
        self.toast.set_visible(bool(self.status.get_label()) and not getattr(self, "tv_on", False))
        cls(self.toast, "err", on=self.status.has_css_class("err"))

    # ---------- Seitenleiste ----------
    def _nav_btn(self, key, glyph, name, k, fn, *classes):
        b = cls(Gtk.Button(focus_on_click=False, tooltip_text=name), "n", *classes)
        b.k = label(k, "k")
        b.name = label(name, hexpand=True, ellipsize=True)
        b.ico = label(glyph)
        b.ico.set_width_chars(1)
        b.set_child(hbox(b.ico, b.name, b.k, spacing=11))
        b.connect("clicked", lambda *_: fn())
        b.update_property([Gtk.AccessibleProperty.LABEL], [name])
        self.navs[key] = b
        return b

    def build_nav(self):
        self.brand_lbl = label("󰝚 musicalist", "brandl")
        self.brand_lbl.set_margin_start(11)
        self.brand_lbl.set_size_request(-1, 44)
        self.brand = Gtk.WindowHandle(child=self.brand_lbl)
        find = self._nav_btn("search", "󰍉", "suchen", "/", self.open_search, "find")
        find.set_margin_bottom(12)
        rows = [self._nav_btn(t, g, n, f"alt {i + 1}", lambda t=t: self.go(t)) for i, (t, g, n) in enumerate(NAV)]
        add = btn("+", None, "q", tip="playlist anheften")
        add.connect("clicked", lambda *_: self.pin_menu(add))
        self.pin_head = margins(hbox(label("angeheftet", "m", "sm", hexpand=True), add), 16, 4, 2, 11)
        self.pin_box = vbox(spacing=2)
        space = Gtk.WindowHandle(vexpand=True, child=Gtk.Box())
        prof = self._nav_btn("me", "󰀄", "mein profil", "", lambda: self.open_profile())
        sett = self._nav_btn("settings", "󰒓", "einstellungen", ",", lambda: self.show_tab("settings"))
        pins = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True, child=self.pin_box)
        self.nav = cls(vbox(self.brand, find, *rows, self.pin_head, pins, space, prof, sett, spacing=2), "nav")
        self.nav.set_hexpand(False)
        if self.fr is None:
            prof.set_visible(False)
        self.fill_pins()

    def fill_pins(self):
        tui.clear(self.pin_box)
        for k in [k for k in self.navs if isinstance(k, tuple)]:
            self.navs.pop(k)
        for p in get_pins():
            key = (p["kind"], p["id"])
            g = "󰋑" if key == ("playlist", "LM") else KIND_ICON.get(p["kind"], "󰲸")
            b = self._nav_btn(key, g, p["title"], "", lambda p=p: self.open_pin(p), "pin")
            rc = Gtk.GestureClick(button=3)
            rc.connect("pressed", lambda _g, _n, x, y, b=b, p=p: self.pin_edit(b, x, y, p))
            b.add_controller(rc)
            self.pin_box.append(b)
        self.mark_nav()

    def open_pin(self, p):
        self.open_detail("locallikes" if p["id"] == "LM" and self.account is None else p["kind"], "" if p["id"] == "LM" and self.account is None else p["id"])

    def pinned(self, kind, ident):
        return any((p["kind"], p["id"]) == (kind, ident) for p in get_pins())

    def set_pin(self, kind, ident, title, on):
        pins = [p for p in get_pins() if (p["kind"], p["id"]) != (kind, ident)]
        engine.set_setting("pins", pins + [{"kind": kind, "id": ident, "title": title}] if on else pins)
        self.fill_pins()

    def pin_edit(self, b, x, y, p):
        pop = self.songs._popover(b, x, y)
        box = vbox(spacing=1)
        pop.set_child(box)
        it = lambda *a, **k: self.songs._item(box, pop, *a, **k)

        def move(d):
            pins = get_pins()
            i = next(i for i, q in enumerate(pins) if (q["kind"], q["id"]) == (p["kind"], p["id"]))
            pins.insert(max(0, i + d), pins.pop(i))
            engine.set_setting("pins", pins)
            self.fill_pins()
        it("󰏌", "öffnen", lambda: self.open_pin(p))
        it("↑", "nach oben", lambda: move(-1))
        it("↓", "nach unten", lambda: move(1))
        it("󰐄", "lösen", lambda: self.set_pin(p["kind"], p["id"], p["title"], False), danger=True)
        pop.popup()

    def pin_menu(self, anchor):
        """„+“ neben „angeheftet“: Playlists, gemeinsame Listen und offline an- und abwählen."""
        import sharedlist
        pop = self.songs._popover(anchor)
        box = vbox(label("anheften", "kp-head"), spacing=1)
        lst = vbox(spacing=1)
        q = tui.Entry("suchen …")
        cand = [("playlist", "LM", "lieblingssongs")] + [("playlist", p["id"], p["title"]) for p in getattr(self, "lib_playlists", []) if p["id"] != "LM"] + \
               [("shared", s["code"], s["name"]) for s in sharedlist.mine()] + \
               [(k, x["id"], x["title"]) for k in ("playlist", "album", "artist") for x in engine.sammlung(k)] + [("offline", "", "offline")]

        def fill(*_):
            tui.clear(lst)
            s = q.get_text().strip().lower()
            for kind, ident, title in dict.fromkeys(cand):
                if s in title.lower():
                    on = self.pinned(kind, ident)
                    b = self.songs._item(lst, pop, "󰄬" if on else KIND_ICON[kind], title, None, "angeheftet" if on else "", close=False)
                    b.connect("clicked", lambda *_, a=(kind, ident, title, not on): GLib.idle_add(lambda: (self.set_pin(*a), fill(), False)[-1]))
        q.connect("changed", fill)
        fill()
        box.append(q)
        box.append(Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True, max_content_height=420, child=lst))
        pop.set_child(box)
        pop.popup()

    def go(self, tid):
        """Klick in der Leiste: immer die oberste Ebene der Seite."""
        if tid == "lib":
            return self.lib_home()
        if tid == "friends" and getattr(self, "_fr_view", None):
            self._fr_goto(None)
        self.show_tab(tid)

    def open_search(self):
        if self.current_tab() == "search":
            self.query.set_text("")
        self.show_tab("search")
        self.query.grab_focus()

    def mark_nav(self):
        cur = self.current_tab()
        if cur == "lib" and self.nav_loc()[0] == "detail" and self.detail_key in self.navs:
            cur = self.detail_key
        elif cur == "friends" and (getattr(self, "_fr_view", None) or ("",))[0] == "me":
            cur = "me"
        for k, b in self.navs.items():
            cls(b, "on", on=k == cur)

    def update_badges(self):
        """Angaben rechts in der Leiste: neue Nachrichten, laufende Marmelade, Konto, Update."""
        ac, j = getattr(self.p, "account", None), self.p.jam
        n = (self.fr.unread_total() + len(self.fr.requests)) if self.fr is not None else 0
        live = j is not None and (j.hosting or j.joined is not None)
        for key, text in (("friends", f"{n} neu" if n else "alt 5"), ("jam", "läuft" if live else "einladung" if j is not None and j.offers else "alt 6"),
                          ("me", "● an" if ac is not None and ac.on else "○"), ("settings", "󰚰 neu" if getattr(self, "update_btn", None) and self.update_btn.has_css_class("news") else ",")):
            if self.navs[key].k.get_label() != text:
                self.navs[key].k.set_label(text)
        return True

    # ---------- Kopf jeder Seite ----------
    def page_head(self, title, *acts, sub=""):
        """Große Überschrift mit Knöpfen; ohne Spalte dazu „läuft gerade“ und ✕."""
        now = btn("󰝚", lambda: self.show_tab("now"), "q", tip="läuft gerade")
        more = btn("⋮", None, "q", tip="alle seiten")
        more.connect("clicked", lambda *_: self.pages_menu(more))
        narrow = hbox(now, more, btn("✕", self.close, "q", tip="schließen"), spacing=2, visible=not self.two)
        more.set_visible(self.tile)
        narrow.more = more
        self.heads.append(narrow)
        # ein Knopf bleibt, wie er ist; mehrere brechen in schmalen Fenstern um
        acts = [a for a in acts if a is not None]
        t, st = label(title, "h1"), label(sub, "m", ellipsize=True)
        f = flow(8, hbox(t, st, spacing=8), flow(8, *acts) if len(acts) > 1 else acts[0] if acts else None, ends=True)
        f.set_hexpand(True)
        h = hbox(f, narrow, spacing=8)
        narrow.set_valign(Gtk.Align.START)
        h.title, h.sub = t, st
        h.set_size_request(-1, 44)
        for a in acts:
            if a is not None:
                a.set_valign(Gtk.Align.CENTER)
        return h

    def page_box(self, *kids, spacing=20):
        return margins(vbox(*kids, spacing=spacing), 14, 26, 22)

    def pages_menu(self, anchor):
        pop = self.songs._popover(anchor)
        box = vbox(spacing=1)
        pop.set_child(box)
        self.songs._item(box, pop, "󰍉", "suchen", self.open_search, "/")
        for t, g, n in NAV + [v for v in VIEWS if v[0] in ("visuals", "history")]:
            self.songs._item(box, pop, g, n, lambda t=t: self.go(t))
        self.songs._item(box, pop, "󰀄", "mein profil", lambda: self.open_profile())
        self.songs._item(box, pop, "󰒓", "einstellungen", lambda: self.show_tab("settings"), ",")
        self.songs._rub(box)
        self.songs._item(box, pop, "✕", "schließen", self.close, "q")
        pop.popup()

    # ---------- Spalte rechts ----------
    def build_side(self):
        self.view_btns = {}
        tabs = hbox(spacing=2)
        for v, g, n in VIEWS:
            b = self.view_btns[v] = btn(g, lambda v=v: self.show_tab(v), "q", tip=n)
            b.glyph, b.long = g, n
            tabs.append(b)
        tabs.append(grow())
        self.tile_btns = [btn("󰍉", self.open_search, "q", tip="suchen"), btn("󰋜", lambda: self.go("start"), "q", tip="start")]
        more = btn("⋮", None, "q", tip="alle seiten")
        more.connect("clicked", lambda *_: self.pages_menu(more))
        self.tile_btns.append(more)
        self.close_btn = btn("✕", self.close, "q", tip="schließen")
        for w in (*self.tile_btns, self.glass_btn, self.close_btn):
            tabs.append(w)
        tabs.set_size_request(-1, 44)
        self.side_tabs = Gtk.WindowHandle(child=tabs)
        self.views = Gtk.Stack(vexpand=True, hexpand=True, hhomogeneous=False, vhomogeneous=False)
        self.side = vbox(self.side_tabs, self.views, spacing=10, hexpand=True)
        cls(self.side, "sidebox")

    def add_view(self, vid, widget, scroll=True):
        if scroll:
            widget = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=widget, vexpand=True)
        self.views.add_named(widget, vid)

    def show_view(self, v):
        if v == "history" and not engine.setting("history"):
            self.say("hörverlauf ist aus – einschalten unter einstellungen (,) → verlauf & daten")
            return
        self.view = v
        self.views.set_visible_child_name(v)
        for k, b in self.view_btns.items():
            on = k == v
            b.set_label(f"{b.glyph} {b.long}" if on and not self.tile else b.glyph)
            cls(b, "on", on=on)
            cls(b, "q", on=not on)
        if not self.two:
            self.stack.set_visible_child_name("now")
        elif self.current_tab() == "settings":          # dort gibt es keine Spalte
            self.stack.set_visible_child_name("start")
        self.tab_changed(self.current_tab())
        self.view_opened()

    def view_shown(self, v):
        """Ist diese Ansicht gerade zu sehen (Spalte oder eigene Seite)?"""
        if getattr(self, "tv_on", False) or self.view != v:
            return False
        return self.side_slot.get_visible() if self.two else self.stack.get_visible_child_name() == "now"

    def view_opened(self):
        if self.view_shown("lyrics"):
            self.load_lyrics()
            GLib.timeout_add(60, lambda: self.sync_lyrics(jump=True) and False)
        elif self.view_shown("visuals"):
            self.visuals.update_track()
        elif self.view_shown("history"):
            self.drawer.fill()
        elif self.view_shown("queue"):
            self.update_queue()
        self.sync_cava()
        self.update_pos()

    # ---------- Ansicht „titel“ ----------
    def build_now(self):
        self.cover = Pic(312)
        self.cover.set_halign(Gtk.Align.CENTER)
        self.attach_pixel_menu(self.cover)
        self.title = label("", "np-title", wrap=True)
        self.title.set_lines(2)
        self.title.set_ellipsize(Pango.EllipsizeMode.END)
        self.artist = cls(Gtk.Button(focus_on_click=False, halign=Gtk.Align.START, tooltip_text="künstlerseite öffnen"), "link2")
        self.artist.set_child(label("", "np-artist", ellipsize=True))
        self.artist.connect("clicked", lambda *_: self.open_artist(self.p.current))
        rows.warm_on(self.artist, lambda: self.warm_artist((self.p.current or {}).get("artistId")))
        self.album = label("", "m", ellipsize=True)
        self.info = label("", "m", "sm", ellipsize=True)
        cur = lambda: self.p.current
        P = self.p
        self.like_btn = btn("󰋕", lambda: P.like(), tip="gefällt mir (l)")
        self.dislike_btn = btn("󰔒", lambda: P.dislike(), tip="gefällt mir nicht – kommt nicht mehr im radio (d)")
        self.pl_btn = btn("󰐒", None, tip="zu playlist (a)")
        self.pl_btn.connect("clicked", lambda *_: self.songs.picker(self.pl_btn, [cur()]))
        self.radio_btn = btn("󰐹", self.now_radio, tip="radio: ähnliche titel als warteschlange")
        art = btn("󰠃", lambda: self.open_artist(cur()), tip="künstlerseite")
        alb = btn("󰀥", self.now_album, tip="album öffnen")
        self.rec_btn = btn("󰡉", self.now_recommend, tip="an alle freund·innen empfehlen")
        self.pixel_btn = btn("󱗼", lambda: set_pixel(not pixel_on()), tip="raster / foto – rechtsklick: einstellen")
        self.attach_pixel_menu(self.pixel_btn)
        PIXEL_LISTENERS.append(self.sync_pixel_btn)
        self.web_btn = btn("↗", self.open_web, tip="in youtube music öffnen")
        menu = btn("⋮", None, tip="alles zum titel")
        menu.connect("clicked", lambda *_: self.now_menu(menu))
        self.now_acts = [self.like_btn, self.dislike_btn, self.pl_btn, self.radio_btn, art, alb, self.rec_btn, self.pixel_btn, self.web_btn, menu]
        g = Gtk.Grid(column_spacing=6, row_spacing=6, column_homogeneous=True)
        for i, b in enumerate(self.now_acts):
            b.set_hexpand(True)
            g.attach(b, i % 5, i // 5, 1, 1)
        self.act_grid = g
        text = vbox(self.title, self.artist, self.album, self.info, spacing=3)
        rc = Gtk.GestureClick(button=3)
        rc.connect("pressed", lambda _g, _n, x, y: cur() and self.songs.menu(text, x, y, cur()))
        text.add_controller(rc)
        # kleine Kachel: Zeit und Knöpfe direkt unter dem Titel
        self.t_pos, self.t_dur = label("0:00", "m"), label("0:00", "m")
        self.t_seek = Bar(1000, self.on_seek, scroll="h", focus_line=False)
        self.t_like = btn("󰋕", lambda: P.like(), tip="gefällt mir (l)")
        self.t_play = btn("󰐊", P.toggle, "on", tip="play/pause (leertaste)")
        t_pl = btn("󰐒", None, tip="zu playlist (a)")
        t_pl.connect("clicked", lambda *_: self.songs.picker(t_pl, [cur()]))
        self.t_prev, self.t_next = btn("󰒮", P.prev, tip="zurück (p)"), btn("󰒭", lambda: P.next(), tip="weiter (n)")
        row = hbox(self.t_like, self.t_prev, self.t_play, self.t_next, t_pl, spacing=7, homogeneous=True)
        for b in self._children(row):
            b.set_size_request(-1, 46)
        self.tile_ctl = vbox(hbox(self.t_pos, self.t_seek, self.t_dur, spacing=10), row, spacing=16, visible=False)
        self.upnext = vbox(spacing=0)
        self.upnext_n = 2
        self.upnext_panel = Sec("danach", self.upnext, [btn("alle 󰲸", lambda: self.show_tab("queue"), "q", tip="ganze warteschlange")])
        self.src_list = sources.SourceList(self.srcs, limit=4)
        self.src_panel = Sec("andere quellen", self.src_list, note="󰓃")
        self.src_panel.set_visible(bool(self.srcs.items))
        self.src_list.on_change = lambda items: self.src_panel.set_visible(bool(items) and not self.tile)
        self.now_page = vbox(self.cover, text, self.tile_ctl, g, self.upnext_panel, self.src_panel, spacing=14)
        self.now_page.set_margin_bottom(16)
        self.add_view("now", self.now_page)
        self.sync_pixel_btn()

    def sync_pixel_btn(self):
        for b in [self.pixel_btn] + ([self.extra["pixel"]] if hasattr(self, "extra") else []):
            cls(b, "on", on=pixel_on() and b is self.pixel_btn and False)
            b.set_label("󱗼" if pixel_on() else "󰋩")

    def now_radio(self):
        self.p.start_radio()
        self.say("radio startet …")

    def now_album(self):
        t = self.p.current
        if t and t.get("podcastId"):
            self.open_detail("podcast", t["podcastId"])
        elif t and t.get("albumId"):
            self.open_detail("album", t["albumId"])
        else:
            self.say("zu diesem titel ist kein album bekannt")

    def now_recommend(self):
        if self.p.current and self.fr is not None and self.fr.recommend(self.p.current):
            self.say("deine freund·innen sehen: empfohlen")

    def now_menu(self, anchor):
        if self.p.current:
            self.songs.menu(anchor, 0, anchor.get_height(), self.p.current)

    # ---------- Spieler unten ----------
    def build_player(self):
        P = self.p
        self.pl_pic = Pic(54)
        self.pl_title, self.pl_artist = label("", "h", ellipsize=True), label("", "m", ellipsize=True)
        face = cls(Gtk.Button(focus_on_click=False, hexpand=True, tooltip_text="läuft gerade"), "plain")
        face.set_child(hbox(self.pl_pic, vbox(self.pl_title, self.pl_artist, spacing=1, valign=Gtk.Align.CENTER, hexpand=True), spacing=10))
        face.connect("clicked", lambda *_: self.show_tab("now"))
        self._face_menu(face)
        self.pl_like = btn("󰋕", lambda: P.like(), "q", tip="gefällt mir (l)")
        self.pl_add = btn("󰐒", None, "q", tip="zu playlist (a)")
        self.pl_add.connect("clicked", lambda *_: self.songs.picker(self.pl_add, [P.current]))
        more = btn("⋮", None, "q", tip="titel-menü")
        more.connect("clicked", lambda *_: self.now_menu(more))
        left = hbox(face, self.pl_like, self.pl_add, more, spacing=4, hexpand=False)
        left.set_size_request(310, -1)
        self.shuffle_btn = btn("󰒝", P.shuffle_queue, "q", tip="warteschlange mischen")
        self.prev_btn = btn("󰒮", P.prev, "big", tip="zurück (p)")
        self.play_btn = btn("󰐊", P.toggle, "big", "pp", "on", tip="play/pause (leertaste)")
        self.next_btn = btn("󰒭", lambda: P.next(), "big", tip="weiter (n)")
        self.repeat_btn = btn("󰑗", P.cycle_repeat, "q", tip="wiederholen: aus / alle / eins")
        self.pos_lbl, self.dur_lbl = label("0:00", "m", "sm", xalign=1), label("0:00", "m", "sm")
        for w in (self.pos_lbl, self.dur_lbl):
            w.set_width_chars(5)
        self.seek = Bar(1000, self.on_seek, scroll="h")
        self.mid = vbox(hbox(self.shuffle_btn, self.prev_btn, self.play_btn, self.next_btn, self.repeat_btn, spacing=6, halign=Gtk.Align.CENTER),
                        hbox(self.pos_lbl, self.seek, self.dur_lbl, spacing=10), spacing=3, valign=Gtk.Align.CENTER)
        self.sleep_btn = btn("󰒲", self.sleep_menu, "q", tip="schlaf-timer (s)")
        self.sound_btn = btn("󰓃", self.sound_menu, "q", tip="klang: equalizer und überblenden (e)")
        self.auto_btn = btn("󰑐", lambda: self.set_autoplay(not P.autoplay), "q", tip="autoplay: am ende ähnliche titel weiterspielen")
        self.vol = Bar(100, P.set_volume, focus_line=False)
        self.vol.set_size_request(84, -1)
        self.vol.set_hexpand(False)
        self.vol_btn = btn("󰕾", self.toggle_mute, "q", tip="stumm")
        px = btn("󱗼", lambda: set_pixel(not pixel_on()), "q", tip="raster / foto – rechtsklick: einstellen")
        self.attach_pixel_menu(px)
        self.extra = {"radio": btn("󰐹", self.now_radio, "q", tip="radio zum titel"), "autoplay": self.auto_btn, "sleep": self.sleep_btn, "mixer": self.sound_btn,
                      "volume": hbox(self.vol_btn, self.vol, spacing=2), "tv": btn("󰔂 t", lambda: self.tv_mode(True), tip="kino-modus (t)"), "pixel": px,
                      "lyrics": btn("󰍰", lambda: self.show_tab("lyrics"), "q", tip="text"), "recommend": btn("󰡉", self.now_recommend, "q", tip="empfehlen"),
                      "web": btn("↗", self.open_web, "q", tip="im browser öffnen")}
        self.right = hbox(spacing=5, halign=Gtk.Align.END, valign=Gtk.Align.CENTER)
        slot = hbox(grow(), self.right, spacing=0)
        slot.set_size_request(352, -1)
        bar = Gtk.CenterBox(start_widget=left, center_widget=self.mid, end_widget=slot)
        self.player_bar = cls(margins(bar, 0, 18), "bar")
        bar.set_size_request(-1, 86)
        self.player_bar = cls(Gtk.Box(), "play")
        bar.set_hexpand(True)
        self.player_bar.append(bar)
        self.apply_player_bar()
        # Mini-Spieler für schmale Fenster
        self.mini_pic = Pic(44)
        self.mini_title, self.mini_artist = label("", "h", ellipsize=True), label("", "m", "sm", ellipsize=True)
        mf = cls(Gtk.Button(focus_on_click=False, hexpand=True, tooltip_text="läuft gerade"), "plain")
        mf.set_child(hbox(self.mini_pic, vbox(self.mini_title, self.mini_artist, spacing=0, valign=Gtk.Align.CENTER, hexpand=True), spacing=10))
        mf.connect("clicked", lambda *_: self.show_tab("now"))
        self._face_menu(mf)
        self.mini_like = btn("󰋕", lambda: P.like(), "q", tip="gefällt mir (l)")
        self.mini_btns = [btn("󰒮", P.prev, tip="zurück (p)"), btn("󰐊", P.toggle, "on", tip="play/pause (leertaste)"), btn("󰒭", lambda: P.next(), tip="weiter (n)")]
        self.mini_seek = Bar(1000, self.on_seek, thick=4, scroll="h", focus_line=False)
        self.mini_seek.set_content_height(8)
        self.mini = cls(vbox(self.mini_seek, margins(hbox(mf, self.mini_like, *self.mini_btns, spacing=7), 5, 14, 9), spacing=0), "play")

    def _face_menu(self, w):
        rc = Gtk.GestureClick(button=3)
        rc.connect("pressed", lambda _g, _n, x, y: self.p.current and self.songs.menu(w, x, y, self.p.current))
        w.add_controller(rc)

    def apply_player_bar(self):
        for w in list(self._children(self.right)):
            self.right.remove(w)
        cur = engine.setting("player_bar")
        for k in cur if isinstance(cur, list) else PLAYER_DEFAULT:
            if k in self.extra:
                self.right.append(self.extra[k])

    def toggle_mute(self):
        v = self.p.volume
        if v:
            self._vol_was = v
        self.p.set_volume(0 if v else getattr(self, "_vol_was", 60))

    def endfx_area(self, sw):
        """Scroll-Ende (glass.EndFx): der Verlauf steigt am Rand der ganzen Spalte auf, nicht mitten im Fenster an der inneren Liste."""
        if self.swipe.st is not None:                    # beim Wischen nicht
            return None
        a = sw.get_vadjustment()
        for pane in (self.swipe.widget, self.side_slot, self.nav):
            if sw.is_ancestor(pane):
                return pane if pane is not self.nav or a.get_upper() > a.get_page_size() + 1 else None
        return sw

    # ---------- Seiten wechseln ----------
    def current_tab(self):
        t = self.stack.get_visible_child_name()
        return self.view if t == "now" else t

    def show_tab(self, tid):
        usage.page(tid)
        if getattr(self, "tv_on", False):
            self.tv_mode(False)
        if tid == "me":
            return self.open_profile()
        if tid in VIEW_IDS:
            return self.show_view(tid)
        if self.stack.get_child_by_name(tid) is None:
            return
        self.stack.set_visible_child_name(tid)
        self.tab_changed(tid)
        if tid == "lib" and getattr(self, "library_stale", False) and self.account:
            self.library_stale = False
            self.load_library()

    def tab_changed(self, tab):
        self.sync_side()
        self.sync_cava()
        self.update_pos()
        self.nav_note()
        self.mark_nav()
        if tab == self.tab_cur:
            return
        self.tab_cur = tab
        if tab == "stats":
            self.an_shown()
        elif tab == "start":
            self.start_shown()
        elif tab == "discover":
            self.discover_shown()
        elif tab == "friends":
            self.friends_shown()
        elif tab == "jam":
            self.update_jam()
        elif tab == "settings":
            self.devices_to(None)
        elif tab == "search":
            GLib.idle_add(lambda: self.query.grab_focus() and False)
            if self.account is not None:          # Playlist-Index für die Suche (höchstens alle 6 h neu)
                import myplaylists
                tui.background(lambda: myplaylists.refresh(self.p.music))

    def close_settings(self):
        """✕ in den Einstellungen: zurück zur Seite davor."""
        self.nav_go_back()

    # ---------- Größe ----------
    def page_w(self):
        """Breite, die eine Seite in der Mitte für ihren Inhalt hat."""
        full = self.get_width() or 1440
        nav = 0 if self.tile else 58 if self.has_css_class("rail") else 226
        return max(280, full - nav - (SIDE_W if self.side_slot.get_visible() else 0) - 52)

    def on_resize(self, width, height):
        two, rail, tile = layout(width)
        moved = two != self.two
        self.tile, self.two = tile, two
        cls(self, "rail", on=rail)
        cls(self, "tile", on=tile)
        if moved:
            (self.now_slot if two else self.side_slot).remove(self.side)
            (self.side_slot if two else self.now_slot).append(self.side)
            if two and self.stack.get_visible_child_name() == "now":
                self.stack.set_visible_child_name("start")
            self.nav_back = [x for x in self.nav_back if x[1] not in VIEW_IDS]
        cls(self.side, "side", on=two)
        for m in ("start", "end"):
            getattr(self.side, f"set_margin_{m}")(0 if two else 18)
        self.side.set_margin_top(0 if two else 10)
        self.side.set_size_request(SIDE_W if two else -1, -1)
        for w in (self.pin_head, self.pin_box, self.brand):
            w.set_visible(not rail)
        self.navs["me"].set_visible(not rail and self.fr is not None)
        for b in self.navs.values():
            b.name.set_visible(not rail)
            b.k.set_visible(not rail)
            b.get_child().set_halign(Gtk.Align.CENTER if rail else Gtk.Align.FILL)
        self.nav.set_size_request(58 if rail else 226, -1)
        self.d_close.set_visible(not two)
        for h in self.heads:
            h.set_visible(not two)
            h.more.set_visible(tile)
        for b in self.tile_btns:
            b.set_visible(tile)
        for w in (self.glass_btn, self.close_btn, self.view_btns["visuals"], self.view_btns["history"]):
            w.set_visible(not tile)
        for w in (self.act_grid, self.upnext_panel):
            w.set_visible(not tile)
        self.src_panel.set_visible(not tile and bool(self.srcs.items))
        self.tile_ctl.set_visible(tile)
        inner = (SIDE_W - 33) if two else width - 36 - (0 if tile else 58)
        self.cover.resize(int(max(90, min(inner, height * (0.5 if tile else 0.42), 420))))
        n = 2 if height < 1000 else 3 if height < 1250 else 5
        if n != self.upnext_n:
            self.upnext_n = n
            self.update_queue()
        self.mid.set_size_request(max(220, min(560, width - 310 - 352 - 80)), -1)
        for k, b in self.view_btns.items():
            if k == self.view:
                b.set_label(b.glyph if tile else f"{b.glyph} {b.long}")
        if tile and not getattr(self, "_tile_was", False) and self.tab_cur in (None, "start"):
            self.show_view("now")                  # kleine Kachel beginnt mit dem laufenden Titel
        self._tile_was = tile
        if moved:
            self.tab_changed(self.current_tab())
            self.view_opened()
        self.sync_side()
        self.fit_pages()
        if self.tv_on:
            self.tv.resize(width, height)
        if self.view_shown("lyrics"):
            self.center_lyric(jump=True)

    def fit_pages(self):
        """Seiten, die ihre Spaltenzahl selbst rechnen, nach einer neuen Breite."""
        w = self.page_w()
        if w != getattr(self, "_fit_w", None):
            self._fit_w = w
            self.st_fit(w)
            self.fit_settings()
            if self.an_res is not None and self.current_tab() == "stats":
                self._an_rerender()
            else:
                self.an_dirty = True

    def sync_side(self):
        """Was ist zu sehen (Seite, Breite, Vollbild, Kino)?"""
        tv, full = getattr(self, "tv_on", False), self.focus_mode
        self._toast()
        tab = self.stack.get_visible_child_name()
        self.nav.set_visible(not tv and not full and not self.tile)
        self.side_slot.set_visible(self.two and not tv and (full or tab != "settings"))
        self.side_slot.set_hexpand(full)
        self.swipe.widget.set_visible(tv or not (full and self.two))
        self.side_tabs.set_visible(not full)
        self.player_bar.set_visible(self.two and not tv and not full)
        self.mini.set_visible(not self.two and not tv and not full and not (self.tile and tab == "now") and self.p.current is not None)

    def toggle_focus(self, on=None):
        """Vollbild nur mit der Visualisierung (f, Esc zurück)."""
        on = (not self.focus_mode) if on is None else on
        if on == self.focus_mode:
            return
        if on:
            self.show_view("visuals")
        self.focus_mode = on
        cls(self, "vfull", on=on)
        cls(self.side, "side", on=self.two and not on)
        self.side.set_margin_bottom(0)
        self.visuals.set_full(on)
        (self.fullscreen if on else self.unfullscreen)()
        self.sync_side()

    # ---------- Anzeige des laufenden Titels ----------
    SRC_NAMES = {"radio": "radio", "autoplay": "autoplay", "jam": "marmelade", "suche": "suche", "playlist": "playlist", "album": "album", "verlauf": "verlauf"}

    def update_track(self):
        t, p = self.p.current, self.p
        rows.mark_playing(t["videoId"] if t else "")
        thumb = t["thumb"] if t else None
        for pic in (self.cover, self.pl_pic, self.mini_pic):
            pic.show(thumb)
        title, artist = (t["title"], t["artist"]) if t else ("nichts läuft", "")
        for w in (self.title, self.pl_title, self.mini_title):
            w.set_label(title)
        for w in (self.artist.get_child(), self.pl_artist, self.mini_artist):
            w.set_label(artist or ("" if t else "/ zum suchen"))
        self.artist.set_sensitive(bool(artist))
        src = (t.get("_src") or ("",)) if t else ("",)
        self.album.set_label(" · ".join(x for x in ((t or {}).get("album"), str((t or {}).get("year") or ""),
                                                    f"quelle: {self.SRC_NAMES.get(src[0], src[0])}" if src[0] else "") if x))
        self.album.set_visible(bool(self.album.get_label()))
        self.visuals.update_track()
        self.update_track_labels()
        self.update_queue()
        self.update_state()
        self.update_pos()
        self.load_lyrics()                         # liegt meist schon bereit (vorgeladen beim Titelwechsel)
        if self.tv_on:
            self.tv.refresh_track()

    def update_track_labels(self):
        t = self.p.current
        liked, dis = bool(t and t.get("liked")), bool(t and engine.is_disliked(t.get("videoId")))
        for b in (self.like_btn, self.t_like, self.pl_like, self.mini_like):
            b.set_label("󰋑" if liked else "󰋕")
            cls(b, "on", on=liked and b in (self.like_btn, self.t_like))
            cls(b, "lit", on=liked and b in (self.pl_like, self.mini_like))
            b.set_sensitive(t is not None)
        self.dislike_btn.set_label("󰔑" if dis else "󰔒")
        cls(self.dislike_btn, "on", on=dis)
        self.sync_side()

    def update_state(self):
        p = self.p
        run = not p.paused and p.started
        for b in (self.play_btn, self.mini_btns[1], self.t_play):
            b.set_label("󰏤" if run else "󰐊")
        self.repeat_btn.set_label({"aus": "󰑗", "alle": "󰑖", "eins": "󰑘"}[p.repeat])
        cls(self.repeat_btn, "lit", on=p.repeat != "aus")
        self.repeat_btn.set_tooltip_text(f"wiederholen: {p.repeat}")
        cls(self.auto_btn, "lit", on=p.autoplay)
        self.auto_btn.set_tooltip_text(f"autoplay {'an' if p.autoplay else 'aus'}: am ende ähnliche titel weiterspielen")
        self.vol.set_value(p.volume)
        self.vol.set_tooltip_text(f"lautstärke {p.volume} % (+ / −)")
        self.vol_btn.set_label("󰕾" if p.volume else "󰝟")
        s, guest = p.stream_info, p._mirror is not None
        can = not guest or (p.jam is not None and p.jam.am_admin(p.jam.remote))
        bits = ["󰀂 läuft beim gastgeber" + (" · du darfst steuern" if can else " · steuern nur mit rechten")] if guest else \
            ["⠿ lädt …"] if p.loading else ["pausiert · leertaste zum fortsetzen"] if p.current and not p.started else []
        self.info.set_label("  ·  ".join(bits))
        self.info.set_visible(bool(bits))
        self.album.set_tooltip_text(f"{(s['codec'] or '').split('.')[0]} {round(s['abr'] or 0)} kbit/s" if s else None)
        for w in (self.prev_btn, self.play_btn, self.next_btn, self.seek, self.mini_seek, self.t_seek, self.t_prev, self.t_play, self.t_next, *self.mini_btns):
            w.set_sensitive(can)
        for w in (self.shuffle_btn, self.repeat_btn):
            w.set_sensitive(not guest)
        for w in (*self.now_acts[1:], self.extra["radio"], self.pl_add):
            w.set_sensitive(p.current is not None and not guest)
        self.pixel_btn.set_sensitive(True)
        if self.tv_on:
            self.tv.refresh_state()
        self.update_queue_now()

    def update_pos(self):
        p = self.p
        dur = p.dur or (p.current or {}).get("duration") or 0
        if self.tv_on:
            self.tv.refresh_pos()
        for a, b, m in ((self.pos_lbl, self.dur_lbl, self.seek), (self.t_pos, self.t_dur, self.t_seek)):
            a.set_label(fmt(p.pos))
            b.set_label(fmt(dur))
            m.set_value(int(p.pos / dur * 1000) if dur else 0)
        self.mini_seek.set_value(self.seek.value)
        if self.view_shown("lyrics"):
            self.sync_lyrics()
        elif self.view_shown("visuals"):
            self.visuals.update_pos()
        elif self.view_shown("queue"):
            self.update_queue_now()

    def on_seek(self, v):
        if self.p.dur:
            self.p.seek(v / 1000 * self.p.dur)

    def set_autoplay(self, on):
        self.p.autoplay = on
        self.p.save_soon()
        self.update_state()
        if hasattr(self, "auto_sw"):
            self.auto_sw.set_active(on)

    def open_web(self):
        if self.p.current:
            engine.open_url(f"https://music.youtube.com/watch?v={self.p.current['videoId']}")

    # ---------- Schlaf-Timer ----------
    SLEEP_OPTS = [(15, "15 minuten"), (30, "30 minuten"), (45, "45 minuten"), (60, "60 minuten"), (90, "90 minuten")]

    def sleep_menu(self, anchor=None):
        anchor = anchor if isinstance(anchor, Gtk.Widget) else self.sleep_btn if self.sleep_btn.get_mapped() else self.statusbar
        pop = self.songs._popover(anchor)
        pop.set_position(Gtk.PositionType.TOP)
        box = vbox(label("schlaf-timer", "kp-head"), spacing=1)
        pop.set_child(box)
        for m, name in self.SLEEP_OPTS:
            self.songs._item(box, pop, "󰔟", name, lambda m=m: self.p.set_sleep(m))
        self.songs._item(box, pop, "󰒭", "nach diesem titel", lambda: self.p.set_sleep(after_track=True))
        if self.p.sleep_left() is not None or self.p.sleep_track:
            self.songs._rub(box)
            self.songs._item(box, pop, "✕", "timer aus", lambda: self.p.set_sleep(), danger=True)
        box.append(label("die letzten 10 s werden leiser", "kp-sub"))
        pop.popup()

    def sleep_text(self):
        left = self.p.sleep_left()
        if left is not None:
            m, s = divmod(int(left) + (1 if left % 1 else 0), 60)
            return f"{m}:{s:02d}"
        return "titel" if self.p.sleep_track else ""

    def update_sleep(self):
        txt = self.sleep_text()
        if not txt and getattr(self, "_sleep_was", False):
            self.say("schlaf-timer: pausiert" if self.p.paused else "schlaf-timer aus")
        self._sleep_was = bool(txt)
        self.sleep_btn.set_label(f"󰒲 {txt}" if txt else "󰒲")
        cls(self.sleep_btn, "lit", "accent", on=bool(txt))
        if hasattr(self, "sleep_row"):
            self.sleep_row.hint.set_label(f"noch {txt}" if ":" in txt else "nach diesem titel" if txt else "gerade aus")
        if self.tv_on:
            self.tv.refresh_sleep()

    # ---------- Tastenliste, Update ----------
    def show_keys(self):
        def part(t, rows, top=0):
            b = vbox(label(t, "h2"), spacing=5, hexpand=True)
            b.set_margin_top(top)
            for k, v in rows:
                r = hbox(label(k, "kcap"), label(v, "m"), spacing=10)
                r.set_size_request(-1, 30)
                b.append(r)
            return b
        parts = [part(*k) for k in KEYS[:3]] + [vbox(part(*KEYS[3]), part(*KEYS[4], 22), spacing=0)]
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=30, row_spacing=20, min_children_per_line=1, max_children_per_line=4)
        for x in parts:
            flow.append(Gtk.FlowBoxChild(child=x, focusable=False))
        w = min(1240, max(360, self.get_width() - 40))
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True, max_content_height=max(300, self.get_height() - 160), child=flow)
        d = dialog(self, "tasten", sc, width=w)
        d.present()
        return d

    def _update_popup(self, latest):
        ask = str(engine.setting("update_asked") or "").split("|")
        if len(ask) == 2 and ask[0] == latest and time.time() - float(ask[1] or 0) < 24 * 3600:
            return
        if not self.get_visible() or getattr(self, "_upd_dlg", None) is not None:
            return
        ver = self.version()
        same = latest == ver

        def close(*_):
            engine.set_setting("update_asked", f"{latest}|{time.time()}")
            self._upd_dlg = None
            d.destroy()

        def go():
            close()
            if getattr(self, "update_btn", None):
                self.update_btn.emit("clicked")
        d = self._upd_dlg = dialog(
            self, f"private ausgabe {latest}" if same else f"neue version {latest}",
            label("du hast zugriff auf die private ausgabe – jetzt umsteigen?" if same else
                  f"dein stand: {ver}. aktualisieren dauert einen moment, die musik pausiert dabei kurz.", "m", wrap=True),
            hbox(btn("jetzt aktualisieren", go, "on"), btn("später", close), spacing=10),
            btn("was ist neu?", lambda: self.changelog_btn.emit("activate") if isinstance(self.changelog_btn, Gtk.MenuButton) else self.changelog_btn.emit("clicked"), "q"))
        d.connect("close-request", lambda *_: (close(), True)[1])
        d.present()

    @staticmethod
    def version():
        try:
            with open(os.path.join(os.path.dirname(os.path.realpath(__file__)), "VERSION")) as f:
                return f.read().strip()
        except OSError:
            return "?"
