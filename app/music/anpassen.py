"""Bearbeiten-Fenster: Knöpfe im Spieler unten und im Kino-Modus, Titelbild-Raster."""
from gi.repository import GLib, Gtk

import engine
import pixelart
import tui
from parts import _ICON, Bar, Switch, btn, chips, cls, dialog, grow
from shell import PLAYER_DEFAULT, PLAYER_NAMES
from tui import hbox, label, vbox
from widgets import big_thumb, draw_photo, fetch_pixbuf, ink_darker, notify_pixel, pixel_on, set_pixel


class AnpassenMixin:
    # ---------- Knopfleisten ----------
    def edit_bar(self, title, names, key, default, apply):
        """Knöpfe einer Leiste wählen und ordnen: names {id: text}, Einstellung key = Liste der sichtbaren."""
        lst = vbox(spacing=0)
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True, max_content_height=max(260, min(620, (self.get_height() or 800) - 200)), child=lst)
        d = dialog(self, title, sc, hbox(btn("standard", lambda: save(None)), grow(), btn("fertig", lambda: d.close(), "on"), spacing=8), width=440)

        def cur():
            v = engine.setting(key)
            return [x for x in (v if isinstance(v, list) else default) if x in names]

        def save(v):
            engine.set_setting(key, v)
            apply()
            GLib.idle_add(lambda: fill() and False)

        def move(k, step):
            c = cur()
            i = c.index(k)
            c.insert(max(0, i + step), c.pop(i))
            save(c)

        def fill():
            tui.clear(lst)
            on = cur()
            for i, k in enumerate(on + [x for x in names if x not in on]):
                up, down = btn("↑", lambda k=k: move(k, -1), "q", tip="nach vorn"), btn("↓", lambda k=k: move(k, 1), "q", tip="nach hinten")
                for b, ok in ((up, 0 < i < len(on)), (down, i < len(on) - 1)):
                    b.set_sensitive(ok)
                r = cls(hbox(label(names[k], hexpand=True), up, down, Switch(k in on, lambda v, k=k: save(cur() + [k] if v else [x for x in cur() if x != k]), names[k]), spacing=8), "rule")
                r.set_size_request(-1, 42)
                lst.append(r)
        fill()
        d.present()
        return d

    def edit_player(self):
        return self.edit_bar("knöpfe im spieler unten", PLAYER_NAMES, "player_bar", PLAYER_DEFAULT, self.apply_player_bar)

    # ---------- Titelbild-Raster ----------
    def attach_pixel_menu(self, btn):
        """Rechtsklick (oder langes Drücken) auf einen Raster-Knopf: Raster einstellen wie in der Handy-App."""
        rc = Gtk.GestureClick(button=3)
        rc.connect("pressed", lambda g, *_: (g.set_state(Gtk.EventSequenceState.CLAIMED), self.pixel_menu(btn)))
        btn.add_controller(rc)
        lp = Gtk.GestureLongPress()
        lp.connect("pressed", lambda *_: self.pixel_menu(btn))
        btn.add_controller(lp)

    def pixel_menu(self, anchor=None):
        """Titelbild-Raster einstellen: eigenes, großes Fenster (links Live-Vorschau, rechts alle Regler). Ein Popover am
        Knopf war im Kinomodus viel zu klein und trug dessen Kino-Schriften/-Farben."""
        old = getattr(self, "_pixel_dlg", None)
        if old is not None:
            old.present()
            return
        holder = vbox(spacing=8)
        timer = {"id": 0}
        preview = cls(Gtk.DrawingArea(content_width=150, content_height=150), "rastered-preview")
        sw = Switch(pixel_on(), lambda on: (set_pixel(on), preview.queue_draw()), "raster")
        top = hbox(preview, vbox(hbox(label("als raster zeigen", "h"), spacing=8), hbox(sw), label("aus = echtes foto", "m", "sm"), spacing=8, valign=Gtk.Align.CENTER), spacing=16)
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True, max_content_height=max(260, min(560, (self.get_height() or 800) - 260)), child=holder)
        dlg = dialog(self, "titelbild-raster", top, sc, hbox(btn("zurücksetzen", lambda: (pixelart.set_cfg(None), changed()), danger=True), grow(), btn("fertig", lambda: dlg.close(), "on"), spacing=8), width=540)
        dlg.set_modal(False)
        cls(dlg, "rastered")
        sample = {}

        def sample_pb():
            """Aktuelles Titelbild, sonst ein Farbverlauf zum Einstellen."""
            t = self.p.current
            if t and t.get("thumb"):
                try:
                    return fetch_pixbuf(big_thumb(t["thumb"]))
                except Exception:  # noqa: BLE001
                    pass
            if "pb" not in sample:
                import cairo
                sf = cairo.ImageSurface(cairo.FORMAT_RGB24, 160, 160)
                cx = cairo.Context(sf)
                g = cairo.RadialGradient(60, 60, 4, 80, 80, 100)
                g.add_color_stop_rgb(0, 1, 0.95, 0.7)
                g.add_color_stop_rgb(0.45, 0.8, 0.25, 0.35)
                g.add_color_stop_rgb(1, 0.05, 0.1, 0.3)
                cx.set_source(g)
                cx.paint()
                sf.flush()
                sample["pb"] = _surface_pixbuf(sf)
            return sample["pb"]

        def _surface_pixbuf(sf):
            from gi.repository import GdkPixbuf
            w, h, st = sf.get_width(), sf.get_height(), sf.get_stride()
            raw, out = bytes(sf.get_data()), bytearray(w * h * 3)
            for y in range(h):
                for x in range(w):
                    o = y * st + x * 4
                    q = (y * w + x) * 3
                    out[q], out[q + 1], out[q + 2] = raw[o + 2], raw[o + 1], raw[o]
            return GdkPixbuf.Pixbuf.new_from_bytes(__import__("gi").repository.GLib.Bytes.new(bytes(out)),
                                                   GdkPixbuf.Colorspace.RGB, False, 8, w, h, w * 3)

        def pdraw(_a, cr, w, h):
            side = min(w, h)
            ox, oy = (w - side) / 2, (h - side) / 2
            pb = sample_pb()
            c = pixelart.cfg()
            cols = tui.colors()
            bg = cols.get("background")
            if bg is not None:                      # Hintergrund wie im Player, damit Farben 1:1 stimmen
                cr.set_source_rgba(bg.red, bg.green, bg.blue, 1)
                cr.rectangle(ox, oy, side, side)
                cr.fill()
            gb = pixelart.background(c) if pixel_on() else None
            if gb:
                cr.set_source_rgba(gb[0], gb[1], gb[2], 1)
                cr.rectangle(ox, oy, side, side)
                cr.fill()
            if not pixel_on():
                draw_photo(cr, pb, ox, oy, side)
                return
            pixelart.draw(cr, pixelart.grid(pb, c["res"], c), side, c, flip=ink_darker(), x0=ox, y0=oy)
        preview.set_draw_func(pdraw)

        def changed(rebuild=True):
            if timer["id"]:
                GLib.source_remove(timer["id"])

            def go():
                timer["id"] = 0
                notify_pixel()
                return False
            preview.queue_draw()
            timer["id"] = GLib.timeout_add(150, go)       # die Titelbilder überall erst nach kurzer Pause neu zeichnen
            if rebuild:
                fill()

        def put(**kw):
            c = pixelart.cfg()
            c.update(kw)
            pixelart.set_cfg(c)
            changed(rebuild=True)

        def line(name, w):
            nm = label(name, "m")
            nm.set_size_request(104, -1)
            nm.set_valign(Gtk.Align.START if hasattr(w, "btns") else Gtk.Align.CENTER)
            w.set_hexpand(True)
            r = hbox(nm, w, spacing=6)
            r.set_size_request(-1, 32)
            holder.append(r)
            return r

        def choice(name, opts, cur, key):
            line(name, chips([(k, _ICON.sub("", n)) for k, n in opts], cur, lambda k: put(**{key: k})))

        def slider(name, key, lo, hi, fmt):
            c = pixelart.cfg()
            val = label(fmt(c[key]), "m", xalign=1)
            val.set_width_chars(6)

            def on(v):
                x = lo + v / 1000 * (hi - lo)
                x = int(round(x)) if key == "res" else round(x, 2)
                pixelart.set_cfg(dict(pixelart.cfg(), **{key: x}))
                val.set_label(fmt(x))
                changed(rebuild=False)
            m = Bar(1000, on)
            m.set_value(int((c[key] - lo) / (hi - lo) * 1000))
            line(name, m).append(val)

        def switch(name, on, key):
            r = hbox(label(name, "h", hexpand=True), Switch(on, lambda v: put(**{key: v}), name))
            r.set_size_request(-1, 32)
            holder.append(r)

        def fill():
            adj = sc.get_vadjustment()
            keep = adj.get_value()
            tui.clear(holder)
            c = pixelart.cfg()
            names = [n for n, _p in pixelart.PRESETS]
            line("vorlage", chips([(n, _ICON.sub("", n)) for n in names], next((n for n, p in pixelart.PRESETS if {k: c[k] for k in p} == p), None),
                                  lambda n: (pixelart.set_cfg(dict(pixelart.PRESETS)[n]), changed())))
            choice("form", [(k, n.split(" ", 1)[-1]) for k, n in pixelart.SHAPES], c["shape"], "shape")
            choice("farbe", pixelart.COLORS, c["color"], "color")
            if c["shape"] in ("quadrat", "punkt"):
                choice("rasterung", pixelart.DITHERS, c["dither"], "dither")
            slider("auflösung", "res", 16, 112, lambda v: str(int(v)))
            slider("punktgröße", "size", 0.25, 1.0, lambda v: f"{int(v * 100)} %")
            slider("kontrast", "contrast", -1.0, 1.0, lambda v: f"{v:+.1f}".replace(".", ","))
            switch("helligkeit ausgleichen", c["eq"], "eq")
            switch("umkehren", c["invert"], "invert")
            if c["shape"] in ("quadrat", "punkt"):
                switch("aus-punkte schwach zeigen", c["off"], "off")
            GLib.idle_add(lambda: (adj.set_value(keep), False)[1])
            preview.queue_draw()

        def closed(*_):
            self._pixel_dlg = None
            return False
        dlg.connect("close-request", closed)
        self._pixel_dlg = dlg
        fill()
        dlg.present()
