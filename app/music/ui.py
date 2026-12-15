# musicalist – Oberfläche: Hauptfenster (Tabs jetzt/warteschlange/bibliothek/lyrics/visuals/suchen) und die
# Vorschau-Karte unten mittig (erscheint, wenn die Maus an den unteren Bildschirmrand in der Mitte fährt).
# Alles im TUI-Stil aus ../tui.py: Cover als Braille-Pixelbild, Spektrum aus ▁▂▃▅▇ (cava), ■-Regler.
import json, math, os, re, socket, subprocess, threading, time

import gi
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Graphene, Gtk, Pango, PangoCairo, GObject
try:   # nur für die Vorschau-Karte; ohne gtk4-layer-shell (oder unter GNOME/X11) läuft der Player trotzdem
    gi.require_version("Gtk4LayerShell", "1.0")
    from gi.repository import Gtk4LayerShell as Layer
except (ImportError, ValueError):
    Layer = None
import shutil

import tui
import istheme
from tui import label, hbox, vbox, esc
import engine
from engine import fmt
import songmenu
import sources
import swipe
import tv
import crowns
import verlauf
import usage
import visuals
from rows import track_row, coll_row, artist_link
from widgets import (Layer, Cover, DotCover, big_thumb, fetch_pixbuf, dither, braille, halftone, placeholder,
                     preview_supported, DotThumb, DESK_POS, TICKS, DOTS, BAYER)
import rows
from settings_page import SettingsMixin
from queue_page import QueueMixin
from search_page import SearchMixin
from library_page import LibraryMixin
from friends_page import FriendsMixin
from anpassen import AnpassenMixin
from lyrics_page import LyricsMixin
from sound_page import SoundMixin
from stats_page import StatsMixin
from start_page import StartMixin
import myplaylists

RUNTIME = engine.RUNTIME

CSS = """
.cover { font-family: "JetBrainsMono Nerd Font", monospace; font-size: 9px; line-height: 1; color: @primary; }
.cover.small { font-size: 6px; }
.spectrum { font-size: 13px; line-height: 0.9; color: @primary; }
.spectrum.small { font-size: 10px; }
.np-title { font-size: 20px; }
button.qtile { padding: 3px; border: 1px solid alpha(@primary, 0.35); border-radius: 6px; background: none; min-width: 0; min-height: 0; }
button.qtile:hover { border-color: @primary; background: alpha(@primary, 0.12); }
button.ctl { font-size: 18px; padding: 2px 12px; }
button.iconact { padding: 3px 16px; }
button.iconact label { font-size: 17px; }
button.ctl label { font-size: 18px; }
.now-ctl button.ctl { padding: 7px 0; }
.now-ctl button.ctl label { font-size: 22px; }
.now-ctl button.ctl.play { background-color: @primary; border-color: @primary; }
.now-ctl button.ctl.play label { font-size: 24px; color: @on_primary; }
flowbox.opts.grid button.tbtn { padding: 5px 0; }
flowbox.opts.grid button.tbtn label { font-size: 16px; }
.lyric { font-size: 16px; color: alpha(@foreground, 0.5); padding: 4px 24px; }
.lyric.now { color: @primary; font-size: 21px; }
.lyric.past { color: alpha(@foreground, 0.28); }
.trk-mark { color: @primary; min-width: 18px; }
flowbox.opts > flowboxchild { padding: 0; min-width: 0; min-height: 0; }
.album-badge { font-size: 9px; font-weight: bold; letter-spacing: 1px; color: @on_primary; background: @primary;
               border-radius: 4px; padding: 0 5px; }
.frlive, button.frlive { background-color: @primary; border-radius: 4px; }
.frlive label, .frlive label.accent, .frlive label.dim, .frlive label.glyph { color: @on_primary; }
.row.trk.frlive:hover { background-color: alpha(@primary, 0.85); }
.frcover { background-color: @background; border-radius: 4px; padding: 2px; }
.day-chip { background-color: alpha(@primary, 0.14); border-radius: 10px; padding: 1px 10px; font-size: 11px; }
.bub-time, .bub-time-out { font-size: 10px; }
.bub-me .bub-time { color: alpha(@on_primary, 0.75); }
.bub-o .bub-time { color: alpha(@foreground, 0.5); }
.bub-me.joined { border-top-right-radius: 12px; }
.bub-o.joined { border-top-left-radius: 12px; }
.chat-input-box { border: 1px solid alpha(@primary, 0.6); border-radius: 4px; }
textview.chat-input, textview.chat-input text { background: none; color: @foreground; }
.bub-me { background-color: @primary; border-radius: 12px 4px 12px 12px; padding: 6px 12px; }
.bub-me label { color: @on_primary; }
.bub-o { border: 1px solid alpha(@primary, 0.55); border-radius: 4px 12px 12px 12px; padding: 6px 12px; }
.bub-me-song { border: 2px solid @primary; border-radius: 6px; padding: 2px; }
.bub-o-song { border: 1px solid alpha(@primary, 0.4); border-radius: 6px; padding: 2px; }
.row.trk:hover { background-color: alpha(@primary, 0.1); border-radius: 4px; }
.row.trk > button.rowhead:hover { background: none; }
button.artlink { background: none; background-image: none; border: none; box-shadow: none; padding: 0 2px;
    min-height: 0; min-width: 0; border-radius: 3px; }
button.artlink:hover label { color: @primary; text-decoration: underline; }
button.artlink:disabled label { color: alpha(@foreground, 0.5); }
label.np-artist.link:hover { text-decoration: underline; }
.row.playing > button.rowhead { background-color: alpha(@primary, 0.16); }
.row.playing .trk-title { color: @primary; }
.row.queued > button.rowhead { background-color: alpha(@primary, 0.07); box-shadow: inset 3px 0 0 @primary; }
.row.dropat { box-shadow: inset 0 2px 0 @primary; }
.row.dropat-end { box-shadow: inset 0 -2px 0 @primary; }
.row.dragging { opacity: 0.4; }
button.mini { padding: 0 6px; border-radius: 4px; color: alpha(@foreground, 0.7); background: none; border: none;
    box-shadow: none; min-height: 0; min-width: 0; }
button.mini:hover { background-color: @primary; color: @on_primary; }
.loginbox { padding: 6px 0; }
/* ganz durchsichtig (none/transparent) bringt die Layer-Größe durcheinander (200×200) – 1 % reicht */
window.preview-trigger { background-color: rgba(0, 0, 0, 0.01); }
window.preview { background: none; backdrop-filter: blur(10px); }
.pcard { background-color: alpha(@background, 0.6); border: 2px solid @primary; border-radius: 15px;
    padding: 11px 14px 14px; color: @foreground; }   /* oben 3 px weniger: Schrift bringt eigenen Freiraum mit */
.pcard * { font-family: "JetBrainsMono Nerd Font", "JetBrains Mono", "Notes Icons", monospace; font-weight: bold; }
.pcard label { font-size: 12px; }
.pcard .np-title { font-size: 15px; }
.pcard .np-artist { font-size: 12px; }
/* Titel ohne Innenabstand: linke Kante = Kante der Steuerknöpfe; Hover färbt nur den Titel */
.pcard button.ptitle, .pcard button.plike { padding: 0; margin: 0; min-height: 0; min-width: 0; border: none;
    background: none; box-shadow: none; }
.pcard button.ptitle:hover .np-title { color: @primary; }
/* das Herz-Symbol ist breiter als sein Platz – so schließt es rechts mit Zeit und Balken ab */
.pcard button.plike label { font-size: 15px; color: @primary; margin-right: 3px; }
.pcard button.plike:hover label { color: @foreground; }
.pcard .src-sep { border-top: 1px solid alpha(@primary, 0.25); padding-top: 10px; }
.pcard button.mini { padding: 0 4px; }
/* Kopfleiste im aktuellen -ist-Stil (wie notist): umrandete Symbolknöpfe, aktiver Tab mit Namen */
.mini-player { border: 1px solid alpha(@primary, 0.45); border-radius: 6px; padding: 5px 8px 3px 5px; margin-top: 6px; }
.mini-player button.ctl { padding: 2px 10px; }
button.ibtn, menubutton.ibtn > button { min-width: 0; min-height: 0; padding: 1px 7px; }
menubutton.ibtn { padding: 0; }
button.ibtn.ibtn-wide { padding: 1px 12px; min-width: 30px; }
menubutton.ibtn > button { background: none; border: none; box-shadow: none; color: inherit; }
popover.kpop > contents { padding: 6px 4px; min-width: 250px; }
popover.kpop .kp-head { color: @primary; font-size: 13px; margin: 2px 10px 0 10px; }
popover.kpop .kp-sub { color: alpha(@foreground, 0.6); font-size: 11px; margin: 0 10px 4px 10px; }
popover.kpop .kp-rub { color: @secondary; font-size: 11px; margin: 6px 10px 2px 10px; }
popover.kpop .kp-line { border-top: 1px solid alpha(@primary, 0.3); margin: 0 2px; min-height: 0; }
popover.kpop button.opt .kp-key { color: alpha(@foreground, 0.45); font-size: 11px; }
popover.kpop button.opt:hover .kp-key { color: @on_primary; }
popover.kpop button.opt.danger { color: @tertiary; }
popover.kpop button.opt.danger:hover { background-color: @tertiary; color: @background; }
/* Suche: Vorschläge beim Tippen (erster größer), bester Treffer als großer Kasten */
.sugg-row { margin: 2px 0 0 18px; }
button.sugg { background: none; border: 1px solid transparent; box-shadow: none; border-radius: 4px; padding: 0 7px;
    min-height: 0; color: alpha(@foreground, 0.62); font-size: 12px; }
button.sugg:hover, button.sugg:focus-visible { border-color: alpha(@primary, 0.55); background-color: alpha(@primary, 0.10);
    color: @foreground; }
button.sugg.first { color: @foreground; font-size: 15px; font-weight: bold; border-color: alpha(@primary, 0.45); padding: 1px 9px; }
button.sugg.first .accent { color: @primary; }
.top-card { padding: 2px 0 4px 0; }
.top-card .top-kind { color: @secondary; font-size: 11px; }
.top-card .top-title { font-size: 19px; font-weight: bold; }
.top-card .top-sub { color: @primary; font-size: 13px; }
.lyric.plain { color: alpha(@foreground, 0.8); }
/* Tastenliste (?) */
popover.kpop .kp-grid label { font-size: 12px; }
.rastered .kp-head { color: @primary; font-size: 16px; font-weight: bold; margin: 0 0 4px 0; }
.rastered .kp-sub { color: @secondary; font-size: 12px; margin: 8px 0 2px 0; }
.rastered .dim { color: alpha(@foreground, 0.6); }
.rastered .rastered-preview { border: 1px solid alpha(@primary, 0.5); border-radius: 6px; }
.rastered .opts button { padding: 6px 12px; }
.rastered .opts button label { font-size: 14px; }
popover.kpop .kp-grid .k { color: @primary; }
""" + sources.CSS + visuals.CSS + verlauf.CSS + songmenu.CSS + crowns.CSS






















# ---------- Spektrum (cava) ----------
class Cava:
    """cava im Raw-Modus: liefert Balkenhöhen 0–16. Läuft nur, solange jemand zuschaut (ref-Zählung)."""

    def __init__(self, bars=64):
        self.bars, self.users, self.proc = bars, set(), None
        # Nur bei laufender Musik: cava hört den Ausgang ab und hält ihn damit wach – Kopfhörer rauschen dann
        # auch bei Pause/Stille (der Verstärker geht nie in den Ruhezustand). set_playing() schaltet das.
        self.playing = False
        self.listeners = []
        self.lock = threading.Lock()
        self.latest, self.last_t, self.scheduled = [], 0.0, False
        self.player = None             # für das eingebaute Spektrum (attach)
        GLib.timeout_add(250, self.watchdog)
        self.cfg = RUNTIME + "/rice-music-cava.conf"
        self.source = "auto"            # Eingabe: „auto“ (Standard-Ausgang) oder eine eigene stumme Soundkarte (Marmelade, Gast ohne Ton)
        self._saved_method = None
        self.methods = self.pick_methods()
        self.method = self.methods[0]
        self.methods_left = self.methods[1:]
        self.write_cfg()

    @staticmethod
    def pick_methods():
        """Eingabe-Methoden in Reihenfolge. cava < 0.8 (Ubuntu 24.04 liefert 0.7.4) kennt „pipewire“ nicht und
        bricht damit sofort ab – dort „pulse“ (läuft auch unter PipeWire, über pipewire-pulse). Was einmal
        funktioniert hat, steht in den Einstellungen (cava_method) und kommt beim nächsten Start zuerst."""
        order = ["pipewire", "pulse"]
        good = engine.setting("cava_method")
        if good in order:
            order.remove(good)
            order.insert(0, good)
        return order

    def write_cfg(self):
        with open(self.cfg, "w") as f:
            f.write(f"""[general]
bars = {self.bars}
framerate = 30
sleep_timer = 1
[input]
method = {self.method}
source = {self.source}
[output]
method = raw
raw_target = /dev/stdout
data_format = ascii
ascii_max_range = 1000
bar_delimiter = 59
frame_delimiter = 10
[smoothing]
noise_reduction = 70
""")

    def set_source(self, name):
        """cava auf eine andere Eingabe umstellen (name = Soundkarte, ihr „.monitor“ wird abgehört) oder zurück auf auto."""
        want = f"{name}.monitor" if name else "auto"
        if want == self.source:
            return
        if name:
            self._saved_method = self.method
            self.method = "pulse"                      # Monitor-Namen kennt pulse (auch über pipewire-pulse) sicher
        elif self._saved_method:
            self.method, self._saved_method = self._saved_method, None
        self.source = want
        self.write_cfg()
        if self.proc is not None:
            self.proc.terminate()
            self.proc = None
        self.latest = []
        self.want(None, False)

    def attach(self, player):
        """Eingebautes Spektrum (engine.SpecTap) anschließen: wird gebraucht, wenn cava fehlt oder nichts liefert."""
        self.player = player
        player.tap_sink = self.push
        player.spec_users = lambda: bool(self.users)
        player.on_tap = lambda: self.want(None, False)
        player.on_source = self.set_source
        if player.tap_on:
            self.want(None, False)

    def intern(self):
        return self.player is not None and self.player.tap_on

    def _early_exit(self, proc):
        """cava sofort wieder beendet (falsche Eingabe-Methode, z. B. pipewire in cava 0.7) → nächste Methode."""
        if self.source == "auto" and self.proc is proc and proc.poll() is not None and self.methods_left and not self.latest:
            self.method = self.methods_left.pop(0)
            self.write_cfg()
            self.proc = None
            self.want(None, False)
        return False

    def _check_cava(self, proc):
        """3 s nach dem Start muss cava Werte liefern (PipeWire fehlt / Pulse-only / Sandbox …) – sonst übernimmt mpv."""
        if self.source == "auto" and self.proc is proc and not (self.player is not None and self.player.tap_on) and self.playing:
            if proc.poll() is not None or not self.latest and self.last_t == 0.0:
                if self.methods_left:                  # andere Eingabe-Methode versuchen, bevor mpv übernimmt
                    self.method = self.methods_left.pop(0)
                    self.write_cfg()
                    proc.terminate()
                    self.proc = None
                    self.want(None, False)
                elif self.player is not None:
                    self.player.set_tap(True)
                    self.want(None, False)
        return False

    def push(self, vals):
        """Aus jedem Thread: neuesten Wert ablegen und sofort ausliefern (höchstens ein Aufruf gleichzeitig). Mit normaler
        Priorität – als Leerlauf-Aufruf kam er unter GTK 4.14 nur ~3× pro Sekunde durch. Ein eigener 40-ms-Takt verschluckte
        regelmäßig Bilder von cava (33 ms)."""
        with self.lock:
            self.latest, self.last_t = vals, time.monotonic()
            first, self.scheduled = not self.scheduled, True
        if first:
            GLib.idle_add(self.deliver, priority=GLib.PRIORITY_DEFAULT)

    def set_playing(self, on):
        if bool(on) != self.playing:
            self.playing = bool(on)
            self.want(None, False)

    def want(self, who, on):
        if who is not None:
            had = bool(self.users)
            (self.users.add if on else self.users.discard)(who)
            if self.player is not None and had != bool(self.users):
                self.player.spec_changed()
        if self.intern():
            if self.proc is not None:
                self.proc.terminate()
                self.proc = None
            return
        if self.users and self.playing and self.proc is None:
            if not shutil.which("cava"):
                if self.player is not None:
                    self.player.set_tap(True)
                return                      # ohne cava misst mpv selbst
            self.proc = tui.spawn_watch(["cava", "-p", self.cfg], stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, text=True)
            threading.Thread(target=self.read, args=(self.proc,), daemon=True).start()
            GLib.timeout_add(1200, self._early_exit, self.proc)
            GLib.timeout_add_seconds(3, self._check_cava, self.proc)
        elif (not self.users or not self.playing) and self.proc is not None:
            self.proc.terminate()
            self.proc = None
            self.latest = []
            for fn in self.listeners:          # Anzeige fällt sofort auf die Grundlinie
                fn([])

    def read(self, proc):
        # Neuester Wert liegt in self.latest; höchstens ein idle-Aufruf gleichzeitig (Lock gegen Wettlauf,
        # früher konnte die Anzeige dadurch für immer stehen bleiben).
        for line in proc.stdout:
            try:
                vals = [int(v) / 62.5 for v in line.strip().strip(";").split(";")]      # 0–1000 → 0–16, fein abgestuft
            except ValueError:
                continue
            if self.source == "auto" and engine.setting("cava_method") != self.method:      # läuft: diese Methode beim nächsten Mal zuerst
                engine.set_setting("cava_method", self.method)
            self.push(vals)

    def deliver(self):
        with self.lock:
            vals, self.scheduled = self.latest, False
        for fn in self.listeners:
            fn(vals)
        return False

    def watchdog(self):
        """cava schweigt bei Stille (sleep_timer) – dann einmal auf die Grundlinie fallen."""
        if self.users and self.latest and time.monotonic() - self.last_t > 0.4:
            self.latest = []
            for fn in self.listeners:
                fn([])
        return True


class Spectrum(Gtk.DrawingArea):
    """Live-Spektrum aus Blockzeichen-Stufen (▁▂▃▄▅▆▇█, je Zeile 8 Stufen). Gezeichnet statt als Text,
    damit es sich jeder Fensterbreite anpasst. Ohne Ton: gedimmte Grundlinie ▁▁▁▁."""

    EASE = 0.035          # Sekunden, in denen die Balken etwa zwei Drittel des Weges schaffen

    def __init__(self, rows=2, cell=9, height=None, flush=False):
        super().__init__(hexpand=True)
        self.rows, self.cell, self.flush = rows, cell, flush
        self.row_h = (height or rows * 16) / rows
        self.set_content_height(int(self.row_h * rows))
        self.vals, self.target = [], []
        self._tick, self._t = 0, 0
        self.set_draw_func(self._draw)

    def set_vals(self, vals):
        """Neue Höhen: die Balken gleiten im Takt des Bildschirms dorthin (gleichmäßig, auch wenn ein Wert mal später kommt)."""
        self.target = vals or [0] * len(self.vals)
        if len(self.vals) != len(self.target):
            self.vals = [0.0] * len(self.target)
        if not self._tick and self.get_mapped():
            self._t = 0
            self._tick = self.add_tick_callback(self._step)

    def _step(self, _w, clock):
        now = clock.get_frame_time()
        dt = min(0.1, (now - self._t) / 1e6) if self._t else 1 / 60
        self._t = now
        k = 1 - math.exp(-dt / self.EASE)
        rest = 0.0
        for i, t in enumerate(self.target):
            d = t - self.vals[i]
            rest = max(rest, abs(d))
            self.vals[i] += d * k
        self.queue_draw()
        if rest > 0.05 and self.get_mapped():
            return True
        self.vals = list(self.target)
        self._tick = 0
        return False

    def set_height(self, h):
        self.rows = max(1, round(h / 16))
        self.row_h = h / self.rows
        self.set_content_height(int(h))

    def _draw(self, _a, cr, width, height):
        c = tui.colors()
        p, fg = c.get("primary"), c.get("foreground")
        n = max(2, int(width // self.cell))
        x0 = (width - n * self.cell) / 2
        vals, m = self.vals, len(self.vals)
        bw = self.cell - 2
        step = (width - bw) / (n - 1)   # flush: erster/letzter Balken genau an den Rändern
        unit = self.row_h / 8
        px = self.get_scale_factor()
        low = []
        cr.set_source_rgba(p.red, p.green, p.blue, 1.0)
        for i in range(n):
            v = vals[min(m - 1, int(i * m / n))] if m else 0
            x = i * step if self.flush else x0 + i * self.cell + 1
            h = round(v / 16 * self.rows * self.row_h * px) / px       # cava liefert 0–16, die Höhe folgt stufenlos
            if h < unit:
                low.append(x)
            else:
                cr.rectangle(x, height - h, bw, h)
        cr.fill()
        cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.18)
        for x in low:
            cr.rectangle(x, height - unit, bw, unit)
        cr.fill()




# ---------- Hauptfenster ----------
def _count_click(button, *_):
    """Jeder Klick in musicalist (nur gezählt, wenn Nutzungsdaten an sind)."""
    if usage.on():
        texts, todo = [], [button]
        while todo:
            w = todo.pop()
            if isinstance(w, Gtk.Label):
                texts.append(w.get_label())
            child = w.get_first_child()
            while child is not None:
                todo.append(child)
                child = child.get_next_sibling()
        usage.tap(" ".join(reversed(texts)))
    return True          # Haken bleibt bestehen


class MusicWindow(SettingsMixin, QueueMixin, SearchMixin, LibraryMixin, FriendsMixin, AnpassenMixin, LyricsMixin, SoundMixin, StatsMixin,
                  StartMixin, tui.TuiWindow):
    APP_ID = "de.invincible.Music"
    # sichtbare Reiter: jetzt · warteschlange · bibliothek · suchen (ganz rechts). Die übrigen Seiten haben keinen Reiter:
    # lyrics/visuals unter „läuft“, hörverhalten in der Bibliothek, freunde oben rechts neben dem Konto, einstellungen = ⚙
    TABS = [("start", "start", "󰋜"), ("now", "jetzt", "󰝚"), ("queue", "warteschlange", "󰲸"), ("lib", "bibliothek", "󰋑"), ("search", "suchen", "󰍉"),
            ("lyrics", "lyrics", "\U000f0370"), ("visuals", "visuals", "󱑽"), ("stats", "hörverhalten", "󰄨"),
            ("friends", "freunde", "󰡉"), ("settings", "einstellungen", "󰒓")]
    HIDDEN_TABS = ("lyrics", "visuals", "stats", "friends", "settings")
    ESC_CLOSES = False          # Esc soll den Player nicht zumachen (nur Tastenkürzel aus der Config / q / ✕)

    def __init__(self, app, player, cava, srcs):
        super().__init__(app, "󰝚 musicalist", [(t, n, i) for t, n, i in self.TABS],
                         size=(900, 700), icons_only=True, hints=())
        self.p, self.cava, self.srcs = player, cava, srcs
        self.songs = songmenu.SongMenus(self)
        GObject.add_emission_hook(Gtk.Button, "clicked", _count_click)
        rows.set_hooks(self.open_artist, player.offline.has)
        css = Gtk.CssProvider()
        css.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
        self.account = None
        self.login_expired = False
        GLib.timeout_add_seconds(4, self.rescan_local)       # Musikordner im Hintergrund einlesen
        self.lyrics_vid = None
        self.lyric_lines = []
        self.detail_tracks = []

        self.tier = 0                  # 0 breit … 3 sehr schmal (Achtel-Kachel), setzt on_resize
        self.focus_mode = False
        self.detail_key, self.detail_names = None, {}
        self.detail_pool, self.editable_ids, self.local_scanned = None, set(), False
        self._shorten = []             # (knopf, lang, kurz) – schmale Fenster bekommen die kurze Beschriftung
        self.build_header()
        self.add_changelog("musicalist", os.path.dirname(os.path.realpath(__file__)))
        GLib.timeout_add_seconds(25, self._update_tick, True)           # „ab und an“ nach Updates sehen → Popup
        self.header_extra.reorder_child_after(self.changelog_btn, None)
        if getattr(self, "update_btn", None):
            self.header_extra.reorder_child_after(self.update_btn, self.changelog_btn)

        self.build_start()
        self.build_now()
        self.build_queue()
        self.build_search()
        self.build_lib()
        self.build_friends()
        self.build_quick()
        self.build_ctl_extra()
        self.apply_lib_order()
        self.build_customize()
        # erneut auf „suchen“ klicken leert die Suchleiste
        for _tid, _b in self.tab_btns:
            if _tid == "search":
                _gc = Gtk.GestureClick()
                _gc.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
                _gc.connect("pressed", lambda *a, b=_b: (self.query.set_text(""), self.query.grab_focus()) if b.get_active() else None)
                _b.add_controller(_gc)
        self.build_lyrics()
        self.build_visuals()
        self.tv_on, self._tv_cookie = False, 0
        self.build_tv()
        self.build_stats()
        self.add_page("friends", self.friends_root, scroll=False)
        self.now_page.insert_child_after(self.jam_panel, self.ctl_panel)
        self.build_settings()
        self.spec = Spectrum(rows=2, cell=9, height=34)
        self.spec.set_margin_top(6)
        self.spec.set_tooltip_text("live-spektrum")
        self.build_side()
        self.content.append(self.mini)
        self.content.append(self.spec)

        # 2-Finger-Zurück (swipe.py, Seitenstapel): Kette endet immer auf Seite 1 „jetzt“
        self.nav_back, self.nav_cur, self._nav_id, self._nav_skip = [], ("tab", "now"), None, False
        self.content.remove(self.stack)
        self.swipe = swipe.SwipeBack(self.stack, self.nav_can_back, self.nav_go_back,
                                     blocked=lambda w: isinstance(w, tui.Meter),
                                     where=self.nav_where, target=self.nav_target,
                                     goto=self.nav_goto)
        self.swipe.widget.set_hexpand(True)
        self.content.prepend(hbox(self.swipe.widget, self.side, spacing=0, vexpand=True))
        # Hörverlauf-Leiste am rechten Rand (verlauf.py) um den ganzen Inhalt
        root = self.root
        root.remove(self.content)
        self.drawer = verlauf.HistoryDrawer(self, self.content, player,
                                            lambda: bool(engine.setting("history_pinned")),
                                            lambda on: engine.set_setting("history_pinned", on))
        root.insert_child_after(self.drawer.widget, self.topbar)
        self.drawer.set_enabled(engine.setting("history"))
        self.show_tab("now")
        self.sync_jam()
        self.update_tab_labels()
        self.nav_track_scroll()
        self.attach_pixel_menu(self.cover)        # Rechtsklick auf das Titelbild-Raster = Rastereinstellungen

        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.on_key)
        self.add_controller(keys)
        self.on_tab = self.tab_changed
        self.on_refresh = self.refresh_account
        player.ctx_fn = self.play_ctx            # Quelle neu gestarteter Titel fürs Hörprotokoll

        player.listeners.append(self.on_player)
        cava.listeners.append(self.on_spectrum)
        self._shown, self._spec_state = False, self.spec_on()
        GLib.timeout_add_seconds(1, self._eco_poll)      # Energiesparmodus an/aus: Spektrum folgt
        self.update_track()
        self.update_state()
        self.update_queue()
        self.refresh_account()
        GLib.timeout_add_seconds(1800, self.auto_relogin)        # Browser-Anmeldung still nachziehen
        self.hook_notices()

    # ---------- Mitteilungen des Betreibers (Server) ----------
    def hook_notices(self):
        ac = getattr(self.p, "account", None)
        if ac is None or getattr(self, "_notice_hooked", False):
            return
        self._notice_hooked = True
        self._notice_dlg = None
        self._banner_seen = ""
        ac.listeners.append(lambda: GLib.idle_add(self._notices_changed))

    def _notices_changed(self):
        ac = getattr(self.p, "account", None)
        if ac is None:
            return False
        if ac.banner and ac.banner != self._banner_seen:
            self._banner_seen = ac.banner
            self.say("󰒓 " + ac.banner, seconds=15)
        if ac.notices and self._notice_dlg is None and self.get_visible():
            n = ac.notices[0]
            dlg = Gtk.Window(title="mitteilung", modal=True, transient_for=self, resizable=False)
            dlg.set_default_size(420, 10)
            box = vbox(spacing=8)
            for m in ("top", "bottom", "start", "end"):
                getattr(box, f"set_margin_{m}")(16)
            box.append(label("󰍡 " + (n.get("title") or "mitteilung"), "accent"))
            if n.get("body"):
                box.append(label(n["body"], wrap=True))
            if len(ac.notices) > 1:
                box.append(label(f"noch {len(ac.notices) - 1} weitere", "dim"))

            def ok(*_):
                ac.dismiss_notice(n)
                self._notice_dlg = None
                dlg.destroy()
                GLib.idle_add(self._notices_changed)
            btn = tui.Button("ok", ok)
            box.append(hbox(btn, spacing=8))
            dlg.set_child(box)
            dlg.connect("close-request", lambda *_: (ok(), True)[1])
            self._notice_dlg = dlg
            dlg.present()
        return False

    # ---------- Kopfleiste ----------
    def build_header(self):
        """[󰝚 musicalist] ¹󰝚 jetzt ²󰲸 ³󰋑 ⁴󰍰 ⁵󱑽 ⁶󰍉 ……… [󰝚 titel · künstler] v1.2 [󰀄 ●] [󰒓] [◐] ✕"""
        top = self.topbar.get_child()
        self.brand_lbl = top.get_first_child()
        # Kopfleiste darf schmaler werden als ihr Inhalt (Achtel-Kachel) – set_tier() räumt dann auf.
        # Ohne das bestimmt sie die Mindestbreite des Fensters (~500 px), Hyprland und GTK streiten → Ruckeln.
        self.topbar.set_child(None)
        self.topbar.set_child(Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                                 vscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_width=True,
                                                 propagate_natural_height=True, child=top))
        self.glass_btn = next((w for w in self._children(top) if isinstance(w, tui.glass.GlassToggle)), None)
        for tid, b in self.tab_btns:
            if tid in self.HIDDEN_TABS:
                b.set_visible(False)
        self.fill_hints()
        self.jam_btn = tui.Button("󰀂", lambda: self.toggle_jam(), tooltip="marmelade – zusammen hören")
        self.jam_btn.add_css_class("ibtn")
        self.header_extra.append(self.jam_btn)
        # Konto
        self.acct_lbl = label("󰀄 ○")
        self.acct_btn = Gtk.MenuButton(child=self.acct_lbl, tooltip_text="konto", valign=Gtk.Align.CENTER)
        self.acct_btn.add_css_class("tbtn")
        self.acct_btn.add_css_class("ibtn")
        pop = Gtk.Popover(has_arrow=False)
        pop.add_css_class("tpop")
        pop.add_css_class("kpop")
        self.acct_box = vbox(spacing=1)
        pop.set_child(self.acct_box)
        pop.connect("show", lambda *_: self.fill_account_menu())
        self.acct_btn.set_popover(pop)
        self.acct_pop = pop
        self.friends_btn = tui.Button("󰡉", lambda: self.open_friends(), tooltip="freunde – hinzufügen, entfernen, chat, empfehlungen")
        self.friends_btn.add_css_class("ibtn")
        self.friends_btn.add_css_class("ibtn-wide")
        # das Symbol ist breiter als seine Zelle (6 px zu breit) und saß deshalb rechts außermittig: Zeichenabstand verteilt den Rest gleichmäßig
        lbl = Gtk.Label(use_markup=True, halign=Gtk.Align.CENTER)
        lbl.set_markup("<span letter_spacing='6144'>󰡉</span>")
        self.friends_btn.set_child(lbl)
        self.header_extra.append(self.friends_btn)
        self.header_extra.append(self.acct_btn)
        self.tv_btn = tui.Button("󰔂", lambda: self.tv_mode(not self.tv_on), tooltip="fernseher-modus (t)")
        self.tv_btn.add_css_class("ibtn")
        self.header_extra.append(self.tv_btn)
        self.gear_btn = tui.Button("󰒓", lambda: self.show_tab("settings"), tooltip="einstellungen (,)")
        self.gear_btn.add_css_class("ibtn")
        self.header_extra.append(self.gear_btn)

    # Tastenhinweise unten: breit alle, halbes Fenster die wichtigsten, schmal keine; ? zeigt immer alle
    HINTS = [(0, "alt+1-5", "tab"), (1, "leer", "play"), (1, "n/p", "weiter/zurück"), (1, "/", "suche"),
             (0, "l", "♥"), (0, "a", "playlist"), (1, "?", "alle tasten")]
    KEYS = [("leertaste", "play / pause"), ("n · p", "nächster / voriger titel"), ("← →", "5 s spulen"),
            ("+ −", "lauter / leiser"), ("l · d", "gefällt mir / gefällt mir nicht"), ("t", "fernseher-modus an / aus"), ("a", "titel zu playlist hinzufügen"),
            ("alt + 1 – 5", "tabs wechseln"), ("bild↑ · bild↓", "analyse: früherer / späterer zeitraum"),
            ("w · m · j · g", "analyse: woche / monat / jahr / gesamt"), ("/", "suchen (tab übernimmt den 1. vorschlag)"), ("h", "hörverlauf-leiste"),
            (",", "einstellungen"), ("[ ]", "lyrics früher / später"), ("k", "karaoke (vollbild)"), ("s", "sleep-timer"), ("e", "klang: equalizer / überblenden"), ("v · f", "visuals: modus / vollbild"),
            ("rechtsklick", "mehr zu jedem titel"), ("q", "schließen"), ("?", "diese liste"),
            ("super+alt+n / p", "weiter / zurück – auch wenn musicalist zu ist"),
            ("super+alt+leertaste", "play / pause von überall")]

    def fill_hints(self):
        tui.clear(self.hint_box)
        self.hint_items = []
        for level, k, v in self.HINTS:
            w = hbox(label(k, "accent"), label(v, "dim"), spacing=5)
            w.level = level
            self.hint_box.append(w)
            self.hint_items.append(w)

    def on_compact(self, compact):
        self.apply_hints()

    def apply_hints(self):
        tier = getattr(self, "tier", 0)
        self.hint_box.set_visible(tier <= 1 and not getattr(self, "focus_mode", False))
        for w in getattr(self, "hint_items", []):
            w.set_visible(tier == 0 or w.level == 1)

    def show_keys(self):
        """Liste aller Tasten (?) als Popover über der Statuszeile."""
        pop = self.songs._popover(self.statusbar)
        pop.set_position(Gtk.PositionType.TOP)
        box = vbox(spacing=2)
        box.append(label("󰌌  tastenkürzel", "kp-head"))
        grid = Gtk.Grid(column_spacing=14, row_spacing=3)
        grid.add_css_class("kp-grid")
        grid.set_margin_start(10)
        grid.set_margin_end(10)
        grid.set_margin_top(6)
        grid.set_margin_bottom(6)
        for i, (k, v) in enumerate(self.KEYS):
            grid.attach(label(k, "k", xalign=1), 0, i, 1, 1)
            grid.attach(label(v, xalign=0), 1, i, 1, 1)
        box.append(grid)
        pop.set_child(box)
        pop.popup()

    def add_page(self, tid, widget, scroll=True):
        """Wie tui.TuiWindow.add_page, aber waagerecht EXTERNAL statt NEVER: die Seite zwingt dem Fenster
        keine Mindestbreite auf (schmale Kacheln), set_tier() sorgt dafür, dass der Inhalt trotzdem passt."""
        if scroll:
            widget = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.EXTERNAL, child=widget, vexpand=True)
        tui.TuiWindow.add_page(self, tid, widget, scroll=False)

    @staticmethod
    def _children(w):
        c = w.get_first_child()
        while c is not None:
            yield c
            c = c.get_next_sibling()

    def fill_account_menu(self):
        """Kontomenü im Stil des notist-Dateimenüs. Der Kontoname wird bewusst nie gezeigt."""
        box = self.acct_box
        tui.clear(box)
        on = self.account is not None
        box.append(label("󰀄  konto", "kp-head"))
        box.append(label("● angemeldet · youtube music" if on else "○ nicht angemeldet – suche geht trotzdem",
                         "kp-sub", wrap=True))

        def rub(text):
            line = Gtk.Box()
            line.add_css_class("kp-line")
            box.append(line)
            if text:
                box.append(label(text, "kp-rub"))

        def item(icon, text, fn, key="", danger=False):
            b = Gtk.Button(focus_on_click=False)
            b.add_css_class("opt")
            if danger:
                b.add_css_class("danger")
            b.set_child(hbox(label(icon, xalign=0.5), label(text, hexpand=True), label(key, "kp-key"), spacing=10))
            b.connect("clicked", lambda *_: (self.acct_pop.popdown(), fn()))
            box.append(b)

        rub("anmeldung")
        if on:
            item("󰑐", "anmeldung neu einlesen", self.login)
        else:
            item("󰍂", "mit zen / firefox anmelden", self.login)
        if self.fr is not None:
            item("󰀄", "mein profil", self.open_profile)
        rub("bibliothek")
        if on:
            item("󰋑", "lieblingssongs", lambda: self.open_detail("playlist", "LM"))
        item("󰲸", "playlists & sammlung", self.lib_home, "³")
        if engine.setting("history"):
            item("󰋚", "hörverlauf", self.drawer.toggle, "h")
        rub("")
        item("󰒓", "einstellungen", lambda: self.show_tab("settings"), ",")
        item("↗", "youtube music im browser", lambda: engine.open_url("https://music.youtube.com"))
        if on:
            item("󰍃", "abmelden", self.do_logout, danger=True)

    def _update_tick(self, first=False):
        """Alle 30 min (die Abfrage selbst höchstens alle 6 h): neue Version → Popup, höchstens einmal je 24 h und Version."""
        try:
            import changelog
            ver = open(os.path.join(os.path.dirname(os.path.realpath(__file__)), "VERSION")).read().strip()
            changelog.check_update("musicalist", ver, self._update_popup)
        except Exception as e:  # noqa: BLE001
            engine.log(f"update-suche: {e!r}")
        if first:
            GLib.timeout_add_seconds(1800, self._update_tick)
            return False
        return True

    def _update_popup(self, latest):
        ask = str(engine.setting("update_asked") or "").split("|")
        if len(ask) == 2 and ask[0] == latest and time.time() - float(ask[1] or 0) < 24 * 3600:
            return
        if not self.get_visible() or getattr(self, "_upd_dlg", None) is not None:
            return
        dlg = Gtk.Window(title="update", modal=True, transient_for=self, resizable=False)
        box = vbox(spacing=8)
        for m in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{m}")(16)
        same = latest == open(os.path.join(os.path.dirname(os.path.realpath(__file__)), "VERSION")).read().strip()
        box.append(label(f"󰚰 private ausgabe v{latest}" if same else f"󰚰 neue version v{latest}", "accent"))
        box.append(label("du hast Zugriff auf die private Ausgabe – jetzt umsteigen?" if same
                         else "musicalist kann sich jetzt aktualisieren.", "dim", wrap=True))

        def close(*_):
            engine.set_setting("update_asked", f"{latest}|{time.time()}")
            self._upd_dlg = None
            dlg.destroy()

        def go(*_):
            close()
            if getattr(self, "update_btn", None):
                self.update_btn.emit("clicked")
        box.append(hbox(tui.Button("später", close), tui.Button("󰇚 jetzt aktualisieren", go), spacing=8))
        dlg.set_child(box)
        dlg.connect("close-request", lambda *_: (close(), True)[1])
        self._upd_dlg = dlg
        dlg.present()

    def update_tab_labels(self):
        """Aktiver Tab mit Namen (wie notist), die anderen nur Symbol; sehr schmal: alle nur Symbol."""
        cur = self.current_tab()
        for tid, (name_lbl, icon_lbl) in self.tab_names.items():
            name_lbl.set_visible(tid == cur and self.tier < 2)
            name_lbl.set_margin_start(5)

    def set_tier(self, tier):
        if tier == self.tier:
            return
        self.tier = tier
        self.brand_lbl.set_label("󰝚" if tier >= 1 else "󰝚 musicalist")
        self.changelog_btn.set_visible(tier <= 1)          # auch im halben Fenster
        if getattr(self, "update_btn", None):
            self.update_btn.set_visible(tier <= 1)
        if self.glass_btn is not None:
            self.glass_btn.set_visible(tier < 3)
        self.gear_btn.set_visible(tier < 3)
        for b, long, short in self._shorten:
            b.set_label(short if tier >= 2 else long)
        for chk in (self.hover_chk, self.bg_chk, self.hist_chk):
            chk.text.set_wrap(tier >= 1)
        self.apply_hints()
        self.visuals.set_narrow(tier >= 2)
        self.drawer.set_narrow(tier >= 2)
        self.update_track_labels()
        self.update_tab_labels()
        if getattr(self, "an_res", None) is not None:   # analyse: Balken/Angaben passen sich der Breite an
            if self.current_tab() == "stats":
                self._an_rerender()
            else:
                self.an_dirty = True

    def _sh(self, btn, long, short):
        self._shorten.append((btn, long, short))
        return btn

    # ---------- Navigation (2-Finger-Zurück) ----------
    TAB_SUP = {"now": "¹ ", "queue": "² ", "lib": "³ ", "search": "⁴ "}

    def nav_loc(self):
        tab = self.current_tab() or "now"
        if tab == "lib" and self.lib_stack.get_visible_child_name() == "detail" and self.detail_key:
            return ("detail",) + self.detail_key
        if tab == "friends" and getattr(self, "_fr_view", None):
            return ("fr",) + tuple(self._fr_view)          # Chat / Profil einer Person = eigene Seite im Zurück-Stapel
        return ("tab", tab)

    def nav_title(self, loc):
        if loc[0] == "detail":
            return self.detail_names.get(loc[1:], self.DETAIL_NAMES.get(loc[1], "playlist"))
        if loc[0] == "fr" and loc[1] == "recaps":
            return "rückblicke"
        if loc[0] == "fr" and loc[1] == "me":
            return "mein profil"
        if loc[0] == "fr":
            fx = next((x for x in (self.fr.friends if self.fr else []) if x["secret"] == loc[2]), None)
            return (fx["name"] if fx else "freunde") + (" · profil" if loc[1] == "profile" else "")
        names = {t: n for t, n, _i in self.TABS}
        return self.TAB_SUP.get(loc[1], "") + names.get(loc[1], loc[1])

    SRC_KIND = {"album": "album", "artist": "künstler", "history": "verlauf", "podcast": "podcast",
                "subs": "künstler", "new": "album", "local": "lokal", "liked": "liked",
                "artist_songs": "künstler"}

    def play_ctx(self):
        """Woher ein Titel gerade gestartet wird (für das Hörprotokoll): (art, name)."""
        tab = self.current_tab() or "now"
        if tab == "lib" and self.lib_stack.get_visible_child_name() == "detail" and self.detail_key:
            kind = self.detail_key[0]
            name = self.detail_names.get(self.detail_key, "")
            return (self.SRC_KIND.get(kind, "playlist"), name)
        if tab == "search":
            return ("suche", self.query.get_text().strip())
        return ({"lib": "bibliothek", "queue": "warteschlange", "stats": "analyse"}.get(tab, "jetzt"), "")

    def nav_where(self):
        loc = self.nav_loc()
        return loc, self.nav_title(loc)

    def nav_note(self):
        if self._nav_id is None and hasattr(self, "nav_back"):
            self._nav_id = GLib.idle_add(self.nav_commit)

    def nav_commit(self):
        self._nav_id = None
        loc = self.nav_loc()
        skip, self._nav_skip = self._nav_skip, False
        if loc == self.nav_cur:
            return False
        if loc == ("tab", self.home_tab()):
            self.nav_back = []                 # Seite 1 ist immer das Ende der Zurück-Kette
        elif not skip and (not self.nav_back or self.nav_back[-1] != self.nav_cur):
            self.nav_back.append(self.nav_cur)
            del self.nav_back[:-40]
        self.nav_cur = loc
        return False

    def nav_can_back(self):
        return self.focus_mode or self.nav_loc() != ("tab", self.home_tab())

    def _nav_next(self, pop):
        cur = self.nav_loc()
        stack = self.nav_back if pop else list(self.nav_back)
        while stack:
            loc = stack.pop()
            if loc != cur:
                return loc
        return ("tab", self.home_tab())

    def nav_target(self):
        loc = self._nav_next(pop=False)
        return loc, self.nav_title(loc)

    def nav_go_back(self):
        if self.focus_mode:                 # Visuals-Vollbild: Wischen = zurück ins Fenster
            self.toggle_focus(False)
            return
        if self.tv_on:                      # Fernseher-Modus: Wischen = raus, zurück auf die Seite davor
            self.tv_mode(False)
            return
        loc = self._nav_next(pop=True)
        self._nav_skip = True
        self._nav_open(loc)
        self.nav_note()

    # ---------- Scrollstand je Seite (2fz stellt ihn wieder her) ----------
    def _page_scroller(self, name):
        w = self.stack.get_child_by_name(name)
        if w is None or isinstance(w, Gtk.ScrolledWindow):
            return w
        todo = [w]
        while todo:
            x = todo.pop(0)
            if isinstance(x, Gtk.ScrolledWindow):
                return x
            c = x.get_first_child()
            while c is not None:
                todo.append(c)
                c = c.get_next_sibling()
        return None

    def nav_track_scroll(self):
        """Merkt sich den Scrollstand jeder Seite unter ihrem Verlaufsschlüssel (nav_loc)."""
        self._nav_pos = {}
        for t, _n, _i in self.TABS:
            sw = self._page_scroller(t)
            if isinstance(sw, Gtk.ScrolledWindow):
                sw.get_vadjustment().connect("value-changed", lambda a, sw=sw: self._nav_rec(sw, a))

    def _nav_rec(self, sw, adj):
        if sw.get_mapped() and self._nav_id is None and not getattr(self, "_nav_restoring", False):
            self._nav_pos[self.nav_loc()] = adj.get_value()

    def _nav_restore(self, loc, tries=(60, 200, 500)):
        pos = self._nav_pos.get(loc)
        if not pos:
            return
        sw = self._page_scroller(self.current_tab() or "now")
        if not isinstance(sw, Gtk.ScrolledWindow):
            return

        def go():
            a = sw.get_vadjustment()
            self._nav_restoring = True
            a.set_value(min(pos, max(0.0, a.get_upper() - a.get_page_size())))
            self._nav_restoring = False
            return False
        for ms in tries:
            GLib.timeout_add(ms, go)

    def _nav_open(self, loc):
        self._nav_open0(loc)
        self._nav_restore(loc)

    def _nav_open0(self, loc):
        if loc[0] == "detail":
            self.open_detail(loc[1], loc[2])
        elif loc[0] == "fr":
            self.show_tab("friends")
            self._fr_goto((loc[1], loc[2]), note=False)
        else:
            if loc[1] == "lib":
                self.lib_stack.set_visible_child_name("home")
            if loc[1] == "friends" and getattr(self, "_fr_view", None):
                self._fr_view = None
                self.fill_friends()
            self.show_tab(loc[1])

    def nav_goto(self, loc):
        self._nav_skip = False
        self._nav_open(loc)
        self.nav_note()
        return True

    def lib_home(self):
        self.update_local_likes()
        self.lib_stack.set_visible_child_name("home")
        self.show_tab("lib")
        self.nav_note()

    # ---------- visuals ----------
    def build_visuals(self):
        self.visuals = visuals.Visuals(self.p, self.cava, halftone, lambda: engine.setting("visual"),
                                       lambda m: engine.set_setting("visual", m), lambda _x: self.toggle_focus())
        self.visuals.set_margin_top(4)
        self.add_page("visuals", self.visuals, scroll=False)
        self.visuals.update_track()

    # ---------- Fernseher-Modus ----------
    def build_tv(self):
        self.tv = tv.TvPage(self)
        # in ScrolledWindow(EXTERNAL): die Seite darf das Fenster nie breiter/höher zwingen als der Bildschirm
        sw = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.EXTERNAL, vscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                child=self.tv, vexpand=True, hexpand=True)
        sw.set_kinetic_scrolling(False)
        self.add_page("tv", sw, scroll=False)
        GLib.timeout_add_seconds(20, lambda: (self.tv.refresh_clock() if self.tv_on else None) or True)

    def tv_mode(self, on):
        """Vollbild-Ansicht für den Fernseher (tv.py); aus: zurück zum Tab, auf dem man war."""
        on = bool(on)
        if on == self.tv_on:
            return
        if on and self.focus_mode:
            self.toggle_focus(False)
        self.tv_on = on
        for w in (self.topbar, self.statusbar):
            w.set_visible(not on)
        self.spec.set_visible(not on)
        self.drawer.set_enabled(False if on else engine.setting("history"))
        if on:
            self.stack.set_visible_child_name("tv")
            self.fullscreen()
            self.tv.refresh_all()
            self.tv.resize(self.get_width(), self.get_height())
            app = self.get_application()
            try:                                    # Bildschirm nicht abdunkeln/sperren, solange der Fernseher läuft
                self._tv_cookie = app.inhibit(self, Gtk.ApplicationInhibitFlags.IDLE, "fernseher-modus")
            except Exception:  # noqa: BLE001 – ohne Inhibit läuft der Modus trotzdem
                self._tv_cookie = 0
        else:
            self.unfullscreen()
            self.stack.set_visible_child_name(self._tab_before_tv())
            if self._tv_cookie:
                try:
                    self.get_application().uninhibit(self._tv_cookie)
                except Exception:  # noqa: BLE001
                    pass
                self._tv_cookie = 0
        self.sync_cava()
        self.apply_hints()
        self.sync_side()
        self.schedule_relayout()
        self.update_tab_labels()

    def say(self, text, error=False, seconds=6):
        if error:
            usage.error("fehlermeldung")
        tui.TuiWindow.say(self, text, error, seconds)
        if getattr(self, "tv_on", False):
            self.tv.toast(text, error, seconds)

    def _tab_before_tv(self):
        for tid, b in self.tab_btns:
            if b.get_active():
                return tid
        return "now"

    def show_tab(self, tid):
        usage.page(tid)
        if getattr(self, "tv_on", False):
            self.tv_mode(False)
        if tid == "now" and self.two:          # steht rechts ohnehin
            tid = "start" if not self.current_tab() else self.current_tab()
        tui.TuiWindow.show_tab(self, tid)
        if tid == "lib" and getattr(self, "library_stale", False) and getattr(self, "account", None):
            self.library_stale = False
            self.load_library()

    def toggle_focus(self, on=None):
        """Vollbild nur mit der Visualisierung (f, Esc zurück)."""
        on = (not self.focus_mode) if on is None else on
        if on == self.focus_mode:
            return
        self.focus_mode = on
        if on and self.current_tab() != "visuals":
            self.show_tab("visuals")
        for w in (self.topbar, self.statusbar):
            w.set_visible(not on)
        self.apply_hints()
        self.visuals.bar.set_visible(not on)
        self.visuals.full_btn.set_visible(not on)
        self.visuals.hint.set_label("esc zurück" if on else "v modus · f vollbild")
        (self.fullscreen if on else self.unfullscreen)()
        self.sync_side()
        self.schedule_relayout()
        self.update_tab_labels()

    # ---------- jetzt ----------
    def build_now(self):
        page = vbox(spacing=10)
        page.set_margin_top(8)
        self.cover = Cover(36, 18)
        self.title = label("", "np-title", wrap=True)
        self.title.set_lines(2)
        self.title.set_ellipsize(Pango.EllipsizeMode.END)
        self.artist = label("", "np-artist", ellipsize=True)
        self.artist.add_css_class("link")
        self.artist.set_cursor_from_name("pointer")
        self.artist.set_tooltip_text("Künstlerseite öffnen")
        ac = Gtk.GestureClick()
        ac.connect("released", lambda *_: self.open_artist(self.p.current))
        self.artist.add_controller(ac)
        self.album = label("", "np-album", ellipsize=True)
        self.info = label("", "dim", ellipsize=True)
        self.like_btn = tui.Button("", lambda: self.p.like(), tooltip="Gefällt mir (l)")
        self.dislike_btn = tui.Button("󰔒", lambda: self.p.dislike(), tooltip="Gefällt mir nicht – kommt nicht mehr im Radio (d)")
        self.radio_btn = tui.Button("󰐹", lambda: (self.p.start_radio(), self.say("radio startet …")),
                                    tooltip="Ähnliche Titel als Warteschlange")
        self.web_btn = tui.Button("↗", self.open_web, tooltip="In YouTube Music öffnen")
        self.pl_btn = tui.Button("󰐒 playlist", lambda: self.songs.picker(self.pl_btn, [self.p.current]),
                                 tooltip="Zu einer Playlist hinzufügen (a)")
        self.lyr_btn = tui.Button("󰍰", lambda: self.show_tab("lyrics"), tooltip="Liedtext mitlesen")
        self.vis_btn = tui.Button("󱑽", lambda: self.show_tab("visuals"), tooltip="Visualisierung zur Musik (Vollbild: f)")
        self.pl_btn.set_label("󰐒")
        for w in (self.like_btn, self.dislike_btn, self.pl_btn):
            w.add_css_class("iconact")
        # wie am Handy: großes Titelbild, darunter Titel/Künstler/Album, daneben 󰔒 ♡ und „zu playlist“
        self.np_icons = hbox(self.dislike_btn, self.like_btn, self.pl_btn, spacing=6)
        self.np_icons.set_valign(Gtk.Align.CENTER)
        self.np_side = hbox(vbox(self.title, self.artist, self.album, spacing=2, hexpand=True), self.np_icons, spacing=8)
        self.cover.set_halign(Gtk.Align.CENTER)
        self.np_box = vbox(self.cover, self.np_side, self.info, spacing=8)
        self.np_panel = tui.Panel("󰝚 läuft", self.np_box)
        page.append(self.np_panel)
        rc = Gtk.GestureClick(button=3)          # Rechtsklick auf „läuft“ = Menü zum aktuellen Titel
        rc.connect("pressed", lambda g, n, x, y: self.p.current and self.songs.menu(self.np_box, x, y, self.p.current))
        self.np_box.add_controller(rc)
        self.pos_lbl = label("0:00", "mono-pct")
        self.dur_lbl = label("0:00", "mono-pct", xalign=1)
        self.seek = tui.Meter(1000, self.on_seek, mark=False, scroll="h")
        self.prev_btn = tui.Button("󰒮", self.p.prev, tooltip="Zurück (p)")
        self.play_btn = tui.Button("󰐊", self.p.toggle, tooltip="Play/Pause (Leertaste)")
        self.next_btn = tui.Button("󰒭", lambda: self.p.next(), tooltip="Weiter (n)")
        for b in (self.prev_btn, self.play_btn, self.next_btn):
            b.add_css_class("ctl")
        self.play_btn.add_css_class("play")
        self.shuffle_btn = tui.Button("󰒝", self.p.shuffle_queue, tooltip="Warteschlange mischen")
        self.repeat_btn = tui.Button("", self.p.cycle_repeat, tooltip="Wiederholen: aus / alle / eins")
        self.sleep_btn = tui.Button("󰒲", self.sleep_menu, tooltip="Sleep-Timer (s)")
        self.sound_btn = tui.Button("󰓃", self.sound_menu, tooltip="Klang: Equalizer und Überblendung (e)")
        self.auto_chk = tui.Check("autoplay", self.p.autoplay, self.set_autoplay,
                                  tooltip="Am Ende der Warteschlange ähnliche Titel weiterspielen")
        self.vol = tui.Meter(100, self.p.set_volume, focus_line=False)
        self.vol.set_size_request(80, -1)
        self.vol_lbl = label("", "mono-pct", xalign=1)
        for b in (self.prev_btn, self.play_btn, self.next_btn):
            b.set_hexpand(True)
        opts = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=6, row_spacing=6, homogeneous=True, hexpand=True)
        opts.add_css_class("opts")
        opts.add_css_class("grid")
        self.ctl_opts = opts
        self._vol_box = hbox(label("󰕾", "accent"), self.vol, self.vol_lbl, spacing=8, hexpand=True)
        self.seek_box = hbox(self.pos_lbl, self.seek, self.dur_lbl, spacing=8, hexpand=True)
        self.ctl_row = hbox(self.prev_btn, self.play_btn, self.next_btn, spacing=10, homogeneous=True)
        self.ctl_long = hbox(spacing=12)           # autoplay + lautstärke (zu breit für das Raster)
        self.ctl_box = vbox(self.seek_box, self.ctl_row, opts, self.ctl_long, spacing=10)
        self.ctl_row.add_css_class("now-ctl")
        ctl = self.ctl_box
        self.ctl_panel = tui.Panel("steuerung", ctl)
        page.append(self.ctl_panel)

        # Andere Quellen (Zen, Spotify, Spiele …) – nur sichtbar, wenn gerade etwas da ist
        self.src_list = sources.SourceList(self.srcs, limit=4)
        self.src_panel = tui.Panel("󰓃 andere quellen", self.src_list)
        self.src_panel.set_visible(bool(self.srcs.items))
        self.src_list.on_change = self.on_sources
        page.append(self.src_panel)

        self.upnext = vbox(spacing=0)
        self.upnext_panel = tui.Panel("als nächstes", self.upnext)
        self.upnext_all = tui.Button("󰲸 ganze warteschlange ›", lambda: self.show_tab("queue"), tooltip="Seite „warteschlange“ öffnen (2)")
        self.upnext_all.set_halign(Gtk.Align.END)
        self.upnext_all.set_margin_top(4)
        self.upnext_panel.body.append(self.upnext_all)
        self.upnext_panel.set_vexpand(True)   # Kasten reicht bis zum Spektrum, kein loser Leerraum
        page.append(self.upnext_panel)
        self.now_page = page
        self.upnext_n = 3      # wie viele "als nächstes" passen – setzt relayout()
        self.short = 0         # wie stark verdichtet (0 = alles zeigen)
        self._relayout_id = None
        self.add_page("now", page)
        self.now_sw = self.stack.get_child_by_name("now")

    # ---------- zwei Spalten (breit) / Mini-Player (schmal) wie in der Handy-App ----------
    TWO_W = 980
    two, jam_open = False, False

    def build_side(self):
        """Rechte Spalte (breite Fenster: dauerhaft „jetzt“) und Mini-Player (schmale Fenster, auf den anderen Seiten)."""
        self.side = vbox()
        self.side.set_visible(False)
        self.side.set_hexpand(False)          # sonst erbt die Spalte das hexpand ihres Inhalts
        self.side.set_margin_start(14)
        self.mini_pic = DotThumb(44)
        self.cover.on_pb = self.mini_pic.set_data
        self.mini_title = label("", ellipsize=True)
        self.mini_artist = label("", "dim", ellipsize=True)
        face = Gtk.Button(child=hbox(self.mini_pic, vbox(self.mini_title, self.mini_artist, spacing=1, hexpand=True,
                                                         valign=Gtk.Align.CENTER), spacing=10),
                          hexpand=True, focus_on_click=False, tooltip_text="„jetzt“ öffnen")
        face.add_css_class("rowhead")
        face.connect("clicked", lambda *_: self.show_tab("now"))
        rc = Gtk.GestureClick(button=3)
        rc.connect("pressed", lambda g, n, x, y: self.p.current and self.songs.menu(face, x, y, self.p.current))
        face.add_controller(rc)
        self.mini_btns = [tui.Button("󰒮", self.p.prev, tooltip="Zurück (p)"), tui.Button("󰐊", self.p.toggle, tooltip="Play/Pause (Leertaste)"),
                          tui.Button("󰒭", lambda: self.p.next(), tooltip="Weiter (n)")]
        for b in self.mini_btns:
            b.add_css_class("ctl")
            b.set_focus_on_click(False)
        self.mini_seek = tui.Meter(1000, self.on_seek, mark=False, scroll="h", small=True, focus_line=False)
        self.mini = vbox(hbox(face, *self.mini_btns, spacing=6), self.mini_seek, spacing=2)
        self.mini.add_css_class("mini-player")
        self.mini.set_visible(False)

    def set_two(self, two):
        if two == self.two:
            return
        self.two = two
        if two:
            if self.current_tab() == "now":
                self.show_tab("start")
            self.stack.remove(self.now_sw)
            self.side.append(self.now_sw)
        else:
            self.side.remove(self.now_sw)
            self.stack.add_named(self.now_sw, "now")
        for tid, b in self.tab_btns:
            if tid == "now":
                b.set_visible(not two)
        self.nav_back = [x for x in self.nav_back if x != ("tab", "now")] if two else self.nav_back
        self.sync_side()
        self.update_pos()

    def side_w(self):
        return int(max(340, min(440, self.get_width() * 0.3)))

    def page_w(self):
        """Breite, die eine Seite links hat (ganzes Fenster oder ohne die „jetzt“-Spalte)."""
        return self.get_width() - (self.side_w() + 14 if self.two else 0)

    def home_tab(self):
        return "start" if self.two else "now"

    def now_visible(self):
        return not self.focus_mode and (self.two or self.current_tab() == "now")

    def sync_side(self):
        """Spalte und Mini-Player ein-/ausblenden (Reiter, Breite, Vollbild, Titel)."""
        full = self.focus_mode or getattr(self, "tv_on", False)
        self.side.set_visible(self.two and not full)
        self.side.set_size_request(self.side_w(), -1)
        self.mini.set_visible(not self.two and not full and self.current_tab() != "now" and self.p.current is not None
                              and self.get_height() >= 360)

    def update_jam(self):
        r = QueueMixin.update_jam(self)
        self.sync_jam()
        return r

    def sync_jam(self):
        """Marmelade: Kasten nur, wenn eine läuft/angeboten wird oder man ihn oben (󰀂) aufklappt."""
        if getattr(self, "jam_panel", None) is None:        # noch im Aufbau
            return
        j = getattr(self.p, "jam", None)
        live = j is not None and (j.hosting or j.joined is not None)
        self.jam_panel.set_visible(self.jam_open or live or bool(j is not None and j.offers))
        (self.jam_btn.add_css_class if live or self.jam_open else self.jam_btn.remove_css_class)("on")
        self.schedule_relayout()

    def toggle_jam(self):
        self.jam_open = not self.jam_open
        if self.jam_open and not self.now_visible():
            self.show_tab("now")
        self.sync_jam()

    def update_track_labels(self):
        t = self.p.current
        liked = bool(t and t.get("liked"))
        self.like_btn.set_label("󰋑" if liked else "󰋕")
        dis = bool(t and engine.is_disliked(t.get("videoId")))
        self.dislike_btn.set_label("󰔑" if dis else "󰔒")
        (self.dislike_btn.add_css_class if dis else self.dislike_btn.remove_css_class)("on")
        if t is not None:
            self.mini_title.set_label(t["title"])
            self.mini_artist.set_label(t["artist"])
        self.sync_side()

    def on_seek(self, v):
        if self.p.dur:
            self.p.seek(v / 1000 * self.p.dur)

    # ---------- Sleep-Timer ----------
    SLEEP_OPTS = [(15, "15 minuten"), (30, "30 minuten"), (45, "45 minuten"), (60, "1 stunde"), (90, "1,5 stunden")]

    def sleep_menu(self, anchor=None):
        anchor = anchor if isinstance(anchor, Gtk.Widget) else (
            self.sleep_btn if self.sleep_btn.get_mapped() else self.statusbar)
        pop = self.songs._popover(anchor)
        if anchor is self.statusbar:
            pop.set_position(Gtk.PositionType.TOP)
        box = vbox(spacing=1)
        pop.set_child(box)
        box.append(label("󰒲  sleep-timer", "kp-head"))
        left = self.p.sleep_left()
        box.append(label("pausiert die musik – die letzten 10 s werden leiser", "kp-sub"))
        for m, name in self.SLEEP_OPTS:
            self.songs._item(box, pop, "󰔟", name, lambda m=m: self.p.set_sleep(m))
        self.songs._item(box, pop, "󰒭", "nach diesem titel", lambda: self.p.set_sleep(after_track=True))
        if left is not None or self.p.sleep_track:
            self.songs._rub(box)
            self.songs._item(box, pop, "✕", "timer aus", lambda: self.p.set_sleep(), danger=True)
        pop.popup()

    def update_sleep(self):
        left = self.p.sleep_left()
        if left is not None:
            m, s = divmod(int(left) + (1 if left % 1 else 0), 60)
            txt, on = f"󰒲 {m}:{s:02d}", True
        elif self.p.sleep_track:
            txt, on = "󰒲 titel", True
        else:
            txt, on = "󰒲", False
            if getattr(self, "_sleep_was", False) and not self.p.sleep_track:
                self.say("sleep-timer: pausiert" if self.p.paused else "sleep-timer aus")
        self._sleep_was = on
        self.sleep_btn.set_label(txt)
        (self.sleep_btn.add_css_class if on else self.sleep_btn.remove_css_class)("accent")
        if getattr(self, "tv_on", False):
            self.tv.refresh_sleep()

    def set_autoplay(self, on):
        self.p.autoplay = on
        self.p.save_soon()

    def open_web(self):
        t = self.p.current
        if t:
            engine.open_url(f"https://music.youtube.com/watch?v={t['videoId']}")

    def on_spectrum(self, vals):
        if self.get_visible():
            if self.tv_on:
                self.tv.on_spectrum(vals)
            elif self.current_tab() == "visuals":
                self.visuals.on_spectrum(vals)
            else:
                self.spec.set_vals(vals)

    def on_sources(self, items):
        if self.src_panel.get_visible() != bool(items):
            self.src_panel.set_visible(bool(items))
        self.schedule_relayout()

    # ---------- Zustand ----------
    def on_player(self, what):
        if what == "track":
            # schnelles Durchskippen (n gedrückt halten): nur einmal pro Frame neu zeichnen
            if not getattr(self, "_track_sched", False):
                self._track_sched = True

                def run():
                    self._track_sched = False
                    self.update_track()
                    return False
                GLib.timeout_add(40, run)
        elif what in ("state", "volume"):
            self.update_state()
        elif what == "pos":
            self.update_pos()
        elif what == "queue_new":
            self.queue_reset_window()           # neue Warteschlange: Fenster wieder klein
        elif what == "queue":
            self.update_queue()
            self.schedule_relayout()
        elif what == "history":
            self.update_hist_info()
        elif what == "sleep":
            self.update_sleep()
        elif what.startswith("error:"):
            self.say(what[6:], error=True, seconds=10)
        elif what.startswith("notice:"):
            if what[7:]:
                self.say(what[7:], seconds=8)
            if hasattr(self, "ytdlp_info"):
                self.update_ytdlp_info()

    def update_track(self):
        if hasattr(self, "_relayout_id"):
            self.schedule_relayout()
        t = self.p.current
        self.cover.show(t["thumb"] if t else None)
        self.title.set_label(t["title"] if t else "nichts läuft")
        self.artist.set_label(t["artist"] if t else "⁴suchen")
        self.album.set_label(t["album"] if t else "")
        self.update_track_labels()
        if hasattr(self, "visuals"):
            self.visuals.update_track()
        self.update_tab_labels()
        (self.like_btn.add_css_class if t and t.get("liked") else self.like_btn.remove_css_class)("on")
        for b in (self.like_btn, self.dislike_btn, self.radio_btn, self.web_btn, self.pl_btn):
            b.set_sensitive(t is not None and not (self.p._mirror is not None))
        self.like_btn.set_sensitive(t is not None)
        self.update_queue()
        self.update_pos()
        self.load_lyrics()                         # liegt meist schon bereit (vorgeladen beim Titelwechsel)
        if self.tv_on:
            self.tv.refresh_track()

    def update_state(self):
        p = self.p
        self.play_btn.set_label("󰏤" if not p.paused and p.started else "󰐊")
        self.mini_btns[1].set_label("󰏤" if not p.paused and p.started else "󰐊")
        self.repeat_btn.set_label({"aus": "󰑗", "alle": "󰑖", "eins": "󰑘"}[p.repeat])
        (self.repeat_btn.remove_css_class if p.repeat == "aus" else self.repeat_btn.add_css_class)("on")
        self.repeat_btn.set_tooltip_text(f"Wiederholen: {p.repeat}")
        self.vol.set_value(p.volume)
        self.vol_lbl.set_label(f"{p.volume}%")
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
        if guest:       # Marmelade als Gast: hier steht, was beim Gastgeber läuft
            bits = ["󰀂 läuft beim gastgeber" + (" · du darfst steuern" if can else " · steuern nur mit rechten")]
        for w in (self.prev_btn, self.play_btn, self.next_btn, self.seek, self.mini_seek, *self.mini_btns):
            w.set_sensitive(can)
        for w in (self.shuffle_btn, self.repeat_btn, self.radio_btn):
            w.set_sensitive(not guest)
        self.info.set_label("  ·  ".join(bits))
        self.info.set_visible(bool(bits) and self.short == 0)
        if self.tv_on:
            self.tv.refresh_state()

    def update_pos(self):
        p = self.p
        dur = p.dur or (p.current or {}).get("duration") or 0
        self.pos_lbl.set_label(fmt(p.pos))
        self.dur_lbl.set_label(fmt(dur))
        (self.seek if self.now_visible() else self.mini_seek).set_value(int(p.pos / dur * 1000) if dur else 0)
        tab = self.current_tab()
        if self.tv_on:
            self.tv.refresh_pos()
        if tab == "lyrics":
            self.sync_lyrics()
        elif tab == "visuals":
            self.visuals.update_pos()

    # ---------- Fenster ----------
    def spec_on(self):
        """Live-Spektrum unten auf Seite 1: im Energiesparmodus aus (Einstellung „eco_spec“ hält es an)."""
        return not istheme.eco() or bool(engine.setting("eco_spec"))

    def sync_cava(self):
        # cava läuft nur, solange es jemand sieht: Spektrum unten, oder die Seite „visuals“
        want = self._shown and (self.spec_on() or self.current_tab() == "visuals" or self.tv_on)
        self.cava.want("window", want)

    def _eco_poll(self):
        on = self.spec_on()
        if on != self._spec_state:
            self._spec_state = on
            self.sync_cava()
            self.schedule_relayout()
        return True

    def on_show(self):
        self._shown = True
        self.sync_cava()
        self.srcs.want("window", True)
        self.update_track()
        self.update_state()

    def on_hide(self):
        self._shown = False
        self.sync_cava()
        self.srcs.want("window", False)

    # ---------- Platz einteilen: Tab 1 passt immer genau ins Fenster ----------
    SPEC_MIN, SPEC_MAX = 28, 44   # Spektrum bleibt flach, den Platz bekommt "als nächstes"

    def schedule_relayout(self):
        if self._relayout_id is None:
            self._relayout_id = GLib.idle_add(self.relayout)

    def _h(self, w, width):
        return w.measure(Gtk.Orientation.VERTICAL, width)[1] if w.get_visible() else 0

    def set_short(self, level):
        """0: alles · 1: ohne Format-Zeile · 2: Titel einzeilig, ohne Album"""
        self.short = level
        self.info.set_visible(level == 0 and bool(self.info.get_label()))
        self.album.set_visible(level < 2 and bool(self.album.get_label()))
        self.title.set_lines(1 if level >= 2 else 2)

    def relayout(self):
        self._relayout_id = None
        W, H = self.get_width(), self.get_height()
        if W <= 0 or H <= 0 or getattr(self, "tv_on", False):      # Fernseher-Modus hat sein eigenes Spektrum (tv.py)
            return False
        inner = (self.side_w() if self.two else W - 28)
        avail = H - self.topbar.get_height() - self.statusbar.get_height() - 6 - 8 - 4   # Spektrum-Abstand, Seitenrand, Luft
        now = self.now_visible()
        self.sync_side()
        if now:
            upcoming = max(0, len(self.p.queue) - self.p.index - 1) if self.p.index >= 0 else 0
            first = self.upnext.get_first_child()
            row_h = max(20, self._h(first, inner - 40)) if first else 28   # echte Zeilenhöhe messen
            chrome = 22 + 12 + 10 + 4 + 36                        # Kasten-Kopf/-Boden/Abstand
            # Titelbild bekommt, was neben Text, Steuerung und drei Zeilen „als nächstes“ übrig ist
            for level in (0, 1, 2):
                self.set_short(level)
                self.cover.set_visible(False)
                core = self._h(self.np_panel, inner) + self._h(self.ctl_panel, inner) + 10 + 8
                for extra in (self.src_panel, self.jam_panel):
                    if extra.get_visible():
                        core += self._h(extra, inner) + 10
                side = min(inner - 28, 420, avail - core - self.SPEC_MIN - 8 - (chrome + row_h * min(3, upcoming) if upcoming else 0))
                if side >= 150:
                    break
            rows = int(side / 5.4) // 2
            self.cover.set_visible(rows >= 8)
            if rows >= 8:
                self.cover.set_size(rows * 2, rows)
                core += int(rows * 2 * 5.4) + 8
            left = max(0, avail - core - self.SPEC_MIN)
            # Rest: Spektrum wächst etwas (max. SPEC_MAX), alles andere bekommt "als nächstes"
            spec_extra = min(self.SPEC_MAX - self.SPEC_MIN, int(left * 0.15))
            fit = max(0, int((left - spec_extra - chrome) // row_h)) if left - spec_extra >= chrome + row_h else 0
            fit = min(fit, 40)
            if fit > upcoming and self.p.autoplay and self.p.current:
                self.p.extend_radio()  # Platz für mehr: Warteschlange mit passenden Titeln auffüllen
            n = min(upcoming, fit)
            used = (chrome + n * row_h) if n else 0
            spec_extra = min(self.SPEC_MAX - self.SPEC_MIN, max(0, left - used))
            if n != self.upnext_n:
                self.upnext_n = n
                self.update_queue()
            self.spec.set_height(self.SPEC_MIN + max(0, spec_extra))
            self._fix_tries = 0
            GLib.timeout_add(60, self.fix_overflow, row_h, upcoming)
        else:
            self.spec.set_height(max(self.SPEC_MIN, min(96, int(H * 0.09))))
        self.spec.set_visible(H >= 300 and self.current_tab() != "visuals" and not self.focus_mode and self.spec_on())
        return False

    def fix_overflow(self, row_h, upcoming):
        """Schätzung exakt machen: steht Tab 1 über (Scrollbalken) → Zeilen weg; ist unten Platz → dazu."""
        if not self.now_visible() or not self.upnext_panel.get_visible() and self.upnext_n == 0:
            return False
        adj = self.now_page.get_parent().get_vadjustment() if isinstance(self.now_page.get_parent(), Gtk.Viewport) \
            else self.now_page.get_ancestor(Gtk.ScrolledWindow).get_vadjustment()
        over = adj.get_upper() - adj.get_page_size()
        n = self.upnext_n
        if over > 0.5 and n > 0:
            n = max(0, n - max(1, int(-(-over // row_h))))
        elif over <= 0.5:
            free = adj.get_page_size() - self.now_page.measure(Gtk.Orientation.VERTICAL, self.now_page.get_width())[1]
            if free >= row_h and n < upcoming:
                n = min(upcoming, n + int(free // row_h))
        self._fix_tries += 1
        if n != self.upnext_n and self._fix_tries <= 4:
            self.upnext_n = n
            self.update_queue()
            GLib.timeout_add(60, self.fix_overflow, row_h, upcoming)
        return False

    def on_resize(self, width, height):
        # Stufen: so passt musicalist auch in eine Achtel-Kachel (360 px) – vorher war das Fenster
        # mindestens ~530 px breit, Hyprland und GTK stritten dann um die Größe (ruckeln).
        self.set_tier(0 if width >= 820 else 1 if width >= 600 else 2 if width >= 440 else 3)
        self.set_two(width >= self.TWO_W and not self.tv_on)
        self.sync_side()
        self.st_fit(self.page_w())
        self.schedule_relayout()
        if self.tv_on:
            self.tv.resize(width, height)
        if self.current_tab() == "lyrics":
            self.center_lyric(jump=True)

    def tab_changed(self, tab):
        self.sync_cava()
        self.sync_side()
        self.update_pos()
        self.schedule_relayout()
        self.nav_note()
        self.update_tab_labels()
        if tab == "visuals":
            self.visuals.update_track()
        if tab == "lyrics":
            self.load_lyrics()
            GLib.timeout_add(60, lambda: self.sync_lyrics(jump=True) and False)
        if tab == "stats":
            self.an_shown()
        if tab == "start":
            self.start_shown()
        if tab == "friends":
            self.friends_shown()
        if tab == "search":
            GLib.idle_add(lambda: self.query.grab_focus() and False)
            if self.account is not None:          # Playlist-Index für die Suche (höchstens alle 6 h neu)
                tui.background(lambda: myplaylists.refresh(self.p.music))

    def _key(self, c, kv, code, state):
        """Vor tui.TuiWindow._key (das Esc sonst immer schluckt): Vollbild/Leiste schließen."""
        if state & Gdk.ModifierType.ALT_MASK and not state & Gdk.ModifierType.CONTROL_MASK:
            # Alt+1…6 wechselt den Tab immer – auch während man im Suchfeld tippt
            i = {Gdk.KEY_1: 0, Gdk.KEY_2: 1, Gdk.KEY_3: 2, Gdk.KEY_4: 3, Gdk.KEY_5: 4, Gdk.KEY_6: 5,
                 Gdk.KEY_7: 6, Gdk.KEY_8: 7, Gdk.KEY_9: 8}.get(kv)
            tabs = [t for t, _n, _i in self.TABS if t not in self.HIDDEN_TABS]
            if i is not None and i < len(tabs):
                if isinstance(self.get_focus(), (Gtk.Text, Gtk.Entry, Gtk.TextView)) and tabs[i] != "search":
                    self.set_focus(None)
                self.show_tab(tabs[i])
                return True
        if (Gdk.KEY_5 <= kv <= Gdk.KEY_9 and not state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK)
                and not isinstance(self.get_focus(), (Gtk.Text, Gtk.Entry, Gtk.TextView))):
            return True          # 5–9: kein Reiter mehr dahinter (versteckte Seiten)
        if self.tv_on and kv == Gdk.KEY_Escape:
            self.tv_mode(False)
            return True
        if kv == Gdk.KEY_Escape and getattr(self, "focus_mode", False):
            self.toggle_focus(False)
            return True
        if kv == Gdk.KEY_Escape and hasattr(self, "drawer") and self.drawer.is_open():
            self.drawer.close()
            return True
        if Gdk.KEY_1 <= kv <= Gdk.KEY_9 and not state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK):
            return False         # Tabs wechseln nur mit Alt+Zahl (reine Zahlen tun nichts mehr)
        return tui.TuiWindow._key(self, c, kv, code, state)

    def on_key(self, _c, kv, _code, state):
        focus = self.get_focus()
        if isinstance(focus, (Gtk.Text, Gtk.Entry, Gtk.TextView)) or state & (Gdk.ModifierType.CONTROL_MASK |
                                                                 Gdk.ModifierType.ALT_MASK):
            return False
        usage.shortcut(Gdk.keyval_name(kv) or "?")          # nur Kürzel, nie Getipptes (oben ausgeschlossen)
        if self.current_tab() == "stats" and self.an_key(kv):
            return True
        if kv == Gdk.KEY_space:
            self.p.toggle()
        elif kv == Gdk.KEY_n:
            self.p.next()
        elif kv == Gdk.KEY_p:
            self.p.prev()
        elif kv == Gdk.KEY_l:
            self.p.like()
        elif kv == Gdk.KEY_d:
            self.p.dislike()
        elif kv == Gdk.KEY_t:
            self.tv_mode(not self.tv_on)
        elif kv == Gdk.KEY_slash:
            self.show_tab("search")
        elif kv == Gdk.KEY_h:
            if engine.setting("history"):
                self.drawer.toggle()
            else:
                self.say("hörverlauf ist aus – einschalten unter einstellungen (,)")
        elif kv == Gdk.KEY_a:
            if self.p.current:
                anchor = self.pl_btn if self.pl_btn.get_mapped() else self.statusbar
                pop = self.songs.picker(anchor, [self.p.current])
                if pop is not None and anchor is self.statusbar:
                    pop.set_position(Gtk.PositionType.TOP)
        elif kv in (Gdk.KEY_question, Gdk.KEY_F1):
            self.show_keys()
        elif kv == Gdk.KEY_k:
            self.karaoke()
        elif kv in (Gdk.KEY_bracketleft, Gdk.KEY_bracketright):
            self.shift_lyrics(-0.25 if kv == Gdk.KEY_bracketleft else 0.25)
        elif kv == Gdk.KEY_comma:
            self.show_tab("settings")
        elif kv == Gdk.KEY_s and not self.tv_on:
            self.sleep_menu()
        elif kv == Gdk.KEY_e and not self.tv_on:
            self.sound_menu()
        elif kv == Gdk.KEY_f and self.current_tab() == "visuals":
            self.toggle_focus()
        elif kv == Gdk.KEY_v and self.current_tab() == "visuals":
            self.visuals.cycle()
        elif kv in (Gdk.KEY_Left, Gdk.KEY_Right) and not isinstance(focus, tui.Meter):
            self.p.seek(-5 if kv == Gdk.KEY_Left else 5, relative=True)
        elif kv in (Gdk.KEY_plus, Gdk.KEY_KP_Add, Gdk.KEY_equal):
            self.p.set_volume(self.p.volume + 5)
        elif kv in (Gdk.KEY_minus, Gdk.KEY_KP_Subtract):
            self.p.set_volume(self.p.volume - 5)
        else:
            return False
        return True




class NoPreview:
    """Ersatz, wenn die Vorschau nicht geht – gleiche Schnittstelle, tut nichts."""
    def hide(self):
        pass

    def set_enabled(self, on):
        pass

    def apply_desk(self):
        pass


def cursor_pos():
    """Zeigerposition (logische Pixel) direkt vom Hyprland-Socket – None, wenn das nicht klappt."""
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    if not sig:
        return None
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(0.3)
            s.connect(f"{RUNTIME}/hypr/{sig}/.socket.sock")
            s.sendall(b"j/cursorpos")
            data = b""
            while chunk := s.recv(4096):
                data += chunk
        d = json.loads(data)
        return d["x"], d["y"]
    except (OSError, ValueError, KeyError):
        return None




class Preview:
    """Unsichtbarer Streifen am unteren Bildschirmrand (Mitte). Maus drauf → Karte mit Titel, Fortschritt
    und Knöpfen gleitet hoch; Maus weg → verschwindet wieder. Klick auf den Titel öffnet den Player."""
    WIDTH = 520

    def __init__(self, app, player, cava, open_player, srcs, desk=False):
        self.p, self.cava, self.open_player, self.srcs = player, cava, open_player, srcs
        self.show_id = self.hide_id = self.watch_id = None
        self.outside_ms = 0
        self.desk = desk
        if desk:                       # Anzeige auf dem Hintergrundbild: nur die Karte, immer da
            self.trigger = None
            self.build_card(app)
            self.p.listeners.append(self.on_player)
            cava.listeners.append(self.on_spectrum)
            self.enabled = False
            return

        self.trigger = Gtk.Window(application=app)
        self.trigger.add_css_class("preview-trigger")
        Layer.init_for_window(self.trigger)
        Layer.set_namespace(self.trigger, "music-trigger")
        Layer.set_layer(self.trigger, Layer.Layer.OVERLAY)  # OVERLAY: liegt auch über Vollbild-Fenstern
        Layer.set_anchor(self.trigger, Layer.Edge.BOTTOM, True)
        Layer.set_exclusive_zone(self.trigger, 0)
        Layer.set_keyboard_mode(self.trigger, Layer.KeyboardMode.NONE)
        self.trigger.set_child(Gtk.Box(width_request=360, height_request=3))
        self.trigger.set_default_size(360, 3)
        self.trigger.set_size_request(360, 3)
        self.trigger.set_resizable(False)
        m = Gtk.EventControllerMotion()
        m.connect("enter", lambda *_: self.arm())
        m.connect("leave", lambda *_: self.disarm())
        self.trigger.add_controller(m)
        self.build_card(app)
        self.p.listeners.append(self.on_player)
        cava.listeners.append(self.on_spectrum)
        self.enabled = False
        self.set_enabled(engine.setting("hover"))

    def build_card(self, app):
        desk = self.desk
        self.card = Gtk.Window(application=app)
        self.card.add_css_class("preview")
        Layer.init_for_window(self.card)
        Layer.set_namespace(self.card, "music-desk" if desk else "music-preview")
        # Hintergrund: BOTTOM = über dem Hintergrundbild, unter allen Fenstern
        Layer.set_layer(self.card, Layer.Layer.BOTTOM if desk else Layer.Layer.OVERLAY)
        if desk:
            self.place_desk()
        else:
            Layer.set_anchor(self.card, Layer.Edge.BOTTOM, True)
            Layer.set_margin(self.card, Layer.Edge.BOTTOM, 10)
        Layer.set_exclusive_zone(self.card, 0)
        Layer.set_keyboard_mode(self.card, Layer.KeyboardMode.NONE)   # Tastatur nur, solange die Karte offen ist
        self.card.set_default_size(self.WIDTH, 1)     # sonst ist die Fläche teils zu hoch (leerer Rest unten)
        self.card.set_resizable(False)
        if not desk:
            # CAPTURE: vor den Knöpfen – sonst "klickt" die Leertaste den fokussierten Knopf (z. B. den Titel,
            # der den Player öffnet), statt Play/Pause auszulösen
            keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
            keys.connect("key-pressed", self.on_key)
            self.card.add_controller(keys)
            m = Gtk.EventControllerMotion()
            m.connect("enter", lambda *_: self.cancel_hide())
            m.connect("leave", lambda *_: self.hide_soon(350))
            self.card.add_controller(m)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.add_css_class("pcard")
        box.set_size_request(self.WIDTH, -1)
        self.cover = DotCover()
        self.title = label("", "np-title", ellipsize=True, hexpand=True)
        self.artist = label("", "np-artist", ellipsize=True)
        title_btn = Gtk.Button(hexpand=True)
        title_btn.add_css_class("ptitle")
        title_btn.set_child(vbox(self.title, self.artist, spacing=3))
        title_btn.set_tooltip_text("Player öffnen")
        title_btn.connect("clicked", lambda *_: (self.desk or self.hide(), self.open_player()))
        self.prev = tui.Button("󰒮", self.p.prev)
        self.play = tui.Button("󰐊", self.p.toggle)
        self.next = tui.Button("󰒭", lambda: self.p.next())
        for b in (self.prev, self.play, self.next):
            b.add_css_class("ctl")
        self.like = Gtk.Button(valign=Gtk.Align.START)
        self.like.add_css_class("plike")
        self.like.connect("clicked", lambda *_: self.p.like())
        self.pos = label("", "dim", xalign=1)
        self.seek = tui.Meter(1000, lambda v: self.p.dur and self.p.seek(v / 1000 * self.p.dur), small=True,
                               mark=False, flush=True, scroll="h")
        self.spec = Spectrum(rows=1, cell=8, height=16, flush=True)
        right = vbox(hbox(title_btn, self.like, spacing=8),
                     hbox(self.prev, self.play, self.next, label("", hexpand=True), self.pos, spacing=6),
                     self.seek, spacing=8, hexpand=True)
        box.append(hbox(self.cover, right, spacing=14))
        box.append(self.spec)
        # Was sonst gerade Ton macht (früher das mpris-Modul in der Waybar)
        if not desk:                   # auf dem Hintergrund nicht: das hieße dauernd pactl abfragen
            self.src_list = sources.SourceList(self.srcs, limit=3)
            self.src_list.add_css_class("src-sep")
            box.append(self.src_list)
        self.card.set_child(box)
        # Cover oben bündig mit der Oberkante der Titelschrift, unten mit den Balkenquadraten
        ink = self.title.create_pango_layout("Hdlk").get_pixel_extents()[0]
        self.cover.set_insets(ink.y, self.seek.square_inset())
        # Größe gleich passend vorgeben (sonst springt es beim ersten Einblenden einmal)
        h = right.measure(Gtk.Orientation.VERTICAL, -1)[1]
        self.cover.set_content_width(max(40, round(h - self.cover.top - self.cover.bottom)))

    def place_desk(self):
        pos = engine.setting("desk_pos") or "bottom"
        for e in (Layer.Edge.TOP, Layer.Edge.BOTTOM, Layer.Edge.LEFT, Layer.Edge.RIGHT):
            Layer.set_anchor(self.card, e, False)
        edges = {"bottom": (Layer.Edge.BOTTOM,), "bottom-left": (Layer.Edge.BOTTOM, Layer.Edge.LEFT),
                 "bottom-right": (Layer.Edge.BOTTOM, Layer.Edge.RIGHT), "top-left": (Layer.Edge.TOP, Layer.Edge.LEFT),
                 "top-right": (Layer.Edge.TOP, Layer.Edge.RIGHT)}.get(pos, (Layer.Edge.BOTTOM,))
        for e in edges:
            Layer.set_anchor(self.card, e, True)
            Layer.set_margin(self.card, e, 24 if e != Layer.Edge.BOTTOM or len(edges) > 1 else 10)

    def apply_desk(self):
        """Einstellungen „anzeige immer auf dem hintergrundbild“ / Position übernehmen."""
        on = bool(engine.setting("desk"))
        self.place_desk()
        self.enabled = on
        if on:
            self.update()
            self.card.set_visible(True)
        else:
            self.card.set_visible(False)
        self.cava.want("desk", on)

    def set_enabled(self, on):
        """Vorschau an/aus (Einstellungen). Aus = kein Auslöse-Streifen am Bildschirmrand."""
        self.enabled = bool(on)
        if self.enabled:
            self.trigger.present()
        else:
            if self.show_id is not None:
                GLib.source_remove(self.show_id)
                self.show_id = None
            self.watch_id = None
            self.hide_now()
            self.trigger.set_visible(False)

    # ----- ein/aus -----
    def arm(self):
        if not self.enabled:
            return
        self.cancel_hide()
        if self.show_id is None and not self.card.get_visible():
            self.show_id = GLib.timeout_add(140, self.show)  # kurz verweilen: kein Aufpoppen im Vorbeiziehen

    def disarm(self):
        if self.show_id is not None:
            GLib.source_remove(self.show_id)
            self.show_id = None
        if self.card.get_visible():
            self.hide_soon(900)  # Zeit, um mit der Maus auf die Karte zu fahren

    def show(self):
        self.show_id = None
        self.update()
        # solange die Karte offen ist, gehört ihr die Tastatur: Leertaste = Play/Pause
        Layer.set_keyboard_mode(self.card, Layer.KeyboardMode.EXCLUSIVE)
        self.card.set_visible(True)
        self.card.set_focus(None)        # kein Knopf vorausgewählt
        self.cava.want("preview", True)
        # Enter/Leave der Karte sind unter Hyprland unzuverlässig (falsches "leave" mitten auf der Karte,
        # danach keins mehr) – deshalb selbst nachsehen, wo der Zeiger ist.
        if self.watch_id is None and cursor_pos() is not None:
            self.outside_ms = -750           # anfangs Zeit, um vom Streifen auf die Karte zu fahren
            self.watch_id = GLib.timeout_add(150, self.watch)
        self.srcs.want("preview", True)
        return False

    def hide_soon(self, ms):
        self.cancel_hide()
        self.hide_id = GLib.timeout_add(ms, self.hide)

    def cancel_hide(self):
        if self.hide_id is not None:
            GLib.source_remove(self.hide_id)
            self.hide_id = None

    def pointer_inside(self):
        pos = cursor_pos()
        if pos is None:
            return None
        surf = self.card.get_surface()
        mon = surf and self.card.get_display().get_monitor_at_surface(surf)
        if not mon:
            return None
        g = mon.get_geometry()
        w, h = self.card.get_width(), self.card.get_height()
        x0, y1 = g.x + (g.width - w) / 2, g.y + g.height          # Karte sitzt unten mittig, 10 px Abstand
        pad = 6
        # Karte plus der Spalt darunter bis zum Bildschirmrand (dort liegt der Auslöse-Streifen)
        return x0 - pad <= pos[0] <= x0 + w + pad and y1 - 10 - h - pad <= pos[1] <= y1

    def watch(self):
        if not self.card.get_visible():
            self.watch_id = None
            return False
        inside = self.pointer_inside()
        if inside is None:             # Socket weg → wieder den Enter/Leave-Ereignissen überlassen
            self.watch_id = None
            return False
        if inside:
            self.outside_ms = min(self.outside_ms, 0)
            self.cancel_hide()
        else:
            self.outside_ms += 150
            if self.outside_ms >= 300:
                self.watch_id = None
                self.hide()
                return False
        return True

    def hide(self):
        self.hide_id = None
        if self.watch_id is not None and self.pointer_inside():
            return False               # Zeiger ist noch auf der Karte – offen lassen
        Layer.set_keyboard_mode(self.card, Layer.KeyboardMode.NONE)   # Fokus zurück an das Fenster darunter
        self.card.set_visible(False)
        self.cava.want("preview", False)
        self.srcs.want("preview", False)
        return False

    def on_key(self, ctrl, keyval, code, state):
        if keyval in (Gdk.KEY_space, Gdk.KEY_KP_Space):
            self.p.toggle()
            return True
        if keyval in (Gdk.KEY_Right, Gdk.KEY_l, Gdk.KEY_n):
            self.p.next()
            return True
        if keyval in (Gdk.KEY_Left, Gdk.KEY_h, Gdk.KEY_p):
            self.p.prev()
            return True
        if keyval == Gdk.KEY_Escape:
            self.watch_id = None
            self.hide_now()
            return True
        return False

    def hide_now(self):
        self.cancel_hide()
        Layer.set_keyboard_mode(self.card, Layer.KeyboardMode.NONE)
        self.card.set_visible(False)
        self.cava.want("preview", False)
        self.srcs.want("preview", False)

    # ----- Inhalt -----
    def on_player(self, what):
        if self.card.get_visible() and what in ("track", "state", "pos"):
            self.update()

    def on_spectrum(self, vals):
        if self.card.get_visible():
            self.spec.set_vals(vals)

    def update(self):
        p, t = self.p, self.p.current
        self.cover.show(t["thumb"] if t else None)
        self.title.set_label(t["title"] if t else "nichts läuft")
        self.artist.set_label(t["artist"] if t else "musicalist")
        self.like.set_label("󰋑" if t and t.get("liked") else "󰋕")
        self.play.set_label("󰏤" if not p.paused and p.started else "󰐊")
        dur = p.dur or (t or {}).get("duration") or 0
        self.pos.set_label(f"{fmt(p.pos)} / {fmt(dur)}")
        self.seek.set_value(int(p.pos / dur * 1000) if dur else 0)
