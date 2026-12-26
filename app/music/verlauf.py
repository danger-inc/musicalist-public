# musicalist – Hörverlauf als Ansicht in der rechten Spalte (Taste h): sieben Tage als Knöpfe, darunter die Titel des gewählten Tages.
# Klick = abspielen, + / » anhängen / als nächstes, 󰄜 = am Handy gehört. Daten: engine.History (history.json).
import datetime
import time

from gi.repository import Gtk

import engine
import tui
from engine import fmt
from parts import Pic, btn, cls, item
from tui import label, hbox, vbox

ROWS = 120
WD = ("mo", "di", "mi", "do", "fr", "sa", "so")


def week(items, today=None):
    """Nur die letzten 7 Tage (angezeigt wird nur das, gespeichert bleibt alles)."""
    first = (today or datetime.date.today()) - datetime.timedelta(days=6)
    return [x for x in items if datetime.date.fromtimestamp(x.get("at", 0)) >= first]


def day_name(ts):
    d = datetime.date.fromtimestamp(ts)
    today = datetime.date.today()
    if d == today:
        return "heute"
    if d == today - datetime.timedelta(days=1):
        return "gestern"
    wd = ("mo", "di", "mi", "do", "fr", "sa", "so")[d.weekday()]
    return f"{wd} {d.day}.{d.month}."


def _day(it):
    return datetime.date.fromtimestamp(it.get("at", 0))


class HistoryView:
    def __init__(self, win, player):
        self.win, self.p, self.day, self.enabled = win, player, None, True
        self.days = Gtk.Box(spacing=4, homogeneous=True)
        self.name, self.count = label("", "h"), label("", "m", "sm", hexpand=True, ellipsize=True)
        self.list = vbox(spacing=0)
        self.limit = ROWS
        self.widget = vbox(self.days, hbox(self.name, self.count, btn("leeren", self._clear, danger=True, tip="ganzen hörverlauf löschen"), spacing=10),
                           Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True, child=self.list), spacing=7)
        player.listeners.append(self._on_player)

    def set_enabled(self, on):
        self.enabled = bool(on)
        self.win.view_btns["history"].set_sensitive(self.enabled)
        if not on and self.win.view == "history":
            self.win.show_view("now")

    def _on_player(self, what):
        if what in ("history", "track") and self.win.view_shown("history"):
            self.fill()

    def _clear(self):
        self.p.history.clear()
        self.p.emit("history")

    def _remove(self, it):
        i = next((i for i, x in enumerate(self.p.history.items) if x is it), None)
        if i is not None:
            self.p.history.remove(i)
        self.fill()

    def _pick(self, d):
        self.day, self.limit = d, ROWS
        self.fill()

    def _items(self):
        """Eigener Verlauf plus das, was andere eigene Geräte ins Hörprotokoll abgeglichen haben (Handy, weitere Rechner)."""
        j = self.p.journal
        if j.rows is None:
            tui.background(j.load, done=lambda _r: self.win.view_shown("history") and self.fill())
            return week(self.p.history.items)
        first, me, far = time.time() - 7 * 86400, engine.device_id()[:8], []
        for e in reversed(j.rows):
            if e["at"] < first:
                break
            if e.get("dev") and e["dev"] != me and (e.get("p") or 0) >= 5:
                far.append({**engine.Stats.rebuild(e["id"], e.get("t") or "?", e.get("a") or "", e.get("d") or 0), "album": e.get("al"), "at": e["at"], "dev": e["dev"]})
        return week(sorted(self.p.history.items + far, key=lambda x: -x.get("at", 0)))

    def fill(self):
        if self.win.songs.open_pop is not None:      # offenes Menü (z. B. „zu playlist“): Zeilen nicht unter ihm wegnehmen
            return
        items = self._items()
        today = datetime.date.today()
        n = {}
        for x in items:
            n[_day(x)] = n.get(_day(x), 0) + 1
        sel = self.day if n.get(self.day) else next((_day(x) for x in items), today)
        tui.clear(self.days)
        for k in range(7):
            d = today - datetime.timedelta(days=k)
            b = Gtk.Button(focus_on_click=False, sensitive=bool(n.get(d)), tooltip_text=f"{n.get(d, 0)} titel")
            b.set_child(vbox(label(WD[d.weekday()], xalign=0.5), label(str(d.day), xalign=0.5), spacing=0))
            cls(b, "tbtn", *(("on",) if d == sel else ()))
            b.connect("clicked", lambda _b, d=d: self._pick(d))
            self.days.append(b)
        rows = [x for x in items if _day(x) == sel]
        self.name.set_label(day_name(rows[0]["at"]) if rows else "heute")
        self.count.set_label(f"{len(rows)} titel · {sum(x.get('duration') or 0 for x in rows) // 60} min")
        tui.clear(self.list)
        for it in rows[:self.limit]:
            self.list.append(self._row(it))
        if len(rows) > self.limit:
            self.list.append(btn(f"{len(rows) - self.limit} weitere anzeigen", lambda: (setattr(self, "limit", self.limit + ROWS), self.fill()), "q"))
        if not rows:
            self.list.append(label("in den letzten 7 tagen nichts gehört. titel landen hier nach 5 s wiedergabe.", "empty", wrap=True))

    def _row(self, it):
        p = self.p
        t = {k: it.get(k) for k in ("videoId", "title", "artist", "album", "duration", "thumb")}
        when = label(time.strftime("%H:%M", time.localtime(it.get("at", 0))), "m", "sm")
        when.set_width_chars(5)

        def play():
            p.ctx_once = ("verlauf", "")
            p.play_now(t)
            if p.autoplay:
                p.start_radio(t)
        acts = [cls(btn(g, fn, "q", tip=tip), "late") for g, tip, fn in (("+", "anhängen", lambda: (p.add(dict(t)), self.win.say(f"+ {t['title']}"))),
                                                                       ("»", "als nächstes", lambda: (p.add(dict(t), next_=True), self.win.say(f"» {t['title']}"))))]
        for a in acts:
            a.set_visible(False)
        phone = label("󰄜", "m") if it.get("dev") else None          # am Handy gehört (Abgleich)
        row = item(Pic(34, t["thumb"], "󰝚"), t["title"] or "?", t["artist"] or "", fn=play, acts=[phone, *acts])
        row.prepend(when)
        when.set_margin_end(10)
        row.set_tooltip_text(" · ".join(x for x in (t["title"], t["artist"], t.get("album"), fmt(t["duration"] or 0)) if x))
        self.win.songs.attach(row, t, lambda: [] if it.get("dev") else [("✕", "aus dem verlauf entfernen", lambda: self._remove(it), True)])
        mo = Gtk.EventControllerMotion()
        mo.connect("enter", lambda *_: [a.set_visible(True) for a in acts])
        mo.connect("leave", lambda *_: [a.set_visible(False) for a in acts])
        row.add_controller(mo)
        return row
