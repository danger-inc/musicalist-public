# musicalist – gemeinsame Zeilen-Bausteine (Titelzeile, Sammlungszeile, Künstler-Link) für ui.py und die Seiten.
# ARTIST_OPEN / OFFLINE_HAS setzt MusicWindow beim Start (set_hooks).
import weakref

from gi.repository import Gdk, GLib, Gtk

import tui
from tui import hbox, esc
from engine import fmt


def label(*a, visible=True, **k):
    lb = tui.label(*a, **k)
    lb.set_visible(visible)
    return lb


def set_hooks(artist_open, offline_has, artist_warm):
    global ARTIST_OPEN, OFFLINE_HAS, ARTIST_WARM
    ARTIST_OPEN, OFFLINE_HAS, ARTIST_WARM = artist_open, offline_has, artist_warm


def warm_on(w, fn):
    """fn(), wenn die Maus kurz auf w stehen bleibt."""
    mo, st = Gtk.EventControllerMotion(), {"id": 0}

    def go():
        st["id"] = 0
        fn()
        return False

    def leave(*_):
        if st["id"]:
            GLib.source_remove(st["id"])
            st["id"] = 0
    mo.connect("enter", lambda *_: (leave(), st.update(id=GLib.timeout_add(100, go))))
    mo.connect("leave", leave)
    w.add_controller(mo)


# ---------- Listen ----------
ARTIST_WARM = None      # Maus auf einem Künstlernamen → Seite vorladen
ARTIST_OPEN = None      # setzt MusicWindow: Klick auf einen Künstlernamen → Künstlerseite
OFFLINE_HAS = None      # setzt MusicWindow: videoId → liegt offline gespeichert?


def who_chip(name, extra=""):
    """Namensschild in der festen Farbe der Person (Marmelade: wer hat den Titel eingereiht)."""
    import jam
    bg = tui.colors().get("background")
    dark = bg is None or (0.299 * bg.red + 0.587 * bg.green + 0.114 * bg.blue) < 0.5
    col = jam.person_color(name, dark)
    lb = label("")
    lb.set_markup(f"<span foreground='{col}' background='{col}' bgalpha='16%' weight='bold' size='small'> {esc(name[:24] + extra)} </span>")
    lb.set_tooltip_text(f"hinzugefügt von {name} (marmelade)")
    return lb


class ColLayout(Gtk.LayoutManager):
    """Spalten nach Anteilen (0 = natürliche Breite); drop = {spalte: ab dieser Zeilenbreite sichtbar}."""

    def __init__(self, weights, drop=()):
        super().__init__()
        self.weights, self.drop = weights, dict(drop)

    @staticmethod
    def kids(w):
        c = w.get_first_child()
        while c is not None:
            yield c
            c = c.get_next_sibling()

    def do_measure(self, w, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            return sum(c.measure(orientation, -1)[0] for i, c in enumerate(self.kids(w)) if not self.weights[i]) + 60, 400, -1, -1
        h = max((c.measure(orientation, -1)[1] for c in self.kids(w) if c.get_visible()), default=0)
        return h, h, -1, -1

    def do_allocate(self, w, width, height, baseline):
        kids = [c for c in self.kids(w)]
        show = [c.get_visible() and width >= self.drop.get(i, 0) for i, c in enumerate(kids)]
        fixed = [c.measure(Gtk.Orientation.HORIZONTAL, -1)[1] if s and not self.weights[i] else 0 for i, (c, s) in enumerate(zip(kids, show))]
        total = sum(x for x, s in zip(self.weights, show) if s) or 1
        rest, x = max(0, width - sum(fixed)), 0.0
        for i, c in enumerate(kids):
            c.set_child_visible(show[i])
            if not show[i]:
                continue
            cw = fixed[i] or rest * self.weights[i] / total
            r = Gdk.Rectangle()
            r.x, r.y, r.width, r.height = round(x), 0, max(round(x + cw) - round(x), c.measure(Gtk.Orientation.HORIZONTAL, -1)[0]), height
            c.size_allocate(r, -1)
            x += cw


def cols(weights, drop, *kids):
    b = Gtk.Box(hexpand=True, layout_manager=ColLayout(weights, drop))
    for k in kids:
        b.append(k)
    return b


ROWS = weakref.WeakSet()           # alle Titelzeilen: der laufende Titel wird überall hervorgehoben
NOW = [None]


def mark_playing(vid=None):
    if vid is not None:
        NOW[0] = vid
    for r in list(ROWS):
        on = r.track.get("videoId") == NOW[0]
        (r.add_css_class if on else r.remove_css_class)("playing")
        r.now.set_visible(on)


W_TRK = (40, 20, 18, 14, 0, 0)       # titel · künstler·in · album · angabe · dauer · knöpfe


DUR_W = 60
DROP = {1: 420, 2: 640, 3: 420}       # schmaler als so viele px: Spalte fällt weg


def track_head(extra="", acts=3, weights=W_TRK):
    """Spaltenköpfe zu track_row."""
    dur, sp = label("dauer", "m", "xs", xalign=1), Gtk.Box()
    dur.set_size_request(DUR_W, -1)
    dur.set_margin_end(8)
    sp.set_size_request(acts * 32, -1)
    kids = [label(x, "m", "xs", ellipsize=True) for x in ("titel", "künstler·in", "album")] + [label(extra, "m", "xs", xalign=1, ellipsize=True)]
    kids[3].set_visible(bool(extra))
    for k, m in zip(kids, (8, 0, 10)):
        k.set_margin_start(m)
    kids[1].set_visible(weights[1] > 1)
    row = cols(weights, DROP, *kids, dur, sp)
    row.add_css_class("thead")
    return row


def track_row(t, on_play, actions, menus=None, extra=None, known="", right="", pic=34, weights=W_TRK):
    """Titelzeile: Bild titel | künstler·in | album | right | dauer | + » ⋮. actions: [(glyph, tooltip, fn)] – was im ⋮-Menü steht, fällt weg.
    menus (songmenu.SongMenus): Rechtsklick-Menü + Vorwärmen beim Überfahren; extra() → weitere Menüeinträge."""
    from parts import Pic
    head = Gtk.Button()
    head.add_css_class("rowhead")
    mark = label("", "trk-mark", visible=False)
    title = label(t["title"], "trk-title", "h", ellipsize=True)
    now = label("󰐊", "accent", visible=False)
    off = None
    if OFFLINE_HAS and OFFLINE_HAS(t.get("videoId")):
        off = label("󰇚", "m")
        off.set_tooltip_text("offline gespeichert")
    src = t.get("_src") or ()
    who = who_chip(src[1]) if len(src) > 1 and src[0] == "jam" and src[1] else None
    kn = label(known, "m", "sm") if known else None          # Suche: Lupe = neulich gesucht, Uhr = schon gehört
    if kn is not None and known in ("󰍉", "󰋚"):
        kn.set_tooltip_text("neulich gesucht" if known == "󰍉" else "schon mal gehört")
    head.set_child(hbox(mark, Pic(pic, t.get("thumb"), "󰝚") if pic else None, title, now, kn, who, off, spacing=10))
    head.connect("clicked", lambda *_: on_play())
    # Knöpfe nicht ineinander schachteln (der innere bekam keinen Klick): Titel, Künstler·in und Rest sind Geschwister
    artist = label(t["artist"], "m", ellipsize=True)
    art = Gtk.Button(child=artist, focus_on_click=False, valign=Gtk.Align.CENTER, halign=Gtk.Align.START, tooltip_text=f"künstlerseite: {t['artist']}" if t["artist"] else None)
    art.add_css_class("artlink")
    art.set_cursor_from_name("pointer")
    art.connect("clicked", lambda *_: ARTIST_OPEN and ARTIST_OPEN(t))
    art.set_sensitive(bool(t["artist"]))
    if t.get("artistId"):
        warm_on(art, lambda: ARTIST_WARM and ARTIST_WARM(t["artistId"]))
    alb = label(t.get("album") or "", "m", ellipsize=True)
    alb.set_margin_start(10)
    rt = label(right, "m", "sm", xalign=1, ellipsize=True, visible=bool(right))
    dur = label(fmt(t["duration"]) if t.get("duration") else "", "m", xalign=1)
    dur.set_size_request(DUR_W, -1)
    dur.set_margin_end(8)
    acts = hbox(spacing=0, valign=Gtk.Align.CENTER, halign=Gtk.Align.END)
    acts.add_css_class("late")
    for glyph, tip, fn, *opt in actions:      # opt: (True,) = fn bekommt den Knopf (Popover daran)
        if menus is not None and glyph in ("󰐒", "󰐹"):
            continue
        b = Gtk.Button(label=glyph, tooltip_text=tip, focus_on_click=False)
        b.add_css_class("mini")
        b.set_size_request(32, -1)
        b.connect("clicked", (lambda _b, f=fn: f(_b)) if opt and opt[0] else (lambda _b, f=fn: f()))
        acts.append(b)
    if menus is not None:
        m = Gtk.Button(label="⋮", tooltip_text="alles zum titel", focus_on_click=False)
        m.add_css_class("mini")
        m.set_size_request(32, -1)
        m.connect("clicked", lambda b: menus.menu(b, 0, b.get_height(), t, extra() if extra else []))
        acts.append(m)
    art.set_visible(weights[1] > 1)
    row = cols(weights, DROP, head, art, alb, rt, dur, acts)
    row.add_css_class("row")
    row.add_css_class("trk")
    row.mark, row.title, row.artist, row.dur, row.now, row.acts, row.track, row.right = mark, title, artist, dur, now, acts, t, rt
    if menus is not None:
        menus.attach(row, t, extra)
    ROWS.add(row)
    if t.get("videoId") == NOW[0]:
        row.add_css_class("playing")
        now.set_visible(True)
    return row


def artist_link(name, artist_id=None, css="dim", chars=24):
    """Künstlername als Knopf → Künstlerseite (ohne ID per Suche nach dem Namen)."""
    lab = label(name, css, ellipsize=True)
    lab.set_max_width_chars(chars)
    b = Gtk.Button(child=lab, focus_on_click=False, valign=Gtk.Align.CENTER, tooltip_text=f"künstlerseite: {name}")
    b.add_css_class("artlink")
    b.set_cursor_from_name("pointer")
    b.connect("clicked", lambda *_: ARTIST_OPEN and ARTIST_OPEN({"artist": name, "artistId": artist_id}))
    b.set_sensitive(bool(name))
    return b


def coll_row(glyph, title, sub, on_open, artist=None, thumb=None, round_=False, right="›", side=38):
    """Zeile für Album, Playlist, Künstler·in …: Bild (oder Symbol), Name, Unterzeile. artist: (name, id) → eigener Link."""
    from parts import Pic, two
    head = Gtk.Button(focus_on_click=False, hexpand=True)
    head.add_css_class("plain")
    head.set_child(hbox(Pic(side, thumb, glyph, round_), two(title, sub), spacing=10))
    head.connect("clicked", lambda *_: on_open())
    row = hbox(head, spacing=6)
    row.add_css_class("row2")
    if artist and artist[0]:
        row.append(artist_link(*artist, css="m"))
    row.append(label(right, "m", "sm"))
    row.set_size_request(-1, side + 9)
    return row
