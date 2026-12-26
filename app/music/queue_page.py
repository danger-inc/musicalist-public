# musicalist – Warteschlange (Teil von MusicWindow, siehe ui.py). Methoden greifen auf self (das Hauptfenster) zu.

import math
import time

from gi.repository import Gdk, GLib, Graphene, Gsk, Gtk

import istheme
import tui
from tui import hbox, vbox
import engine
from engine import fmt
import jam
from parts import Pic, Sec, avatar, btn, cls, grow, item, two
from rows import cols, label, who_chip


def drop_slot(kids, i, dy, first=0):
    """Platz, an dem eine gezogene Zeile landet. kids: [(y, höhe)] in Ruhelage, i: gezogene Zeile, dy: Zugweg, first: oberster erlaubter Platz.
    Eine Nachbarzeile weicht, sobald die Kante der gezogenen über ihre Mitte geht."""
    y, h = kids[i]
    at = i
    while at + 1 < len(kids) and y + dy + h > kids[at + 1][0] + kids[at + 1][1] / 2:
        at += 1
    while at <= i and at > first and y + dy < kids[at - 1][0] + kids[at - 1][1] / 2:
        at -= 1
    return at


class DragBox(Gtk.Box):
    """Liste, deren Zeilen man mit der Maus umsortiert: die gezogene schwebt am Zeiger, die anderen gleiten zur Seite,
    nach dem Loslassen gleitet alles an seinen Platz. Die Zeilen werden nur versetzt gezeichnet, das Layout bleibt in Ruhe."""
    __gtype_name__ = "MusDragBox"

    def __init__(self, on_drop):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.on_drop = on_drop          # (zeile, zeile davor|None, zeile danach|None) → Schlüssel der Zeile nach dem Umsortieren
        self.off = {}                   # Zeile → [Versatz jetzt, Ziel]
        self.row, self.held, self.lift = None, False, 0.0
        self.before = None              # sichtbare Lagen vor dem Umsortieren {Schlüssel: y}
        self._tid = self._t = 0

    def kids(self):
        out, c = [], self.get_first_child()
        while c is not None:
            out.append(c)
            c = c.get_next_sibling()
        return out

    def _y(self, c):
        ok, r = c.compute_bounds(self)
        return r.get_y() if ok else 0.0

    # ----- Ziehen -----
    def grab_row(self, row, y):
        self.all = self.kids()
        self.pos = [(self._y(c), c.get_height()) for c in self.all]
        self.i = self.at = self.all.index(row)
        self.first = 0 if hasattr(self.all[0], "q_t") else 1             # nicht über die oberste Überschrift
        self.row, self.held, self.y0, self.dy = row, True, y, 0.0
        self.sw = self.get_ancestor(Gtk.ScrolledWindow)
        self._run()

    def drag(self, dy):
        y, h = self.pos[self.i]
        last = self.pos[-1]
        self.dy = max(self.pos[self.first][0] - y, min(last[0] + last[1] - h - y, dy))
        self.off[self.row] = [self.dy, self.dy]
        self.at = drop_slot(self.pos, self.i, self.dy, self.first)
        for j, c in enumerate(self.all):
            if j != self.i:
                t = -h if self.i < j <= self.at else h if self.at <= j < self.i else 0.0
                if c in self.off or t:
                    self.off.setdefault(c, [0.0, 0.0])[1] = t
        self._run()

    def drop(self, cancel=False):
        if not self.held:
            return
        self.held = False
        if cancel or self.at == self.i:
            for o in self.off.values():
                o[1] = 0.0
            self._run()
            return
        order = [c for c in self.all if c is not self.row]
        order.insert(self.at, self.row)
        near = lambda js: next((order[j] for j in js if hasattr(order[j], "q_t")), None)
        before = {self.key(c): self._y(c) + self.off.get(c, (0.0,))[0] for c in self.all if c is not self.row}
        mine = self._y(self.row) + self.dy
        new = self.on_drop(self.row, near(range(self.at - 1, -1, -1)), near(range(self.at + 1, len(order))))
        before[new] = mine
        self.before, self.new = before, new
        self.queue_draw()

    @staticmethod
    def key(c):
        return id(c.q_t) if hasattr(c, "q_t") else c

    # ----- Bewegung -----
    def _run(self):
        if not self._tid:
            self._t = 0
            self._tid = self.add_tick_callback(self._tick)
        self.queue_draw()

    def _tick(self, _w, clock):
        t = clock.get_frame_time() / 1e6
        dt = min(0.05, t - self._t) if self._t else 0.016
        self._t = t
        k = 1.0 if istheme.eco() else 1 - math.exp(-dt * 18)
        if self.held:
            self._edge(dt)
        for c, o in list(self.off.items()):
            o[0] = o[1] if abs(o[1] - o[0]) < 0.4 else o[0] + (o[1] - o[0]) * k
            if o == [0.0, 0.0] and not self.held:
                del self.off[c]
        self.lift += ((1.0 if self.held else 0.0) - self.lift) * k
        self.queue_draw()
        if self.held or self.off or self.lift > 0.02 or self.before is not None:
            return True
        self.lift, self.row, self._tid = 0.0, None, 0
        return False

    def _edge(self, dt):
        """Am Rand der Liste mitscrollen."""
        if self.sw is None:
            return
        ok, p = self.compute_point(self.sw, Graphene.Point().init(0, self.y0 + self.dy))
        if not ok:
            return
        h, a = self.sw.get_height(), self.sw.get_vadjustment()
        pull = p.y - 40 if p.y < 40 else p.y - h + 40 if p.y > h - 40 else 0
        was = a.get_value()
        if pull:
            a.set_value(was + max(-40, min(40, pull)) * 14 * dt)
            if a.get_value() != was:
                self.drag(self.dy + a.get_value() - was)

    # ----- Zeichnen -----
    def do_snapshot(self, snap):
        kids = self.kids()
        if self.before is not None:                 # frisch umsortiert: jede Zeile startet, wo sie eben zu sehen war
            old, self.before = self.before, None
            self.off = {c: [old[self.key(c)] - self._y(c), 0.0] for c in kids if self.key(c) in old}
            self.row = next((c for c in kids if self.key(c) == self.new), None)
        for c in kids:
            if c is not self.row:
                self._put(snap, c)
        if self.row is not None and self.row in kids:
            self._put(snap, self.row, self.lift)

    def _put(self, snap, c, lift=0.0):
        o = self.off.get(c)
        snap.save()
        if o:
            snap.translate(Graphene.Point().init(0, o[0]))
        if lift > 0.02:
            ok, r = c.compute_bounds(self)
            rr = Gsk.RoundedRect()
            rr.init_from_rect(r, 7.0)
            st = self.get_style_context()
            tint = lambda name, a: (lambda x: Gdk.RGBA(red=x.red, green=x.green, blue=x.blue, alpha=a))(st.lookup_color(name)[1])
            snap.append_outset_shadow(rr, Gdk.RGBA(red=0, green=0, blue=0, alpha=0.4 * lift), 0, 5 * lift, 0, 16 * lift)
            snap.push_rounded_clip(rr)
            snap.append_color(tint("mus_pop", lift), r)
            snap.append_color(tint("primary", 0.14 * lift), r)
            self.snapshot_child(c, snap)
            snap.pop()
            snap.append_border(rr, [1.0] * 4, [tint("primary", 0.7 * lift)] * 4)
        else:
            self.snapshot_child(c, snap)
        snap.restore()


class QueueMixin:

    # ---------- Warteschlange ----------
    def build_queue(self):
        """Ansicht „danach“ in der rechten Spalte."""
        P = self.p
        pl = btn("󰐒 playlist", None, tip="ganze warteschlange in eine playlist legen")
        pl.connect("clicked", lambda *_: self.queue_to_playlist(pl))
        self.q_pos = label("", "m", "sm")
        self.q_now = vbox()
        self.queue_box, self._q_late = DragBox(self._queue_drop), False
        self.queue_empty = label("leer – / öffnet die suche", "empty", xalign=0.5)
        self.queue_more = btn("", self.queue_expand, "q")
        self.queue_more.set_halign(Gtk.Align.START)
        self.queue_limit, self.queue_all_past = self.QUEUE_WINDOW, False
        inner = vbox(self.q_now, self.queue_box, self.queue_more, self.queue_empty, spacing=5)
        self.queue_past = btn("gespielte zeigen", self.queue_toggle_past, "q")
        self.undo_lbl = label("", "m", "sm", ellipsize=True)
        self.undo_bar = hbox(self.undo_lbl, btn("rückgängig", self.undo_remove_click, "q", "lit"), spacing=4, visible=False)
        self._undo_timer = 0
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=inner, vexpand=True)
        foot = hbox(self.queue_past, grow(), self.undo_bar, spacing=4)
        foot.set_margin_bottom(10)
        self.add_view("queue", vbox(hbox(btn("󰒝 mischen", P.shuffle_queue), pl, btn("leeren", lambda: P.clear(), danger=True), spacing=6),
                                    sc, foot, spacing=8), scroll=False)

    def remove_undo(self, t):
        """Aus der Warteschlange entfernen und kurz „rückgängig“ anbieten."""
        self.p.remove(self._qi(t))
        lr = self.p.last_removed
        if lr:
            self.undo_lbl.set_label(f"„{lr[0].get('title') or '?'}“ entfernt")
            self.undo_bar.set_visible(True)
            if self._undo_timer:
                GLib.source_remove(self._undo_timer)
            self._undo_timer = GLib.timeout_add(3000, self._undo_hide)

    def _undo_hide(self):
        self._undo_timer = 0
        self.undo_bar.set_visible(False)
        return False

    def undo_remove_click(self):
        t = self.p.undo_remove()
        if t:
            self.say(f"„{t.get('title') or '?'}“ zurückgeholt")
        self._undo_hide()

    # ---------- Marmelade (jam.py) ----------
    def build_jam(self):
        """Eigene Seite „marmelade“: gemeinsam hören."""
        j = self.p.jam
        self.jam_remote = None          # letzter Zustand der gastgebenden Seite (als Gast)
        self.jam_acts = hbox(spacing=8)
        self.jam_head = self.page_head("marmelade", self.jam_acts)
        self.jam_top = vbox(spacing=10)
        self.jam_left = vbox(spacing=5, hexpand=True)
        self.jam_out = vbox(spacing=6)
        if j is None:
            self.add_page("jam", self.page_box(self.jam_head, label("marmelade nicht verfügbar", "empty")))
            return
        self.jam_near = self.jam_join_box()
        self.jam_cols = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, min_children_per_line=1, max_children_per_line=2,
                                    column_spacing=30, row_spacing=20, valign=Gtk.Align.START)
        for w in (self.jam_left, vbox(self.jam_out, self.jam_near, spacing=14)):
            w.set_size_request(270, -1)
            self.jam_cols.append(Gtk.FlowBoxChild(child=w, focusable=False))
        rights = Sec("was die stufen dürfen", spacing=0)
        for i, r in enumerate((("stufe", "wünschen", "weiter, pause, entfernen", "sofort spielen"), ("gast", "ja", "nein", "nein"),
                               ("󰌆 rechte", "ja", "ja", "nein"), ("󰓎 ultra / eigenes gerät", "ja", "ja", "ja"))):
            row = cols((34, 18, 28, 20), {}, *[label(x, *(("m", "xs") if not i else ("h",) if not n else ("m",)), ellipsize=True) for n, x in enumerate(r)])
            row.set_size_request(-1, 36)
            rights.body.append(cls(row, "rule"))
        self.add_page("jam", self.page_box(self.jam_head, self.jam_top, self.jam_cols, rights))
        j.say = self.say
        c = tui.colors()

        def hx(name, fb):
            v = c.get(name)
            return "#%02x%02x%02x" % (int(v.red * 255), int(v.green * 255), int(v.blue * 255)) if v else fb
        j.colors = (hx("background", "#faf8ff"), hx("on_background", hx("foreground", "#1b1b21")), hx("primary", "#4c5c92"))
        j.listeners.append(self.update_jam)
        j.watch()
        self.update_jam()
        self._jam_sought = 0
        GLib.timeout_add_seconds(3, self._jam_poll)

    def _jam_poll(self):
        j = self.p.jam
        if j.joined is not None and self.get_visible():
            self.jam_remote = j.remote          # liest jam.py im Hintergrund mit (auch für „läuft“)
            self.update_jam()
        elif self.current_tab() == "jam" and not j.hosting and time.monotonic() - self._jam_sought > 30:
            self._jam_sought = time.monotonic()
            self.jam_search()
        return True

    def _qr(self, code, size=168):
        qr = jam.qr_matrix(jam.WEB + code)
        if not qr:
            return None
        n = len(qr)
        cell = max(3, size // (n + 4))
        area = Gtk.DrawingArea(content_width=(n + 4) * cell, content_height=(n + 4) * cell, valign=Gtk.Align.CENTER)
        # Farben des Designs, aber in der Richtung, die jede Kamera liest: dunkle Module auf heller Fläche
        dark, light = jam.qr_palette(tui.colors().get("foreground"), tui.colors().get("background"))

        def draw(_a, cr, _w, _h):
            cr.set_source_rgb(*((light.red, light.green, light.blue) if light is not None else (1, 1, 1)))
            cr.paint()
            cr.set_source_rgb(*((dark.red, dark.green, dark.blue) if dark is not None else (0, 0, 0)))
            for y, line in enumerate(qr):
                for x, on in enumerate(line):
                    if on:
                        cr.rectangle((x + 2) * cell, (y + 2) * cell, cell, cell)
            cr.fill()
        area.set_draw_func(draw)
        return area

    def _person(self, name, sub, *acts):
        return item(avatar(name, 38, True), name, sub, acts=[hbox(*acts, spacing=7)] if acts else [], height=54)

    def update_jam(self, *_):
        j = self.p.jam
        if j is None or not hasattr(self, "jam_cols"):
            return False
        again = self.update_jam
        live = j.hosting or j.joined is not None
        for b in (self.jam_acts, self.jam_top, self.jam_left, self.jam_out):
            tui.clear(b)
        self.jam_near.set_visible(not live)
        self.update_badges()
        title = jam.jam_title() if j.hosting else (self.jam_remote or {}).get("title") or f"marmelade von {j.joined['host_name']}" if live else "marmelade"
        self.jam_head.title.set_label(title)
        for oname, o in ([] if live else list(j.offers.items())):       # gekoppeltes Gerät hat eine Marmelade gestartet → mitmachen
            self.jam_top.append(cls(hbox(two(f"{o['who']} hat eine marmelade gestartet", "eigenes gerät, ohne code"),
                                         btn("mitmachen", lambda oname=oname, o=o: self.jam_take(oname, o), "on"),
                                         btn("✕", lambda oname=oname: (j.offers.pop(oname, None), again()), tip="ignorieren"), spacing=8), "box"))
        if j.hosting:
            self._jam_host(j)
        elif live:
            self._jam_guest(j)
        else:
            self.jam_head.sub.set_label("zusammen hören, jede person wünscht sich titel")
            self.jam_top.append(cls(hbox(two("eine marmelade starten", "du bekommst einen code und einen qr-code. mitmachen geht mit der app oder im browser, auch übers internet."),
                                         btn("󰀂 starten", self.jam_start, "on"), spacing=14), "box"))
            self.jam_top.get_last_child().get_first_child().get_last_child().set_wrap(True)
            self.jam_left.append(Sec("so geht es", vbox(*[label(x, "m", wrap=True) for x in (
                "wer dabei ist, sucht und wünscht titel. sie landen in deiner warteschlange.",
                "mit 󰌆 rechte darf jemand auch weiter, pause und entfernen.",
                "eigene, gekoppelte geräte dürfen immer alles.")], spacing=8)))
        return False

    def jam_take(self, oname, o):
        self.say(f"tritt der marmelade von {o['who']} bei …")

        def done(res):
            self.say(f"beitreten ging nicht: {res}" if isinstance(res, Exception) else f"󰀂 du spielst jetzt mit {res}", error=isinstance(res, Exception))
            self.update_jam()
        tui.background(lambda: self.p.jam.accept_offer(oname), done=done)

    def _jam_host(self, j):
        again = self.update_jam
        n = len(j._groups())                 # nach Person gezählt: Geräte desselben Kontos = eine Person, eigene Geräte gar nicht
        self.jam_head.sub.set_label(f"läuft · {n + 1} dabei" if n else "läuft · noch keine gäste")
        self.jam_acts.append(btn("󰏫", self.jam_rename_form, "q", tip="umbenennen"))
        self.jam_acts.append(btn("beenden", lambda: (j.stop(), self.say("marmelade beendet")), danger=True))
        if getattr(self, "jam_rename", None) is not None:
            if self.jam_rename.get_parent() is not None:
                self.jam_rename.unparent()
            self.jam_top.append(self.jam_rename)
        code = label("", "h")
        code.set_markup(f"<span size='33pt' weight='bold' letter_spacing='6000'>{tui.esc(j.code)}</span>")
        url = jam.WEB + j.code
        send = btn("󰡉 an freund·in schicken", None)
        send.connect("clicked", lambda *_: self.jam_send(send, url))
        net = "gilt auch übers internet" if j.net_status == "verbunden" else f"internet: {j.net_status or 'startet …'}"
        lan = label("im wlan auch: " + j.url().split("/?")[0], "m", "sm", ellipsize=True) if j.lan_ok and j.url() else None
        if lan is not None:
            lan.set_selectable(True)
        self.jam_top.append(cls(hbox(self._qr(j.code), vbox(
            label("im browser mitmachen, ohne app", "m", ellipsize=True), code, label(f"code für die app · {net}", "m", ellipsize=True), lan,
            hbox(btn("󰆏 link kopieren", lambda: self.copy_text(url)), send, spacing=7), spacing=4, hexpand=True, valign=Gtk.Align.CENTER), spacing=22), "box"))
        if j.error:
            self.jam_top.append(label(j.error, "err", wrap=True))
        elif not j.lan_ok:
            self.jam_top.append(label(f"für browser-gäste im wlan: port {jam.PORT}/tcp in der firewall öffnen (sudo ufw allow {jam.PORT}/tcp)", "m", "sm", wrap=True))
        left = self.jam_left
        knocks = [(k, v) for k, v in j.knocks.items() if v["state"] == "wait" and time.time() - v["at"] < 120]
        if knocks:
            left.append(Sec("klopfen an"))
        for key, k in knocks:
            left.append(self._person(k["name"], "möchte beitreten", btn("reinlassen", lambda key=key: (j.answer_knock(key, True), again()), "on"),
                                     btn("✕", lambda key=key: (j.answer_knock(key, False), again()), tip="ablehnen")))
        left.append(Sec("dabei"))
        if not j.guests:
            left.append(label("noch niemand. schick den code oder lass den qr-code scannen.", "m", wrap=True))
        for key, g in sorted(j.guests.items(), key=lambda kv: (kv[1].get("name") or "").lower()):
            admin, ultra = j.is_admin(key), j.is_ultra(key)
            tr = bool(g.get("dev")) and g["dev"] in jam.trusted()
            sub = " · ".join(x for x in ("app" if g.get("dev") else "browser", "󰓎 ultra" if ultra else "󰌆 darf überspringen und pausieren" if admin else "darf wünschen",
                                         f"{g['added']} titel" if g.get("added") else "", "gemerkt" if tr else "") if x)
            more = btn("⋮", None, "q", tip="mehr")
            more.connect("clicked", lambda b, key=key, g=g, tr=tr: self.jam_guest_menu(b, key, g, tr))
            left.append(self._person(g.get("name") or "gast", sub,
                                     btn("rechte weg" if admin else "󰌆 rechte", lambda k=key, a=admin: (j.set_admin(k, not a), again()),
                                         tip="überspringen, pause, titel entfernen") if not ultra else None,
                                     btn("ultra weg" if ultra else "󰓎 ultra", lambda k=key, u=ultra: (j.set_ultra(k, not u), again()),
                                         tip="alle rechte wie du, auch titel sofort abspielen. gilt nur für diese marmelade."), more))
        for e in j.events[:3]:
            left.append(label(e, "m", "sm", ellipsize=True))
        self._jam_outputs([("", "diesem rechner")] + [(k, g.get("name") or "gerät") for k, g in j.own_devices()], j.out_dev or "", lambda k: (j.set_output(k), again()))

    def jam_guest_menu(self, b, key, g, trusted):
        j = self.p.jam
        pop = self.songs._popover(b)
        box = vbox(label(g.get("name") or "gast", "kp-head"), spacing=1)
        pop.set_child(box)
        if g.get("dev"):
            self.songs._item(box, pop, "󰐃", "vergessen" if trusted else "merken: in jeder marmelade sofort rechte", lambda: (j.trust(key, not trusted), self.update_jam()))
        self.songs._item(box, pop, "✕", "aus der marmelade entfernen", lambda: (j.kick(key), self.update_jam()), danger=True)
        pop.popup()

    def _jam_outputs(self, devs, cur, pick):
        if len(devs) < 2:
            self.jam_out.append(Sec("ton kommt aus", label("diesem rechner. eigene, gekoppelte geräte in der marmelade stehen hier zur wahl.", "m", "sm", wrap=True)))
            return
        self.jam_out.append(Sec("ton kommt aus", vbox(*[btn(("◉  " if k == cur else "○  ") + n, lambda k=k: pick(k), "q", *(("lit",) if k == cur else ())) for k, n in devs], spacing=2)))
        for b in self._children(self.jam_out.get_first_child().body.get_first_child()):
            b.set_halign(Gtk.Align.START)

    def jam_send(self, anchor, url):
        if self.fr is None:
            return
        pop = self.songs._popover(anchor)
        box = vbox(label("einladung schicken an", "kp-head"), spacing=1)
        pop.set_child(box)
        for fx in self.fr.friends:
            self.songs._item(box, pop, "󰀄", fx["name"], lambda fx=fx: (self.fr.send_msg(fx, f"komm in meine marmelade: {url} (code {self.p.jam.code})"),
                                                                     self.say(f"einladung an {fx['name']} geschickt")))
        if not self.fr.friends:
            box.append(label("noch keine freund·innen", "kp-empty"))
        pop.popup()

    def _jam_guest(self, j):
        st, left = self.jam_remote, self.jam_left
        admin, ultra, now = j.am_admin(st), j.am_ultra(st), (st or {}).get("now")
        self.jam_head.sub.set_label("du bist gast" + (" · übers internet" if j.joined.get("net") else ""))
        self.jam_acts.append(btn("verlassen", lambda: (j.leave(), setattr(self, "jam_remote", None), self.update_jam()), danger=True))

        def ctl(op, vid=None):
            def done(res):
                if isinstance(res, Exception):
                    self.say(f"marmelade: {res}", error=True)
                j.poke()
                GLib.timeout_add(1800 if j.joined and j.joined.get("net") else 600, lambda: self._jam_poll() and False)
            tui.background(j.ctl_remote, op, vid, done=done)
        right = "󰓎 du bist ultra: ein klick spielt sofort" if ultra else "󰌆 du darfst weiter, pause und entfernen" if admin else "deine titel landen in der gemeinsamen warteschlange"
        self.jam_top.append(cls(hbox(two(f"läuft: {now.get('t')} · {now.get('a')}" if now else "wartet auf den stand …" if st is None else "gerade läuft nichts", right),
                                     *([btn("󰒮", lambda: ctl("prev"), tip="zurück"), btn("󰏤" if (st or {}).get("playing") else "󰐊", lambda: ctl("toggle"), "on", tip="pause/weiter"),
                                        btn("󰒭", lambda: ctl("next"), tip="weiter")] if admin else []), spacing=7), "box"))
        ppl = (st or {}).get("people") or [{"n": n} for n in (st or {}).get("guests") or []]
        left.append(Sec("dabei"))
        for x in ppl[:16]:
            left.append(self._person(x["n"] or "gast", "󰓎 ultra" if x.get("u") else "󰌆 rechte" if x.get("a") else "darf wünschen"))
        devs = (st or {}).get("devs") or []
        me = jam.hid(jam.device_id())
        if ultra and len(devs) > 1:            # Ausgabe wählen: nur zwischen den gekoppelten Geräten dieser Marmelade
            self._jam_outputs([(d.get("h") or "", (d.get("n") or "gerät") + (" (hier)" if d.get("h") == me else " (gastgebend)" if not d.get("h") else "")) for d in devs],
                              st.get("out", ""), lambda h: ctl("out", h))
        elif j.out_here(st):
            self.jam_out.append(Sec("ton kommt aus", label("diesem gerät", "accent")))

    def jam_rename_form(self):
        if getattr(self, "jam_rename", None) is not None:
            self.jam_rename = None
            self.update_jam()
            return
        jm = jam
        e = tui.Entry(f"marmelade von {jm.host_name()}", text=engine.setting("jam_title") or "")

        def save(*_):
            self.p.jam.rename(e.get_text())
            self.jam_rename = None
            self.say(f"marmelade heißt jetzt „{jm.jam_title()}“")
            self.update_jam()
        e.connect("activate", save)
        self.jam_rename = hbox(e, tui.Button("speichern", save), tui.Button("abbrechen", self.jam_rename_form))
        self.update_jam()

    def jam_start(self):
        j = self.p.jam
        if j.start():
            self.say(f"marmelade läuft – code {j.code}")
        else:
            self.say(f"marmelade startet nicht: {j.error}", error=True)
        self.update_jam()

    def jam_join_box(self):
        """Beitreten: im WLAN gefundene Marmeladen, darunter Code (geht auch übers Internet). Bleibt beim Neuzeichnen stehen."""
        j = self.p.jam
        self.jam_found = vbox(spacing=0)
        self.jam_name = tui.Entry("dein name", text=engine.setting("jam_name") or jam.host_name())
        self.jam_code = tui.Entry("code eingeben", activate=lambda: self.jam_join())
        self.jam_addr = tui.Entry("adresse im wlan (nur wenn nötig)")
        self.jam_state = label("", "accent", "sm", wrap=True, visible=False)
        more = btn("name und adresse ändern", lambda: opt.set_visible(not opt.get_visible()), "q")
        more.set_halign(Gtk.Align.START)
        opt = vbox(self.jam_name, self.jam_addr, spacing=6, visible=False)
        return Sec("andere in der nähe", vbox(self.jam_found, self.jam_state, hbox(self.jam_code, btn("beitreten", self.jam_join), spacing=6), more, opt, spacing=6),
                   [btn("󰑐", self.jam_search, "q", tip="im wlan neu suchen")])

    def jam_search(self):
        def found(res):
            tui.clear(self.jam_found)
            res = [] if isinstance(res, Exception) else res
            for f in res:
                self.jam_found.append(item(avatar(f[0], 34, True), f[0], "im wlan", acts=[btn("mitmachen", lambda f=f: self.jam_tap(f))], height=50))
            if not res:
                self.jam_found.append(label("im wlan ist gerade keine marmelade. mit code geht es auch übers internet.", "m", "sm", wrap=True))
        tui.background(self.p.jam.discover, done=found)

    def _jam_joined(self, res):
        self.jam_state.set_visible(False)
        if isinstance(res, Exception):
            self.say(f"marmelade: {res}", error=True)
        else:
            self.jam_code.set_text("")
            self.say(f"󰀂 in der marmelade von {res}")
            self.update_jam()

    def jam_join(self, f=None):
        j = self.p.jam
        code, name = jam.norm_code(self.jam_code.get_text()), self.jam_name.get_text().strip()
        more = list(f[3]) if f and len(f) > 3 else []
        ad = self.jam_addr.get_text().split(":")
        host, port = (f[1], f[2]) if f else (ad[0].strip(), (ad + [""])[1] or 37530)
        if len(code) != 6:
            self.say("der code hat 6 zeichen", error=True)
            return
        engine.set_setting("jam_name", name)

        def work():
            # im WLAN gefunden/angegeben → direkt; sonst (oder wenn das WLAN Geräte trennt) übers Internet
            lan_err = None
            if host:
                try:
                    return j.join(host, port, code, name, more)
                except Exception as e:  # noqa: BLE001
                    lan_err = e
                    if str(e) in ("code falsch", "kicked"):
                        raise
            try:
                return j.join_net(code, name)
            except Exception as e:  # noqa: BLE001
                raise RuntimeError(f"wlan: {lan_err} · internet: {e}" if lan_err else str(e)) from None
        tui.background(work, done=self._jam_joined)

    def jam_tap(self, f):
        """Gefundene Marmelade: mit Code gleich beitreten, sonst anklopfen (die gastgebende Person lässt rein)."""
        if len(jam.norm_code(self.jam_code.get_text())) == 6:
            return self.jam_join(f)
        engine.set_setting("jam_name", self.jam_name.get_text().strip())

        def state(t):
            self.jam_state.set_label(t or "")
            self.jam_state.set_visible(bool(t))
            return False
        state(f"klopft bei „{f[0]}“ an …")
        tui.background(self.p.jam.knock_join, f, self.jam_name.get_text(), lambda s: GLib.idle_add(state, s), done=self._jam_joined)

    QUEUE_WINDOW = 50           # so viele Zeilen werden gebaut, der Rest auf Wunsch

    def rows_chunked(self, box, items, make, first=60, step=100):
        """Lange Listen portionsweise bauen: erst `first` Zeilen, der Rest über „weitere N anzeigen“.
        make(i, item) → Zeile. (Eine Zeile kostet ~1,5 ms: 500 Titel am Stück ließen das Fenster ruckeln.)"""
        state = {"i": 0, "btn": None}

        def more():
            if state["btn"] is not None:
                box.remove(state["btn"])
                state["btn"] = None
            lo = state["i"]
            hi = min(len(items), lo + (first if lo == 0 else step))
            for i in range(lo, hi):
                box.append(make(i, items[i]))
            state["i"] = hi
            if hi < len(items):
                b = self.more_button(more)
                b.set_label(f"{len(items) - hi} weitere anzeigen")
                box.append(b)
                state["btn"] = b
        more()

    @staticmethod
    def more_button(fn):
        b = Gtk.Button(focus_on_click=False)
        b.add_css_class("rowhead")
        # Aktion im Leerlauf: sie entfernt/ersetzt den Knopf selbst, das darf nicht mitten in seinem Signal passieren
        b.connect("clicked", lambda *_: GLib.idle_add(lambda: (fn(), False)[1]))
        return b

    def queue_expand(self):
        self.queue_limit += self.QUEUE_WINDOW
        self.update_queue()

    def queue_toggle_past(self):
        self.queue_all_past = not self.queue_all_past
        self.update_queue()

    def queue_range(self):
        """(von, bis) der angezeigten Zeilen: ab dem laufenden Titel, QUEUE_WINDOW Stück (wachsend)."""
        n, cur = len(self.p.queue), max(0, self.p.index)
        lo = 0 if self.queue_all_past else cur        # laufender Titel oben, Gespieltes erst auf Wunsch
        return lo, min(n, max(lo + self.queue_limit, cur + 20))

    def _queue_row(self, t, drag=True):
        src = t.get("_src") or ()
        who = who_chip(src[1]) if len(src) > 1 and src[0] == "jam" and src[1] else None
        rm = cls(btn("✕", lambda: self.remove_undo(t), "q", tip="entfernen"), "late")
        row = item(Pic(34, t.get("thumb"), "󰝚"), t["title"], t["artist"], "" if who else fmt(t["duration"] or 0), lambda: self.p.jump(self._qi(t)),
                   [who, rm] if drag else [who])
        if drag:
            grip = label("⠿", "m")
            grip.set_margin_end(8)
            row.prepend(grip)
            row.q_t = t
            self.queue_drag(row, t)
        self.songs.attach(row, t, lambda: self.queue_extra(t))
        return row

    def update_queue(self):
        p, q = self.p, self.p.queue
        if self.tv_on:
            self.tv.refresh_queue()
        nxt = q[p.index + 1:p.index + 1 + self.upnext_n] if p.index >= 0 else []
        self.upnext_panel.set_visible(bool(nxt) and not self.tile)
        tui.sync_rows(self.upnext, nxt, id, lambda t: self._queue_row(t, False), lambda *_: None)
        if p.autoplay and p.current and 0 <= p.index and len(q) - p.index - 1 < self.upnext_n:
            p.extend_radio()                       # Platz für mehr: mit passenden Titeln auffüllen
        if not self.view_shown("queue"):
            return
        if self.queue_box.held:                     # Zeilen nicht unter der Hand austauschen
            self._q_late = True
            return
        self._q_late = False
        self.queue_empty.set_visible(not q)
        lo, hi = self.queue_range()
        mine, rows, head = len(p.queued()), [], None
        for i in range(lo, hi):
            kind = "past" if i < p.index else "now" if i == p.index else "mine" if i <= p.index + mine else "auto"
            if kind == "now":
                continue
            if kind != head:
                rows.append(kind)
                head = kind
            rows.append(q[i])
        names = {"past": "schon gespielt", "mine": "von dir eingereiht", "auto": "danach"}

        def make(t):
            if isinstance(t, str):
                r = hbox(label("", "m", "sm", hexpand=True), btn("󰐹 auffüllen", p.extend_radio, "q", tip="mit ähnlichen titeln auffüllen") if t == "auto" else None)
                r.set_size_request(-1, 34)
                return r
            return self._queue_row(t)

        def update(row, t):
            if isinstance(t, str):
                src = next(((x.get("_src") or ("",))[0] for x in q[p.index + 1 + mine:]), "")
                row.get_first_child().set_label(names[t] + (" aus dem radio" if t == "auto" and src in ("radio", "autoplay") else ""))
        tui.sync_rows(self.queue_box, rows, lambda t: t if isinstance(t, str) else id(t), make, update)
        cur = p.current
        key = cur and cur.get("videoId")
        if getattr(self, "_q_key", 0) != key:
            self._q_key = key
            tui.clear(self.q_now)
            if cur:
                self.q_pos = label("", "m", "sm")
                self.q_state = label("", "accent")
                r = item(self.q_state, cur["title"], cur["artist"], fn=lambda: self.show_tab("now"), acts=[self.q_pos], accent=True)
                self.songs.attach(r, cur)
                self.q_now.append(r)
        self.update_queue_now()
        self.queue_past.set_visible(p.index > 0)
        self.queue_past.set_label("gespielte ausblenden" if self.queue_all_past else "gespielte zeigen")
        self.queue_more.set_visible(hi < len(q))
        self.queue_more.set_label(f"{len(q) - hi} weitere anzeigen")

    def update_queue_now(self):
        if self.view_shown("queue") and self.p.current and hasattr(self, "q_state"):
            self.q_pos.set_label(f"{fmt(self.p.pos)} / {fmt(self.p.dur or self.p.current.get('duration') or 0)}")
            self.q_state.set_label("󰐊" if not self.p.paused and self.p.started else "󰏤")

    def queue_drag(self, row, t):
        """Zeile mit der Maus verschieben (Bewegung: DragBox).
        Die Controller kosten pro Zeile ~0,3 ms – sie werden erst beim ersten Überfahren angehängt."""
        hover = Gtk.EventControllerMotion()
        state = {"armed": True}

        def finish():
            # Erst im Leerlauf: ein Controller darf sich nicht aus seinem eigenen Signal entfernen (GTK stürzt ab)
            if row.get_root() is not None:
                row.remove_controller(hover)
                self._queue_drag_attach(row, t)
            return False

        def attach(*_):
            if state["armed"]:
                state["armed"] = False
                GLib.idle_add(finish)
        hover.connect("enter", attach)
        row.add_controller(hover)

    def _queue_drag_attach(self, row, t):
        box, g = self.queue_box, Gtk.GestureDrag(button=1)
        g.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)       # vor dem Knopf der Zeile; ein Klick ohne Ziehen bleibt seiner

        def update(g, _dx, dy):
            if not box.held:
                if abs(dy) < 6:
                    return
                g.set_state(Gtk.EventSequenceState.CLAIMED)
                box.grab_row(row, box._y(row) + g.get_start_point()[2])
            box.drag(dy)

        def end(cancel):
            if box.held:                    # erst im Leerlauf: sonst verschwindet die Zeile in ihrem eigenen Signal
                GLib.idle_add(lambda: (box.drop(cancel), self._q_late and self.update_queue(), False)[2])
        g.connect("drag-update", update)
        g.connect("drag-end", lambda *_: end(False))
        g.connect("cancel", lambda *_: end(True))
        row.add_controller(g)

    def _queue_drop(self, row, prev, nxt):
        """Gezogene Zeile liegt jetzt zwischen prev und nxt → Warteschlange umsortieren."""
        a = self._qi(row.q_t)
        b = self._qi(prev.q_t) + 1 if prev is not None else self._qi(nxt.q_t) if nxt is not None else a
        b -= a < b
        if a < 0 or b < 0 or a == b:
            return id(row.q_t)
        t = self.p.queue[a]
        self.p.move(a, b)
        self.update_queue()
        return id(self.p.queue[b]) if self.p.queue[b].get("videoId") == t.get("videoId") else id(t)

    def queue_reset_window(self):
        self.queue_limit, self.queue_all_past = self.QUEUE_WINDOW, False

    def queue_extra(self, t):
        i = self._qi(t)
        out = []
        if i > self.p.index + 1:
            out.append(("»", "als nächstes (vorziehen)", lambda: self.p.move(self._qi(t), self.p.index + 1)))
        if i > 0:
            out.append(("↑", "nach oben", lambda: self.p.move(self._qi(t), self._qi(t) - 1)))
        if 0 <= i < len(self.p.queue) - 1:
            out.append(("↓", "nach unten", lambda: self.p.move(self._qi(t), self._qi(t) + 1)))
        if i != self.p.index:
            out.append(("󰐊", "hierhin springen", lambda: self.p.jump(self._qi(t))))
        out.append(("✕", "aus der warteschlange", lambda: self.remove_undo(t), True))
        return out

    def queue_to_playlist(self, anchor):
        rest = self.p.queue[max(0, self.p.index):] if self.p.index >= 0 else self.p.queue
        self.songs.picker(anchor, rest[:200])

    def _qi(self, t):
        for i, x in enumerate(self.p.queue):
            if x is t:
                return i
        return -1
