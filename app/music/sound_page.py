# musicalist – Klang-Menü (Teil von MusicWindow, siehe ui.py): Überblendung und Equalizer.
from gi.repository import GLib, Gtk

import audiofx
import engine
import tui
from parts import Bar, Switch, btn, chips, cls, grow, margins
from tui import hbox, label, vbox


class SoundMixin:
    EQ_DEBOUNCE_MS = 150

    def sound_menu(self, anchor=None):
        p = self.p
        anchor = anchor if isinstance(anchor, Gtk.Widget) else self.sound_btn if self.sound_btn.get_mapped() else self.statusbar
        pop = self.songs._popover(anchor)
        pop.set_position(Gtk.PositionType.TOP)      # hoch: nach oben aufgehen, dort ist Platz
        st = {"eq": dict(p.eq, gains=list(p.eq["gains"])), "id": None, "paint": False}
        xl = label("", "m", xalign=1)
        xl.set_width_chars(4)

        def cross(v):
            xl.set_label(f"{v} s" if v else "aus")
        cf = Bar(audiofx.CROSSFADE_CHOICES[-1][0], lambda v: (cross(v), p.set_crossfade(v)))
        cf.set_value(int(engine.setting("crossfade") or 0))
        cf.set_tooltip_text("der nächste titel startet unter dem ende des laufenden, wenn er schon geladen ist")
        cross(int(engine.setting("crossfade") or 0))
        sliders = []

        def commit():
            st["id"] = None
            p.set_eq(st["eq"])
            return False

        def changed():                       # entprellt: beim Ziehen nicht jede Stufe an mpv schicken
            if st["id"] is not None:
                GLib.source_remove(st["id"])
            st["id"] = GLib.timeout_add(self.EQ_DEBOUNCE_MS, commit)

        def customs():
            return dict(engine.setting("eq_custom") or {})

        def paint():
            st["paint"] = True
            for i, s in enumerate(sliders):
                s.set_value(st["eq"]["gains"][i] if i < 10 else st["eq"]["pre"])
            st["paint"] = False
            mark()

        def mark():
            name = audiofx.preset_name(st["eq"]["gains"], customs())
            presets.set(name)
            delb.set_visible(name in customs())

        def on_preset(name):
            st["eq"]["gains"] = [float(x) for x in audiofx.all_presets(customs())[name]]
            st["eq"]["on"] = True
            chk.set_active(True)
            paint()
            changed()

        def on_band(i, s):
            g = float(round(s.get_value()))
            s.set_tooltip_text(f"{g:+.0f} dB")
            if st["paint"]:
                return
            if i < 10:
                st["eq"]["gains"][i] = g
                mark()
            else:
                st["eq"]["pre"] = g
            st["eq"]["on"] = True
            chk.set_active(True)
            changed()

        chk = Switch(st["eq"]["on"], lambda on: (st["eq"].update(on=on), changed()), "equalizer")
        slot = vbox()
        presets = None

        def fill_presets():
            nonlocal presets
            tui.clear(slot)
            presets = chips([(n, n) for n in audiofx.all_presets(customs())], None, on_preset)
            slot.append(presets)
        bands = hbox(spacing=4, homogeneous=True)
        for i in range(11):
            s = cls(Gtk.Scale.new_with_range(Gtk.Orientation.VERTICAL, -audiofx.GAIN_MAX, audiofx.GAIN_MAX, 1), "vsl", "knob")
            s.set_inverted(True)
            s.set_draw_value(False)
            s.set_size_request(30, 150)
            s.set_halign(Gtk.Align.CENTER)
            name = audiofx.LABELS[i] if i < 10 else "vor"
            s.update_property([Gtk.AccessibleProperty.LABEL], [name + (" hertz" if i < 10 else "verstärker")])
            s.connect("value-changed", lambda s, i=i: on_band(i, s))
            sliders.append(s)
            bands.append(vbox(s, label(name, "m", "xs", xalign=0.5), spacing=5))
        namee = tui.Entry("name")
        namee.set_hexpand(True)

        def save_custom():
            if not namee.get_visible():
                namee.set_visible(True)
                return namee.grab_focus()
            n = namee.get_text().strip()[:24]
            if not n or n in audiofx.PRESETS:
                return self.say("bitte einen eigenen namen eingeben (nicht „flach“, „rock“ …)", error=True)
            engine.set_setting("eq_custom", dict(customs(), **{n: [float(g) for g in st["eq"]["gains"]]}))
            namee.set_text("")
            namee.set_visible(False)
            fill_presets()
            mark()
            self.say(f"vorlage „{n}“ gespeichert")

        def drop():
            n = audiofx.preset_name(st["eq"]["gains"], customs())
            engine.set_setting("eq_custom", {k: v for k, v in customs().items() if k != n})
            fill_presets()
            mark()
            self.say(f"vorlage „{n}“ gelöscht")
        namee.set_visible(False)
        namee.connect("activate", lambda *_: save_custom())
        delb = btn("löschen", drop, danger=True)
        fill_presets()
        row = lambda *w: (lambda r: (r.set_size_request(-1, 34), r)[1])(hbox(*w, spacing=10))
        box = margins(vbox(label("klang", "h2"), row(label("überblenden", "h"), cf, xl), row(label("equalizer", "h"), grow(), chk), slot, margins(bands, 10, 0, 4),
                           hbox(namee, btn("als eigenes speichern", save_custom), delb, grow(), btn("zurücksetzen", lambda: (st["eq"].update(gains=[0.0] * 10, pre=0.0), paint(), changed()), "q"), spacing=6),
                           spacing=6), 4, 6)
        box.set_size_request(430, -1)
        paint()
        pop.set_child(Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True, propagate_natural_width=True, max_content_height=max(240, min(560, self.get_height() - 120)), child=box))

        def closed(*_):
            if st["id"] is not None:
                GLib.source_remove(st["id"])
                commit()
            if hasattr(self, "sync_sound"):
                self.sync_sound()
        pop.connect("closed", closed)
        pop.popup()
