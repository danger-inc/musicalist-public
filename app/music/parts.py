# musicalist – Bausteine der Oberfläche ab 3.0: Seitenkopf, Abschnitt, Chips, Regler, Schalter, Bilder, Karten.
# Aussehen steht nur hier (CSS); die Seiten setzen Klassen: h fett · m leise · sm/xs kleiner · on aktiv · q ohne Rahmen.
import base64
import re
import weakref
from concurrent.futures import ThreadPoolExecutor

from gi.repository import Gdk, GLib, Gtk, Pango

import tui
from tui import label, hbox, vbox
from widgets import DotThumb, _thumbs, big_thumb, fetch_pixbuf
from rows import warm_on
import pixelart

CSS = """
@define-color mus_err mix(@tertiary, #ff4030, 0.5);
window.mus * { font-weight: normal; }
window.mus label { font-size: 14px; }
window.mus .h, window.mus .h label { font-weight: bold; }
window.mus .m { color: alpha(@foreground, 0.64); }
window.mus .sm, window.mus .sm label { font-size: 13px; }
window.mus .xs, window.mus .xs label { font-size: 12px; }
window.mus .h1 { font-size: 26px; font-weight: bold; }
window.mus .h0 { font-size: 32px; font-weight: bold; }
window.mus .h2 { font-size: 16px; font-weight: bold; }
window.mus .accent, window.mus .accent label { color: @primary; }
window.mus .warn { color: @mus_err; }
window.mus label.dim { color: alpha(@foreground, 0.64); }

window.mus button.tbtn, window.mus menubutton.tbtn, window.mus button.glass-toggle { border: 1px solid alpha(@foreground, 0.2); border-radius: 5px;
    padding: 4px 10px; min-height: 22px; min-width: 0; color: @foreground; background: none; }
window.mus menubutton.tbtn { padding: 0; }
window.mus menubutton.tbtn > button { padding: 4px 10px; min-height: 22px; border-radius: 5px; }
window.mus button.tbtn:hover, window.mus menubutton.tbtn:hover, window.mus button.tbtn:focus-visible { background: alpha(@primary, 0.14);
    border-color: @primary; color: @foreground; }
window.mus menubutton.tbtn:hover .accent { color: @primary; }
window.mus button.tbtn:active { background: alpha(@primary, 0.4); }
window.mus button.tbtn.on, window.mus button.tbtn.active { background: @primary; border-color: @primary; color: @on_primary; }
window.mus button.tbtn.on label, window.mus button.tbtn.active label { color: @on_primary; font-weight: bold; }
window.mus button.tbtn.on:hover, window.mus button.tbtn.active:hover { background: alpha(@primary, 0.85); }
window.mus button.tbtn.q, window.mus button.glass-toggle { border-color: transparent; padding: 4px 7px; color: @secondary; }
window.mus button.tbtn.q:hover, window.mus button.tbtn.q:focus-visible { background: alpha(@primary, 0.14); color: @foreground; }
window.mus button.tbtn.q.lit, window.mus button.tbtn.q.lit label { color: @primary; }
window.mus button.tbtn.danger { color: @mus_err; border-color: alpha(@mus_err, 0.45); }
window.mus button.tbtn.danger:hover { background: alpha(@mus_err, 0.2); color: @mus_err; border-color: @mus_err; }
window.mus button.tbtn.link { color: @primary; }
window.mus button.link2 { background: none; border: none; box-shadow: none; padding: 0; min-height: 0; min-width: 0; color: @primary; }
window.mus button.link2:hover label { text-decoration: underline; }
window.mus button.plain { background: none; border: none; box-shadow: none; padding: 0; min-height: 0; min-width: 0; color: @foreground; border-radius: 6px; outline: none; }
window.mus button.plain:focus-visible { box-shadow: inset 0 0 0 1px @primary; }
window.mus entry.tentry, window.mus .field { background: @mus_field; border: 1px solid alpha(@foreground, 0.2); border-radius: 5px;
    min-height: 30px; padding: 0 11px; font-size: 14px; }
window.mus entry.tentry:focus-within, window.mus .field:focus-within { border-color: @primary; }

window.mus .box { background: alpha(@foreground, 0.04); border-radius: 8px; padding: 14px 18px; }
window.mus .cell { background: alpha(@foreground, 0.04); border-radius: 6px; padding: 7px; }
window.mus button.plain.cell { background: alpha(@foreground, 0.04); padding: 7px; }
window.mus button.plain.rule { border-bottom: 1px solid alpha(@foreground, 0.1); border-radius: 0; }
window.mus .np-title { font-size: 24px; font-weight: bold; }
window.mus .np-artist { font-size: 16px; }
window.mus button.cell:hover, window.mus button.plain.row2:hover { background: alpha(@primary, 0.12); }
window.mus button.card:hover label.h { color: @primary; }
window.mus .frame { border: 1px solid alpha(@foreground, 0.2); border-radius: 8px; padding: 11px 12px; }
window.mus .rule { border-bottom: 1px solid alpha(@foreground, 0.1); }
window.mus .row + .row { border-top: 1px solid alpha(@foreground, 0.08); }
window.mus .row.trk { padding: 3px 0; border-radius: 0; }
window.mus .row.trk:hover { background: alpha(@primary, 0.08); }
window.mus .row.trk:hover .late, window.mus .row2:hover .late { opacity: 1; }
window.mus .bub { background: alpha(@foreground, 0.07); border-radius: 9px; padding: 9px 13px; }
window.mus .bub.me { background: alpha(@primary, 0.32); }
window.mus button.plain.row2.sel, window.mus .row2.sel { background: alpha(@primary, 0.1); }
window.mus button.person { padding: 7px 9px; min-height: 40px; }
window.mus .crown { color: @tertiary; }
window.mus .chat-input-box { background: @mus_field; border: 1px solid alpha(@foreground, 0.2); border-radius: 5px; }
window.mus .chat-input-box:focus-within { border-color: @primary; }
window.mus textview.chat-input, window.mus textview.chat-input text { background: none; font-size: 14px; }
window.mus .djn { font-size: 20px; font-weight: bold; }
window.mus .kpi { font-size: 30px; font-weight: bold; }
window.mus .top-title { font-size: 22px; font-weight: bold; color: @foreground; }
window.mus .sfield { border: 2px solid @primary; border-radius: 8px; background: @mus_field; padding: 0 14px; min-height: 46px; }
window.mus .sfield entry.tentry, window.mus .sfield entry.tentry:focus-within { border: none; background: none; box-shadow: none; outline: none; padding: 0; font-size: 18px; }
window.mus .sfield entry.tentry text { font-size: 18px; }
window.mus .late { opacity: 0.45; }
window.mus button.rowhead { padding: 4px 8px; border-radius: 5px; }
window.mus .thead { padding: 6px 0; border-bottom: 1px solid alpha(@foreground, 0.1); }
window.mus .row.playing > button.rowhead { background: none; }
window.mus .row.playing .trk-title { color: @primary; }
window.mus button.mini { min-height: 24px; min-width: 22px; padding: 0 5px; color: alpha(@foreground, 0.64); }
window.mus button.mini:hover { background: @primary; color: @on_primary; }
window.mus .empty { color: alpha(@foreground, 0.6); padding: 18px 0; }
window.mus .cat { font-size: 13px; color: alpha(@foreground, 0.64); padding: 18px 11px 4px 11px; }

window.mus button.sw { border: 1px solid alpha(@foreground, 0.4); border-radius: 12px; background: none; box-shadow: none; min-width: 36px;
    min-height: 16px; padding: 3px; outline: none; }
window.mus button.sw .knob { background: alpha(@foreground, 0.6); border-radius: 8px; min-width: 16px; min-height: 16px; }
window.mus button.sw.on { background: @primary; border-color: @primary; }
window.mus button.sw.on .knob { background: @on_primary; }
window.mus button.sw:focus-visible { box-shadow: 0 0 0 2px alpha(@primary, 0.6); }
window.mus button.sw:disabled { opacity: 0.4; }

window.mus .nav { background: @mus_side; border-right: 1px solid alpha(@foreground, 0.1); padding: 10px; }
window.mus .play { background: @mus_side; border-top: 1px solid alpha(@foreground, 0.1); }
window.mus .side { border-left: 1px solid alpha(@foreground, 0.1); padding: 10px 16px 0 16px; }
window.mus.glass .nav, window.mus.glass .play { background: alpha(@background, 0.25); }
window.mus button.n { background: none; border: 1px solid transparent; box-shadow: none; border-radius: 6px; padding: 0 10px; min-height: 34px; min-width: 0;
    color: alpha(@foreground, 0.86); outline: none; }
window.mus button.n.pin { min-height: 30px; }
window.mus button.n:hover, window.mus button.n:focus-visible { background: alpha(@primary, 0.12); }
window.mus button.n.on { background: @primary; }
window.mus button.n.on label { color: @on_primary; font-weight: bold; }
window.mus button.n .k { font-size: 12px; color: alpha(@foreground, 0.6); }
window.mus button.n.find { background: @mus_field; border-color: alpha(@foreground, 0.2); }
window.mus button.n.find.on { background: @primary; }
window.mus.rail .nav { padding: 10px 8px; }
window.mus.rail button.n { padding: 0; }
window.mus .brandl { font-size: 16px; font-weight: bold; color: @primary; }
window.mus .toast { background: @mus_field; border: 1px solid alpha(@primary, 0.6); border-radius: 8px; padding: 8px 16px; }
window.mus .toast.err { border-color: @mus_err; }
window.mus .toast.err label { color: @mus_err; }
window.mus .play button.big { min-width: 22px; min-height: 30px; }
window.mus .play button.big label { font-size: 17px; }
window.mus .play button.big.pp { min-width: 42px; }

window.mus popover.tpop > contents, popover.tpop > contents { background-color: @mus_pop; border: 1px solid alpha(@foreground, 0.2);
    border-radius: 9px; padding: 10px; }
window.mus popover.kpop > contents { padding: 10px; }
window.mus popover.tpop button.opt { padding: 5px 8px; min-height: 22px; }
window.mus popover.tpop button.opt:hover, window.mus popover.tpop button.opt:focus-visible { background: alpha(@primary, 0.18); color: @foreground; }
window.mus popover.tpop button.opt:hover .kp-key { color: alpha(@foreground, 0.6); }
window.mus popover.tpop button.opt label:first-child { color: @primary; }
window.mus popover.tpop button.opt.danger label { color: @mus_err; }
window.mus popover.kpop button.opt.danger:hover { background: alpha(@mus_err, 0.2); }
window.mus popover.kpop .kp-head, window.mus popover.kpop .kp-title { font-size: 16px; font-weight: bold; color: @foreground; margin: 2px 8px 2px 8px; }
window.mus popover.kpop .kp-sub { font-size: 13px; color: alpha(@foreground, 0.64); margin: 0 8px 4px 8px; }
window.mus popover.kpop .kp-line { border-top: 1px solid alpha(@foreground, 0.2); margin: 5px 0; }
window.mus popover.kpop .kp-rub { font-size: 12px; margin: 2px 8px; }
window.mus popover.kpop entry.tentry { margin: 2px 6px 6px 6px; }
window.mus .kcap { border: 1px solid alpha(@foreground, 0.2); border-radius: 5px; padding: 2px 9px; color: @primary; }
window.mus .dlg { padding: 24px; }
window.mus .dlg button.tbtn { min-height: 24px; }
window.mus .dlg .h1 { font-size: 20px; }
window.mus .avatar { background: alpha(@primary, 0.25); border-radius: 100px; }
window.mus .avatar.b { background: alpha(@tertiary, 0.25); }
window.mus .avatar.pic { background: none; }
window.mus .avatar label { font-weight: bold; }
window.mus scale.vsl { padding: 0; min-width: 18px; }
window.mus scale.vsl > trough { min-width: 8px; border-radius: 4px; background: alpha(@foreground, 0.14); border: none; box-shadow: none; }
window.mus scale.vsl > trough > highlight { margin: 0; padding: 0; min-height: 0; min-width: 8px; border-radius: 4px; background: @primary; border: none; box-shadow: none; }
window.mus scale.vsl > trough > slider { min-width: 18px; min-height: 10px; margin: 0 -5px; border-radius: 3px; background: @primary; border: none; box-shadow: none; }
window.mus scale.vsl.knob > trough > highlight { background: transparent; }
window.mus scale.vsl:focus-visible > trough > slider { box-shadow: 0 0 0 2px alpha(@primary, 0.5); }
window.mus popover.tpop button.opt.done { background: @primary; margin-top: 6px; }
window.mus popover.tpop button.opt.done label { color: @on_primary; font-weight: bold; }
window.tile.mus .srow { padding-bottom: 9px; }
window.mus .tick { border: 1px solid @primary; border-radius: 4px; min-width: 18px; min-height: 18px; }
window.mus popover.tpop button.opt .tick label { color: transparent; font-size: 13px; }
window.mus .pl-has .tick { background: @primary; }
window.mus .pl-has .tick label { color: @on_primary; }
window.mus popover.tpop button.opt.pl-has label { color: @foreground; }
window.mus popover.tpop button.opt.pl-has .tick label { color: @on_primary; }
window.mus .badge { background: @primary; color: @on_primary; border-radius: 9px; padding: 0 7px; font-size: 12px; font-weight: bold; }
"""
_ICON = re.compile("^[\ue000-\uf8ff\U000f0000-\U000fffff]+ +")
_pool = ThreadPoolExecutor(4)


def cls(w, *names, on=True):
    for n in names:
        (w.add_css_class if on else w.remove_css_class)(n)
    return w


def btn(text, fn=None, *classes, tip=None, danger=False):
    b = tui.Button(text, fn, danger=danger, tooltip=tip)
    b.set_focus_on_click(False)
    if tip:                                              # Symbolknöpfe: Name für Vorleseprogramme
        b.update_property([Gtk.AccessibleProperty.LABEL], [tip])
    return cls(b, *classes)


def grow():
    return Gtk.Box(hexpand=True)


_tones = None


def tones(light):
    """Farbtöne für Leisten, Felder und Menüs: im Dunkeln dunkler als der Grund, im Hellen fast wie er."""
    global _tones
    side, field, pop = ("mix(@background, @foreground, 0.045)", "mix(@background, #ffffff, 0.6)", "mix(@background, #ffffff, 0.5)") if light else (
        "shade(@background, 0.86)", "shade(@background, 0.78)", "shade(@background, 1.25)")
    if _tones is None:
        _tones = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), _tones, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
    _tones.load_from_string(f"@define-color mus_side {side};\n@define-color mus_field {field};\n@define-color mus_pop {pop};")


def margins(w, top=0, right=None, bottom=None, left=None):
    right = top if right is None else right
    bottom = top if bottom is None else bottom
    left = right if left is None else left
    w.set_margin_top(top)
    w.set_margin_end(right)
    w.set_margin_bottom(bottom)
    w.set_margin_start(left)
    return w


class Sec(Gtk.Box):
    """Abschnitt: fette Überschrift, Angabe daneben, Knöpfe rechts, Inhalt darunter (gleiche Schnittstelle wie tui.Panel)."""

    def __init__(self, title="", child=None, acts=(), note="", spacing=6):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.lbl = label("", "h2", ellipsize=True)
        self.note = label(note, "m", "sm", ellipsize=True, hexpand=True)
        self.acts = hbox(*acts, spacing=2)
        self.head = hbox(self.lbl, self.note, self.acts, spacing=10)
        self.head.set_size_request(-1, 32)
        self.append(self.head)
        self.body = vbox(spacing=spacing)
        self.append(self.body)
        self.set_title(title)
        if child is not None:
            self.body.append(child)

    def set_title(self, text, markup=False):
        text = _ICON.sub("", text)                       # Überschriften stehen ohne Symbol
        (self.lbl.set_markup if markup else self.lbl.set_label)(text)
        self.head.set_visible(bool(text) or self.acts.get_first_child() is not None)

    def on_title(self, fn):
        """Überschrift antippen → passende Seite."""
        self.lbl.set_label(self.lbl.get_label() + "  ›")
        self.lbl.set_cursor_from_name("pointer")
        g = Gtk.GestureClick()
        g.connect("released", lambda *_: fn())
        self.lbl.add_controller(g)


class _Flow(Gtk.LayoutManager):
    """Kinder in natürlicher Breite nebeneinander, bei Platzmangel in der nächsten Zeile. ends: zwei Gruppen, die zweite rechts außen."""

    def __init__(self, gap, rows, ends):
        super().__init__()
        self.gap, self.rows, self.ends = gap, rows, ends

    def lines(self, w, width):
        out, x = [[]], 0
        for k in _Split.kids(w):
            lo, nat = k.measure(Gtk.Orientation.HORIZONTAL, -1)[:2]
            kw = max(lo, min(nat, width))
            if self.ends and len(out[-1]) == 1 and x + kw > width:        # erst die linke Gruppe kürzen, dann umbrechen
                k0 = out[-1][0][0]
                if k0.measure(Gtk.Orientation.HORIZONTAL, -1)[0] + self.gap + kw <= width:
                    out[-1] = [(k0, 0, width - self.gap - kw)]
                    x = width - kw
            if out[-1] and x + kw > width:
                out.append([])
                x = 0
            out[-1].append((k, x, kw))
            x += kw + self.gap
        return [(ln, max((k.measure(Gtk.Orientation.VERTICAL, kw)[1] for k, _x, kw in ln), default=0)) for ln in out]

    def do_get_request_mode(self, w):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, w, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            ms = [k.measure(orientation, -1)[:2] for k in _Split.kids(w)]
            return max((m for m, _n in ms), default=0), sum(n for _m, n in ms) + self.gap * max(0, len(ms) - 1), -1, -1
        ls = self.lines(w, for_size if for_size > 0 else 99999)
        h = sum(h for _l, h in ls) + self.rows * (len(ls) - 1)
        return h, h, -1, -1

    def do_allocate(self, w, width, height, baseline):
        y = 0
        ls = self.lines(w, width)
        for ln, h in ls:
            for n, (k, x, kw) in enumerate(ln):
                r = Gdk.Rectangle()
                r.x, r.y, r.width, r.height = width - kw if self.ends and n and n == len(ln) - 1 else x, y, kw, h
                k.size_allocate(r, -1)
            y += h + self.rows


def flow(gap=7, *kids, rows=None, ends=False):
    b = Gtk.Box(layout_manager=_Flow(gap, gap if rows is None else rows, ends))
    for k in kids:
        if k is not None:
            b.append(k)
    return b


def chips(names, cur, fn, wrap=True):
    """Reihe von Auswahlknöpfen: names = [(id, text)]. .set(id) setzt den aktiven, ohne fn zu rufen."""
    row = flow(7) if wrap else hbox(spacing=5)
    row.btns = {}

    def put(i):
        for k, b in row.btns.items():
            cls(b, "on", on=k == i)
    for i, text in names:
        b = row.btns[i] = btn(text, lambda i=i: (put(i), fn(i)))
        row.append(b)
    row.set = put
    put(cur)
    return row


class Switch(Gtk.Button):
    """Schalter; gleiche Schnittstelle wie tui.Check (set_active ruft callback nicht)."""

    def __init__(self, active=False, callback=None, name="", tooltip=None):
        super().__init__(valign=Gtk.Align.CENTER, accessible_role=Gtk.AccessibleRole.SWITCH)
        cls(self, "sw")
        self.knob = cls(Gtk.Box(halign=Gtk.Align.START), "knob")
        self.set_child(self.knob)
        self.callback, self.active = callback, None
        if tooltip:
            self.set_tooltip_text(tooltip)
        if name:
            self.update_property([Gtk.AccessibleProperty.LABEL], [name])
        self.set_active(active)
        self.connect("clicked", self._clicked)

    def set_active(self, on):
        self.active = bool(on)
        cls(self, "on", on=self.active)
        self.knob.set_halign(Gtk.Align.END if self.active else Gtk.Align.START)
        self.update_state([Gtk.AccessibleState.CHECKED], [int(self.active)])

    def _clicked(self, *_):
        self.set_active(not self.active)
        if self.callback:
            self.callback(self.active)


class Bar(tui.Meter):
    """Durchgehender Regler/Balken statt der Kästchen; Bedienung (Ziehen, Scrollen, Tasten) wie tui.Meter."""

    def __init__(self, maximum=100, callback=None, thick=6, **kw):
        kw.setdefault("mark", False)
        super().__init__(maximum, callback, interactive=callback is not None, flush=True, **kw)
        self.thick = thick
        self.set_content_height(max(thick, 16 if callback else thick))
        self.set_valign(Gtk.Align.CENTER)

    def _cells(self):
        return max(1, self.get_width()), 1, self.thick

    def _draw(self, _a, cr, w, h):
        c = tui.colors()
        fg, p = c.get("foreground"), c.get("primary")
        y, r = (h - self.thick) / 2, min(3, self.thick / 2)

        def line(x1, col, a):
            if x1 < 1:
                return
            cr.set_source_rgba(col.red, col.green, col.blue, a)
            cr.new_sub_path()
            cr.arc(x1 - r, y + r, r, -1.5708, 0)
            cr.arc(x1 - r, y + self.thick - r, r, 0, 1.5708)
            cr.arc(r, y + self.thick - r, r, 1.5708, 3.1416)
            cr.arc(r, y + r, r, 3.1416, 4.7124)
            cr.close_path()
            cr.fill()
        line(w, fg, 0.14)
        k = min(1, self.value / self.maximum) if self.maximum else 0
        line(max(k * w, 2 * r if k else 0), p, 0.5 if self.muted else 1)
        if self.interactive and self.focus_line and self.has_focus():
            cr.set_source_rgba(p.red, p.green, p.blue, 0.9)
            cr.rectangle(0, h - 1, w, 1)
            cr.fill()


class Pic(DotThumb):
    """Titelbild, das sich selbst lädt (erst, wenn es zu sehen ist). Kleine Bilder bekommen ein gröberes Raster."""

    def __init__(self, side, url=None, glyph=None, round_=False, res=None):
        self.glyph, self.round, self.url, self.wait = glyph, round_, None, 0
        super().__init__(side)
        self.fix_res = res
        self.connect("map", lambda *_: self._load())
        self.show(url)

    def show(self, url):
        if url == self.url and self.pb is not None:
            return
        self.url = url
        self.set_data(None)
        if self.get_mapped():
            self._load()

    def _load(self):
        if self.pb is not None or not self.url or self.wait == self.url:
            return
        url = self.wait = self.url
        src = big_thumb(url, 120 if self.side <= 60 else 544 if self.side > 240 else 226)
        if src in _thumbs:                      # schon geladen: sofort zeigen (sonst blitzt beim Neuaufbau einer Seite der Platzhalter auf)
            self.wait = 0
            self.set_data(_thumbs[src])
            return

        def work():
            try:
                pb = fetch_pixbuf(src)
            except Exception:  # noqa: BLE001 – kein Bild: Platzhalter bleibt
                pb = None
            GLib.idle_add(got, pb)

        def got(pb):
            if getattr(self, "wait", None) is None:       # Zeile inzwischen entfernt und freigegeben
                return False
            if self.wait == url:
                self.wait = 0
            if self.url == url and pb is not None:
                self.set_data(pb)
            return False
        _pool.submit(work)

    def resize(self, side):
        if side != self.side:
            self.side = side
            self.set_content_width(side)
            self.set_content_height(side)

    def _draw(self, a, cr, w, h):
        side = min(w, h)
        if side <= 0:
            return
        self.res = self.fix_res or min(pixelart.cfg()["res"], max(10, side // 3))
        if self.round:
            cr.arc(w / 2, h / 2, side / 2, 0, 6.2832)
            cr.clip()
        super()._draw(a, cr, w, h)
        if self.pb is None and self.glyph:
            lay = self.create_pango_layout(self.glyph)
            lay.set_font_description(Pango.FontDescription.from_string(f"{tui.FONT} {max(8, int(side * 0.26))}"))
            from gi.repository import PangoCairo
            tw, th = lay.get_pixel_size()
            p = tui.colors().get("primary")
            cr.set_source_rgba(p.red, p.green, p.blue, 0.9)
            cr.move_to((w - tw) / 2, (h - th) / 2)
            PangoCairo.show_layout(cr, lay)


class Tile(Pic):
    """Quadratisches Bild, das so breit wird wie seine Spalte (Höhe folgt der Breite)."""
    MIN = 96

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, orientation, for_size):
        s = self.MIN if orientation == Gtk.Orientation.HORIZONTAL or for_size <= 0 else for_size
        return s, s, -1, -1

    def __init__(self, url=None, glyph=None, round_=False):
        super().__init__(130, url, glyph, round_)
        self.set_halign(Gtk.Align.FILL)
        self.set_valign(Gtk.Align.START)
        self.set_hexpand(True)


def card(title, sub, url, fn, glyph=None, badge="", menu=None, round_=False, warm=None):
    """Karte für Raster und Regale: Bild, fetter Titel, Unterzeile, rechts klein die Herkunft."""
    t = label(title, "h", ellipsize=True)
    s = label(sub, "m", "sm", ellipsize=True, hexpand=True)
    for lb in (t, s):                                    # der Text bestimmt nicht, wie viele Karten nebeneinander passen
        lb.set_max_width_chars(1)
    b = cls(Gtk.Button(focus_on_click=False, hexpand=True, tooltip_text=f"{title} · {sub}" if sub else title), "plain", "card")
    b.set_child(vbox(Tile(url, glyph, round_), t, hbox(s, label(badge, "m", "xs"), spacing=6) if sub or badge else None, spacing=4))
    b.connect("clicked", lambda *_: fn())
    if menu:
        g = Gtk.GestureClick(button=3)
        g.connect("pressed", lambda _g, _n, x, y: menu(b, x, y))
        b.add_controller(g)
    if warm:
        warm_on(b, warm)
    return b


def grid(cols=6, gap=14):
    """Kartenraster: höchstens cols nebeneinander, schmaler von allein weniger."""
    f = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, column_spacing=gap, row_spacing=gap, min_children_per_line=2,
                    max_children_per_line=cols, valign=Gtk.Align.START)
    cls(f, "opts")
    return f


def fill_up(flow, cols, n):
    """Letzte Reihe auffüllen: sonst zieht FlowBox wenige Karten auf die ganze Breite."""
    for _ in range(max(0, cols - n)):
        c = Gtk.FlowBoxChild(child=Tile(), focusable=False, can_target=False, opacity=0)
        flow.append(c)


class _Split(Gtk.LayoutManager):
    def __init__(self, weights, gap, narrow):
        super().__init__()
        self.weights, self.gap, self.narrow = weights, gap, narrow

    @staticmethod
    def kids(w):
        c = w.get_first_child()
        while c is not None:
            if c.get_visible():
                yield c
            c = c.get_next_sibling()

    def widths(self, w, width):
        ks = list(self.kids(w))
        if width < self.narrow or len(ks) < 2:
            return [(k, width) for k in ks], True
        total = sum(self.weights[:len(ks)])
        return [(k, int((width - self.gap * (len(ks) - 1)) * self.weights[i] / total)) for i, k in enumerate(ks)], False

    def do_get_request_mode(self, w):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, w, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            m = max((k.measure(orientation, -1)[0] for k in self.kids(w)), default=0)
            return m, max(m, self.narrow), -1, -1
        ks, stacked = self.widths(w, for_size if for_size > 0 else self.narrow)
        hs = [k.measure(orientation, max(cw, k.measure(Gtk.Orientation.HORIZONTAL, -1)[0]))[1] for k, cw in ks]
        h = (sum(hs) + self.gap * max(0, len(hs) - 1)) if stacked else max(hs, default=0)
        return h, h, -1, -1

    def do_allocate(self, w, width, height, baseline):
        ks, stacked = self.widths(w, width)
        at = 0
        for k, cw in ks:
            cw = max(cw, k.measure(Gtk.Orientation.HORIZONTAL, -1)[0])
            h = k.measure(Gtk.Orientation.VERTICAL, cw)[1] if stacked else height
            r = Gdk.Rectangle()
            r.x, r.y, r.width, r.height = (0, at, cw, h) if stacked else (at, 0, cw, height)
            k.size_allocate(r, -1)
            at += (h if stacked else cw) + self.gap


def split(*kids, weights=(1, 1, 1), gap=28, narrow=640):
    """Spalten nach Gewicht nebeneinander; unter narrow px untereinander."""
    b = Gtk.Box(hexpand=True, layout_manager=_Split(weights, gap, narrow))
    for k in kids:
        b.append(k)
    return b


def wrap_row(left, right):
    """Zwei Gruppen: links und rechts außen; zu schmal → untereinander."""
    return flow(8, left, right, ends=True)


SHELVES = weakref.WeakSet()
COLS = [6]


def fit_cols(width):
    """Karten je Reihe für die Breite der Mitte; Regale zeichnen sich bei einer anderen Zahl neu."""
    n = max(2, min(8, int(width + 14) // 135))
    if n != COLS[0]:
        COLS[0] = n
        for s in list(SHELVES):
            s.turn(0)


class Shelf(Sec):
    """Regal: eine Reihe Karten, ‹ › (oder seitlich wischen) blättert. makes = Funktionen, die je eine Karte bauen."""

    def __init__(self, title, makes, acts=(), note="", cap=0):
        self.makes, self.at, self._dx, self.cap = makes, 0, 0.0, cap
        self.prev, self.next = btn("‹", lambda: self.turn(-1), "q", tip="zurückblättern"), btn("›", lambda: self.turn(1), "q", tip="weiterblättern")
        super().__init__(title, acts=[*acts, self.prev, self.next], note=note)
        self.row = hbox(spacing=14, homogeneous=True)
        self.body.append(self.row)
        sc = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES)
        sc.connect("scroll", self._scroll)
        self.row.add_controller(sc)
        SHELVES.add(self)
        self.turn(0)

    def _scroll(self, _c, dx, dy):
        if abs(dx) <= abs(dy):
            return False                    # senkrecht: die Seite scrollt
        self._dx += dx
        if abs(self._dx) >= 1:
            self.turn(1 if self._dx > 0 else -1)
            self._dx = 0.0
        return True

    def turn(self, d):
        n = min(COLS[0], self.cap or 99)
        self.at = max(0, min(self.at + d * n, (len(self.makes) - 1) // n * n))
        tui.clear(self.row)
        part = self.makes[self.at:self.at + n]
        for m in part:
            self.row.append(m())
        for _ in range(n - len(part)):
            self.row.append(Gtk.Box())
        for b, on in ((self.prev, self.at > 0), (self.next, self.at + n < len(self.makes))):
            b.set_sensitive(on)
            b.set_visible(len(self.makes) > n)


def avatar(name, side=38, alt=False, pic=""):
    """Rundes Profilbild (pic: base64-JPEG) oder der Anfangsbuchstabe."""
    if pic:
        try:
            tex = Gdk.Texture.new_from_bytes(GLib.Bytes.new(base64.b64decode(pic)))
            b = cls(Gtk.Box(valign=Gtk.Align.CENTER, halign=Gtk.Align.START, overflow=Gtk.Overflow.HIDDEN), "avatar", "pic")
            b.append(Gtk.Image(paintable=tex, pixel_size=side))
            return b
        except (GLib.Error, ValueError):            # fremde Daten: unlesbar → Buchstabe
            pass
    lb = label((name or "?")[0], xalign=0.5)
    lb.set_hexpand(True)
    if side > 60:
        lb.set_markup(f"<span size='{int(side * 0.4 * 1024 * 0.75)}'>{GLib.markup_escape_text((name or '?')[0])}</span>")
    b = cls(Gtk.Box(valign=Gtk.Align.CENTER, halign=Gtk.Align.START, hexpand=False), "avatar")
    b.set_size_request(side, side)
    b.append(lb)
    return cls(b, "b", on=alt)


def two(title, sub, *t_cls):
    """Zwei Zeilen: fett, darunter leise."""
    return cls(vbox(label(title, "h", *t_cls, ellipsize=True), label(sub, "m", "sm", ellipsize=True), spacing=0, hexpand=True, valign=Gtk.Align.CENTER))


def item(pic, title, sub, right="", fn=None, acts=(), height=46, tip=None, accent=False):
    """Schmale Zeile mit Bild: Klick = fn, Knöpfe rechts. Für rechte Spalte, Start, Freund·innen."""
    head = cls(Gtk.Button(focus_on_click=False, hexpand=True, tooltip_text=tip), "plain")
    head.set_child(hbox(pic, two(title, sub, *(("accent",) if accent else ())), label(right, "m", "sm") if right else None, spacing=10))
    if fn:
        head.connect("clicked", lambda *_: fn())
    row = cls(hbox(head, *acts, spacing=2), "row2")
    row.set_size_request(-1, height)
    row.head = head
    return row


def srow(title, hint="", *ctl):
    """Einstellungszeile: fett + Erklärung, rechts die Bedienung. Text bleibt für die Suche in .find."""
    left = vbox(label(title, "h", wrap=True), label(hint, "m", "sm", wrap=True) if hint else None, spacing=1, hexpand=True, valign=Gtk.Align.CENTER)
    r = cls(hbox(left, hbox(*ctl, spacing=12, hexpand=False), spacing=12), "rule", "srow")
    r.set_size_request(-1, 58)
    margins(left, 9, 0)
    r.find = f"{title} {hint}".lower()
    r.hint = left.get_last_child() if hint else None
    r.title = left.get_first_child()
    for c in ctl:
        if c is not None:
            c.set_valign(Gtk.Align.CENTER)
            c.set_hexpand(False)
    return r


def dialog(win, title, *body, width=420, close=True):
    """Kleines Fenster in der Mitte (erster Start, Update, Mitteilung, Rückfrage)."""
    d = Gtk.Window(title=_ICON.sub("", title), modal=True, transient_for=win, resizable=False, destroy_with_parent=True)
    cls(d, "tui", "mus", "pb-window")
    d.set_default_size(width, -1)
    d.set_child(cls(vbox(label(_ICON.sub("", title), "h1", wrap=True), *body, spacing=13), "dlg"))
    if close:
        k = Gtk.EventControllerKey()
        k.connect("key-pressed", lambda _c, kv, *_: (d.close(), True)[1] if kv == 0xff1b else False)
        d.add_controller(k)
    return d
