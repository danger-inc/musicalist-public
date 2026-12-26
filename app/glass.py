# Glas-Modus für Pixelblick, wallist und Notes: Fenster werden durchscheinend wie die Konsole
# (kitty: background_opacity 0.6), Hyprland zeichnet den Blur dahinter. Die Einstellung gilt für alle
# Apps gemeinsam und wird live übernommen, auch in Fenstern, die schon offen sind.
import json, os, subprocess, sys

from gi.repository import Gio, GLib, Graphene, Gtk

# Windows: Python öffnet Textdateien dort mit cp1252 – JSON mit „☑“, Umlauten in Namen usw. brach beim Speichern ab
# (UnicodeEncodeError). Alle Apps importieren glass früh, also hier einmal UTF-8 als Standard setzen.
if os.name == "nt":
    import builtins
    import io
    _open = builtins.open

    def _utf8_open(file, mode="r", buffering=-1, encoding=None, errors=None, *a, **k):
        if encoding is None and "b" not in mode:
            encoding = "utf-8"
            if errors is None and not any(c in mode for c in "wax+"):
                errors = "replace"
        return _open(file, mode, buffering, encoding, errors, *a, **k)
    builtins.open = io.open = _utf8_open

SETTINGS = os.path.expanduser("~/.config/rice-apps/settings.json")

# Windows: Glas an (alpha-Hintergrund, wie vor der Unterlage). Eingefroren ist dort nur die Unterlage (BlurMarker:
# push_copy/append_paste, GTK >= 4.22) – die bleibt unter Windows aus, siehe SUPPORTED.
AVAILABLE = True

# Nur Hintergründe werden durchsichtig; Schrift, Rahmen und Akzentfarben bleiben voll deckend.
# :not(...) sorgt dafür, dass Hover-/Aktiv-Zustände ihre volle Akzentfüllung behalten.
GLASS_CSS = """
/* backdrop-filter: GTK (ab 4.24) meldet Hyprland damit die Blur-Fläche. Ohne diese Zeile schaltet
   Hyprland den Blur hinter GTK-Fenstern ab, weil GTK sonst eine leere Blur-Fläche anmeldet.
   Aber: GTK rechnet den Blur dann zusätzlich selbst, jedes Bild über das ganze Fenster (unsichtbar, den
   sichtbaren Blur zeichnet Hyprland) – Scrollen ruckelt, große Fenster nur 30 Bilder/s. Deshalb meldet eine
   Unterlage hinter dem Inhalt (BlurMarker, siehe unten) die Fläche ohne diese Rechnung und zeichnet die Tönung
   (Farbe über die CSS-Eigenschaft color); das Fenster selbst bleibt durchsichtig.
   Fenster ohne Unterlage (Klasse glass-ul fehlt, z. B. GTK < 4.22) behalten den alten Weg. */
window.pb-window.glass:not(.glass-ul) { background-color: alpha(@background, 0.6); backdrop-filter: blur(10px); }
window.glass.glass-ul { background-color: transparent; backdrop-filter: none; }
window.glass .glass-under { color: alpha(@background, 0.6); }
.glass .card, .glass .tile, .glass .editor, .glass .canvas-frame, .glass .dropzone.loaded {
    background-color: alpha(@surface_container, 0.42);
}
.glass .dropzone { background-color: alpha(@surface_container, 0.25); }
.glass .tile.add { background-color: alpha(@surface_container, 0.2); }
.glass list.notes > row:not(:selected) { background-color: alpha(@surface_container, 0.42); }
.glass button.pb:not(:hover):not(:checked):not(:focus-visible):not(:disabled),
.glass entry.pb, .glass .chip { background-color: alpha(@background, 0.3); }
.glass button.pb:disabled { background-color: transparent; }
.glass .preview { background-color: alpha(@background, 0.82); }
.glass .badge:not(.accent) { background-color: alpha(@background, 0.6); }
button.glass-toggle { padding: 4px 11px; }
"""


def tiling_desktop():
    """Kachel-Fenstermanager (Hyprland, Sway, …) zeichnen Rahmen selbst. Überall sonst (GNOME, KDE, Windows)
    braucht das Fenster einen eigenen Rahmen zum Verschieben und Größe-Ändern."""
    env = os.environ
    if os.name == "nt":
        return False
    if env.get("HYPRLAND_INSTANCE_SIGNATURE") or env.get("SWAYSOCK") or env.get("NIRI_SOCKET"):
        return True
    desk = env.get("XDG_CURRENT_DESKTOP", "").lower()
    return any(d in desk for d in ("hyprland", "sway", "river", "niri", "wayfire", "i3", "bspwm", "qtile"))


def fit_size(w, h):
    """Startgröße auf den Bildschirm begrenzen (kleine Laptops, z. B. 1366×768: sonst ragt das Fenster über den
    Rand). Kachel-WMs bestimmen die Größe ohnehin selbst."""
    try:
        from gi.repository import Gdk
        mons = Gdk.Display.get_default().get_monitors()
        if mons.get_n_items():
            g = mons.get_item(0).get_geometry()
            w, h = min(w, int(g.width * 0.92)), min(h, int(g.height * 0.86))
    except Exception:   # noqa: BLE001 – ohne Bildschirm-Info einfach die Wunschgröße
        pass
    return w, h


def frame_window(win):
    """Kachel-WM: rahmenlos (Rahmen und Rundung kommen vom Compositor). Sonst: GTK-Rahmen mit Schatten und
    Größenänderung, aber ohne zusätzliche Titelleiste – verschoben wird über die eigene Kopfzeile."""
    if tiling_desktop():
        win.set_decorated(False)
    elif os.name == "nt":
        # Windows: echte Titelleiste (verschieben, Größe ändern, minimieren/maximieren/schließen). Mit der
        # unsichtbaren Leiste unten ließ sich das Fenster dort nicht anfassen.
        win.set_decorated(True)
        win.set_titlebar(None)
    else:
        win.set_decorated(True)
        bar = Gtk.Box(visible=False)      # unsichtbare Titelleiste: nur Rahmen, keine Standard-Leiste
        win.set_titlebar(bar)
        win.add_css_class("framed")


def win32_style(win):
    """Windows: die echte Titelleiste in den Farben des Designs (Hintergrund, Schrift, dunkel/hell) und mit runden
    Ecken (Windows 11). Die Leiste bleibt die echte – Verschieben, Ziehen an den oberen Rand (Vollbild),
    Rand-Andocken, Win+Pfeile und Minimieren/Maximieren funktionieren so von Haus aus. Fehler: still ignorieren."""
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes
        import istheme
        css, light = istheme.resolve()
        col = istheme.parse(css)
        user32, dwm = ctypes.windll.user32, ctypes.windll.dwmapi
        pid = os.getpid()
        title = win.get_title() or ""
        found = []
        EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def each(hwnd, _):
            p = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
            if p.value == pid and user32.IsWindowVisible(hwnd):
                buf = ctypes.create_unicode_buffer(256)
                user32.GetWindowTextW(hwnd, buf, 256)
                if buf.value == title:
                    found.append(hwnd)
            return True
        user32.EnumWindows(EnumProc(each), 0)

        def bgr(hexcol):                     # #rrggbb → COLORREF 0x00BBGGRR
            r, g, b = (int(hexcol[i:i + 2], 16) for i in (1, 3, 5))
            return (b << 16) | (g << 8) | r

        def attr(hwnd, what, value):
            v = ctypes.c_int(value)
            dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), what, ctypes.byref(v), 4)
        bg = col.get("background") or ("#f5f5f5" if light else "#1b1b1b")
        fg = col.get("foreground") or ("#1b1b1b" if light else "#e6e6e6")
        for hwnd in found:
            attr(hwnd, 20, 0 if light else 1)          # DWMWA_USE_IMMERSIVE_DARK_MODE (Windows 10 20H1+)
            attr(hwnd, 33, 2)                          # DWMWA_WINDOW_CORNER_PREFERENCE = rund (Windows 11)
            attr(hwnd, 34, bgr(bg))                    # DWMWA_BORDER_COLOR
            attr(hwnd, 35, bgr(bg))                    # DWMWA_CAPTION_COLOR
            attr(hwnd, 36, bgr(fg))                    # DWMWA_TEXT_COLOR
    except Exception:  # noqa: BLE001 – ältere Windows-Versionen kennen die Attribute nicht
        pass


def make_movable(win, notebook):
    """GNOME/KDE: die Titelleiste ist unsichtbar, also lässt sich das Fenster am freien Platz der Tab-Leiste
    (nicht auf Tabs, Knöpfen oder Seiteninhalt) ziehen. Kachel-WM/Windows brauchen das nicht."""
    if tiling_desktop() or os.name == "nt":
        return
    from gi.repository import Gtk
    drag = Gtk.GestureDrag(button=1)
    drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    state = {"ok": False}

    def free(x, y):
        """None: nicht ziehbar, "free": freier Platz, "tab": auf einem Reiter (die Reiter füllen die Kopfzeile,
        freien Platz gibt es kaum – sonst ließ sich das Fenster auf GNOME/KDE nicht mehr verschieben)."""
        w = notebook.pick(x, y, 0)
        pages = [notebook.get_nth_page(i) for i in range(notebook.get_n_pages())]
        kind = "free"
        while w is not None and w is not notebook:
            if isinstance(w, (Gtk.Button, Gtk.Entry, Gtk.Text, Gtk.Popover)) or w in pages:
                return None
            if w.get_css_name() == "tab":
                kind = "tab"
            w = w.get_parent()
        return kind if w is notebook else None

    def begin(g, x, y):
        state["ok"] = free(x, y)

    def update(g, dx, dy):
        if not state["ok"] or dx * dx + dy * dy < 25:
            return
        if state["ok"] == "tab" and notebook.get_n_pages() > 1 and abs(dx) >= abs(dy):
            return                              # waagerecht über mehreren Reitern = Reihenfolge ändern (Gtk), nicht das Fenster
        state["ok"] = False
        ok, sx, sy = g.get_start_point()
        pt = notebook.compute_point(win, __import__("gi").repository.Graphene.Point().init(sx, sy))
        surf = win.get_surface()
        if surf is not None and pt[0]:
            g.set_state(Gtk.EventSequenceState.CLAIMED)
            surf.begin_move(g.get_device(), 1, pt[1].x, pt[1].y, g.get_current_event_time())
    drag.connect("drag-begin", begin)
    drag.connect("drag-update", update)
    notebook.add_controller(drag)


def _hypr(*args):
    out = subprocess.run(["hyprctl", *args], capture_output=True, text=True, timeout=2).stdout
    return json.loads(out) if "-j" in args else out


def bring_here(win):
    """Hyprland: ist das Fenster schon auf einem anderen Arbeitsbereich/Bildschirm offen, wird es vor dem
    Zeigen auf den aktuellen geholt (statt dorthin zu springen). Danach win.present() aufrufen."""
    if not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") or not win.get_visible():
        return                           # ein frisch gezeigtes Fenster landet ohnehin auf dem aktuellen
    try:
        ws = _hypr("activeworkspace", "-j")
        mine = [c for c in _hypr("clients", "-j") if c.get("pid") == os.getpid() and c.get("mapped", True)]
        title = win.get_title() or ""
        hit = [c for c in mine if c.get("title") == title] or (mine if len(mine) == 1 else [])
        for c in hit[:1]:
            if c["workspace"]["id"] != ws["id"]:
                _hypr("dispatch", f'hl.dsp.window.move({{ workspace = {ws["id"]}, '
                                  f'window = "address:{c["address"]}", follow = false }})')
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        pass


def load():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def is_on():
    return AVAILABLE and bool(load().get("glass", False))


def set_on(on):
    data = load()
    data["glass"] = bool(on)
    os.makedirs(os.path.dirname(SETTINGS), exist_ok=True)
    tmp = SETTINGS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, SETTINGS)


# GTK meldet eine Blur-Fläche, wenn im Zeichenbaum ein Blur (Radius >= 20) über einem „Einfügen“ des Hintergrunds
# liegt (gsk_render_node_compute_background_blur). Die Fläche wird über die Verschiebung/Skalierung ermittelt, der
# Schwellwert aber am Radius vor der Skalierung geprüft. Also: alles auf 1/1000 verkleinert zeichnen – gemeldet wird
# die volle Fläche, gerechnet wird ein Blur mit Radius 0,024 px (praktisch nichts). Gemessen mit Scourge, halbes
# Fenster, Glas an: GPU beim Scrollen 47 % → 28 % (Glas aus: 22 %); großes Fenster 30 → 60 Bilder/s.
_TINY = 0.001
SUPPORTED = hasattr(Gtk.Snapshot, "push_copy") and hasattr(Gtk.Snapshot, "append_paste")   # GTK >= 4.22
# Der Software-Renderer (GSK_RENDERER=cairo, z. B. ricetui/musicd) kann die riesige Fläche nicht anlegen
# („drawing failure … too big“) – dann bleibt das ganze Fenster leer. Dort gilt weiter backdrop-filter aus GLASS_CSS.
if os.environ.get("GSK_RENDERER", "").strip().lower() == "cairo" or os.name == "nt" or sys.platform.startswith(("win", "cygwin", "msys")):
    SUPPORTED = False


class BlurMarker(Gtk.Widget):
    """Leere Unterlage hinter dem Fensterinhalt: meldet im Glas-Modus die Blur-Fläche und zeichnet die Tönung."""

    def do_snapshot(self, snap):
        root = self.get_root()
        if root is None or not root.has_css_class("glass"):
            return
        w, h = self.get_width(), self.get_height()
        snap.save()
        snap.scale(_TINY, _TINY)
        snap.push_copy()
        snap.push_blur(24)
        snap.append_paste(Graphene.Rect().init(0, 0, w / _TINY, h / _TINY), 0)
        snap.pop()
        snap.pop()
        snap.restore()
        snap.append_color(self.get_color(), Graphene.Rect().init(0, 0, w, h))   # Tönung erst danach (sonst doppelt)


def underlay(win):
    """Legt die Unterlage (BlurMarker) hinter den Fensterinhalt, siehe GLASS_CSS. Wird der Inhalt später
    ausgetauscht (set_child), kommt er automatisch wieder auf eine Unterlage. Mehrfach aufrufbar."""
    if not AVAILABLE or not SUPPORTED or getattr(win, "_glass_ul", False):
        return
    win._glass_ul = True
    win._glass_ov = None

    def wrap(*_):
        child = win.get_child()
        if child is None or child is win._glass_ov:
            return
        old = win._glass_ov
        if old is not None:                    # alte Unterlage steckt evtl. noch tief im neuen Inhalt: abschalten
            old.get_child().set_visible(False)
        ov = Gtk.Overlay()
        leaf = BlurMarker(can_target=False)
        leaf.add_css_class("glass-under")
        ov.set_child(leaf)
        win._glass_ov = ov
        win.set_child(ov)                      # löst child vom Fenster, danach in die Ebene darüber
        ov.add_overlay(child)
        ov.set_measure_overlay(child, True)
        win.add_css_class("glass-ul")

    win.connect("notify::child", wrap)
    wrap()


class GlassToggle(Gtk.ToggleButton):
    """Schalter für die Kopfzeile. Hält das Fenster und die Datei synchron."""

    def __init__(self, window):
        super().__init__(label="󰃝", tooltip_text="Glas-Effekt an/aus (durchscheinend wie die Konsole)",
                         valign=Gtk.Align.CENTER)
        self.add_css_class("pb")
        self.add_css_class("glass-toggle")
        self.window = window
        if not AVAILABLE:                      # Windows: unsichtbar und ohne Wirkung
            self.set_visible(False)
            window.remove_css_class("glass")
            return
        underlay(window)
        self._sync = False
        self.apply(is_on())
        self.connect("toggled", self.on_toggled)
        os.makedirs(os.path.dirname(SETTINGS), exist_ok=True)
        self.monitor = Gio.File.new_for_path(SETTINGS).monitor_file(Gio.FileMonitorFlags.NONE, None)
        self.monitor.connect("changed", lambda *_: GLib.timeout_add(80, self.reload))

    def apply(self, on):
        self._sync = True
        self.set_active(on)
        self._sync = False
        (self.window.add_css_class if on else self.window.remove_css_class)("glass")

    def on_toggled(self, *_):
        if not self._sync:
            set_on(self.get_active())
            self.apply(self.get_active())

    def reload(self):
        on = is_on()
        if on != self.window.has_css_class("glass"):
            self.apply(on)
        return False


# ---------------------------------------------------------------------------------------------------------
# Animierter Textcursor wie in kitty (cursor_trail): Ein Balken, dessen vier Ecken dem Ziel verschieden schnell
# folgen – wer viel tippt oder löscht, sieht einen dicken Schmierstreifen, der Stillstand läuft zum Strich zusammen.
# Gilt für JEDES Textfeld jedes Fensters, das glass importiert (Gtk.Text/Entry/TextView). Der GTK-eigene Cursor
# wird nur im gerade bearbeiteten Feld unsichtbar gemacht (Klasse ist-caret), alles andere bleibt unberührt.
# Abschalten: Umgebungsvariable IST_NO_CARET=1.
import math, time, weakref


def _eco():
    """Energy-saving mode (istheme.eco): animations off."""
    try:
        import istheme
        return istheme.eco()
    except Exception:      # noqa: BLE001
        return False


from gi.repository import Gdk

CARET_WIDTH = 2.0          # Breite des Balkens in Pixeln
CARET_FAST = 0.008        # Zeitkonstante (s) der vorauseilenden Ecken
CARET_SLOW = 0.10          # … der nachziehenden Ecken (je größer der Abstand, desto dicker der Streifen)
CARET_IDLE = 0.6           # Ruhe (s) bis zum Blinken
CARET_BLINK = 0.53         # Halbperiode des Blinkens (s)
_caret_cfg_cache = [0.0, True, 1.0]     # Stand, an, Stärke


def caret_cfg():
    """(an, Stärke) aus ~/.config/rice-apps/settings.json (caret_trail / caret_trail_strength in %), live alle 0,5 s."""
    c = _caret_cfg_cache
    now = time.monotonic()
    if now - c[0] > 0.5:
        c[0] = now
        d = load()
        c[1] = bool(d.get("caret_trail", True))
        try:
            c[2] = max(0.0, min(2.0, float(d.get("caret_trail_strength", 100)) / 100))
        except (TypeError, ValueError):
            c[2] = 1.0
    return c[1], c[2]


CARET_CSS = """
.ist-caret, .ist-caret text { caret-color: transparent; -gtk-secondary-caret-color: transparent; }
"""


def _caret_widget(w):
    """Ist w ein bearbeitbares Textfeld, in dem ein Cursor sichtbar ist?"""
    if isinstance(w, Gtk.Text):
        return w.get_editable()
    if isinstance(w, Gtk.TextView):
        return w.get_editable() and w.get_cursor_visible()
    return callable(getattr(w, "ist_caret", None))      # eigene Zeichenfläche mit Cursor: siehe caret_active()


def caret_active(w):
    """Für selbst gezeichnete Textfelder: True, wenn die Cursor-Ebene den Cursor übernimmt (dann nicht selbst zeichnen)."""
    root = w.get_root()
    return root is not None and getattr(root, "_ist_caret", None) is not None and not os.environ.get("IST_NO_CARET") and caret_cfg()[0]


def _caret_rect(w):
    """(Widget, x, y, h, Farbe|None) des Cursors in Koordinaten des Widgets oder None (z. B. weggescrollt).
    Eigene Zeichenflächen liefern das über w.ist_caret() -> (Widget, x, y, h, (r, g, b)) | None."""
    try:
        hook = getattr(w, "ist_caret", None)
        if callable(hook):
            return hook()
        if isinstance(w, Gtk.Text):
            r = w.compute_cursor_extents(w.get_position())[0]
            x, y, h = r.get_x(), r.get_y(), r.get_height()
        else:
            buf = w.get_buffer()
            r = w.get_iter_location(buf.get_iter_at_mark(buf.get_insert()))
            x, y = w.buffer_to_window_coords(Gtk.TextWindowType.WIDGET, r.x, r.y)
            h = r.height
    except (TypeError, ValueError, AttributeError):
        return None
    if h <= 0 or y + h < 0 or y > w.get_height() or x < -2 or x > w.get_width() + 2:
        return None
    return w, x, y, h, None


import gi

try:                                       # GTK ≥ 4.14: Spur als GPU-Pfad zeichnen statt als Cairo-Fläche über das ganze Fenster
    gi.require_version("Gsk", "4.0")
    from gi.repository import Gsk
    _CARET_PATH = hasattr(Gsk, "PathBuilder") and hasattr(Gtk.Snapshot, "append_fill")
except (ValueError, ImportError):
    _CARET_PATH = False


class CaretTrail(Gtk.Widget if _CARET_PATH else Gtk.DrawingArea):
    """Liegt als durchklickbare Ebene über dem Fensterinhalt und zeichnet den Cursor des fokussierten Textfelds."""

    if _CARET_PATH:
        __gtype_name__ = "IstCaretTrail"

        def do_snapshot(self, snap):
            if self._cur is None or not self._on:
                return
            pb = Gsk.PathBuilder.new()
            pb.move_to(*self._cur[0])
            for c in self._cur[1:]:
                pb.line_to(*c)
            pb.close()
            r, g, b, a = self._color
            col = Gdk.RGBA()
            col.red, col.green, col.blue, col.alpha = r, g, b, a
            snap.append_fill(pb.to_path(), Gsk.FillRule.WINDING, col)

    def __init__(self, win):
        super().__init__(can_target=False, can_focus=False, hexpand=True, vexpand=True)
        self._win = weakref.ref(win)
        self._tgt = None                       # (x, y, h) in eigenen Koordinaten
        self._cur = None                       # vier Ecken [[x, y] …] (oben links, oben rechts, unten rechts, unten links)
        self._dir = (0.0, 0.0)
        self._widget = None                    # weakref auf das Feld, dessen Cursor wir zeichnen
        self._moved = time.monotonic()
        self._on = True
        self._ticking = False
        self._last = 0
        self._poll_id = 0
        self._color = (0.9, 0.9, 0.9, 1.0)
        if not _CARET_PATH:
            self.set_draw_func(self._draw)
        self.set_opacity(0)                    # leer = unsichtbar: eine leere Vollfenster-Ebene kostet im Glas-Modus beim Scrollen Frames
        self._wired = False
        self.connect("map", self._start)
        self.connect("unmap", self._stop)

    # --- Abfrage des fokussierten Felds ------------------------------------------------------------------
    # Der 40-ms-Takt läuft nur, solange ein Textfeld den Fokus hat; sonst ruht er und Fokus-/Aktivwechsel des Fensters wecken ihn.
    def _start(self, *_):
        win = self._win()
        if win is not None and not self._wired:
            self._wired = True
            win.connect("notify::focus-widget", self._wake)
            win.connect("notify::is-active", self._wake)
        if not self._poll_id:
            self._poll_id = GLib.timeout_add(40, self._poll)

    def _wake(self, *_):
        if self.get_mapped() and not self._poll_id:
            self._poll_id = GLib.timeout_add(40, self._poll)

    def _stop(self, *_):
        if self._poll_id:
            GLib.source_remove(self._poll_id)
            self._poll_id = 0
        self._release()

    def _watch(self, w):
        """Cursorbewegung des Felds sofort melden (statt bis zu 40 ms auf den nächsten Takt zu warten)."""
        self._unwatch()
        src = w if isinstance(w, Gtk.Text) else (w.get_buffer() if isinstance(w, Gtk.TextView) else None)
        if src is None:
            return
        kick = lambda *_: GLib.idle_add(self._kick)
        self._watched = (src, [src.connect("notify::cursor-position", kick), src.connect("changed", kick)])

    def _unwatch(self):
        cur = getattr(self, "_watched", None)
        self._watched = None
        if cur:
            for i in cur[1]:
                try:
                    cur[0].disconnect(i)
                except TypeError:
                    pass

    def _follow_on(self):
        """Solange ein Feld den Fokus hat, jedes Bild (statt alle 40 ms) abfragen – der Cursor hinkt sonst beim Moduswechsel."""
        self._follow_until = GLib.get_monotonic_time() + 600000     # nur kurz nach Fokus/Eingabe jedes Bild, danach 40-ms-Takt
        if not getattr(self, "_following", False):
            self._following = True
            self.add_tick_callback(self._follow)

    def _follow(self, *_):
        if self._widget is None or not self._poll_id or GLib.get_monotonic_time() > getattr(self, "_follow_until", 0):
            self._following = False
            return GLib.SOURCE_REMOVE
        self._poll()
        return GLib.SOURCE_CONTINUE

    def _kick(self):
        if self._poll_id:
            self._poll()
            self._follow_on()
        return False

    def _release(self):
        self._unwatch()
        w = self._widget() if self._widget else None
        if w is not None:
            w.remove_css_class("ist-caret")
        self._widget = None
        if self._tgt is not None:
            self._tgt = self._cur = None
            self.queue_draw()
        self.set_opacity(0)

    def _poll(self):
        win = self._win()
        if win is None:
            self._poll_id = 0
            return False
        w = win.get_focus() if win.is_active() and caret_cfg()[0] else None
        if w is None or not _caret_widget(w) or not w.get_mapped() or w.get_native() is not win.get_native():
            if self._widget is not None:
                self._release()
            self._poll_id = 0              # kein Textfeld im Fokus: Takt ruht bis zum nächsten Fokuswechsel
            return False
        old = self._widget() if self._widget else None
        if old is not w:
            if old is not None:
                old.remove_css_class("ist-caret")
            w.add_css_class("ist-caret")
            self._widget = weakref.ref(w)
            self._watch(w)
            self._follow_on()
            self._cur = self._tgt = None        # anderes Feld: kein Streifen quer über das Fenster, sondern neu erscheinen
        r = _caret_rect(w)
        host = r[0] if r else w
        p = host.compute_point(self, Graphene.Point().init(r[1], r[2])) if r else None
        sw = host.get_ancestor(Gtk.ScrolledWindow) if p and p[0] else None
        if sw is not None:                      # im Scrollbereich: Cursor außerhalb des Sichtfensters bleibt unsichtbar
            b = sw.compute_bounds(self)
            if b[0] and not (b[1].get_y() - 1 <= p[1].y and p[1].y + r[3] <= b[1].get_y() + b[1].get_height() + 1):
                p = None
        if p is None or not p[0]:
            if self._tgt is not None:
                self._tgt = self._cur = None
                self.queue_draw()
            self.set_opacity(0)
            return True
        if r[4]:
            self._color = (*r[4], 1.0)
        else:
            rgba = w.get_color()
            self._color = (rgba.red, rgba.green, rgba.blue, rgba.alpha)
        tgt = (p[1].x, p[1].y, r[3])
        # Position im Text (Fensterposition + Scrollstand): bleibt sie gleich, hat nur das Scrollen den Cursor verschoben
        # (Mitscrollen, Mausrad) → ohne Schweif mitnehmen, sonst hinkt der Streifen dem Text hinterher und ruckelt
        key = (round(tgt[0], 1), round(tgt[1] + (sw.get_vadjustment().get_value() if sw is not None else 0), 1), tgt[2])
        scrolled = tgt != self._tgt and key == getattr(self, "_key", None) and self._tgt is not None
        self._key = key
        if scrolled:
            self._snap(tgt)
        elif tgt != self._tgt:
            self._retarget(tgt)
        else:
            self._blink()
        return True

    def _snap(self, tgt):
        x, y, h = self._tgt = tgt
        self._cur = [[x, y], [x + CARET_WIDTH, y], [x + CARET_WIDTH, y + h], [x, y + h]]
        self._on, self._moved = True, time.monotonic()
        self.queue_draw()

    def _retarget(self, tgt):
        now = time.monotonic()
        old, self._tgt = self._tgt, tgt
        self.set_opacity(1)
        self._moved, self._on = now, True
        x, y, h = tgt
        corners = [[x, y], [x + CARET_WIDTH, y], [x + CARET_WIDTH, y + h], [x, y + h]]
        if self._cur is None or old is None:
            self._cur = corners                 # erstes Erscheinen: kein Weg
            self.queue_draw()
            return
        dx = (x + CARET_WIDTH / 2) - sum(c[0] for c in self._cur) / 4
        dy = (y + h / 2) - sum(c[1] for c in self._cur) / 4
        n = math.hypot(dx, dy)
        if n < 1.5 or caret_cfg()[1] < 0.05:
            self._cur = corners
            self.queue_draw()
            return
        self._dir = (dx / n, dy / n)
        self._ensure_tick()

    def _blink(self):
        if self._tgt is None or self._ticking:
            return
        try:
            blink = Gtk.Settings.get_default().props.gtk_cursor_blink
        except AttributeError:
            blink = True
        idle = time.monotonic() - self._moved - CARET_IDLE
        on = True if (not blink or idle < 0) else int(idle / CARET_BLINK) % 2 == 0
        if on != self._on:
            self._on = on
            self.queue_draw()

    # --- Animation ---------------------------------------------------------------------------------------
    def _ensure_tick(self):
        if not self._ticking:
            self._ticking = True
            self._last = 0
            self.add_tick_callback(self._tick)

    def _tick(self, _w, clock):
        t = clock.get_frame_time()
        dt = min((t - self._last) / 1e6, 0.1) if self._last else 1 / 60
        self._last = t
        if self._tgt is None or self._cur is None:
            self._ticking = False
            return GLib.SOURCE_REMOVE
        x, y, h = self._tgt
        goal = [(x, y), (x + CARET_WIDTH, y), (x + CARET_WIDTH, y + h), (x, y + h)]
        if _eco():             # energy-saving mode: caret jumps instead of gliding
            self._cur = [list(g) for g in goal]
            self._on = True
            self._moved = time.monotonic()
            self.queue_draw()
            self._ticking = False
            return GLib.SOURCE_REMOVE
        f = max(caret_cfg()[1], 0.05)
        cx, cy = x + CARET_WIDTH / 2, y + h / 2
        far = 0.0
        for c, g in zip(self._cur, goal):
            # Ecken, die in Bewegungsrichtung vorn liegen, laufen schnell; die hinteren ziehen nach
            lead = (g[0] - cx) * self._dir[0] + (g[1] - cy) * self._dir[1] >= 0
            k = 1 - math.exp(-dt / ((CARET_FAST if lead else CARET_SLOW) * f))
            c[0] += (g[0] - c[0]) * k
            c[1] += (g[1] - c[1]) * k
            far = max(far, abs(g[0] - c[0]), abs(g[1] - c[1]))
        self._on = True
        self._moved = time.monotonic()
        self.queue_draw()
        if far < 0.25:
            self._cur = [list(g) for g in goal]
            self._ticking = False
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def _draw(self, _a, cr, _w, _h):
        if self._cur is None or not self._on:
            return
        r, g, b, a = self._color
        cr.set_source_rgba(r, g, b, a)
        cr.move_to(*self._cur[0])
        for c in self._cur[1:]:
            cr.line_to(*c)
        cr.close_path()
        cr.fill()


_caret_css_done = False


def _caret_attach(win):
    """Hängt die Cursor-Ebene über den Inhalt von win (einmal je Fenster)."""
    global _caret_css_done
    if getattr(win, "_ist_caret", None) is not None:
        return
    if not _caret_css_done:
        _caret_css_done = True
        prov = Gtk.CssProvider()
        prov.load_from_data(CARET_CSS.encode())
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_USER + 6)
    trail = CaretTrail(win)
    win._ist_caret = trail
    wref = weakref.ref(win)

    def host(*_):
        win = wref()
        if win is None:
            return False
        child = win.get_child()
        if child is None or trail.get_root() is win:
            return False                       # noch kein Inhalt, oder die Ebene steckt schon im Fenster
        if trail.get_parent() is not None:
            trail.get_parent().remove_overlay(trail)
        if isinstance(child, Gtk.Overlay):
            child.add_overlay(trail)
        else:
            win.set_child(None)
            ov = Gtk.Overlay()
            ov.set_child(child)
            ov.add_overlay(trail)
            win.set_child(ov)
        return False

    win.connect("notify::child", lambda *_: GLib.idle_add(host))
    host()


def _caret_scan():
    if Gdk.Display.get_default() is None:
        return True
    for win in Gtk.Window.list_toplevels():
        try:
            _caret_attach(win)
        except Exception:      # noqa: BLE001 – der Cursor ist Zierde und darf nie ein Fenster verhindern
            pass
    return True


def enable_caret():
    """Einmal je Prozess: alle (auch später geöffnete) Fenster bekommen den animierten Cursor."""
    if os.environ.get("IST_NO_CARET") or getattr(enable_caret, "done", False) or Gtk.get_major_version() < 4:
        return
    enable_caret.done = True
    GLib.timeout_add(400, _caret_scan)


# ---------- Scroll-Ende: Schattierung aus Terminal-Zeichen ----------
# Wer am Ende einer Seite weiterscrollt, sieht aus der Kante einen Verlauf aus ░ ▒ ▓ █ aufsteigen, am Mauszeiger am
# höchsten. Die Liste selbst bewegt sich nicht. Läuft ohne Überschwingen aus. Eine Ebene je Fenster (wie der Cursor),
# Scroll-Ereignisse werden im Fenster abgefangen, das ScrolledWindow unter dem Zeiger wird per pick() gesucht.
# Aus: IST_NO_ENDFX=1, Energiesparen (istheme.eco) oder "scroll_end": false in ~/.config/rice-apps/settings.json.
ENDFX_MAX = 110.0          # Zugweg (px), an dem der Widerstand fast voll ist
ENDFX_IDLE = 0.11          # s ohne Scroll-Ereignis = losgelassen
_endfx_cfg_cache = [0.0, True]


def endfx_on():
    c = _endfx_cfg_cache
    now = time.monotonic()
    if now - c[0] > 0.5:
        c[0] = now
        c[1] = bool(load().get("scroll_end", True)) and not _eco()
    return c[1]


try:
    from gi.repository import Pango
except ImportError:
    Pango = None


class EndFx(Gtk.Widget):
    __gtype_name__ = "IstEndFx"

    def __init__(self, win):
        super().__init__(can_target=False, can_focus=False, hexpand=True, vexpand=True)
        self._win = weakref.ref(win)
        self._sw = None                        # das gezogene ScrolledWindow (nur während des Zugs)
        self._area = None                      # Fläche, an deren Rand der Verlauf steht
        self._x = 0.0                          # Zugweg in px (>= 0)
        self._dir = 1                          # 1 = unteres Ende, -1 = oberes
        self._px = 0.5                         # Zeigerlage 0..1 im ScrolledWindow
        self._pos = None
        self._last_ev = 0.0
        self._t = 0
        self._ticking = False
        self._tid = 0
        self.connect("unmap", self._reset)
        self._cw = 0.0
        self._lh = 16.0
        self._lay = {}
        self.set_opacity(0)
        wr = weakref.ref(self)
        mot = Gtk.EventControllerMotion()
        mot.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        mot.connect("motion", lambda c, x, y: wr() and wr()._motion(x, y))
        win.add_controller(mot)
        sc = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
        sc.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        sc.connect("scroll", lambda c, dx, dy: wr()._scroll(c, dx, dy) if wr() else False)
        win.add_controller(sc)
        self._sc = sc

    def _motion(self, x, y):
        self._pos = (x, y)

    @staticmethod
    def _can_move(sw, dy):
        adj = sw.get_vadjustment()
        v, lo, up, pg = adj.get_value(), adj.get_lower(), adj.get_upper(), adj.get_page_size()
        return (dy > 0 and v < up - pg - 0.5) or (dy < 0 and v > lo + 0.5)

    def _scroll(self, ctrl, dx, dy):
        win = self._win()
        dbg = os.path.exists(os.path.expanduser("~/.cache/endfx-debug"))

        def log(*a):
            if dbg:
                with open("/tmp/endfx.log", "a", encoding="utf-8") as f:
                    f.write(" ".join(str(x) for x in a) + "\n")
        ev = ctrl.get_current_event()
        if ev is not None:                              # Lage direkt aus dem Ereignis (ohne vorherige Mausbewegung)
            try:
                p = ev.get_position()
                p = p[1:] if len(p) == 3 else p
                tx, ty = win.get_surface_transform()
                if math.isfinite(p[0]) and math.isfinite(p[1]):         # Scroll-Ereignisse melden oft nan
                    self._pos = (p[0] - tx, p[1] - ty)
            except Exception as e:      # noqa: BLE001
                log("pos-fehler", repr(e))
        log(type(win).__name__ if win else None, "dy", dy, "dx", dx, "pos", self._pos, "on", endfx_on())
        if win is None or dy == 0 or abs(dy) < abs(dx) or self._pos is None or not endfx_on():
            return False
        unit = 6.0 if ctrl.get_unit() == Gdk.ScrollUnit.WHEEL else 0.5
        d = min(40.0, abs(dy) * unit)
        cur = self._sw
        if self._x > 1 and cur is not None:             # läuft schon: weiterziehen oder zurückgehen
            if (dy > 0) == (self._dir > 0):
                self._pull(d)
            else:
                self._x = max(0.0, self._x - d)
                self._kick()
            self._last_ev = time.monotonic()
            return False
        w = win.pick(self._pos[0], self._pos[1], Gtk.PickFlags.DEFAULT)
        cand = None
        while w is not None:
            if isinstance(w, Gtk.ScrolledWindow) and w.get_policy()[1] != Gtk.PolicyType.NEVER:
                if self._can_move(w, dy):
                    log("kann weiter:", w.get_css_classes())
                    return False                        # irgendwo darüber/darunter geht es noch weiter
                cand = cand or w
            w = w.get_parent()
        log("kandidat", cand, "pick", type(win.pick(self._pos[0], self._pos[1], Gtk.PickFlags.DEFAULT)).__name__)
        if cand is None:
            return False
        area = getattr(win, "endfx_area", None)          # Fenster mit Spalten: die ganze Spalte statt der inneren Liste (None = kein Effekt)
        self._area = area(cand) if area else cand
        if self._area is None:
            return False
        self._sw = cand                         # stark halten (sonst stirbt der Python-Wrapper sofort); wird beim Auslaufen gelöst
        self._dir = 1 if dy > 0 else -1
        ok, r = cand.compute_bounds(win)
        self._px = min(1.0, max(0.0, (self._pos[0] - r.get_x()) / max(1.0, r.get_width()))) if ok else 0.5
        self._pull(d)
        self._last_ev = time.monotonic()
        return False

    def _pull(self, d):
        self._x = min(ENDFX_MAX * 1.2, max(0.0, self._x + d * max(0.08, 1 - self._x / ENDFX_MAX) * 0.55))
        self._kick()

    def _kick(self):
        if not self._ticking:
            self._ticking = True
            self._t = 0
            self._tid = self.add_tick_callback(self._tick)

    def _reset(self, *_):
        """Alles zurücknehmen (Fenster versteckt, Scroll-Fenster weg): sonst bliebe das letzte Bild stehen."""
        if self._tid:
            self.remove_tick_callback(self._tid)
            self._tid = 0
        self._x = 0.0
        self._sw = self._area = None
        self._ticking = False
        self.set_opacity(0)
        self.queue_draw()

    def _tick(self, w, clock):
        t = clock.get_frame_time() / 1e6
        dt = min(0.05, t - self._t) if self._t else 0.016
        self._t = t
        if time.monotonic() - self._last_ev > ENDFX_IDLE:      # losgelassen: ohne Überschwingen auslaufen
            self._x *= 0.86 ** (dt * 60)
        if self._x < 0.3 or self._sw is None or not self._sw.get_mapped():
            self._tid = 0
            self._reset()
            return GLib.SOURCE_REMOVE
        self.set_opacity(1)
        self.queue_draw()
        return GLib.SOURCE_CONTINUE

    def _visible(self, sw):
        """Sichtbarer Teil des ScrolledWindows in eigenen Koordinaten (abgeschnitten an Fenster und allen Eltern)."""
        ok, r = sw.compute_bounds(self)
        if not ok:
            return None
        w = sw.get_parent()
        while w is not None and w is not self.get_parent():
            ok, pr = w.compute_bounds(self)
            if ok:
                ok, r = r.intersection(pr)
                if not ok:
                    return None
            w = w.get_parent()
        ok, r = r.intersection(Graphene.Rect().init(0, 0, self.get_width(), self.get_height()))
        return r if ok and r.get_width() > 4 and r.get_height() > 4 else None

    def do_snapshot(self, snap):
        sw = self._sw
        if sw is None or self._x < 0.3 or Pango is None:
            return
        r = self._visible(self._area)
        win = self._win()
        if r is None or win is None or self._pos is None:
            return
        ok, pt = win.compute_point(self, Graphene.Point().init(self._pos[0], self._pos[1]))
        px = pt.x if ok else r.get_x() + r.get_width() / 2          # Zeiger in eigenen Koordinaten
        x = self._x
        amp = min(1.0, x / 40)
        if not self._lay:
            fd = Pango.FontDescription.from_string("JetBrainsMono Nerd Font, JetBrains Mono, monospace Bold")
            fd.set_absolute_size(12 * Pango.SCALE)
            for ch in "░▒▓█":
                lay = self.create_pango_layout(ch)
                lay.set_font_description(fd)
                self._lay[ch] = lay
            self._cw = max(4.0, self._lay["█"].get_size()[0] / Pango.SCALE)
            self._lh = max(8.0, self._lay["█"].get_size()[1] / Pango.SCALE)
        cw, lh = self._cw, 16.0
        cols = max(1, math.ceil(r.get_width() / cw))
        rows = int(r.get_height() / lh)
        hh = 1 + x / 26
        pc = (px - r.get_x()) / cw - 0.5                            # Spalte unter dem Zeiger
        sg = 3 + x * 0.12
        ok2, col = self.get_style_context().lookup_color("primary")
        if not ok2:
            col = self.get_color()
        ramp = " ░▒▓█"
        ty = (lh - self._lh) / 2
        snap.push_clip(r)
        for e in range(min(rows, int(hh) + 1)):
            y = r.get_y() + r.get_height() - (e + 1) * lh - 1 if self._dir > 0 else r.get_y() + e * lh + 1
            for c in range(cols):
                i = amp * math.exp(-(((c - pc) / sg) ** 2)) * max(0.0, 1 - e / hh)
                k = min(4, math.ceil(i * 4 - 0.05))
                if k <= 0:
                    continue
                cc = Gdk.RGBA()
                cc.red, cc.green, cc.blue, cc.alpha = col.red, col.green, col.blue, min(1.0, 0.35 + 0.6 * i)
                snap.save()
                snap.translate(Graphene.Point().init(r.get_x() + c * cw, y + ty))
                snap.append_layout(self._lay[ramp[k]], cc)
                snap.restore()
        snap.pop()


ENDFX_CSS = """
scrolledwindow > overshoot, scrolledwindow > overshoot.top, scrolledwindow > overshoot.bottom,
scrolledwindow > overshoot.left, scrolledwindow > overshoot.right {
    background: none; background-image: none; border: none; box-shadow: none; min-height: 0; min-width: 0; }
"""
_endfx_css_done = [False]


def _endfx_attach(win):
    if getattr(win, "_ist_endfx", None) is not None:
        return
    if not _endfx_css_done[0]:
        _endfx_css_done[0] = True
        prov = Gtk.CssProvider()
        prov.load_from_string(ENDFX_CSS) if hasattr(prov, "load_from_string") else prov.load_from_data(ENDFX_CSS.encode())
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_USER + 7)
    fx = EndFx(win)
    win._ist_endfx = fx
    wref = weakref.ref(win)

    def host(*_):
        win = wref()
        if win is None:
            return False
        child = win.get_child()
        if child is None or fx.get_root() is win:
            return False
        if fx.get_parent() is not None:
            fx.get_parent().remove_overlay(fx)
        if isinstance(child, Gtk.Overlay):
            child.add_overlay(fx)
        else:
            win.set_child(None)
            ov = Gtk.Overlay()
            ov.set_child(child)
            ov.add_overlay(fx)
            win.set_child(ov)
        return False

    win.connect("notify::child", lambda *_: GLib.idle_add(host))
    host()


def _endfx_scan():
    if Gdk.Display.get_default() is None:
        return True
    for win in Gtk.Window.list_toplevels():
        try:
            _endfx_attach(win)
        except Exception:      # noqa: BLE001 – Zierde darf nie ein Fenster verhindern
            pass
    return True


def enable_endfx():
    """Einmal je Prozess: alle (auch später geöffnete) Fenster bekommen die Scroll-Ende-Schattierung."""
    if os.environ.get("IST_NO_ENDFX") or getattr(enable_endfx, "done", False) or Gtk.get_major_version() < 4:
        return
    enable_endfx.done = True
    GLib.timeout_add(400, _endfx_scan)


# ---------- Überblendung beim Hell/Dunkel-Wechsel ----------
FADE_HOLD = 0.0           # s: altes Bild bleibt kurz voll stehen, bis die neuen Farben gezeichnet sind
FADE_TIME = 0.12          # s: Dauer der Überblendung


def theme_fade_begin():
    """Vor dem Designwechsel aufrufen: legt von jedem Fenster ein Standbild des alten Aussehens darüber.
    Gibt eine Funktion zurück, die nach dem Wechsel das Standbild ausblendet (None, wenn nichts zu tun ist)."""
    if os.environ.get("IST_NO_FADE") or Gtk.get_major_version() < 4:
        return None
    layers = []
    for win in Gtk.Window.list_toplevels():
        try:
            child = win.get_child()
            if not isinstance(child, Gtk.Overlay) or not win.get_mapped() or child.get_width() < 2:
                continue
            snap = Gtk.WidgetPaintable(widget=child).get_current_image()
            pic = Gtk.Picture(paintable=snap, can_shrink=True, can_target=False, hexpand=True, vexpand=True)
            pic.set_content_fit(Gtk.ContentFit.FILL)
            child.add_overlay(pic)
            layers.append((child, pic))
        except Exception as e:      # noqa: BLE001
            if os.environ.get("IST_FADE_DEBUG"):
                print("fade:", repr(e), flush=True)
            continue
    if os.environ.get("IST_FADE_DEBUG"):
        print("fade layers:", len(layers), [type(w.get_child()).__name__ for w in Gtk.Window.list_toplevels()], flush=True)
    if not layers:
        return None

    def start(at=0.0):
        """Ausblenden beginnen – zum Zeitpunkt `at` (Epoche), sonst sofort."""
        t0 = [None]
        go = [at <= 0]

        def tick(w, clock):
            if not go[0]:
                go[0] = time.time() >= at
                if not go[0]:
                    return GLib.SOURCE_CONTINUE
            t = clock.get_frame_time() / 1e6
            if t0[0] is None:
                t0[0] = t
            k = (t - t0[0] - FADE_HOLD) / FADE_TIME
            if k >= 1:
                for ov, pic in layers:
                    try:
                        ov.remove_overlay(pic)
                    except Exception:      # noqa: BLE001
                        pass
                return GLib.SOURCE_REMOVE
            k = min(max(k, 0.0), 1.0)
            op = 1 - (k * k * (3 - 2 * k))
            for ov, pic in layers:
                pic.set_opacity(op)
            return GLib.SOURCE_CONTINUE
        layers[0][0].add_tick_callback(tick)
    return start


enable_caret()
enable_endfx()
