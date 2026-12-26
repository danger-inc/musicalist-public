# musicalist – Kino-Modus: groß genug für die Couch (Vollbild, Taste t oder Knopf 󰔂 t unten rechts). Alle Funktionen sind da: gefällt mir / gefällt mir nicht, Playlist, Radio,
# Spulen, Lautstärke, Sleep-Timer, Klang, Autoplay, mitlaufende Lyrics, „als nächstes“, Spektrum.
# Die Seite hat keinen eigenen Zustand – MusicWindow ruft refresh_*() auf, wenn sich etwas ändert.
import time

from gi.repository import Gdk, GLib, Graphene, Gtk, Pango

import engine
import tui
from tui import label, hbox, vbox
from engine import fmt
from parts import Bar, Pic, Sec, btn, cls, item, margins
from widgets import DotCover

UPNEXT_MAX = 25                        # so viele Titel zeigt „als nächstes“ (scrollbar)


class TvCover(DotCover):
    """Das Punkt-Cover der App, nur feiner gerastert – auf dem Fernseher ist es groß."""
    DOTS = 60

    def set_side(self, px):
        self.set_content_width(px)
        self.set_content_height(px)
        self.queue_draw()


def css(s):
    """CSS für Skalierung s (1.0 = Fenster ab ~800 px Höhe, wächst mit der Auflösung)."""
    f = lambda px: f"{round(px * s)}px"
    return f"""
.tv label {{ font-size: {f(15)}; }}
.tv .tv-brand {{ font-size: {f(15)}; font-weight: bold; color: @primary; }}
.tv .tv-clock {{ font-size: {f(20)}; font-weight: bold; }}
.tv .tv-title {{ font-size: {f(62)}; font-weight: bold; }}
.tv .tv-title.long {{ font-size: {f(40)}; }}
.tv .tv-artist {{ font-size: {f(28)}; font-weight: bold; color: @primary; }}
.tv .tv-album {{ font-size: {f(16)}; color: alpha(@foreground, 0.64); }}
.tv .tv-info {{ font-size: {f(13)}; color: alpha(@foreground, 0.6); }}
.tv button.tbtn {{ padding: {f(5)} {f(8)}; }}
.tv button.bx {{ border-radius: {f(6)}; padding: 0; }}
.tv button.bx.big {{ min-height: {f(54)}; }}
.tv button.bx.big label {{ font-size: {f(24)}; }}
.tv button.bx.small {{ min-height: {f(38)}; min-width: 0; }}
.tv button.bx.small label {{ font-size: {f(16)}; }}
.tv .h2 {{ font-size: {f(13)}; font-weight: bold; }}
.tv .tvlyric {{ font-size: {f(18)}; color: alpha(@foreground, 0.35); padding: {f(4)} 0; }}
.tv .tvlyric.near {{ color: alpha(@foreground, 0.64); }}
.tv .tvlyric.now {{ font-size: {f(25)}; font-weight: bold; color: @primary; }}
.tv .tvlyric.msg {{ font-size: {f(16)}; }}
.tv .row2 .h {{ font-size: {f(15)}; }}
.tv .row2 .m {{ font-size: {f(12.5)}; }}
.tv .tv-msg {{ font-size: {f(14)}; color: @primary; }}
.tv .tv-msg.err {{ color: @tertiary; }}
.tv scale.vsl > trough, .tv scale.vsl > trough > highlight {{ min-width: {f(10)}; border-radius: {f(5)}; }}
.tv scale.vsl > trough > slider {{ min-width: {f(10)}; min-height: 4px; margin: 0; background: transparent; }}
"""


class TvPage(Gtk.Box):
    def __init__(self, win):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.w, self.p = win, win.p
        self.add_css_class("tv")
        self._scale, self._css = 0.0, Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), self._css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_USER + 2)
        self._lyr_key = None
        self._lyr_anim = None
        self._lyr_idx = None
        self._fit_id = None
        self._k, self._ups = 0, []

        # --- Kopfzeile: Marke, Marmelade, Stift, Uhr, Ausstieg ---
        self.clock = label("", "tv-clock")
        exit_btn = btn("✕  t", lambda: win.tv_mode(False), tip="kino-modus beenden (t · esc)")
        self.msg = label("", "tv-msg", ellipsize=True)
        self._msg_id = None
        self.edit_btn = btn("󰏫", lambda: self.bar_edit(), tip="knöpfe bearbeiten")
        self.jam_btn = btn("󰀂 marmelade", self.jam_open, tip="marmelade: gemeinsam hören, code und qr zeigen")
        self._jam_pop = None
        if self.p.jam is not None:
            self.p.jam.listeners.append(lambda *_: self.refresh_jam())
        self.append(hbox(label("󰝚 musicalist", "tv-brand"), label("", hexpand=True), self.msg, self.jam_btn, self.edit_btn, self.clock, exit_btn, spacing=14))
        self._vol_set = False
        self.vol = cls(Gtk.Scale.new_with_range(Gtk.Orientation.VERTICAL, 0, 100, 1), "vsl")
        self.vol.set_inverted(True)
        self.vol.set_draw_value(False)
        self.vol.set_halign(Gtk.Align.CENTER)
        self.vol.update_property([Gtk.AccessibleProperty.LABEL], ["lautstärke"])
        self.vol.connect("value-changed", lambda s: self._vol_set or self.p.set_volume(int(s.get_value())))
        self.vol_lbl = label("", "m", xalign=0.5)
        self.vol_lbl.set_width_chars(3)
        self.vol_box = vbox(label("󰕾", "m", xalign=0.5), self.vol, self.vol_lbl, spacing=12, valign=Gtk.Align.CENTER)

        # --- läuft: Cover links, Titel + Knöpfe in der Mitte, Lautstärke rechts ---
        self.cover = TvCover(260)
        self.cover.set_valign(Gtk.Align.CENTER)
        self.title = label("", "tv-title", wrap=True)
        self.title.set_lines(2)
        self.title.set_ellipsize(Pango.EllipsizeMode.END)
        self.artist = label("", "tv-artist", ellipsize=True)
        self.artist.set_cursor_from_name("pointer")
        ac = Gtk.GestureClick()
        ac.connect("released", lambda *_: self._open_artist())
        self.artist.add_controller(ac)
        self.album = label("", "tv-album", ellipsize=True)
        self.info = label("", "tv-info", ellipsize=True)

        def bx(glyph, cb, tip, big=False):
            b = btn(glyph, cb, "bx", "big" if big else "small", tip=tip)
            b.set_hexpand(True)
            return b
        from widgets import pixel_on, set_pixel, PIXEL_LISTENERS
        self.prev_btn = bx("󰒮", self.p.prev, "zurück (p)", True)
        self.play_btn = bx("󰐊", self.p.toggle, "Play/Pause (Leertaste)", True)
        self.play_btn.add_css_class("on")
        self.next_btn = bx("󰒭", lambda: self.p.next(), "weiter (n)", True)
        self.shuffle_btn = bx("󰒝", self.p.shuffle_queue, "Warteschlange mischen")
        self.repeat_btn = bx("󰑗", self.p.cycle_repeat, "Wiederholen: aus / alle / eins")
        self.like_btn = bx("󰋕", lambda: self.p.like(), "gefällt mir (l)")
        self.dislike_btn = bx("󰔒", lambda: self.p.dislike(), "gefällt mir nicht (d)")
        self.pl_btn = bx("󰐒", lambda: win.songs.picker(self.pl_btn, [self.p.current]) if self.p.current else None,
                         "zu einer playlist hinzufügen (a)")
        self.radio_btn = bx("󰐹", lambda: (self.p.start_radio(), win.say("radio startet …")), "Ähnliche Titel als Warteschlange")
        self.web_btn = bx("↗", win.open_web, "In YouTube Music öffnen")
        self.menu_btn = bx("⋮", lambda: self.p.current and win.songs.menu(self.menu_btn, 0, self.menu_btn.get_height(), self.p.current),
                           "Alles zu diesem Titel")
        self.pixel_btn = bx("󱗼", lambda: set_pixel(not pixel_on()), "Titelbilder: Raster / Foto – Rechtsklick: einstellen")
        win.attach_pixel_menu(self.pixel_btn)
        win.attach_pixel_menu(self.cover)          # Rechtsklick auf das Titelbild = Rastereinstellungen
        self.sleep_btn = bx("󰒲", lambda: win.sleep_menu(self.sleep_btn), "Sleep-Timer")
        self.sound_btn = bx("󰓃", lambda: win.sound_menu(self.sound_btn), "Klang: Equalizer und Überblendung")
        self.auto_btn = bx("󰑐", self._toggle_autoplay, "Autoplay: am Ende ähnliche Titel weiterspielen")
        self.artist_btn = bx("󰠃", self._open_artist, "Künstlerseite")
        self.album_btn = bx("󰀥", self._open_album, "Album öffnen (bei Podcast-Folgen: den Podcast)")
        self.rec_btn = bx("󰡉", self._recommend, "An alle Freunde empfehlen")
        self.bar_all = {
            "shuffle": (self.shuffle_btn, "󰒝 mischen"), "repeat": (self.repeat_btn, "󰑗 wiederholen"),
            "like": (self.like_btn, "󰋑 gefällt mir"), "dislike": (self.dislike_btn, "󰔒 gefällt mir nicht"),
            "playlist": (self.pl_btn, "󰐒 playlist"), "radio": (self.radio_btn, "󰐹 radio"),
            "browser": (self.web_btn, "↗ browser"), "menu": (self.menu_btn, "⋮ titel-menü"),
            "pixel": (self.pixel_btn, "󱗼 raster / foto"), "sleep": (self.sleep_btn, "󰒲 schlaf-timer"),
            "mixer": (self.sound_btn, "󰓃 klang / mixer"), "autoplay": (self.auto_btn, "󰑐 autoplay"),
            "artist": (self.artist_btn, "󰠃 künstler"), "album": (self.album_btn, "󰀥 album"),
            "recommend": (self.rec_btn, "󰡉 empfehlen"),
        }

        def sync_pix():
            (self.pixel_btn.add_css_class if pixel_on() else self.pixel_btn.remove_css_class)("on")
        PIXEL_LISTENERS.append(sync_pix)
        sync_pix()

        self.pos_lbl = label("0:00", "m")
        self.dur_lbl = label("0:00", "m", xalign=1)
        self.seek = Bar(1000, win.on_seek, thick=12, scroll="h", focus_line=False)
        seek_row = hbox(self.pos_lbl, self.seek, self.dur_lbl, spacing=14, hexpand=True)
        big = hbox(self.prev_btn, self.play_btn, self.next_btn, spacing=12, homogeneous=True, hexpand=True)
        self.small = hbox(spacing=8, homogeneous=True, hexpand=True)
        rc2 = Gtk.GestureClick(button=3)                 # Rechtsklick auf die Leiste = bearbeiten
        rc2.connect("pressed", lambda *_: self.bar_edit())
        self.small.add_controller(rc2)
        self.apply_bar()
        head = vbox(self.title, self.artist, self.album, self.info, spacing=4, hexpand=True)
        side = vbox(head, seek_row, big, self.small, spacing=12, hexpand=True, valign=Gtk.Align.CENTER)
        self.now_row = hbox(self.cover, side, self.vol_box, spacing=42)
        rc = Gtk.GestureClick(button=3)           # Rechtsklick auf den Titel = Menü dazu
        rc.connect("pressed", lambda g, n, x, y: self.p.current and win.songs.menu(head, x, y, self.p.current))
        head.add_controller(rc)
        self.append(self.now_row)

        # --- unten: Lyrics | als nächstes ---
        # Die Lyrics-Fläche hat immer dieselbe Größe: alle Zeilen liegen in einem festen Ausschnitt (Spacer oben und
        # unten, damit auch die erste/letzte Zeile in die Mitte kommt); die aktuelle Zeile wird weich in die Mitte gescrollt.
        self.lyr_box = vbox(spacing=2)
        self.lyr_top, self.lyr_bot = Gtk.Box(), Gtk.Box()
        self.lyr_view = Gtk.ScrolledWindow(child=self.lyr_box, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                           vscrollbar_policy=Gtk.PolicyType.EXTERNAL, min_content_height=20,
                                           propagate_natural_height=False, vexpand=True, hexpand=True)
        self.lyr_view.set_kinetic_scrolling(False)
        self.lyr_view.add_controller(self._no_scroll())
        self.lyr_view.get_vadjustment().connect("notify::page-size", self._lyr_resized)
        self.lyr_msg = label("", "tvlyric", wrap=True)
        self.lyr_msg.set_valign(Gtk.Align.CENTER)
        self.lyr_stack = Gtk.Stack(vexpand=True, hexpand=True)
        self.lyr_stack.add_named(self.lyr_view, "lines")
        self.lyr_stack.add_named(self.lyr_msg, "msg")
        self.lyr_panel = Sec("text", self.lyr_stack, acts=[btn("k karaoke", win.karaoke, "q", tip="text in groß")])
        self.upnext = vbox(spacing=8)
        self.up_scroll = Gtk.ScrolledWindow(child=self.upnext, hscrollbar_policy=Gtk.PolicyType.NEVER, vscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                            min_content_height=40, propagate_natural_height=False, vexpand=True, hexpand=True)
        self.upnext_panel = Sec("danach", self.up_scroll)
        right = vbox(self.upnext_panel, hexpand=True, vexpand=True)
        for w in (self.lyr_panel, self.upnext_panel):
            w.set_hexpand(True)
            w.set_vexpand(True)
            w.body.set_vexpand(True)

        def clip(w):
            # Mindesthöhe klein halten: sonst bestimmt der Inhalt die Fensterhöhe (und das Fenster passt nie auf 720 p)
            # EXTERNAL statt NEVER: nur dann meldet der Ausschnitt wirklich eine kleine Mindesthöhe
            sw = Gtk.ScrolledWindow(child=w, hscrollbar_policy=Gtk.PolicyType.NEVER, vscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                    min_content_height=40, propagate_natural_height=False, vexpand=True, hexpand=True)
            sw.set_kinetic_scrolling(False)
            sw.add_controller(self._no_scroll())
            return sw
        self.lyr_clip, self.right_clip = clip(self.lyr_panel), right
        self.mid = hbox(self.lyr_clip, self.right_clip, spacing=80, homogeneous=True)
        self.mid.set_vexpand(True)
        self.append(self.mid)

        # --- Spektrum über die ganze Breite ---
        from ui import Spectrum
        self.spec = Spectrum(rows=2, cell=20, height=30)
        self.spec.set_margin_top(2)
        self.append(self.spec)

        self.refresh_jam()
        self.resize(1280, 800)

    # ---------- Größe ----------
    def resize(self, width, height, keep=False):
        """Skalierung nach Fenstergröße; passt der Inhalt trotzdem nicht in die Höhe, wird er schrittweise kleiner
        (_fit) – der Fernseher-Modus ist nie scrollbar, alles steht auf einen Blick da."""
        if not keep:
            self._k = 0
        self._avail = (width, height)
        k = getattr(self, "_k", 0)
        s = max(0.5, round(min(height / 800, width / 1280) * 8) / 8)
        s = max(0.5, s - 0.0625 * k)
        if s != self._scale:
            self._scale = s
            self._css.load_from_string(css(s))
        m = int(max(14, width * 0.031))
        margins(self, int(m * 0.6), m)
        self.set_spacing(int(16 * s))
        self.now_row.set_spacing(int(max(20, 42 * s)))
        side = int(max(90, min(height * 0.5, width * 0.29)) * (1 - 0.08 * k))
        self.cover.set_side(side)
        self.vol.set_size_request(-1, int(side * 0.68))
        self.spec.set_height(int(max(18, min(height * 0.03, 60))))
        for r in self._ups:
            r.pic.resize(int(41 * s))
        if self._fit_id is None:
            self._fit_id = GLib.timeout_add(80, self._fit)

    def _fit(self):
        self._fit_id = None
        w, h = getattr(self, "_avail", (0, 0))
        if w <= 0 or h <= 0 or not self.get_mapped():
            return False
        need = self.measure(Gtk.Orientation.VERTICAL, w)[0] + self.get_margin_top() + self.get_margin_bottom()
        if need > h and getattr(self, "_k", 0) < 8:
            self._k = getattr(self, "_k", 0) + 1
            self.resize(w, h, keep=True)
        return False

    @staticmethod
    def _no_scroll():
        """Mausrad/Touchpad dürfen die Lyrics nicht verschieben – sie laufen von allein mit."""
        c = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES)
        c.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        c.connect("scroll", lambda *_: True)
        return c

    def _lyr_resized(self, adj, _p=None):
        h = int(adj.get_page_size() / 2)
        if self.lyr_top.get_size_request()[1] != h:
            self.lyr_top.set_size_request(-1, h)
            self.lyr_bot.set_size_request(-1, h)
            GLib.idle_add(lambda: self.center_lyric(jump=True) and False)

    # ---------- Zustand ----------
    def refresh_all(self):
        self.refresh_track()
        self.refresh_state()
        self.refresh_pos()
        self.refresh_queue()
        self.refresh_sleep()
        self.refresh_clock()

    # ---------- Leiste bearbeiten ----------
    BAR_DEFAULT = ["like", "dislike", "playlist", "radio", "shuffle", "repeat", "autoplay", "sleep", "mixer", "menu"]

    def bar_ids(self):
        cur = engine.setting("tv_bar")
        return [x for x in (cur if isinstance(cur, list) else self.BAR_DEFAULT) if x in self.bar_all]

    def apply_bar(self):
        child = self.small.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.small.remove(child)
            child = nxt
        for k in self.bar_ids():
            self.small.append(self.bar_all[k][0])
        if hasattr(self, "spec"):                       # erst nach dem Aufbau der Seite
            self.refresh_state()
            self.refresh_track()
            self.refresh_sleep()

    def bar_edit(self):
        self.w.edit_bar("knöpfe im kino-modus", {k: n for k, (_b, n) in self.bar_all.items()}, "tv_bar", self.BAR_DEFAULT, self.apply_bar)

    def _toggle_autoplay(self):
        self.w.set_autoplay(not self.p.autoplay)
        self.refresh_state()

    def _open_album(self):
        t = self.p.current
        if t and t.get("podcastId"):
            self.w.tv_mode(False)
            self.w.open_detail("podcast", t["podcastId"])
        elif t and t.get("albumId"):
            self.w.tv_mode(False)
            self.w.open_detail("album", t["albumId"])
        else:
            self.w.say("zu diesem titel ist kein album bekannt")

    def _recommend(self):
        t = self.p.current
        fr = getattr(self.p, "friends", None)
        if t and fr and fr.recommend(t):
            self.w.say("freunde sehen: empfohlen")

    # ---------- Marmelade (Jam) ----------
    def refresh_jam(self):
        j = self.p.jam
        if j is None:
            self.jam_btn.set_visible(False)
            return
        if j.hosting:
            txt = f"󰀂 marmelade · {j.code}" + (f" · {len(j.guests)}" if j.guests else "")
        elif j.joined is not None:
            txt = "󰀂 verbunden"
        else:
            txt = "󰀂 marmelade"
        self.jam_btn.set_label(txt)
        if self._jam_pop is not None and self._jam_pop.get_visible():
            self._fill_jam(self._jam_pop)

    def jam_open(self):
        j = self.p.jam
        if j is None:
            return
        if not j.hosting and j.joined is None and not j.start():
            self.w.say(f"marmelade startet nicht: {j.error}", error=True)
            return
        pop = self.w.songs._popover(self.jam_btn)
        pop.set_position(Gtk.PositionType.BOTTOM)
        self._jam_pop = pop
        self._fill_jam(pop)
        self.refresh_jam()
        pop.popup()

    def _fill_jam(self, pop):
        j = self.p.jam
        jm = __import__("jam")
        box = vbox(spacing=10)
        for m in ("set_margin_top", "set_margin_bottom", "set_margin_start", "set_margin_end"):
            getattr(box, m)(12)
        pop.set_child(box)
        if j.hosting:
            box.append(label("󰀂  " + jm.jam_title(), "kp-head"))
            big = label("")
            big.set_markup(f"<span size='300%' weight='bold'>{j.code[:3]} {j.code[3:]}</span>")
            big.set_xalign(0.5)
            box.append(label("code – in der app (handy oder pc): marmelade beitreten", "m", xalign=0.5))
            box.append(big)
            url = j.url() if j.lan_ok else None
            qr = jm.qr_matrix(jm.WEB + j.code)
            if qr:
                n = len(qr)
                cell = max(4, 240 // n)
                area = Gtk.DrawingArea(content_width=n * cell, content_height=n * cell, halign=Gtk.Align.CENTER)
                dark, light = jm.qr_palette(tui.colors().get("foreground"), tui.colors().get("background"))

                def draw(_a, cr, _w, _h, m=qr, cell=cell):
                    cr.set_source_rgb(light.red, light.green, light.blue) if light else cr.set_source_rgb(1, 1, 1)
                    cr.paint()
                    cr.set_source_rgb(dark.red, dark.green, dark.blue) if dark else cr.set_source_rgb(0, 0, 0)
                    for y, line in enumerate(m):
                        for x, on in enumerate(line):
                            if on:
                                cr.rectangle(x * cell, y * cell, cell, cell)
                    cr.fill()
                area.set_draw_func(draw)
                box.append(area)
                box.append(label("qr-code: im browser mitmachen, ohne app", "m", xalign=0.5))
            box.append(label("internet: " + (j.net_status or "startet …"), "accent" if j.net_status == "verbunden" else "m", xalign=0.5))
            import time as _t
            for key, k in list(j.knocks.items()):
                if k["state"] == "wait" and _t.time() - k["at"] <= 120:
                    box.append(hbox(label("󰌹 " + k["name"] + " möchte beitreten", hexpand=True),
                                    btn("reinlassen", lambda key=key: (j.answer_knock(key, True), self.refresh_jam())),
                                    btn("✕", lambda key=key: (j.answer_knock(key, False), self.refresh_jam()), danger=True)))
            names = [g.get("name") or "gast" for g in j.guests.values()]
            box.append(label(("gäste: " + ", ".join(names)) if names else "noch keine gäste", "m", xalign=0.5, wrap=True))
            box.append(btn("marmelade beenden", lambda: (j.stop(), pop.popdown(), self.refresh_jam(), self.w.say("marmelade beendet")),
                                  danger=True))
        else:
            box.append(label("󰀂  du bist in einer marmelade", "kp-head"))
            box.append(btn("verlassen", lambda: (j.leave(), pop.popdown(), self.refresh_jam()), danger=True))

    def toast(self, text, error=False, seconds=6):
        """Meldungen der Statuszeile (Like, Playlist, Fehler …) – die Statuszeile ist im Fernseher-Modus weg."""
        self.msg.set_label(("✗ " if error else "▸ ") + str(text).strip().replace("\n", " "))
        (self.msg.add_css_class if error else self.msg.remove_css_class)("err")
        if self._msg_id:
            GLib.source_remove(self._msg_id)
        self._msg_id = GLib.timeout_add_seconds(max(seconds, 20) if error else seconds, self._msg_clear)

    def _msg_clear(self):
        self.msg.set_label("")
        self._msg_id = None
        return False

    def refresh_clock(self):
        self.clock.set_label(time.strftime("%H:%M"))
        return True

    def _open_artist(self):
        if self.p.current:
            self.w.open_artist(self.p.current)

    def refresh_track(self):
        t = self.p.current
        self.cover.show(t["thumb"] if t else None)
        self.title.set_label(t["title"] if t else "nichts läuft")
        cls(self.title, "long", on=bool(t and len(t["title"]) > 18))
        self.artist.set_label(t["artist"] if t else "")
        self.album.set_label(" · ".join(str(x) for x in ((t or {}).get("album"), (t or {}).get("year")) if x))
        liked = bool(t and t.get("liked"))
        self.like_btn.set_label("󰋑" if liked else "󰋕")
        (self.like_btn.add_css_class if liked else self.like_btn.remove_css_class)("on")
        dis = bool(t and engine.is_disliked(t.get("videoId")))
        self.dislike_btn.set_label("󰔑" if dis else "󰔒")
        (self.dislike_btn.add_css_class if dis else self.dislike_btn.remove_css_class)("on")
        guest = self.p._mirror is not None
        for b in (self.like_btn, self.dislike_btn, self.pl_btn, self.radio_btn, self.web_btn, self.menu_btn):
            b.set_sensitive(t is not None and not (guest and b is not self.menu_btn))
        self.refresh_queue()
        self.refresh_lyrics(force=True)

    def refresh_state(self):
        p = self.p
        self.play_btn.set_label("󰏤" if not p.paused and p.started else "󰐊")
        self.repeat_btn.set_label({"aus": "󰑗", "alle": "󰑖", "eins": "󰑘"}[p.repeat])
        (self.repeat_btn.add_css_class if p.repeat != "aus" else self.repeat_btn.remove_css_class)("on")
        (self.auto_btn.add_css_class if p.autoplay else self.auto_btn.remove_css_class)("on")
        self._vol_set = True
        self.vol.set_value(p.volume)
        self._vol_set = False
        self.vol_lbl.set_label(str(p.volume))
        s = p.stream_info
        bits = []
        if p.loading:
            bits.append("⠿ lädt …")
        if s:
            bits.append(f"{(s['codec'] or '').split('.')[0]} {round(s['abr'] or 0)} kbps")
        if p.current and not p.started:
            bits.append("pausiert · leertaste zum fortsetzen")
        guest = p._mirror is not None
        can = not guest or (p.jam is not None and p.jam.am_admin(p.jam.remote))
        if guest:
            bits = ["󰀂 läuft beim gastgeber" + (" · du darfst steuern" if can else " · steuern nur mit rechten")]
        for x in (self.prev_btn, self.play_btn, self.next_btn, self.seek):
            x.set_sensitive(can)
        for x in (self.shuffle_btn, self.repeat_btn, self.radio_btn):
            x.set_sensitive(not guest)
        self.info.set_label("  ·  ".join(bits))

    def refresh_pos(self):
        p = self.p
        dur = p.dur or (p.current or {}).get("duration") or 0
        self.pos_lbl.set_label(fmt(p.pos))
        self.dur_lbl.set_label(fmt(dur))
        self.seek.set_value(int(p.pos / dur * 1000) if dur else 0)
        self.refresh_lyrics()

    def refresh_sleep(self):
        on = self.w.sleep_btn.has_css_class("accent")
        (self.sleep_btn.add_css_class if on else self.sleep_btn.remove_css_class)("on")
        lbl = self.w.sleep_btn.get_label() or "󰒲"
        self.sleep_btn.set_label(lbl if on else "󰒲")

    def refresh_queue(self):
        p = self.p
        nxt = p.queue[p.index + 1:p.index + 1 + UPNEXT_MAX] if p.index >= 0 else []
        self.upnext_panel.set_visible(bool(nxt))
        w, side = self.w, int(41 * (self._scale or 1))

        def make(t):
            pic = Pic(side, t.get("thumb"), "󰝚")
            r = item(pic, t["title"], t["artist"], fmt(t.get("duration") or 0), lambda: p.jump(w._qi(t)), height=side + 12)
            r.pic = pic
            w.songs.attach(r, t, extra=lambda: w.queue_extra(t))
            return r
        tui.sync_rows(self.upnext, nxt, id, make, lambda *_: None)
        self._ups = list(w._children(self.upnext))

    # ---------- Lyrics: alle Zeilen in festem Ausschnitt, aktuelle Zeile weich in der Mitte ----------
    def _show_msg(self, text):
        self.lyr_msg.set_label(text)
        self.lyr_stack.set_visible_child_name("msg")

    def _build_lines(self, lines):
        tui.clear(self.lyr_box)
        self.lyr_box.append(self.lyr_top)
        self.lyr_labels = []
        for _t, lbl in lines:
            l = label(lbl.get_label(), "tvlyric", wrap=True)
            self.lyr_box.append(l)
            self.lyr_labels.append(l)
        self.lyr_box.append(self.lyr_bot)
        self._lyr_idx = None

    def refresh_lyrics(self, force=False):
        w = self.w
        lines = w.lyric_lines
        if not lines:
            # Meldung der Lyrics-Seite („lädt …“, „kein songtext gefunden“) übernehmen
            msg = ""
            first = w.lyr_box.get_first_child()
            if first is not None and isinstance(first, Gtk.Label):
                msg = first.get_label()
            key = ("msg", msg)
            if key != self._lyr_key or force:
                self._lyr_key = key
                self.lyr_msg.add_css_class("msg")
                self._show_msg(msg or "")
            return
        if not w.lyr_synced:
            key = ("plain", w.lyrics_vid)
            if key != self._lyr_key or force:
                self._lyr_key = key
                self.lyr_msg.add_css_class("msg")
                self._show_msg("songtext ohne zeitstempel – zum mitlesen in der rechten spalte: text")
            return
        cur = w.current_lyric()
        if cur is None:
            return
        key = ("sync", w.lyrics_vid, len(lines), w.lyr_offset)
        if key != self._lyr_key or force:
            if (self._lyr_key or ("",))[0] != "sync" or self._lyr_key[1:3] != key[1:3] or force:
                self._build_lines(lines)
            self._lyr_key = key
            self.lyr_msg.remove_css_class("msg")
            self.lyr_stack.set_visible_child_name("lines")
            self._mark(cur)
            GLib.idle_add(lambda: self.center_lyric(jump=True) and False)
            return
        if cur != self._lyr_idx:
            self._mark(cur)
            self.center_lyric()

    def _mark(self, cur):
        self._lyr_idx = cur
        for i, l in enumerate(self.lyr_labels):
            d = abs(i - cur)
            (l.add_css_class if d == 0 else l.remove_css_class)("now")
            (l.add_css_class if d == 1 else l.remove_css_class)("near")

    def center_lyric(self, jump=False):
        """Aktuelle Zeile in die Mitte des festen Ausschnitts: weich (300 ms, easeOutCubic), beim Laden/Größenwechsel sofort."""
        cur = self._lyr_idx
        if cur is None or cur >= len(getattr(self, "lyr_labels", ())):
            return False
        adj = self.lyr_view.get_vadjustment()
        lbl = self.lyr_labels[cur]
        if self.lyr_box.get_height() == 0 or lbl.get_height() == 0:
            GLib.timeout_add(40, lambda: self.center_lyric(jump) and False)
            return False
        ok, pt = lbl.compute_point(self.lyr_box, Graphene.Point().init(0, 0))
        if not ok:
            return False
        target = pt.y + lbl.get_height() / 2 - adj.get_page_size() / 2
        target = max(adj.get_lower(), min(target, adj.get_upper() - adj.get_page_size()))
        if self._lyr_anim is not None:
            self.lyr_view.remove_tick_callback(self._lyr_anim)
            self._lyr_anim = None
        if jump or not self.lyr_view.get_mapped():
            adj.set_value(target)
            return False
        start, t0 = adj.get_value(), None

        def step(_w, clock):
            nonlocal t0
            now = clock.get_frame_time()
            t0 = t0 or now
            k = min(1.0, (now - t0) / 300_000)
            adj.set_value(start + (target - start) * (1 - (1 - k) ** 3))
            if k >= 1.0:
                self._lyr_anim = None
                return GLib.SOURCE_REMOVE
            return GLib.SOURCE_CONTINUE
        self._lyr_anim = self.lyr_view.add_tick_callback(step)
        return False

    def on_spectrum(self, vals):
        self.spec.set_vals(vals)
