# musicalist – Seite „visuals“: große Live-Visualisierung aus dem cava-Spektrum im -ist-Stil.
# Vier Modi, alles aus Zellen/Punkten wie der Rest der Suite (■-Regler, Braille-Cover, btop-Kästen):
#   orbit   – Cover als runder Halbton-Punktraster, ringsum strahlen Spektrum-Zellen, Spitzen als Punkte
#   säulen  – btop-Säulen aus ■-Zellen mit Spiegelung am Boden
#   linien  – gestaffelte Spektrum-Linien der letzten Sekunden („Unknown Pleasures“), vorne hell, hinten blass
#   matrix  – LED-Punktmatrix, Spitzen bleiben kurz stehen
# Gezeichnet wird nur, solange die Seite sichtbar ist (Tick-Callback an map/unmap). v = Modus wechseln,
# f = Vollbild ohne Rahmen (Esc zurück).
import math, time
from collections import deque

import cairo

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk, Pango, PangoCairo

import tui


def _eco():
    """Energy-saving mode (istheme.eco): animations off."""
    try:
        import istheme
        return istheme.eco()
    except Exception:      # noqa: BLE001
        return False

from tui import label, hbox, vbox

MODES = [("orbit", "orbit", "󰽥"), ("saeulen", "säulen", "󰐰"), ("linien", "linien", "󱑽"), ("matrix", "matrix", "󰝘")]

CSS = """
.vz-frame { background: @mus_field; border: 1px solid alpha(@foreground, 0.15); border-radius: 8px; padding: 14px; }
.vz-full { background: @mus_field; padding: 60px 80px; }
.vz-full .vz-frame { border: none; padding: 0; background: none; }
window.mus .vz-full .vz-title { font-size: 30px; font-weight: bold; }
window.mus .vz-full .m, window.mus .vz-full label.vz-artist { font-size: 20px; }
"""


def _mix(a, b, t):
    return (a.red + (b.red - a.red) * t, a.green + (b.green - a.green) * t, a.blue + (b.blue - a.blue) * t)


class Canvas(Gtk.DrawingArea):
    BINS = 64
    TRAIL_DT = 0.07

    def __init__(self, owner):
        super().__init__(hexpand=True, vexpand=True)
        self.owner = owner
        self.mode = "orbit"
        self.vals = [0.0] * self.BINS        # geglättet, 0–1
        self.target = [0.0] * self.BINS
        self.peaks = [0.0] * self.BINS
        self.hold = [0.0] * self.BINS        # Haltezeit der Spitzen (matrix)
        self.trail = deque(maxlen=26)        # linien: frühere Spektren als (nummer, werte)
        self.trail_t = 0.0
        self.trail_n = 0
        self._lin = None                     # linien: vorberechnete Stützstellen je Breite
        self._tiles = {}                     # matrix: Punkt-Kachel je (abstand, radius)
        self.bass = 0.0
        self.t0 = time.monotonic()
        self.last = self.t0
        self.last_draw = 0.0
        self.cover = None                    # n×n Helligkeiten 0–1 (Halbton) oder None
        self._tick = None
        self.set_draw_func(self._draw)
        self.connect("map", lambda *_: self._start())
        self.connect("unmap", lambda *_: self._stop())

    # ---------- Takt ----------
    def _start(self):
        if self._tick is None:
            self.last = time.monotonic()
            self._tick = self.add_tick_callback(self._on_tick)

    def _stop(self):
        if self._tick is not None:
            self.remove_tick_callback(self._tick)
            self._tick = None

    def set_vals(self, raw):
        n = self.BINS
        if not raw:
            self.target = [0.0] * n
            return
        m = len(raw)
        self.target = [min(1.0, raw[min(m - 1, int(i * m / n))] / 16.0) for i in range(n)]

    def _on_tick(self, _w, clock):
        now = time.monotonic()
        if _eco() and now - self.last < 1 / 12:     # energy-saving mode: ~12 images per second
            return GLib.SOURCE_CONTINUE
        dt = min(0.1, now - self.last)
        self.last = now
        k_up, k_dn = 1 - math.exp(-dt * 28), 1 - math.exp(-dt * 7)
        quiet = True
        for i in range(self.BINS):
            v, t = self.vals[i], self.target[i]
            v += (t - v) * (k_up if t > v else k_dn)
            self.vals[i] = v
            if v > 0.01 or self.peaks[i] > 0.01:
                quiet = False
            if v >= self.peaks[i]:
                self.peaks[i], self.hold[i] = v, 0.35
            elif self.hold[i] > 0:
                self.hold[i] -= dt
            else:
                self.peaks[i] = max(0.0, self.peaks[i] - dt * 0.55)
        self.bass += (sum(self.vals[:6]) / 6 - self.bass) * (1 - math.exp(-dt * 12))
        if now - self.trail_t >= self.TRAIL_DT:
            self.trail_t = now
            self.trail_n += 1
            self.trail.appendleft((self.trail_n, list(self.vals)))
        # Stille: nur noch langsam weiterdrehen (spart Strom), sonst jedes Bild
        if not quiet or now - self.last_draw > (0.1 if self.mode == "orbit" else 0.5):
            self.last_draw = now
            self.queue_draw()
        return GLib.SOURCE_CONTINUE

    # ---------- Zeichnen ----------
    def _draw(self, _a, cr, w, h):
        if w < 20 or h < 20:
            return
        c = tui.colors()
        col = {k: c.get(k) for k in ("primary", "secondary", "tertiary", "foreground", "background")}
        if any(v is None for v in col.values()):
            return
        getattr(self, "_draw_" + self.mode, self._draw_orbit)(cr, w, h, col)

    def _sym(self, i, n):
        """Spektrum gespiegelt: Bass in der Mitte, Höhen zu beiden Seiten (symmetrisch, ruhiger)."""
        half = n / 2
        d = abs(i + 0.5 - half) / half          # 0 Mitte … 1 Rand
        f = d * (self.BINS - 1)
        a = int(f)
        b = min(self.BINS - 1, a + 1)
        return self.vals[a] + (self.vals[b] - self.vals[a]) * (f - a), self.peaks[a]

    def _ring(self, i, n):
        """Für orbit: Bass oben und unten, Höhen links und rechts (zweifach symmetrisch)."""
        d = abs(math.sin(2 * math.pi * (i + 0.5) / n))
        f = d * (self.BINS - 1)
        a = int(f)
        b = min(self.BINS - 1, a + 1)
        return self.vals[a] + (self.vals[b] - self.vals[a]) * (f - a), self.peaks[a]

    def _draw_orbit(self, cr, w, h, col):
        p, ter, fg, sec = col["primary"], col["tertiary"], col["foreground"], col["secondary"]
        info_h = self.owner.info_height()
        avail_h = h - info_h - 46                    # oben Modusleiste, unten Titel frei lassen
        cx, cy = w / 2, 40 + avail_h / 2
        R0 = max(24.0, min(w / 2 - 12, avail_h / 2) / 2.62)
        R = R0 * (1 + 0.05 * self.bass)
        rot = (time.monotonic() - self.t0) * 0.06
        # Ringe im Hintergrund (btop-Raster)
        cr.set_line_width(1)
        cr.set_dash([2, 6])
        for k in range(1, 5):
            cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.07)
            cr.arc(cx, cy, R * (1.12 + 0.42 * k), 0, 2 * math.pi)
            cr.stroke()
        cr.set_dash([])
        # Cover als runder Halbton
        grid = self.cover
        n = len(grid) if grid else 30
        pitch = 2 * R / n
        for y in range(n):
            for x in range(n):
                dx, dy = (x + 0.5) * pitch - R, (y + 0.5) * pitch - R
                if dx * dx + dy * dy > R * R:
                    continue
                b = grid[y][x] if grid else 0.0
                if b > 0.04:
                    cr.set_source_rgba(p.red, p.green, p.blue, 0.35 + 0.65 * b)
                    rad = pitch * (0.16 + 0.32 * b)
                else:
                    cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.08)
                    rad = pitch * 0.14
                cr.arc(cx + dx, cy + dy, rad, 0, 2 * math.pi)
                cr.fill()
        if not grid:
            lay = self.create_pango_layout("♪")
            lay.set_font_description(Pango.FontDescription.from_string(f"{tui.FONT} Bold {int(R / 2.2)}"))
            tw, th = lay.get_pixel_size()
            cr.set_source_rgba(p.red, p.green, p.blue, 0.8)
            cr.move_to(cx - tw / 2, cy - th / 2)
            PangoCairo.show_layout(cr, lay)
        # Rand des Covers pulsiert mit dem Bass
        cr.set_line_width(1.5)
        cr.set_source_rgba(p.red, p.green, p.blue, 0.35 + 0.6 * self.bass)
        cr.arc(cx, cy, R * 1.05, 0, 2 * math.pi)
        cr.stroke()
        # Strahlen aus Zellen
        n_rays = 96
        s = max(2.5, R * 0.055)
        gap = s * 1.55
        r_in = R * 1.14
        reach = R * 1.45
        maxc = max(1, int(reach / gap))
        for i in range(n_rays):
            v, pk = self._ring(i, n_rays)
            a = -math.pi / 2 + (i + 0.5) / n_rays * 2 * math.pi + rot
            ca, sa = math.cos(a), math.sin(a)
            cells = int(v * maxc + 0.5)
            for j in range(cells):
                t = j / maxc
                rr = r_in + j * gap
                cr.set_source_rgba(*_mix(p, ter, t), 0.95 - 0.35 * t)
                cr.save()
                cr.translate(cx + ca * rr, cy + sa * rr)
                cr.rotate(a)
                cr.rectangle(-s / 2, -s / 2, s, s)
                cr.fill()
                cr.restore()
            if pk > 0.03:
                rr = r_in + pk * maxc * gap + gap * 0.3
                cr.set_source_rgba(sec.red, sec.green, sec.blue, 0.85)
                cr.arc(cx + ca * rr, cy + sa * rr, s * 0.32, 0, 2 * math.pi)
                cr.fill()
            elif cells == 0:
                cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.12)
                cr.arc(cx + ca * r_in, cy + sa * r_in, s * 0.25, 0, 2 * math.pi)
                cr.fill()

    def _draw_saeulen(self, cr, w, h, col):
        p, ter, fg = col["primary"], col["tertiary"], col["foreground"]
        info_h = self.owner.info_height()
        cell = 14 if w >= 700 else 10
        sq = cell - 4
        n = max(8, int((w - 24) // cell))
        x0 = (w - n * cell) / 2 + 2
        base = h - info_h - max(30.0, h * 0.16)
        top = 50
        rows = max(4, int((base - top) // cell))
        # Raster
        cr.set_line_width(1)
        cr.set_dash([2, 5])
        for k in (0.25, 0.5, 0.75, 1.0):
            y = base - rows * cell * k
            cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.06)
            cr.move_to(x0, y)
            cr.line_to(x0 + n * cell - 4, y)
            cr.stroke()
        cr.set_dash([])
        refl = max(0, int((h - base - 6) // cell))
        for i in range(n):
            v, pk = self._sym(i, n)
            lit = int(v * rows + 0.5)
            x = x0 + i * cell
            if lit == 0:
                cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.14)
                cr.rectangle(x, base - 3, sq, 2)
                cr.fill()
            for j in range(lit):
                t = j / rows
                cr.set_source_rgba(*_mix(p, ter, t * t), 1.0)
                cr.rectangle(x, base - (j + 1) * cell + 2, sq, sq)
                cr.fill()
            for j in range(min(lit, refl)):        # Spiegelung, nach unten ausblendend
                a = 0.16 * (1 - j / max(1, refl))
                cr.set_source_rgba(p.red, p.green, p.blue, a)
                cr.rectangle(x, base + j * cell + 4, sq, sq)
                cr.fill()
            pr = int(pk * rows + 0.5)
            if pr > lit:
                cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.85)
                cr.rectangle(x, base - pr * cell + 2, sq, max(2, sq / 3))
                cr.fill()

    def _draw_linien(self, cr, w, h, col):
        """Gestaffelte Linien. Die Linien wandern stufenlos nach hinten (Bruchteil seit der letzten Aufnahme),
        vorne liegt das Live-Spektrum – früher sprangen sie alle 70 ms eine ganze Zeile weiter (Ruckeln)."""
        p, fg, bg = col["primary"], col["foreground"], col["background"]
        info_h = self.owner.info_height()
        margin = max(40.0, w * 0.14)
        span = w - 2 * margin
        pts = 56
        bottom = h - info_h - 30
        maxlen = self.trail.maxlen
        spacing = max(6.0, (bottom - 60) / (maxlen + 4))
        amp = spacing * 5.5
        if self._lin is None or self._lin[0] != (pts, self.BINS):
            us = [q / pts for q in range(pts + 1)]
            idx = []
            for u in us:
                f = abs(u - 0.5) * 2 * (self.BINS - 1)          # Mitte = Bass
                a = int(f)
                idx.append((a, min(self.BINS - 1, a + 1), f - a, math.exp(-((u - 0.5) / 0.26) ** 2)))
            self._lin = ((pts, self.BINS), us, idx)
        _key, us, idx = self._lin
        phase = min(1.0, (time.monotonic() - self.trail_t) / self.TRAIL_DT)
        lines = [(0.0, -1, self.vals)] + [(k + phase, n, v) for k, (n, v) in enumerate(self.trail)]
        xs = [margin + u * span for u in us]
        # hinten (alt, oben) zuerst, vorne (neu, unten) zuletzt – jede Linie verdeckt die dahinter
        for off, n, vals in reversed(lines):
            if off > maxlen - 1:
                continue
            y0 = bottom - off * spacing
            age = off / (maxlen - 1)
            fade = min(1.0, (maxlen - 1 - off) / 2.0)          # hinterste Linie blendet weich aus
            wob = self._wobble(n, us)
            cr.new_path()
            cr.move_to(margin, y0)
            for q, (a, b, fr, env) in enumerate(idx):
                v = vals[a] + (vals[b] - vals[a]) * fr
                cr.line_to(xs[q], y0 - (v + wob[q]) * env * amp)
            cr.line_to(margin + span, y0)
            cr.set_source_rgba(bg.red, bg.green, bg.blue, 0.94 * fade)
            cr.fill_preserve()
            cr.set_line_width(1.6 if off < 0.5 else 1.2)
            if n < 0:
                cr.set_source_rgba(p.red, p.green, p.blue, 1.0)
            else:
                cr.set_source_rgba(*_mix(p, fg, age * 0.6), max(0.12, 0.85 - age * 0.8) * fade)
            cr.stroke()

    def _wobble(self, n, us):
        """Leichte Unruhe je Linie (auch bei Stille) – einmal je Aufnahme berechnet, nicht jedes Bild."""
        cache = self.__dict__.setdefault("_wob", {})
        key = (n % 997, len(us))
        wob = cache.get(key)
        if wob is None:
            wob = [abs(0.03 * math.sin(u * 37 + n * 1.7)) for u in us]
            if len(cache) > 64:
                cache.clear()
            cache[key] = wob
        return wob

    def _tile(self, pitch, r):
        """Ein Punkt als wiederholbares Muster (A8-Maske) – statt tausender einzelner Kreise pro Bild."""
        key = (pitch, round(r, 2))
        pat = self._tiles.get(key)
        if pat is None:
            surf = cairo.ImageSurface(cairo.FORMAT_A8, pitch, pitch)
            c = cairo.Context(surf)
            c.arc(pitch / 2, pitch / 2, r, 0, 2 * math.pi)
            c.fill()
            pat = cairo.SurfacePattern(surf)
            pat.set_extend(cairo.EXTEND_REPEAT)
            pat.set_filter(cairo.FILTER_NEAREST)
            if len(self._tiles) > 8:
                self._tiles.clear()
            self._tiles[key] = pat
        return pat

    def _draw_matrix(self, cr, w, h, col):
        p, ter, fg, sec = col["primary"], col["tertiary"], col["foreground"], col["secondary"]
        info_h = self.owner.info_height()
        pitch = 13 if w >= 700 else 10
        n = max(8, int((w - 30) // pitch))
        top, bottom = 52, h - info_h - 24
        rows = max(4, int((bottom - top) // pitch))
        left = round((w - n * pitch) / 2)            # ganze Pixel: Muster und Raster liegen deckungsgleich
        bottom = round(bottom)
        gtop = bottom - rows * pitch
        r = pitch * 0.34
        # unbeleuchtete Punkte: ein Muster über das ganze Raster
        small, big = self._tile(pitch, r * 0.7), self._tile(pitch, r)
        for pat in (small, big):
            pat.set_matrix(cairo.Matrix(x0=-left, y0=-gtop))
        cr.save()
        cr.rectangle(left, gtop, n * pitch, rows * pitch)
        cr.clip()
        cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.06)
        cr.mask(small)
        cr.restore()
        # beleuchtete Säulen: Rechtecke als Ausschnitt, Farbverlauf unten → oben durch die Punkt-Maske
        peaks = []
        cr.save()
        cr.new_path()
        any_lit = False
        for i in range(n):
            v, pk = self._sym(i, n)
            lit = int(v * rows + 0.5)
            pr = int(pk * rows + 0.5)
            x = left + i * pitch
            if lit:
                cr.rectangle(x, bottom - lit * pitch, pitch, lit * pitch)
                any_lit = True
            if pr > lit:
                peaks.append((x + pitch / 2, bottom - (pr - 1) * pitch - pitch / 2))
        if any_lit:
            cr.clip()
            grad = cairo.LinearGradient(0, bottom, 0, gtop)
            grad.add_color_stop_rgba(0, p.red, p.green, p.blue, 0.75)
            grad.add_color_stop_rgba(1, ter.red, ter.green, ter.blue, 1.0)
            cr.set_source(grad)
            cr.mask(big)
        cr.restore()
        if peaks:
            cr.set_source_rgba(sec.red, sec.green, sec.blue, 0.9)
            for x, y in peaks:
                cr.new_sub_path()
                cr.arc(x, y, r, 0, 2 * math.pi)
            cr.fill()


class Visuals(Gtk.Box):
    """Ansicht „visuals“: Moduswahl, Leinwand, im Vollbild darunter der Titel. cover_grid(url, n) → Raster."""

    def __init__(self, player, cava, cover_grid, get_mode, set_mode, on_focus):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=14, hexpand=True, vexpand=True)
        from parts import Pic, btn, chips, cls, grow, margins
        self.p, self.cava, self.cover_grid, self.set_mode_pref, self.on_focus = player, cava, cover_grid, set_mode, on_focus
        self.cls, self.full, self._hide_id, self.url = cls, False, None, None
        self.canvas = Canvas(self)
        self.chips = chips([(m, f"{icon} {name}") for m, name, icon in MODES], None, self.set_mode)
        self.note = label("verschwindet nach 2 s", "m")
        self.esc = btn("esc", lambda: self.on_focus(False), tip="vollbild beenden")
        self.top = hbox(self.chips, grow(), self.note, self.esc, spacing=14)
        self.chips.set_hexpand(False)
        self.frame = cls(Gtk.Box(vexpand=True), "vz-frame")
        self.frame.append(self.canvas)
        self.foot = margins(hbox(label("v wechselt den modus", "m", "sm", hexpand=True), btn("󰊓 vollbild  f", lambda: self.on_focus(True)), spacing=8), 0, 0, 14)
        self.pic, self.title, self.artist, self.time = Pic(76), label("", "vz-title", ellipsize=True), label("", "m", "vz-artist", ellipsize=True), label("", "m")
        self.info = hbox(self.pic, vbox(self.title, self.artist, spacing=0, hexpand=True, valign=Gtk.Align.CENTER), self.time, spacing=20)
        for w in (self.top, self.frame, self.foot, self.info):
            self.append(w)
        mo = Gtk.EventControllerMotion()
        mo.connect("motion", self._motion)
        self.add_controller(mo)
        self.connect("map", lambda *_: self.cava.want("visuals", True))
        self.connect("unmap", lambda *_: self.cava.want("visuals", False))
        self.set_mode(get_mode() if get_mode() in self.chips.btns else "orbit", save=False)
        self.set_full(False)

    def set_full(self, on):
        self.full = on
        self.cls(self, "vz-full", on=on)
        for w in (self.note, self.esc, self.info):
            w.set_visible(on)
        self.foot.set_visible(not on)
        self._controls(True)
        if on:
            self._motion()

    def _controls(self, on):
        for w in (self.top, self.info):
            w.set_opacity(1 if on else 0)
        self.set_cursor_from_name(None if on else "none")

    def _motion(self, *_):
        """Im Vollbild: Leiste und Titel nur zeigen, solange sich die Maus bewegt (2 s)."""
        if not self.full:
            return
        self._controls(True)
        if self._hide_id:
            GLib.source_remove(self._hide_id)

        def hide():
            self._hide_id = None
            if self.full:
                self._controls(False)
            return False
        self._hide_id = GLib.timeout_add(2000, hide)

    def info_height(self):
        return 0

    def set_mode(self, mode, save=True):
        self.canvas.mode = mode
        self.chips.set(mode)
        if save:
            self.set_mode_pref(mode)
        self.canvas.queue_draw()

    def cycle(self):
        ids = [m[0] for m in MODES]
        self.set_mode(ids[(ids.index(self.canvas.mode) + 1) % len(ids)])
        self._motion()

    def on_spectrum(self, vals):
        if self.canvas.get_mapped():
            self.canvas.set_vals(vals)

    def update_track(self):
        t = self.p.current
        self.title.set_label(t["title"] if t else "nichts läuft")
        self.artist.set_label(t["artist"] if t else "")
        url = t.get("thumb") if t else None
        self.pic.show(url)
        if url != self.url:
            self.url = url
            self.canvas.cover = None
            if url:
                def done(res, url=url):
                    if self.url == url and isinstance(res, list):
                        self.canvas.cover = res
                        self.canvas.queue_draw()
                tui.background(self.cover_grid, url, 34, done=done)
        self.update_pos()

    def update_pos(self):
        from engine import fmt
        self.time.set_label(f"{fmt(self.p.pos)} / {fmt(self.p.dur or (self.p.current or {}).get('duration') or 0)}")
