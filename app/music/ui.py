# musicalist – Oberfläche: Hauptfenster (Tabs jetzt/warteschlange/bibliothek/lyrics/visuals/suchen) und die
# Vorschau-Karte unten mittig (erscheint, wenn die Maus an den unteren Bildschirmrand in der Mitte fährt).
# Alles im TUI-Stil aus ../tui.py: Cover als Braille-Pixelbild, Spektrum aus ▁▂▃▅▇ (cava), ■-Regler.
import json, math, os, socket, subprocess, threading, time

import gi
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Graphene, Gtk, GObject
try:   # nur für die Vorschau-Karte; ohne gtk4-layer-shell (oder unter GNOME/X11) läuft der Player trotzdem
    gi.require_version("Gtk4LayerShell", "1.0")
    from gi.repository import Gtk4LayerShell as Layer
except (ImportError, ValueError):
    Layer = None
import shutil

import tui
import istheme
from tui import label, hbox, vbox
import engine
from engine import fmt
import songmenu
import sources
import tv
import crowns
import verlauf
import usage
import visuals
from widgets import Layer, Cover, halftone, preview_supported
import rows
import settings_page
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
from shell import ShellMixin, NAV, VIEWS
from parts import CSS as PARTS_CSS, Bar, Pic, btn, dialog, tones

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
button.mini { padding: 0 6px; border-radius: 4px; color: alpha(@foreground, 0.7); background: none; border: none;
    box-shadow: none; min-height: 0; min-width: 0; }
button.mini:hover { background-color: @primary; color: @on_primary; }
.loginbox { padding: 6px 0; }
/* ganz durchsichtig (none/transparent) bringt die Layer-Größe durcheinander (200×200) – 1 % reicht */
window.preview-trigger { background-color: rgba(0, 0, 0, 0.01); }
window.preview { background: none; backdrop-filter: blur(10px); }
.pcard { background-color: alpha(@background, 0.92); border: 1px solid alpha(@foreground, 0.12); border-radius: 10px; padding: 14px 18px; color: @foreground; }
.pcard label { font-family: "JetBrainsMono Nerd Font", "JetBrains Mono", "Notes Icons", monospace; }
.pcard .np-title { font-size: 18px; }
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
""" + sources.CSS + songmenu.CSS + crowns.CSS + PARTS_CSS + visuals.CSS + settings_page.CSS






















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


def click_through(pop, *_):
    """Klick neben ein offenes Menü: GTK schließt es nur und schluckt den Klick. Hier geht er an den Knopf darunter weiter
    (außer an den, der das Menü geöffnet hat – der schließt es)."""
    host = pop.get_parent()
    nat = host.get_native() if host is not None else None
    seat = Gdk.Display.get_default().get_default_seat()
    if nat is None or nat.get_surface() is None or seat is None:
        return True
    ok, x, y, mask = nat.get_surface().get_device_position(seat.get_pointer())
    if not ok or not mask & Gdk.ModifierType.BUTTON1_MASK:       # per Esc, Auswahl oder Programm geschlossen
        return True
    tx, ty = nat.get_surface_transform()
    w = nat.pick(x - tx, y - ty, Gtk.PickFlags.DEFAULT)
    if w is not None and isinstance(host, Gtk.MenuButton) and w.is_ancestor(host):
        return True
    while w is not None and w is not host:
        if isinstance(w, (Gtk.Button, Gtk.CheckButton, Gtk.Switch, Gtk.Text)):
            def go(w=w):
                if w.get_mapped() and w.is_sensitive():
                    w.emit("clicked") if isinstance(w, Gtk.Button) else w.grab_focus() if isinstance(w, Gtk.Text) else w.activate()
                return False
            GLib.idle_add(go)
            break
        w = w.get_parent()
    return True


class MusicWindow(ShellMixin, SettingsMixin, QueueMixin, SearchMixin, LibraryMixin, FriendsMixin, AnpassenMixin, LyricsMixin, SoundMixin, StatsMixin,
                  StartMixin, tui.TuiWindow):
    APP_ID = "de.invincible.Music"
    ESC_CLOSES = False          # Esc soll den Player nicht zumachen (nur Tastenkürzel aus der Config / q / ✕)

    def __init__(self, app, player, cava, srcs):
        super().__init__(app, "󰝚 musicalist", [], size=(1280, 820), hints=())
        self.p, self.cava, self.srcs = player, cava, srcs
        self.songs = songmenu.SongMenus(self)
        GObject.add_emission_hook(Gtk.Button, "clicked", _count_click)
        Gtk.Popover()                          # die Klasse muss geladen sein, sonst kennt GObject das Signal noch nicht
        GObject.add_emission_hook(Gtk.Popover, "closed", click_through)
        rows.set_hooks(self.open_artist, player.offline.has, self.warm_artist)
        css = Gtk.CssProvider()
        css.load_from_string(CSS)
        tones(self.theme.light)
        self.theme.listeners.append(lambda: tones(self.theme.light))
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
        self.account = None
        self.login_expired = False
        GLib.timeout_add_seconds(4, self.rescan_local)       # Musikordner im Hintergrund einlesen
        self.lyrics_vid = None
        self.lyric_lines = []
        self.detail_tracks = []
        self.focus_mode = self.tv_on = self._shown = False
        self._tv_cookie, self._tv_back = 0, "start"
        self.detail_key, self.detail_names = None, {}
        self.detail_pool, self.editable_ids, self.local_scanned = None, set(), False
        self.nav_back, self.nav_cur, self._nav_id, self._nav_skip = [], ("tab", "start"), None, False
        self.add_changelog("musicalist", os.path.dirname(os.path.realpath(__file__)))
        GLib.timeout_add_seconds(25, self._update_tick, True)           # „ab und an“ nach Updates sehen → Popup

        self.build_shell()
        self.build_start()
        self.build_discover()
        self.build_lib()
        self.build_stats()
        self.build_friends()
        self.build_jam()
        self.build_search()
        self.build_now()
        self.build_queue()
        self.build_lyrics()
        self.build_visuals()
        self.drawer = verlauf.HistoryView(self, player)
        self.add_view("history", self.drawer.widget, scroll=False)
        self.build_tv()
        self.build_settings()
        self.drawer.set_enabled(engine.setting("history"))
        self.nav_track_scroll()
        self.update_badges()
        GLib.timeout_add_seconds(5, self.update_badges)

        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.on_key)
        self.add_controller(keys)
        self.on_refresh = self.refresh_account
        player.ctx_fn = self.play_ctx            # Quelle neu gestarteter Titel fürs Hörprotokoll

        player.listeners.append(self.on_player)
        cava.listeners.append(self.on_spectrum)
        self._spec_state = self.spec_on()
        GLib.timeout_add_seconds(1, self._eco_poll)      # Energiesparmodus an/aus: Spektrum folgt
        self.show_view("now")
        self.show_tab("start")
        self.update_track()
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

            def ok(*_):
                ac.dismiss_notice(n)
                self._notice_dlg = None
                dlg.destroy()
                GLib.idle_add(self._notices_changed)
            more = len(ac.notices) - 1
            dlg = dialog(self, n.get("title") or "mitteilung", label(n["body"], "m", wrap=True) if n.get("body") else None,
                         label(f"noch {more} weitere", "m", "sm") if more else None, btn("ok", ok, "on"))
            dlg.connect("close-request", lambda *_: (ok(), True)[1])
            self._notice_dlg = dlg
            dlg.present()
        return False

    # ---------- Updates ----------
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

    # ---------- Navigation (2-Finger-Zurück) ----------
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
        if loc[0] == "fr" and loc[1] == "top":
            return "top-liste"
        if loc[0] == "fr" and loc[1] == "me":
            return "mein profil"
        if loc[0] == "fr":
            fx = next((x for x in (self.fr.friends if self.fr else []) if x["secret"] == loc[2]), None)
            return (fx["name"] if fx else "freunde") + (" · profil" if loc[1] == "profile" else "")
        return {**{t: n for t, _g, n in NAV + VIEWS}, "search": "suchen", "settings": "einstellungen"}.get(loc[1], loc[1])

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
        return ({"lib": "bibliothek", "queue": "warteschlange", "stats": "analyse", "discover": "entdecken"}.get(tab, "jetzt"), "")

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
        if loc == ("tab", "start"):
            self.nav_back = []                 # Seite 1 ist immer das Ende der Zurück-Kette
        elif not skip and (not self.nav_back or self.nav_back[-1] != self.nav_cur):
            self.nav_back.append(self.nav_cur)
            del self.nav_back[:-40]
        self.nav_cur = loc
        return False

    def nav_can_back(self):
        return self.focus_mode or self.nav_loc() != ("tab", "start")

    def _nav_next(self, pop):
        cur = self.nav_loc()
        stack = self.nav_back if pop else list(self.nav_back)
        while stack:
            loc = stack.pop()
            if loc != cur:
                return loc
        return ("tab", "start")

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
    nav_opening = False          # Seite wird gerade per zurück/vor geöffnet: Stand von vorhin zeigen, nicht neu laden

    def _page_scroller(self, name):
        if name == "friends":
            return self.friends_page if self.friends_page.get_visible() else self.fr_list_sc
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
        self._nav_pos, self._scroll_gen, self._scroll_hold = {}, 0, 0.0
        for sw in [self._page_scroller(t) for t in [n[0] for n in NAV] + ["search", "settings"]] + [self.friends_page]:
            if isinstance(sw, Gtk.ScrolledWindow):
                sw.get_vadjustment().connect("value-changed", lambda a, sw=sw: self._nav_rec(sw, a))

    def _nav_rec(self, sw, adj):
        if sw.get_mapped() and self._nav_id is None and time.monotonic() > self._scroll_hold:
            self._nav_pos[self.nav_loc()] = adj.get_value()

    def scroll_to(self, sw, pos):
        """Scrollstand setzen, sobald der Inhalt hoch genug ist (inf = Ende), also ohne sichtbaren Sprung. Wer selbst scrollt, gewinnt."""
        self._scroll_gen += 1
        gen, a = self._scroll_gen, sw.get_vadjustment()
        end = time.monotonic() + 1.5
        self._scroll_hold = end                     # bis dahin nichts als eigenen Scrollstand merken
        st = {"n": 0, "set": None}

        def tick(*_):
            if gen != self._scroll_gen:
                return False
            top = max(0.0, a.get_upper() - a.get_page_size())
            mine = st["set"] is None or abs(a.get_value() - min(st["set"], top)) <= 1
            if mine:
                st["set"] = min(pos, top)
                a.set_value(st["set"])
                st["n"] += 1
                if (st["n"] < 6 or top < pos != float("inf")) and time.monotonic() < end:
                    return True
            self._scroll_hold = 0.0
            return False
        if tick():
            sw.add_tick_callback(tick)

    def _nav_restore(self, loc):
        sw = self._page_scroller(self.current_tab() or "now")
        if isinstance(sw, Gtk.ScrolledWindow) and loc[:2] != ("fr", "chat"):     # ein Chat steht immer am Ende
            self.scroll_to(sw, self._nav_pos.get(loc, 0.0))

    def _nav_open(self, loc):
        self.nav_opening = True
        try:
            self._nav_open0(loc)
        finally:
            self.nav_opening = False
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
        self.lib_stack.set_visible_child_name("home")
        self.show_tab("lib")
        self.nav_note()
        self._nav_restore(("tab", "lib"))        # Übersicht und Listen teilen sich eine Scrollfläche

    # ---------- visuals ----------
    def build_visuals(self):
        self.visuals = visuals.Visuals(self.p, self.cava, halftone, lambda: engine.setting("visual"),
                                       lambda m: engine.set_setting("visual", m), self.toggle_focus)
        self.add_view("visuals", self.visuals, scroll=False)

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
        """Kino-Modus: Vollbild-Ansicht für den Fernseher (tv.py); aus: zurück zur Seite davor."""
        on = bool(on)
        if on == self.tv_on:
            return
        if on and self.focus_mode:
            self.toggle_focus(False)
        self.tv_on = on
        if on:
            self._tv_back = self.stack.get_visible_child_name()
            self.stack.set_visible_child_name("tv")
            self.fullscreen()
            self.tv.refresh_all()
            self.tv.resize(self.get_width(), self.get_height())
            try:                                    # Bildschirm nicht abdunkeln/sperren, solange der Kino-Modus läuft
                self._tv_cookie = self.get_application().inhibit(self, Gtk.ApplicationInhibitFlags.IDLE, "kino-modus")
            except Exception:  # noqa: BLE001 – ohne Inhibit läuft der Modus trotzdem
                self._tv_cookie = 0
        else:
            self.unfullscreen()
            self.stack.set_visible_child_name(self._tv_back)
            if self._tv_cookie:
                try:
                    self.get_application().uninhibit(self._tv_cookie)
                except Exception:  # noqa: BLE001
                    pass
                self._tv_cookie = 0
        self.sync_side()
        self.sync_cava()
        self.view_opened()

    def say(self, text, error=False, seconds=6):
        if error:
            usage.error("fehlermeldung")
        tui.TuiWindow.say(self, text, error, seconds)
        if getattr(self, "tv_on", False):
            self.tv.toast(text, error, seconds)

    def on_spectrum(self, vals):
        if self.get_visible():
            if self.tv_on:
                self.tv.on_spectrum(vals)
            elif self.view_shown("visuals"):
                self.visuals.on_spectrum(vals)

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
            self.update_queue()
        elif what == "queue":
            self.update_queue()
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

    # ---------- Fenster ----------
    def spec_on(self):
        """Live-Spektrum im Kino-Modus: im Energiesparmodus aus (Einstellung „eco_spec“ hält es an)."""
        return not istheme.eco() or bool(engine.setting("eco_spec"))

    def sync_cava(self):
        # cava läuft nur, solange es jemand sieht: Kino-Modus oder die Ansicht „visuals“
        self.cava.want("window", self._shown and (self.view_shown("visuals") or self.tv_on and self.spec_on()))

    def _eco_poll(self):
        on = self.spec_on()
        if on != self._spec_state:
            self._spec_state = on
            self.sync_cava()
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

    def _key(self, c, kv, code, state):
        """Vor tui.TuiWindow._key (das Esc sonst immer schluckt): Vollbild/Leiste schließen."""
        if state & Gdk.ModifierType.ALT_MASK and not state & Gdk.ModifierType.CONTROL_MASK:
            # Alt+1…6 wechselt den Tab immer – auch während man im Suchfeld tippt
            i = kv - Gdk.KEY_1
            if 0 <= i < len(NAV):
                if isinstance(self.get_focus(), (Gtk.Text, Gtk.Entry, Gtk.TextView)):
                    self.set_focus(None)
                self.go(NAV[i][0])
                return True
        if self.tv_on and kv == Gdk.KEY_Escape:
            self.tv_mode(False)
            return True
        if kv == Gdk.KEY_Escape and getattr(self, "focus_mode", False):
            self.toggle_focus(False)
            return True
        if kv == Gdk.KEY_Escape and not isinstance(self.get_focus(), (Gtk.Text, Gtk.Entry, Gtk.TextView)) and self.current_tab() == "settings":
            self.close_settings()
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
            self.show_view("now" if self.view_shown("history") else "history")
        elif kv == Gdk.KEY_a:
            if self.p.current:
                anchor = self.pl_btn if self.pl_btn.get_mapped() else self.pl_add if self.pl_add.get_mapped() else self.statusbar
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
        elif kv == Gdk.KEY_f and self.view_shown("visuals"):
            self.toggle_focus()
        elif kv == Gdk.KEY_v and self.view_shown("visuals"):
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
    WIDTH = 600

    def __init__(self, app, player, cava, open_player, srcs, desk=False):
        self.p, self.cava, self.open_player, self.srcs = player, cava, open_player, srcs
        self.show_id = self.hide_id = self.watch_id = None
        self.outside_ms = 0
        self.desk = desk
        if desk:                       # Anzeige auf dem Hintergrundbild: nur die Karte, immer da
            self.trigger = None
            self.build_card(app)
            self.p.listeners.append(self.on_player)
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
        self.card.set_default_size(300 if desk else self.WIDTH, 1)     # sonst ist die Fläche teils zu hoch (leerer Rest unten)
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

        box = vbox(spacing=10)
        box.add_css_class("pcard")
        box.set_size_request(300 if desk else self.WIDTH, -1)
        self.cover = Pic(64 if desk else 76, None, "󰝚")
        self.title = label("", "np-title", ellipsize=True)
        self.artist = label("", "m", ellipsize=True)
        for lb in (self.title, self.artist):
            lb.set_max_width_chars(1)
            lb.set_hexpand(True)
        self.seek = Bar(1000, lambda v: self.p.dur and self.p.seek(v / 1000 * self.p.dur), scroll="h", focus_line=False)
        self.pos, self.dur = label("", "m"), label("", "m")
        text = vbox(self.title, self.artist, hbox(None if desk else self.pos, self.seek, None if desk else self.dur, spacing=10), spacing=5 if desk else 6, hexpand=True,
                    valign=Gtk.Align.CENTER)
        row = hbox(self.cover, text, spacing=12)
        for w in (self.cover, self.title, self.artist):
            c = Gtk.GestureClick()
            c.connect("released", lambda *_: (self.desk or self.hide(), self.open_player()))
            w.add_controller(c)
            w.set_cursor_from_name("pointer")
        self.title.set_tooltip_text("musicalist öffnen")
        self.like = btn("󰋕", lambda: self.p.like(), "q", tip="gefällt mir")
        self.prev, self.next = btn("󰒮", self.p.prev, tip="zurück"), btn("󰒭", lambda: self.p.next(), tip="weiter")
        self.play = btn("󰐊", self.p.toggle, "on", tip="play / pause")
        box.append(row)
        # Was sonst gerade Ton macht (früher das mpris-Modul in der Waybar)
        if not desk:                   # auf dem Hintergrund nicht: das hieße dauernd pactl abfragen
            ctl = hbox(self.like, self.prev, self.play, self.next, spacing=10, valign=Gtk.Align.CENTER)
            row.append(ctl)
            box.append(label("leertaste, ← → funktionieren", "m", "sm"))
            self.src_list = sources.SourceList(self.srcs, limit=3)
            self.src_list.add_css_class("src-sep")
            box.append(self.src_list)
        self.card.add_css_class("mus")
        self.card.set_child(box)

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
        self.srcs.want("preview", False)

    # ----- Inhalt -----
    def on_player(self, what):
        if self.card.get_visible() and what in ("track", "state", "pos"):
            self.update()

    def update(self):
        p, t = self.p, self.p.current
        self.cover.show(t["thumb"] if t else None)
        self.title.set_label(t["title"] if t else "nichts läuft")
        self.artist.set_label(t["artist"] if t else "musicalist")
        self.like.set_label("󰋑" if t and t.get("liked") else "󰋕")
        self.play.set_label("󰏤" if not p.paused and p.started else "󰐊")
        dur = p.dur or (t or {}).get("duration") or 0
        self.pos.set_label(fmt(p.pos))
        self.dur.set_label(fmt(dur))
        self.seek.set_value(int(p.pos / dur * 1000) if dur else 0)
