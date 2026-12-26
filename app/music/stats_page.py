# musicalist – Tab „analyse“: Hörverhalten genau auswerten, mit Wochen-, Monats- und Jahresrückblick
# (Teil von MusicWindow, siehe ui.py). Rechnet analyse.py im Hintergrund über das Hörprotokoll (engine.Journal).
import math
import os
import random

from gi.repository import Gdk, GLib, Gtk, Pango, PangoCairo

import tui
from tui import label, hbox, vbox
import analyse as A
import engine
from engine import Stats
from parts import Bar, Pic, Sec, btn, chips, cls, flow, item, margins, split, wrap_row
from rows import artist_link

ART_OPTS = [("w", "woche  w"), ("m", "monat  m"), ("y", "jahr  j"), ("a", "gesamt  g")]


def _rgba(name, fallback=(0.9, 0.7, 0.55)):
    c = tui.colors().get(name)
    return (c.red, c.green, c.blue) if c else fallback


def hm(sec):
    """Hörzeit groß: „5:31 h“."""
    m = int(sec // 60)
    return f"{m // 60}:{m % 60:02d} h" if m >= 60 else f"{m} min"


# ---------- gezeichnete Diagramme ----------
class BarChart(Gtk.DrawingArea):
    """Säulen (z. B. Hörzeit je Tag/Monat), Beschriftung darunter, genaue Werte als Tooltip."""

    def __init__(self, height=150):
        super().__init__(content_height=height, hexpand=True, has_tooltip=True)
        self.items = []
        self.set_draw_func(self._draw)
        self.connect("query-tooltip", self._tip)

    def set_items(self, items):
        """items: [{"v": wert, "short": beschriftung, "tip": text, "now": bool, "future": bool}]"""
        self.items = items
        self.queue_draw()

    def _slot(self, w):
        return (w - 2) / max(1, len(self.items))

    def _draw(self, _a, cr, w, h):
        if not self.items:
            return
        p, fg = _rgba("primary"), _rgba("foreground", (0.9, 0.9, 0.9))
        lay = self.create_pango_layout("")
        lay.set_font_description(Pango.FontDescription.from_string(f"{tui.FONT} 9"))
        lab_h, top = 22, 22
        ch = h - lab_h - top
        vmax = max(i["v"] for i in self.items) or 1
        slot = self._slot(w)
        bw = max(2.0, slot * 0.72)
        # Beschriftung: nur jede k-te, damit nichts überlappt
        widest = max(len(i["short"]) for i in self.items) * 7.4 + 6
        k = max(1, math.ceil(widest / max(1, slot)))
        for n, it in enumerate(self.items):
            x = 1 + n * slot + (slot - bw) / 2
            bh = (it["v"] / vmax) * ch if it["v"] else 0
            if it.get("future"):
                cr.set_source_rgba(*fg, 0.10)
                cr.rectangle(x, top + ch - 2, bw, 2)
                cr.fill()
            elif bh:
                cr.set_source_rgba(*p, 1.0 if it["v"] == vmax else 0.42)
                y = 0.0
                while y < bh:                              # Streifen wie im Rest der App: 6 px Balken, 3 px Luft
                    d = min(6.0, max(1.0, bh - y))
                    cr.rectangle(x, top + ch - y - d, bw, d)
                    y += 9
                cr.fill()
                if slot >= 30:
                    lay.set_text(str(round(it["v"] / 60)), -1)
                    tw, _th = lay.get_pixel_size()
                    cr.set_source_rgba(*fg, 0.64)
                    cr.move_to(1 + n * slot + slot / 2 - tw / 2, top + ch - bh - 18)
                    PangoCairo.show_layout(cr, lay)
            else:
                cr.set_source_rgba(*fg, 0.18)
                cr.rectangle(x, top + ch - 1, bw, 1)
                cr.fill()
            if n % k == 0 or it.get("now"):
                lay.set_text(it["short"], -1)
                tw, _th = lay.get_pixel_size()
                cr.set_source_rgba(*(p if it.get("now") else fg), 1.0 if it.get("now") else 0.55)
                cr.move_to(1 + n * slot + slot / 2 - tw / 2, h - lab_h + 4)
                PangoCairo.show_layout(cr, lay)

    def _tip(self, _w, x, _y, _kb, tip):
        if not self.items:
            return False
        n = int((x - 1) / self._slot(self.get_width()))
        if 0 <= n < len(self.items):
            tip.set_text(self.items[n]["tip"])
            return True
        return False


class Heat(Gtk.DrawingArea):
    """Raster (Zeilen × Spalten), Farbstärke = Wert. Wochentag × Stunde oder Kalender (Tage × Wochen)."""

    def __init__(self, rows, cols, row_labels, col_labels, cell_h=22, left=33, center=False):
        super().__init__(hexpand=True, has_tooltip=True, content_height=rows * cell_h + 20)
        self.rows, self.cols, self.cell_h, self.left = rows, cols, cell_h, left
        self.row_labels, self.col_labels = row_labels, col_labels     # col_labels: {spalte: text}
        self.center = center                                          # Spaltenbeschriftung mittig
        self.vals = [[0.0] * cols for _ in range(rows)]
        self.tips = {}
        self.mark = None
        self.set_draw_func(self._draw)
        self.connect("query-tooltip", self._tip)

    def set_data(self, vals, tips, mark=None):
        self.vals, self.tips, self.mark = vals, tips, mark
        self.queue_draw()

    def _cell(self, w):
        return (w - self.left) / self.cols

    def _draw(self, _a, cr, w, h):
        p, fg = _rgba("primary"), _rgba("foreground", (0.9, 0.9, 0.9))
        lay = self.create_pango_layout("")
        lay.set_font_description(Pango.FontDescription.from_string(f"{tui.FONT} 9"))
        cw, chh = self._cell(w), self.cell_h
        vmax = max((v for row in self.vals for v in row if v is not None), default=0) or 1
        gap = 4 if cw > 12 else 2 if cw > 7 else 1
        for r in range(self.rows):
            if self.row_labels[r]:
                lay.set_text(self.row_labels[r], -1)
                cr.set_source_rgba(*fg, 0.55)
                cr.move_to(0, r * chh + (chh - gap - 14) / 2)
                PangoCairo.show_layout(cr, lay)
            for c in range(self.cols):
                v = self.vals[r][c]
                if v is None:                    # außerhalb des Zeitraums
                    continue
                x, y = self.left + c * cw, r * chh
                if v:
                    cr.set_source_rgba(*p, 0.18 + 0.82 * (v / vmax) ** 0.6)
                else:
                    cr.set_source_rgba(*fg, 0.07)
                rd = min(3, (cw - gap) / 4)
                x1, y1 = x + cw - gap - rd, y + chh - gap - rd
                cr.new_sub_path()
                for ax, ay, a0 in ((x1, y + rd, -1.5708), (x1, y1, 0), (x + rd, y1, 1.5708), (x + rd, y + rd, 3.1416)):
                    cr.arc(ax, ay, rd, a0, a0 + 1.5708)
                cr.close_path()
                cr.fill()
                if self.mark == (r, c):
                    cr.set_source_rgba(*fg, 0.9)
                    cr.set_line_width(1)
                    cr.rectangle(x + 0.5, y + 0.5, cw - gap - 1, chh - gap - 1)
                    cr.stroke()
        for c, text in self.col_labels.items():
            lay.set_text(text, -1)
            tw, _th = lay.get_pixel_size()
            cr.set_source_rgba(*fg, 0.55)
            cr.move_to(self.left + c * cw + ((cw - tw) / 2 if self.center else 0), self.rows * chh + 2)
            PangoCairo.show_layout(cr, lay)

    def _tip(self, _w, x, y, _kb, tip):
        c = int((x - self.left) / self._cell(self.get_width()))
        r = int(y / self.cell_h)
        text = self.tips.get((r, c))
        if text:
            tip.set_text(text)
            return True
        return False


# ---------- Seite ----------
class StatsMixin:
    """Tab „analyse“. Zustand: an_art (w/m/y/a), an_off (0 = laufender Zeitraum), an_res (letzte Auswertung)."""

    def build_stats(self):
        self.an_art = "w"                    # immer laufende Kalenderwoche (Wunsch), nicht die zuletzt gewählte Art
        self.an_off, self.an_res, self.an_gen, self.an_dirty = 0, None, 0, True
        self.an_more = set()                 # aufgeklappte Abschnitte
        self.an_clear_armed = 0
        self._an_refresh_id = None
        self.an_sel = chips(ART_OPTS, "w", self.an_set_art)
        self.an_prev = btn("‹", lambda: self.an_step(-1), tip="früherer zeitraum (bild ↑)")
        self.an_next = btn("›", lambda: self.an_step(1), tip="späterer zeitraum (bild ↓)")
        self.an_today = btn("jetzt", lambda: self.an_go(0), tip="zum laufenden zeitraum (pos1)")
        self.an_title = label("", "h")
        self.an_play = btn("󰐊 top 50 spielen", lambda: self.an_res and not self.an_res.get("empty") and self._play_list(self.an_res["tracks"][:50], 0, self.an_res["title"]), "on")
        pics = btn("󰄨 rückblick-bilder", lambda: (self.show_tab("friends"), self._fr_goto(("recaps", "-"))), tip="wochen-, monats- und jahresbild")
        pics.set_visible(getattr(self.fr, "recaps", None) is not None)
        self.an_box = vbox(spacing=26)
        bar = wrap_row(hbox(self.an_prev, self.an_title, self.an_next, self.an_today, spacing=8), hbox(pics, self.an_play, spacing=8))
        self.an_page = self.page_box(self.page_head("hörverhalten", self.an_sel), bar, self.an_box)
        self.add_page("stats", self.an_page)
        self.an_scroll = self._page_scroller("stats")
        self.p.journal.listeners.append(self.an_changed)
        GLib.timeout_add_seconds(6, lambda: self.an_check_review() and False)
        GLib.timeout_add_seconds(3600, lambda: self.an_check_review() or True)    # läuft als Daemon tagelang

    # ----- Steuerung -----
    def an_set_art(self, art):
        self.an_art, self.an_off = art, 0
        self.an_sel.set(art)
        engine.set_setting("analyse_art", art)
        self.an_refresh(top=True)

    def an_step(self, d):
        r = self.an_res
        if d < 0 and r is not None and not r.get("older") and not r.get("empty"):
            return
        if d > 0 and self.an_off >= 0:
            return
        self.an_go(self.an_off + d)

    def an_go(self, off):
        self.an_off = min(0, off)
        self.an_refresh(top=True)

    def an_key(self, kv):
        """Tasten im Tab analyse (nur ohne Fokus im Eingabefeld)."""
        keys = {Gdk.KEY_Page_Up: lambda: self.an_step(-1), Gdk.KEY_Page_Down: lambda: self.an_step(1),
                Gdk.KEY_Home: lambda: self.an_go(0), Gdk.KEY_w: lambda: self.an_set_art("w"),
                Gdk.KEY_m: lambda: self.an_set_art("m"), Gdk.KEY_j: lambda: self.an_set_art("y"),
                Gdk.KEY_g: lambda: self.an_set_art("a")}
        fn = keys.get(kv)
        if fn:
            fn()
            return True
        return False

    def an_changed(self):
        """Neuer Eintrag im Hörprotokoll: sichtbar → gleich (gebündelt) neu rechnen, sonst beim nächsten Öffnen."""
        self.an_dirty = True
        if self.current_tab() == "stats" and self._an_refresh_id is None:
            self._an_refresh_id = GLib.timeout_add_seconds(3, self._an_refresh_later)

    def _an_refresh_later(self):
        self._an_refresh_id = None
        if self.current_tab() == "stats":
            self.an_refresh()
        return False

    def an_shown(self):
        """Tab wurde geöffnet."""
        pend = getattr(self, "an_pending", None)
        if pend:                                   # neuer Rückblick wartet → direkt dorthin
            self.an_pending = None
            art, key = pend
            seen = dict(engine.setting("review_seen") or {})
            seen[art] = key
            engine.set_setting("review_seen", seen)
            self.an_art, self.an_off = art, -1
            self.an_sel.set(art)
            self.an_refresh(top=True)
        elif (self.an_art, self.an_off) != ("w", 0) and not self.nav_opening:    # Daemon läuft tagelang: beim Öffnen zurück auf die laufende Woche
            self.an_art, self.an_off = "w", 0
            self.an_sel.set("w")
            self.an_refresh(top=True)
        elif self.an_dirty or self.an_res is None:
            self.an_refresh()

    def an_refresh(self, top=False):
        self.an_dirty = False
        self.an_gen += 1
        gen, art, off = self.an_gen, self.an_art, self.an_off
        if self.an_res is None:
            tui.clear(self.an_box)
            self.an_box.append(label("rechne …", "empty"))
        pos = 0 if top else self.an_scroll.get_vadjustment().get_value()

        def work():
            rows = list(self.p.journal.load())
            return A.analyse(rows, art, off)

        def done(res):
            if gen != self.an_gen:
                return
            if isinstance(res, Exception):
                engine.log(f"analyse: {res}")
                tui.clear(self.an_box)
                self.an_box.append(label(f"auswertung fehlgeschlagen: {res}", "empty", wrap=True))
                return
            self.an_res = res
            self.an_render(res)
            GLib.idle_add(lambda: self.an_scroll.get_vadjustment().set_value(pos) and False)
        tui.background(work, done=done)

    # ----- Rückblick-Hinweis: neue Woche/Monat/Jahr -----
    @staticmethod
    def _period_key(art, lo):
        import datetime as dt
        d = dt.date.fromtimestamp(lo + 3600 * 12)
        return {"w": "%d-W%02d" % d.isocalendar()[:2], "m": f"{d.year}-{d.month:02d}", "y": str(d.year)}[art]

    def an_check_review(self):
        """Ist ein Zeitraum (Jahr > Monat > Woche) frisch zu Ende und noch nicht angesehen → Hinweis."""
        if not engine.setting("history"):
            return False

        def work():
            rows = self.p.journal.load()
            for art in ("y", "m", "w"):
                lo, hi, title, _sub = A.bounds(art, -1)
                if any(lo <= e["at"] < hi for e in reversed(rows[-20000:])):
                    key = self._period_key(art, lo)
                    seen = (engine.setting("review_seen") or {}).get(art)
                    if seen is None:             # erster Start mit dieser Version: still als gesehen merken
                        return ("init", art, key, title)
                    if seen != key:
                        return ("new", art, key, title)
            return None

        def done(res):
            if not res or isinstance(res, Exception):
                return
            kind, art, key, title = res
            if kind == "init":
                seen = dict(engine.setting("review_seen") or {})
                for a in ("w", "m", "y"):
                    lo, _hi, _t, _s = A.bounds(a, -1)
                    seen.setdefault(a, self._period_key(a, lo))
                engine.set_setting("review_seen", seen)
                return
            if getattr(self, "an_pending", None) == (art, key):
                return                           # schon gemeldet, noch nicht angesehen
            self.an_pending = (art, key)
            what = {"w": "wochen", "m": "monats", "y": "jahres"}[art]
            self.say(f"󰄨 dein {what}rückblick ist da ({title}) – unter hörverhalten", seconds=12)
        tui.background(work, done=done)
        return False

    # ----- Darstellung -----
    def an_render(self, r):
        self.an_title.set_label(" · ".join(x for x in (r["title"], r["sub"] if r["art"] != "a" else "") if x))
        self.an_title.set_tooltip_text(r["sub"] + ("  · läuft noch" if r.get("running") and r["art"] != "a" else ""))
        self.an_prev.set_sensitive(bool(r.get("older")) or bool(r.get("empty")))
        self.an_next.set_sensitive(self.an_off < 0)
        self.an_today.set_visible(self.an_off < 0 and r["art"] != "a")
        self.an_prev.set_visible(r["art"] != "a")
        self.an_next.set_visible(r["art"] != "a")
        self.an_play.set_sensitive(not r.get("empty"))
        box = self.an_box
        tui.clear(box)
        if r.get("empty"):
            if not engine.setting("history"):
                msg = "der hörverlauf ist aus (einstellungen) – dann wird nichts protokolliert"
            elif not r["total_rows"]:
                msg = "noch nichts gehört – die analyse füllt sich beim hören"
            else:
                msg = "in diesem zeitraum nichts gehört"
            box.append(label(msg, "empty", wrap=True))
            box.append(self._an_log_panel(r))
            return

        def part(fn):
            try:
                return fn(r)
            except Exception as e:  # noqa: BLE001 – ein kaputter Abschnitt darf nicht die ganze Seite kosten
                engine.log(f"analyse {fn.__name__}: {type(e).__name__}: {e}")
                return None
        for fns in ((self._an_overview,), (self._an_timeline, self._an_habits), (self._an_top_tracks, self._an_top_artists), (self._an_top_albums, self._an_discover),
                    (self._an_behaviour, self._an_sessions), (self._an_sources, self._an_variety), (self._an_taste, self._an_milestones), (self._an_log_panel,)):
            ws = [w for w in map(part, fns) if w is not None]
            if ws:
                box.append(ws[0] if len(ws) == 1 and len(fns) == 1 else split(*ws, weights=(1, 1), gap=34, narrow=620))

    # kleine Bausteine
    @staticmethod
    def _panel(title, *children, acts=(), note=""):
        p = Sec(title, None, acts, note, spacing=10)
        p.set_valign(Gtk.Align.START)
        for c in children:
            if c is not None:
                p.body.append(c)
        return p

    @staticmethod
    def _line(text, *names):
        return label(text, *(names or ("m",)), "sm", wrap=True)

    @staticmethod
    def _sub(text):
        return margins(label(text, "m", "sm", wrap=True), 8, 0, 0)

    @staticmethod
    def _kv(rows):
        """Zeilen „name … wert“."""
        box = vbox(spacing=0)
        for k, v in rows:
            val = label(v, "h", xalign=1, wrap=True, hexpand=True)
            r = hbox(label(k, "m"), val, spacing=14)
            r.set_size_request(-1, 28)
            box.append(r)
        return box

    def _facts(self, key, rows, extra=(), n=4):
        """Die wichtigsten n Angaben; „mehr“ zeigt alle und extra() (weitere Diagramme)."""
        on = key in self.an_more
        out = [self._kv(rows if on else rows[:n])]
        if on:
            out += extra() if callable(extra) else []
        if on or len(rows) > n or callable(extra):
            b = btn("weniger" if on else "mehr", lambda: self._toggle_more(key), "q")
            b.set_halign(Gtk.Align.START)
            out.append(b)
        return out

    def _bars(self, rows, rank=False):
        """[(anteil 0–1, text oder widget, rechts, klick)] → Zeilen: Name und Angabe, darunter ein Balken."""
        box = vbox(spacing=0)
        for i, (frac, text, right, click) in enumerate(rows):
            mid = text if isinstance(text, Gtk.Widget) else label(text, "h", ellipsize=True)
            mid.set_hexpand(True)
            rl = label(right, "m", "sm", xalign=1)
            bar = Bar(100)
            bar.set_value(max(0, min(100, frac * 100)))
            bar.set_hexpand(True)
            inner = vbox(hbox(mid, rl, spacing=10), bar, spacing=5, hexpand=True, valign=Gtk.Align.CENTER)
            if rank:
                num = label(str(i + 1), "m")
                num.set_width_chars(2)
                inner = hbox(num, inner, spacing=10)
            inner.set_size_request(-1, 47)
            if click:
                b = cls(Gtk.Button(child=inner, hexpand=True, focus_on_click=False), "plain", "row2")
                b.connect("clicked", lambda _b, f=click: f())
                inner = b
            box.append(inner)
        return box

    def _more_btn(self, key, n_all, shown):
        if n_all <= shown and key not in self.an_more:
            return None
        on = key in self.an_more
        b = btn("weniger" if on else f"alle {n_all} zeigen", lambda: self._toggle_more(key), "q")
        b.set_halign(Gtk.Align.CENTER)
        return b

    def _toggle_more(self, key):
        self.an_more ^= {key}
        self._an_rerender()

    def _an_rerender(self):
        if self.an_res:
            pos = self.an_scroll.get_vadjustment().get_value()
            self.an_render(self.an_res)
            GLib.idle_add(lambda: self.an_scroll.get_vadjustment().set_value(pos) and False)

    @staticmethod
    def _badge(text):
        return label(text, "accent", "xs")

    @staticmethod
    def _day(d):
        """„mo, 3. nov“ – mit Jahr, wenn es nicht das laufende ist."""
        y = f" {d.year}" if d.year != A.day_key(GLib.get_real_time() / 1e6).year else ""
        return f"{A.WD[d.weekday()]}, {d.day}. {A.MON[d.month - 1]}{y}"

    # ----- Abschnitte -----
    def _an_overview(self, r):
        b, prev, dl = r["base"], r["prev"], r["deltas"]
        ns, na = len(r["new_tracks"]) if r.get("know_new") else 0, len(r["new_artists"]) if r.get("know_new") else 0
        vs = f"vergleich: {prev['title']}" + (" bis zum gleichen zeitpunkt" if prev.get("partial") else "") if prev else None
        diff = b["secs"] - prev["secs"] if prev and prev.get("secs") else None
        ago = {"w": "zur vorwoche", "m": "zum vormonat", "y": "zum vorjahr"}.get(r["art"], "")
        n, *_ = r["streak"]
        g = cls(Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, min_children_per_line=2, max_children_per_line=4, row_spacing=8), "box")
        more = lambda k: (f"{'+' if dl[k] >= 0 else ''}{dl[k]:.0f} % {ago}" if dl.get(k) is not None else "")
        for num, name, sub, tip in ((hm(b["secs"]), "hörzeit", f"{'+' if diff >= 0 else '−'}{A.dur(abs(diff))} {ago}" if diff is not None else "", vs),
                                    (str(b["tracks"]), "titel", f"{ns} davon neu" if ns else more("tracks"), f"{b['starts']} angespielt, {b['plays']} davon ≥ 30 s oder halb gehört"),
                                    (str(b["artists"]), "künstler·innen", f"{na} neu entdeckt" if na else more("artists"), vs),
                                    (f"{r.get('streak_now') or n} {'tag' if (r.get('streak_now') or n) == 1 else 'tage'}", "serie", f"rekord: {n}", "tage in folge gehört")):
            c = vbox(label(num, "kpi", ellipsize=True), label(name, "m", ellipsize=True), label(sub or " ", "accent", "sm", ellipsize=True), spacing=2)
            c.set_tooltip_text(tip)
            c.set_size_request(118, -1)
            g.append(Gtk.FlowBoxChild(child=c, focusable=False))
        if not r["story"]:
            return g
        on = "story" in self.an_more
        b = btn("weniger" if on else "mehr", lambda: self._toggle_more("story"), "q")
        b.set_valign(Gtk.Align.START)
        return vbox(g, hbox(vbox(*[label(x, "m", "sm", wrap=True) for x in (r["story"] if on else r["story"][:1])], spacing=4, hexpand=True), b, spacing=8), spacing=8)

    def _an_timeline(self, r):
        chart = BarChart()
        items = []
        for b in r["timeline"]:
            tip = f"{b['long']} · {A.dur(b['secs'])} · {b['plays']} wiedergaben"
            if b["artist"]:
                tip += f"\nmeist: {b['artist']}"
            if b["track"] and b["track"][0]:
                tip += f"\ntitel: {b['track'][0]}"
            items.append({"v": b["secs"], "short": b["short"], "tip": tip, "now": b["now"], "future": b["future"]})
        chart.set_items(items)
        d, v = r["best_day"]
        parts = [chart, self._line(f"stärkster tag: {self._day(d)} mit {A.dur(v)}  ·  ø {A.dur(r['per_day'])} "
                                   f"pro tag, ø {A.dur(r['per_active_day'])} an hör-tagen", "dim")]
        if r["art"] in ("y", "a", "m"):
            parts.insert(1, self._calendar(r))
        return self._panel("verlauf", *parts, note="minuten je " + {"y": "monat", "a": "zeitabschnitt"}.get(r["art"], "tag"))

    def _month_calendar(self, r):
        """Monat als Kalenderblatt: Zeilen = Wochen, Spalten = mo–so."""
        import datetime as dt
        lo, hi = A.day_key(r["lo"]), A.day_key(r["hi"] - 1)
        start = lo - dt.timedelta(days=lo.weekday())
        weeks = (hi - start).days // 7 + 1
        today = A.day_key(GLib.get_real_time() / 1e6)
        vals = [[None] * 7 for _ in range(weeks)]
        tips, mark = {}, None
        for i in range(weeks * 7):
            d = start + dt.timedelta(days=i)
            row, c = i // 7, i % 7
            if lo <= d <= hi:
                v = r["days"].get(d.isoformat(), 0.0)
                vals[row][c] = v if d <= today else None
                tips[(row, c)] = f"{self._day(d)} · {A.dur(v) if v else 'nichts gehört'}"
                if d == today:
                    mark = (row, c)
        labels = [f"kw {(start + dt.timedelta(weeks=w)).isocalendar()[1]}" for w in range(weeks)]
        h = Heat(weeks, 7, labels, {c: A.WD[c] for c in range(7)}, cell_h=24, left=44, center=True)
        h.set_data(vals, tips, mark)
        h.set_hexpand(False)
        h.set_halign(Gtk.Align.START)
        h.set_size_request(44 + 7 * 36, -1)
        h.set_margin_top(6)
        return h

    def _calendar(self, r):
        """Kalender-Heatmap (wie bei GitHub): Spalten = Wochen, Zeilen = mo–so."""
        import datetime as dt
        if r["art"] == "m":
            return self._month_calendar(r)
        lo, hi = A.day_key(r["lo"]), A.day_key(min(r["hi"], r["lo"] + 400 * 86400 if r["art"] != "a" else r["hi"]) - 1)
        if r["art"] == "a":
            lo = max(lo, A.day_key(r["hi"] - 1) - dt.timedelta(days=370))
        start = lo - dt.timedelta(days=lo.weekday())
        weeks = (hi - start).days // 7 + 1
        vals = [[None] * weeks for _ in range(7)]
        tips, cols, last_m = {}, {}, None
        today = A.day_key(GLib.get_real_time() / 1e6)
        mark = None
        for i in range((hi - start).days + 1):
            d = start + dt.timedelta(days=i)
            c, row = i // 7, d.weekday()
            if d < lo or d > hi:
                continue
            v = r["days"].get(d.isoformat(), 0.0)
            vals[row][c] = v if d <= today else None
            tips[(row, c)] = f"{self._day(d)} · {A.dur(v) if v else 'nichts gehört'}"
            if d.month != last_m:
                cols[c] = A.MON[d.month - 1]
                last_m = d.month
            if d == today:
                mark = (row, c)
        h = Heat(7, weeks, ["mo", "", "mi", "", "fr", "", "so"], cols, cell_h=12)
        h.set_data(vals, tips, mark)
        h.set_margin_top(6)
        return h

    def _play_list(self, items, i, title):
        tracks = []
        for t in items:
            x = Stats.rebuild(t["id"], t["t"] or "?", t["a"] or "", t.get("d") or 0)
            if t.get("aid"):
                x["artistId"] = t["aid"]
            if t.get("al"):
                x["album"], x["albumId"] = t["al"], t.get("alid")
            tracks.append(x)
        self.p.play_tracks(tracks, start=i, src=("analyse", title))

    def _an_top_tracks(self, r):
        by_time = getattr(self, "an_track_sort", "plays") == "secs"
        items = r["tracks_time"] if by_time else r["tracks"]
        shown = items[:min(len(items) if "tracks" in self.an_more else 5, 100)]
        key = "secs" if by_time else "plays"
        top = shown[0][key] or 1
        rows = []
        for i, t in enumerate(shown):
            mid = hbox(label(t["t"] or "?", "h", ellipsize=True), label(t["a"] or "", "m", "sm", ellipsize=True), self._badge("neu") if t["new"] else None, spacing=8)
            mid.set_tooltip_text(f"{t['t']} · {t['a']}\n{t['plays']}× · {A.dur(t['secs'])}" + (f" · {t['skips']}× übersprungen" if t["det"] and t["skips"] else ""))
            rows.append((t[key] / top, mid, A.dur(t["secs"]) if by_time else f"{t['plays']}×", lambda i=i: self._play_list(shown, i, r["title"])))
        sort = btn("nach hörzeit ▾" if by_time else "nach plays ▾", None, tip="sortierung")
        sort.connect("clicked", lambda *_: self.sort_menu(sort, {"plays": "nach plays", "secs": "nach hörzeit"}, key, self._set_track_sort))
        top50 = items[:50]

        def to_playlist():
            if self.account is None:
                return self.say("dafür erst bei youtube music anmelden", error=True)
            name = f"musicalist · top {len(top50)} · {r['title']}"
            self.say("playlist wird angelegt …")

            def done(res):
                self.say(f"playlist „{name}“ angelegt" if not isinstance(res, Exception) else f"playlist: {engine.explain(res)}", error=isinstance(res, Exception))
            tui.background(self.p.music.create_playlist, name, [t["id"] for t in top50], done=done)
        return self._panel("top-titel", self._bars(rows, True), self._more_btn("tracks", len(items), 5),
                           acts=[sort, btn("󰒝", lambda: self._play_list(random.sample(top50, len(top50)), 0, r["title"]), "q", tip="mischen"),
                                 btn("󰐒", to_playlist, "q", tip="die top 50 als neue playlist bei youtube music")])

    def _set_track_sort(self, v):
        self.an_track_sort = v
        self._an_rerender()

    def _an_top_artists(self, r):
        items = r["artists"]
        shown = items[:min(len(items) if "artists" in self.an_more else 5, 100)]
        top = shown[0]["secs"] or 1
        rows = []
        for x in shown:
            mid = hbox(label(x["name"], "h", ellipsize=True), self._badge("neu") if x["new"] else None, spacing=8)
            mid.set_tooltip_text(f"{x['share']:.1f} % · {x['tracks']} titel · {x['ndays']} tage")
            rows.append((x["secs"] / top, mid, A.dur(x["secs"]), lambda x=x: self.open_artist({"artist": x["name"], "artistId": x["aid"]})))
        return self._panel("top-künstler·innen", self._bars(rows, True), self._more_btn("artists", len(items), 5))

    def _an_top_albums(self, r):
        items = r["albums"]
        if not items:
            return None
        shown = items[:min(len(items) if "albums" in self.an_more else 3, 60)]
        top = shown[0]["secs"] or 1
        rows = [(y["secs"] / top, hbox(label(y["al"], "h", ellipsize=True), label(y["a"], "m", "sm", ellipsize=True), spacing=8), A.dur(y["secs"]),
                 (lambda a=y["alid"]: self.open_detail("album", a)) if (y.get("alid") or "").startswith("MPRE") else None) for y in shown]
        return self._panel("top-alben", self._bars(rows, True), self._more_btn("albums", len(items), 3))

    def _an_discover(self, r):
        nt, na = r["new_tracks"], r["new_artists"]
        on = "disc" in self.an_more
        parts, acts = [], []
        if not r.get("know_new"):
            if r["art"] == "a":
                return None
            parts.append(self._line("hier beginnt dein protokoll. was neu für dich war, zeigt sich ab dem nächsten zeitraum"))
        elif nt:
            acts.append(btn("󰐊", lambda: self._play_list(nt, 0, "entdeckungen"), "q", tip="alle neuen titel spielen"))
            box = vbox(spacing=3)
            for i, t in enumerate(nt[:30 if on else 3]):
                first = t.get("first") or t.get("at")
                box.append(item(Pic(34, Stats.rebuild(t["id"], "", "", 0)["thumb"], "󰝚"), t["t"] or "?", t["a"] or "",
                                f"neu am {A.WD[A.day_key(first).weekday()]}" if first else f"{t['plays']}×", lambda i=i: self._play_list(nt, i, "entdeckungen")))
            parts.append(box)
        kv = [("neue titel", f"{len(nt)}"), ("neue künstler·innen", f"{len(na)}"), ("davon hörzeit", f"{r['new_share']:.0f} %")] if r.get("know_new") else []
        if r.get("obsession"):
            t, d, n = r["obsession"]
            kv.append(("obsession", f"„{t['t']}“, {n}× am {self._day(d)}"))
        if r.get("earworm"):
            t, n = r["earworm"]
            kv.append(("ohrwurm", f"„{t['t']}“, {n} tage in folge"))
        if r.get("evergreen") and r["evergreen"]["ndays"] > 1:
            kv.append(("dauerbrenner", f"„{r['evergreen']['t']}“, an {r['evergreen']['ndays']} tagen"))
        if on:
            parts.append(self._kv(kv))
            if na:
                parts += [self._sub("neue künstler·innen"), self._bars([(x["secs"] / (na[0]["secs"] or 1), x["name"], A.dur(x["secs"]), lambda x=x: self.open_artist(
                    {"artist": x["name"], "artistId": x["aid"]})) for x in na[:6]])]
            if r.get("comebacks"):
                box = flow(10)
                for x in r["comebacks"][:12]:
                    box.append(artist_link(x["name"], x["aid"], css="accent", chars=22))
                parts += [self._sub("comebacks, über 3 monate nicht gehört"), box]
        if kv:
            b = btn("weniger" if on else "mehr", lambda: self._toggle_more("disc"), "q")
            b.set_halign(Gtk.Align.START)
            parts.append(b)
        return self._panel("entdeckungen", *parts, acts=acts) if parts else None

    def _an_habits(self, r):
        tips = {}
        for d in range(7):
            for hr in range(24):
                v = r["heat"][d][hr]
                tips[(d, hr)] = f"{A.WDAYS[d]}, {hr}–{hr + 1} uhr · {A.dur(v) if v else 'nichts'}"
        h = Heat(7, 24, A.WD, {})
        h.set_data(r["heat"], tips)
        tot = r["base"]["secs"] or 1
        wd = r["wdays"]
        best = max(((v, d, hr) for d, row in enumerate(r["heat"]) for hr, v in enumerate(row)), default=(0, 0, 0))
        parts = [h, self._line(f"am liebsten {A.WDAYS[best[1]]}s gegen {best[2]} uhr")]
        on = "hab" in self.an_more
        if on:
            parts += [self._sub(f"tageszeit · typ: {r['chronotype']}"), self._bars([(p / 100, name, f"{p:.0f} % · {A.dur(v)}", None) for name, v, p in r["dayparts"]]),
                      self._sub("wochentag"), self._bars([(v / (max(wd) or 1), A.WDAYS[i], f"{v / tot * 100:.0f} % · {A.dur(v)}", None) for i, v in enumerate(wd)])]
            kv = [("typischer start", f"{r['typ_first']} uhr"), ("typisches ende", f"{r['typ_last']} uhr"),
                  ("frühester start", f"{r['earliest'][1]} uhr am {self._day(r['earliest'][0])}"), ("spätestes ende", f"{r['latest'][1]} uhr am {self._day(r['latest'][0])}")]
            if r.get("workday_avg") is not None and r.get("weekend_avg") is not None:
                kv.append(("werktag / wochenende", f"ø {A.dur(r['workday_avg'])} / ø {A.dur(r['weekend_avg'])} pro tag"))
            parts += [self._sub("rhythmus"), self._kv(kv)]
        b = btn("weniger" if on else "mehr", lambda: self._toggle_more("hab"), "q")
        b.set_halign(Gtk.Align.START)
        return self._panel("wann du hörst", *parts, b, note="0 – 24 uhr")

    def _an_sessions(self, r):
        s = r["session_longest"]
        st = A.datetime.fromtimestamp(s["start"])
        en = A.datetime.fromtimestamp(s["end"])
        n, a, b = r["streak"]
        kv = [("sitzungen", f"{r['sessions']}"), ("längste", A.dur(s["secs"])), ("im schnitt", A.dur(r["session_avg"])),
              ("tage in folge", f"{r.get('streak_now') or 0}"), ("titel je sitzung", f"{r['session_tracks']:.1f}"),
              ("die längste war", f"{self._day(st.date())}, {st:%H:%M}–{en:%H:%M} ({s['n']} titel)"), ("tage gehört", f"{r['base']['days']} von {r['span_days']}"),
              ("im schnitt pro tag", f"{A.dur(r['per_day'])}, an hör-tagen {A.dur(r['per_active_day'])}")]
        if n > 1:
            kv.append(("längste serie", f"{n} tage ({self._day(a)} – {self._day(b)})"))
        if r["longest_gap"]:
            kv.append(("längste pause", f"{r['longest_gap']} {'tag' if r['longest_gap'] == 1 else 'tage'} ohne musik"))
        hist = r["session_hist"]
        names = ["unter 10 min", "10–30 min", "30–60 min", "1–2 stunden", "über 2 stunden"]
        return self._panel("sitzungen & serien", *self._facts("sess", kv, lambda: [
            self._sub("länge der sitzungen"), self._bars([(v / (max(hist) or 1), names[i], f"{v}×", None) for i, v in enumerate(hist)])]))

    def _an_behaviour(self, r):
        if not r.get("det_n"):
            return self._panel("so hörst du", self._line("dafür fehlen noch daten. überspringen, spulen und pausen werden erst seit version 1.16 protokolliert"))
        kv = [("ganz gehört", f"{r['complete_rate']:.0f} %"), ("übersprungen", f"{r['skip_rate']:.0f} %"), ("schnell weg (unter 10 s)", f"{r['early_skip']:.0f} %"),
              ("direkt wiederholt", f"{r['repeats']}×"), ("wiedergaben", f"{r['base']['plays']} von {r['base']['starts']} angespielten")]
        if r.get("skip_after"):
            kv.append(("übersprungen meist nach", A.dur(r["skip_after"])))
        kv += [("zurückgesprungen", f"{r['back_rate']:.0f} %"), ("gespult", f"ø {r['seeks']:.2f}× pro titel"), ("pausen", f"{r['pauses']}× · zusammen {A.dur(r['pause_secs'])}"),
               ("ø titellänge", A.dur(r["avg_len"]))]
        if r.get("volume") is not None:
            kv.append(("ø lautstärke", f"{r['volume']:.0f} %"))
        kv.append(("herzen", f"{r['liked_share']:.0f} % der hörzeit"))
        if r.get("shuffle_share"):
            kv.append(("zufallswiedergabe", f"{r['shuffle_share']:.0f} % der titel"))
        if r.get("xf_n"):
            kv.append(("überblendungen", f"{r['xf_n']}×"))
        if r.get("errors"):
            kv.append(("ladefehler", f"{r['errors']}×"))

        def extra():
            out = []
            if r.get("most_skipped"):
                top = r["most_skipped"][0]["skips"]
                out += [self._sub("am häufigsten übersprungen"), self._bars([(t["skips"] / top, f"{t['t']} · {t['a']}", f"{t['skips']} von {t['starts']}×", None) for t in r["most_skipped"]])]
            for title, rows in (("am ehesten weggeklickt", r.get("skip_artists")), ("am treuesten durchgehört", r.get("loyal_artists"))):
                if rows:
                    out += [self._sub(title), self._kv([(x["name"], f"{x['skip']:.0f} % übersprungen") for x in rows])]
            return out
        return self._panel("so hörst du", *self._facts("beh", kv, extra))

    def _an_sources(self, r):
        if not r.get("sources"):
            return None
        kv = [(n, f"{p:.0f} %") for n, _v, p in r["sources"][:3]]
        dev = {}
        for e in self.p.journal.rows or []:                       # Geräte: aus dem Protokoll, gleicher Zeitraum
            if r["lo"] <= e["at"] < r["hi"]:
                here = not e.get("dev") or e["dev"] == engine.device_id()[:8]
                dev["dieser rechner" if here else e.get("dn") or "anderes gerät"] = dev.get("dieser rechner" if here else e.get("dn") or "anderes gerät", 0) + (e.get("p") or 0)
        tot = sum(dev.values()) or 1
        dev = sorted(dev.items(), key=lambda x: -x[1])[:3]
        if len(dev) > 1:
            kv.append((" / ".join(n for n, _v in dev), " / ".join(f"{v / tot * 100:.0f}" for _n, v in dev) + " %"))
        kv += [(n, f"{p:.0f} %") for n, _v, p in r["sources"][3:9]]

        def extra():
            out = []
            if r.get("named_sources"):
                top = r["named_sources"][0][2] or 1
                out += [self._sub("meistgenutzte playlists, alben, radios, suchen"), self._bars([(v / top, f"{name} · {kind}", A.dur(v), None) for kind, name, v in r["named_sources"]])]
            if r.get("outputs") and any(n != "?" for n, _v, _p in r["outputs"]):
                out += [self._sub("gehört über"), self._kv([(n if n != "?" else "unbekannt", f"{p:.0f} %") for n, _v, p in r["outputs"]])]
            if r.get("kinds"):
                names = {"stream": "youtube (stream)", "offline": "offline-kopie", "lokal": "lokale dateien"}
                out += [self._sub("gespielt von"), self._kv([(names.get(n, n), f"{p:.0f} %") for n, _v, p in r["kinds"]])]
            return out
        return self._panel("quellen & geräte", *self._facts("src", kv, extra))

    def _an_variety(self, r):
        kv = [("vielfalt", f"{r['diversity']:.0f} von 100"), ("lieblings-künstler·in", f"{r['top1_share']:.0f} % der hörzeit"), ("top 5 künstler·innen", f"{r['top5_share']:.0f} % der hörzeit"),
              ("einmal gehört", f"{r['one_off']} titel"), ("lieblinge (3× und öfter)", f"{r['repeat_share']:.0f} % der wiedergaben"), ("alben", f"{r['base']['albums']}")]
        if r.get("longest_full"):
            t = r["longest_full"]
            kv.append(("längster ganz gehört", f"„{t['t']}“ ({A.dur(t['d'])})"))
        p = self._panel("vielfalt", *self._facts("var", kv))
        p.set_tooltip_text("vielfalt = wie gleichmäßig sich deine hörzeit auf künstler·innen verteilt: 100 = alle gleich viel, 0 = nur eine person")
        return p

    def _an_taste(self, r):
        rows = [b for b in r["timeline"] if b["artist"]]
        if len(rows) < 2:
            return None
        unit = {"w": "tag", "m": "tag", "y": "monat", "a": "zeitabschnitt"}[r["art"]]
        return self._panel("geschmack im verlauf", *self._facts("taste", [(b["long"], b["artist"]) for b in rows], n=7), note=f"pro {unit} am meisten")

    def _an_milestones(self, r):
        kv = []
        for n, e in r["milestones"]:
            d = A.datetime.fromtimestamp(e["at"])
            kv.append((f"{n}. wiedergabe" if n > 1 else "allererste", f"„{e['t']}“ · {e['a']} – {d.day}. {A.MON[d.month - 1]} {d.year}"))
        for n, e in r["hour_milestones"]:
            d = A.datetime.fromtimestamp(e["at"])
            kv.append((f"{n} stunden musik", f"erreicht mit „{e['t']}“ – {d.day}. {A.MON[d.month - 1]} {d.year}"))
        f, la = r["first"], r["last"]
        fd, ld = A.datetime.fromtimestamp(f["at"]), A.datetime.fromtimestamp(la["at"])
        kv.append(("erster titel", f"„{f['t']}“ · {f['a']} ({fd.day}. {A.MON[fd.month - 1]}, {fd:%H:%M})"))
        kv.append(("letzter titel", f"„{la['t']}“ · {la['a']} ({ld.day}. {A.MON[ld.month - 1]}, {ld:%H:%M})"))
        return self._panel("meilensteine", *self._facts("mile", kv))

    def _an_log_panel(self, r):
        rows = self.p.journal.rows or []
        old = sum(1 for e in rows if e.get("alt"))
        info = f"{len(rows)} einträge" + (f", davon {old} aus dem alten rückblick (ohne details)" if old else "")
        path = engine.JOURNAL.replace(os.path.expanduser("~"), "~")
        txt = self._line(f"{info} · nur auf diesem gerät: {path}\n"
                         "protokolliert wird nur bei eingeschaltetem hörverlauf (einstellungen).")
        self.an_clear_btn = btn("protokoll löschen", self._an_clear, danger=True, tip="löscht die ganze auswertung (nicht den verlauf). zweimal klicken.")
        return self._panel("protokoll", txt, acts=[self.an_clear_btn])

    def _an_clear(self):
        now = GLib.get_monotonic_time()
        if now - self.an_clear_armed > 4_000_000:
            self.an_clear_armed = now
            self.an_clear_btn.set_label("wirklich löschen?")
            return
        self.an_clear()

    def an_clear(self):
        self.an_clear_armed = 0
        self.p.journal.clear()
        self.p.stats.clear()
        self.an_res = None
        self.say("hörprotokoll gelöscht")
        self.an_refresh(top=True)
