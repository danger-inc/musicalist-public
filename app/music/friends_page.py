# musicalist – Seite „freund·innen“: Chats, Top-Liste, Rückblicke, Profile (Teil von MusicWindow, siehe ui.py).
import crowns
import os
import time

from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

import tui
import engine
from tui import hbox, vbox
from parts import Pic, Sec, avatar, btn, chips, cls, dialog, flow, grid, grow, item, margins, split, two
from rows import cols, label
import friends as fr


def hmin(pf):
    """Hörzeit der Woche als „2h 16min“ (hm = Minuten; ältere Geräte senden nur h = Stunden auf 0,1 gerundet)."""
    m = int(pf["hm"]) if "hm" in pf else int(round(float(pf.get("h") or 0) * 60))
    h, mm = divmod(m, 60)
    return f"{h}h {mm}min" if h and mm else (f"{h}h" if h else f"{mm}min")


# Rubriken der Wochen-Topliste: (Schlüssel, Name, Wert aus Hörprofil → (Zahl, Text, Zusatz) oder None, absteigend?)
def _v_h(pf):
    return (pf["h"], hmin(pf), "") if "h" in pf else None


def _v_rep(pf):
    t = (pf.get("trk") or [None])[0]
    return (t["n"], f"{t['n']}×", f"{t['t']} – {t['a']}") if t else None


def _v_n(pf):
    return (pf["n"], f"{pf['n']}", "titel") if "n" in pf else None


def _v_ar(pf):
    return (pf["ar"], f"{pf['ar']}", "künstler") if "ar" in pf else None


def _v_art(pf):
    a = (pf.get("art") or [None])[0]
    return (a["m"], f"{a['m']} min", a["n"]) if a else None


def _v_skip(pf):
    return (pf["sk"], f"{pf['sk']} %", "übersprungen") if "sk" in pf else None


def _num(key, unit, extra=""):
    return lambda pf: (pf[key], f"{pf[key]}{unit}", extra) if key in pf and (key != "sn" or pf[key]) else None


RUBRIKEN = [("h", "hörzeit", _v_h, True), ("rep", "wiederholungen", _v_rep, True), ("n", "titel", _v_n, True),
            ("ar", "künstler·innen", _v_ar, True), ("art", "lieblingskünstler·in", _v_art, True), ("sk", "durchhörer·in", _v_skip, False),
            ("dv", "vielfalt", _num("dv", " %", "wie breit gestreut"), True), ("nw", "entdecker·in", _num("nw", "", "neue künstler"), True),
            ("sn", "serie", _num("sn", "", "tage in folge"), True)]


ICONS = {"h": "󰥔", "rep": "󰑖", "n": "󰝚", "ar": "󰠃", "art": "󰋑", "sk": "󰒭", "dv": "󰏘", "nw": "󰍉", "sn": "󰃭"}


def period_pf(pf, art):
    """Hörprofil einer Woche / eines Monats / Jahres in derselben Form (mo und yr haben nur Hörzeit, Titel, Künstler·innen, Platz 1)."""
    if art == "w" or not pf:
        return pf
    x = pf.get({"m": "mo", "y": "yr"}[art])
    return x and {**{k: x[k] for k in ("h", "hm", "n", "ar") if k in x}, "h": x.get("h", (x.get("hm") or 0) / 60), "art": [x["a"]] if x.get("a") else [], "trk": [x["s"]] if x.get("s") else []}


def top_rows(entries, key):
    """entries: [(name, pf, ich)] → sortierte Zeilen [(name, text, zusatz, ich)] der gewählten Rubrik (nur wer die Angabe teilt)."""
    _k, _n, fn, desc = next(r for r in RUBRIKEN if r[0] == key)
    rows = []
    for name, pf, me in entries:
        v = fn(pf) if pf else None
        if v:
            rows.append((v[0], name, v[1], v[2], me))
    rows.sort(key=lambda r: (-r[0] if desc else r[0], r[1]))
    return [(n, t, z, m) for _v, n, t, z, m in rows]


def ago(ms):
    if not ms:
        return "noch nichts gesehen"
    m = int((time.time() * 1000 - ms) / 60000)
    if m < 1:
        return "gerade eben"
    if m < 60:
        return f"vor {m} min"
    if m < 1440:
        return f"vor {m // 60} h"
    return f"vor {m // 1440} tagen"


class FriendsMixin:
    TABS = [("", "chats"), ("top", "top-liste"), ("recaps", "rückblicke")]

    def build_friends(self):
        self._fr_view, self._fr_only, self._fr_timer, self._top_art, self._top_open = None, False, 0, "w", None
        self.fr_tabs = chips(self.TABS, "", lambda t: self._fr_goto((t, "-") if t else None))
        self.fr_head = self.page_head("freund·innen", self.fr_tabs, btn("󰑐", self.refresh_friends, "q", tip="neu abfragen"))
        self.fr_list = vbox(spacing=6)
        self.fr_list_sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=self.fr_list, vexpand=True)
        self.fr_add = tui.Entry("name hinzufügen", activate=self.fr_request)
        self.fr_chat = vbox(spacing=12, hexpand=True)
        self.fr_msgs = vbox(spacing=0)
        self.fr_msgs_sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=self.fr_msgs, vexpand=True)
        self.fr_two = hbox(self.fr_list_sc, self.fr_chat, spacing=26, vexpand=True)
        self.fr_body = margins(vbox(spacing=22), 0, 14, 0, 0)          # rechts Platz für den Scrollbalken
        self.friends_page = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=self.fr_body, vexpand=True, visible=False)
        self._fr_input()
        page = self.page_box(self.fr_head, self.fr_two, self.friends_page)
        page.set_margin_bottom(12)
        self.add_page("friends", page, scroll=False)
        f = self.fr
        if f is not None:
            f.say = lambda m: GLib.idle_add(lambda: (self.say(m), False)[1])
            f.listeners.append(lambda: GLib.idle_add(self._fr_changed))
            self.connect("map", lambda *_: GLib.timeout_add(1500, self.ensure_username))   # Pflicht: Nutzername beim (ersten) Start

    def ask_username(self, first=False):
        """Fenster zum Festlegen/Ändern des Nutzernamens. Beim ersten Start Pflicht (nicht schließbar)."""
        f = self.fr
        if f is None or getattr(self, "_name_dlg", None) is not None:
            return
        e = tui.Entry("anmeldename", text=f.name if (f.named and not first) else "")
        status = label("", "m", "sm", wrap=True)
        ok = btn("festlegen", None, "on")
        box = vbox(spacing=13)
        dlg = dialog(self, "wähle deinen namen" if first else "anmeldename", box, width=380, close=not first)
        if first:
            dlg.set_deletable(False)
        box.append(label("damit meldest du dich an, und so finden dich freund·innen. 3–20 zeichen: buchstaben, ziffern, . _ -  "
                         "alle deine geräte nutzen denselben namen.", "m", wrap=True))

        def go(*_):
            txt = e.get_text()
            ok.set_sensitive(False)
            status.set_label("prüfe …")

            def done(res):
                ok.set_sensitive(True)
                if isinstance(res, Exception):
                    status.set_label(str(res))
                    return
                self._name_dlg = None
                dlg.destroy()
                self.say(f"anmeldename: {f.name}")
                self.fill_friends()
                GLib.timeout_add(400, self.ensure_account)
                for fn in ("update_peers", "update_handy"):           # Geräteliste zeigt „name (gerät)“
                    getattr(self, fn, lambda: None)()
            tui.background(f.set_username, txt, done=done)
        e.connect("activate", go)
        ok.connect("clicked", go)
        box.append(e)
        box.append(status)
        box.append(ok)
        ac = getattr(self.p, "account", None)
        if first and ac is not None:
            # schon ein Konto (anderes Gerät)? Anmelden statt neuen Namen wählen – der Anmeldename gilt auf allen Geräten
            box.append(label("du hast schon ein konto (z. b. auf dem handy)? oben den anmeldenamen, hier das passwort – "
                             "freund·innen, chats und einstellungen kommen mit.", "m", wrap=True))
            pw = tui.Entry("passwort", password=True)
            pst = label("", "m", wrap=True)
            pb = btn("anmelden", None)

            def login(*_):
                pb.set_sensitive(False)
                pst.set_label("meldet an …")

                def work():
                    m = ac.login(e.get_text(), pw.get_text())
                    if not f.named:
                        try:
                            f.set_username(ac.name)
                        except Exception:  # noqa: BLE001
                            pass
                    return m

                def done(res):
                    pb.set_sensitive(True)
                    if isinstance(res, Exception):
                        pst.set_label(str(res))
                        return
                    self._name_dlg = None
                    dlg.destroy()
                    self.say(res)
                    self.fill_friends()
                tui.background(work, done=done)
            pb.connect("clicked", login)
            pw.connect("activate", login)
            box.append(pw)
            box.append(pb)
            box.append(pst)
        dlg.connect("close-request", lambda *_: (first and not f.named))      # beim ersten Mal nicht schließbar
        dlg.connect("destroy", lambda *_: setattr(self, "_name_dlg", None))
        self._name_dlg = dlg
        dlg.present()
        e.grab_focus()

    def ensure_username(self):
        f = self.fr
        if f is not None and not f.named and self.get_visible():
            self.ask_username(first=True)
        else:
            self.ensure_account()
        return False

    def ensure_account(self):
        """Pflicht: ohne Konto bei musicalist-server geht es nicht weiter (Fenster bleibt, bis angelegt/angemeldet).
        Nur wenn der Server nicht erreichbar ist, gibt es „später“ – dann kommt das Fenster beim nächsten Start wieder."""
        ac = getattr(self.p, "account", None)
        if ac is not None and not ac.on and self.get_visible() and not getattr(self, "_acct_dlg", None) and not getattr(self, "_name_dlg", None):
            self.ask_account()
        return False

    def ask_account(self):
        ac = self.p.account
        nm = tui.Entry("name", text=(getattr(self.fr, "uname", "") if self.fr is not None else "") or "")
        pw = tui.Entry("passwort (mind. 10 zeichen)", password=True)
        inv = tui.Entry("einladungscode (nur falls der server einen verlangt)")
        status = label("", "m", "sm", wrap=True, visible=False)
        create, login, later = btn("konto erstellen", None, "on"), btn("ich habe schon eins", None), btn("später, erst mal ohne", None, "q")
        later.set_visible(False)
        busy = {"on": False}
        dlg = dialog(self, "willkommen", label("ein konto verbindet handy und rechner und bringt deine freund·innen mit. vergisst du das passwort, setzt es die person zurück, die den server betreibt.",
                                             "m", wrap=True), nm, pw, inv, create, login, later, status, width=380, close=False)
        dlg.set_deletable(False)

        def go(make):
            if busy["on"]:
                return
            busy["on"] = True
            status.set_visible(True)
            status.set_label("einen moment …")
            n, p = nm.get_text(), pw.get_text()

            def work():
                return (ac.create(n, p, inv.get_text()) or "konto angelegt – deine daten sind gesichert") if make else ac.login(n, p)

            def done(res):
                busy["on"] = False
                if isinstance(res, Exception):
                    status.set_label(str(res))
                    later.set_visible(str(res).startswith("server nicht erreichbar"))
                    return
                self._acct_dlg = None
                dlg.destroy()
                self.say(res if isinstance(res, str) else "konto angelegt")
                self.fill_friends()
                self.ask_youtube()
            tui.background(work, done=done)
        create.connect("clicked", lambda *_: go(True))
        login.connect("clicked", lambda *_: go(False))
        pw.connect("activate", lambda *_: go(True))
        later.connect("clicked", lambda *_: (setattr(self, "_acct_dlg", None), dlg.destroy()))
        dlg.connect("close-request", lambda *_: True)           # nicht schließbar
        dlg.connect("destroy", lambda *_: setattr(self, "_acct_dlg", None))
        self._acct_dlg = dlg
        dlg.present()
        nm.grab_focus()

    def ask_youtube(self):
        """Einmal nach dem ersten Start: Anmeldung bei YouTube Music anbieten."""
        if self.account is not None or os.path.exists(engine.BROWSER_JSON) or engine.setting("yt_asked"):
            return
        engine.set_setting("yt_asked", True)
        d = dialog(self, "youtube music verbinden", label("musicalist übernimmt die anmeldung aus deinem browser. suchen und hören geht auch ohne.", "m", wrap=True),
                   btn("󰈹 mit zen / firefox anmelden", lambda: (d.destroy(), self.login()), "on"), btn("überspringen", lambda: d.destroy(), "q"), width=380)
        d.present()

    def friends_visible(self):
        return self.current_tab() == "friends"

    def _fr_changed(self):
        if self.friends_visible():
            self.fill_friends()
        self.st_fill_live()                # Startseite: „hören gerade“ aktuell halten
        self.update_badges()
        f, cur = self.fr, self.p.current
        if f is not None and cur:          # „hört gerade dasselbe wie du“: einmal je Person und Titel
            seen = self.__dict__.setdefault("_same_seen", set())
            for x in f.friends:
                k = (x["secret"], cur.get("videoId"))
                if k not in seen and f.same_as_me(x, cur):
                    seen.add(k)
                    self.say(f"󰓃 {x['name']} hört gerade dasselbe wie du")
        return False

    @property
    def fr(self):
        return getattr(self.p, "friends", None)

    def friends_shown(self):
        """Seite wurde geöffnet: Stand holen, dann regelmäßig auffrischen, solange sie offen ist."""
        self.fill_friends()
        self.refresh_friends()
        if not self._fr_timer:
            self._fr_n = 0
            self._fr_timer = GLib.timeout_add_seconds(12, self._fr_tick)

    def _fr_tick(self):
        """Alle 12 s den Eingang (Chat), alle 60 s zusätzlich den Stand aller Freunde."""
        if self.friends_visible() and self.get_visible():
            self._fr_n += 1
            if self._fr_n % 5 == 0:
                self.refresh_friends()
            elif self.fr:
                f = self.fr
                tui.background(f.poll_inbox, done=lambda n: self._fr_chat_changed(n))
            return True
        self._fr_timer = 0
        return False

    def refresh_friends(self):
        f = self.fr
        if not f:
            return

        def done(_):
            if self.friends_visible():
                self.fill_friends()
        tui.background(f.refresh, done=done)

    def _fr_chat_changed(self, n):
        if n and not isinstance(n, Exception) and self.friends_visible():
            if self._fr_view and self._fr_view[0] == "chat":
                return self._fr_goto(self._fr_view)
            self.fill_friends()

    def open_profile(self):
        """Eigenes Profil."""
        if self.fr is None:
            return
        self.show_tab("friends")
        self._fr_goto(("me", "-"))

    def _fr_goto(self, view, note=True):
        """None = Liste · ("chat", code) · ("profile", code) · ("me"|"top"|"recaps", "-")."""
        self._fr_view = view
        if note:
            self.nav_note()
        if view and view[0] == "chat":
            self.fr.mark_read(view[1])
            self.update_badges()
        self.fill_friends()
        self.mark_nav()
        if view and view[0] == "chat":
            self.scroll_to(self.fr_msgs_sc, float("inf"))
        elif view and note:                        # zurück/vor stellt den Stand selbst her
            self.scroll_to(self.friends_page, 0.0)

    def fill_friends(self):
        f, view = self.fr, self._fr_view
        foc, dev = self.get_focus(), getattr(self, "dev_sec", None)
        if dev is not None and dev.get_parent() is self.fr_body:
            if view == ("me", "-") and foc is not None and foc.is_ancestor(dev):      # gerade wird ein Name oder Code getippt
                return
            self.devices_to(None)
        kind = view[0] if view else ""
        if f is None:
            tui.clear(self.fr_list)
            self.fr_list.append(label("freund·innen nicht verfügbar", "empty"))
            return
        x = next((x for x in f.friends if view and x["secret"] == view[1]), None)
        if kind in ("chat", "profile") and x is None:
            kind, self._fr_view = "", None
        chats = kind in ("", "chat")
        wide = self.page_w() >= 640
        rc = getattr(f, "recaps", None)
        self.fr_tabs.set(kind if kind in ("top", "recaps") else "" if chats else None)
        self.fr_tabs.btns["recaps"].set_label("rückblicke · neu" if rc is not None and rc.unseen else "rückblicke")
        self.fr_head.set_visible(kind not in ("me", "profile"))
        self.fr_two.set_visible(chats)
        self.friends_page.set_visible(not chats)
        if chats:
            self.fr_list_sc.set_visible(wide or not kind)
            self.fr_list_sc.set_hexpand(not wide)
            self.fr_list_sc.set_size_request(296 if wide else -1, -1)
            self.fr_chat.set_visible(wide or kind == "chat")
            self._fill_list(x)
            self._fill_chat(x, wide)
            return
        tui.clear(self.fr_body)
        {"recaps": self._fill_recaps, "top": self._top_list, "me": self._fill_me}.get(kind, lambda: self._fill_profile(x))()

    # ---------- Liste ----------
    def _fill_list(self, cur):
        f, box = self.fr, self.fr_list
        if self.fr_add.get_parent() is not None:              # Eingabe überlebt das Neuzeichnen
            self.fr_add.get_parent().remove(self.fr_add)
        tui.clear(box)
        live = [x for x in f.friends if self._now_text(x, f)[1]]
        if f.friends:
            ch = chips([("", "alle"), ("live", f"hören gerade · {len(live)}")], "live" if self._fr_only else "", lambda k: (setattr(self, "_fr_only", bool(k)), GLib.idle_add(self.fill_friends)))
            box.append(ch)
        else:
            box.append(label("noch niemand. trag unten den namen einer person ein und schick eine anfrage.", "m", wrap=True))
        rows = vbox(spacing=4)
        for x in sorted(live if self._fr_only else f.friends, key=lambda x: (not self._now_text(x, f)[1], -(x.get("at") or 0))):
            rows.append(self._friend_row(x, x is cur))
        box.append(rows)
        if f.requests or f.friends_sent:
            fr_ = cls(vbox(spacing=8), "frame")
            for r in f.requests:
                def acc(r=r):
                    tui.background(f.accept, r, done=lambda res: (self.say(str(res) if isinstance(res, Exception) else f"{res} ist jetzt mit dir befreundet", error=isinstance(res, Exception)),
                                                                  self.fill_friends()))
                fr_.append(hbox(two(f"{r['name']} möchte dazu", "anfrage" + (f" · {r['uname']}" if r["uname"] != r["name"] else "")), btn("annehmen", acc, "on"),
                                btn("✕", lambda r=r: (f.decline(r), self.fill_friends()), tip="ablehnen"), spacing=8))
            for x in f.friends_sent:
                fr_.append(hbox(label(f"an {x['name']} gesendet", "m", "sm", hexpand=True, ellipsize=True), btn("zurückziehen", lambda u=x["uname"]: (f.cancel_sent(u), self.fill_friends()), "q"), spacing=8))
            box.append(fr_)
        box.append(hbox(self.fr_add, btn("anfragen", self.fr_request), spacing=6))
        if f.inbox:
            sec = Sec("für dich empfohlen")
            for i, e in enumerate(f.inbox):
                rm = btn("✕", lambda i=i: (f.dismiss(i), self.fill_friends()), "q", tip="ausblenden")
                sec.body.append(self._rec_item(e, f"von {e['from']}", rm))
            box.append(sec)

    def fr_request(self, *_):
        def done(res):
            if isinstance(res, Exception):
                self.say(str(res), error=True)
            else:
                self.say(f"anfrage an {res} geschickt. sobald die person annimmt, seid ihr befreundet")
                self.fr_add.set_text("")
            self.fill_friends()
        if self.fr_add.get_text().strip():
            tui.background(self.fr.request, self.fr_add.get_text(), done=done)

    def _rec_item(self, e, right="", *acts, t=None, side=34):
        """Empfehlung (Titel, Album oder Playlist) als Zeile."""
        if fr.is_album(e):
            kind, ident = ("playlist", e["id"][3:].removeprefix("VL")) if str(e["id"]).startswith("pl:") else ("album", e["id"][4:])
            return item(Pic(side, e.get("th"), "󰲸" if kind == "playlist" else "󰀥"), e.get("t") or "?", f"{kind} · {e.get('a') or ''}".rstrip(" ·"), right, lambda: self.open_detail(kind, ident), acts)
        t = t or fr.to_track(e)
        r = item(Pic(side, t.get("thumb"), "󰝚"), t["title"], t["artist"], right, lambda: self.p.play_tracks([t], src=("freunde", "")), acts)
        self.songs.attach(r, t)
        return r

    @staticmethod
    def _now_text(x, f):
        """(Text, live?): aktuelles Lied „titel · künstler“ oder Status."""
        pr = x.get("prof") or {}
        now = pr.get("now")
        if fr.inc_active(pr.get("inc")):
            until = int(pr.get("inc") or 0)
            return "󰗹 incognito" + (f" · bis {time.strftime('%H:%M', time.localtime(until))}" if until > 1 else ""), False
        if now and f.live(x):
            return f"󰐊 {now.get('t')} · {now.get('a')}", True
        if x.get("error") and not x.get("at"):
            return x["error"], False
        if not x.get("at"):
            return "noch nichts gesehen", False
        return ago(x.get("at")) + (f" · {now['t']}" if now and now.get("t") else ""), False

    @staticmethod
    def _jam_text(x, f):
        """In welcher Marmelade die Person gerade ist (und ob mit dir) – oder None."""
        pr = x.get("prof") or {}
        jm = pr.get("jm")
        if not jm or fr.inc_active(pr.get("inc")) or not x.get("at") or time.time() * 1000 - x["at"] > 6 * 60_000:
            return None, False
        t = jm.get("t") or "marmelade"
        if jm.get("i") and jm.get("i") == f.my_jam_id():
            return f"󰀂 mit dir in der marmelade „{t}“", True
        return f"󰀂 in der marmelade „{t}“" + (" (gastgebend)" if jm.get("h") else ""), False

    def _friend_row(self, x, sel):
        f = self.fr
        txt, live = self._now_text(x, f)
        jt, with_me = self._jam_text(x, f)
        if f.same_as_me(x, self.p.current):
            txt = "󰓃 dasselbe wie du"
        b = cls(Gtk.Button(focus_on_click=False, hexpand=True, tooltip_text=jt or txt), "plain", "row2", "person", *(("sel",) if sel else ()))
        n = f.unread(x["secret"])
        name = hbox(label(x["name"], "h", ellipsize=True), label(self._crown_tag(x["name"]), "crown"), label("󰀂", "accent" if with_me else "m") if jt else None, spacing=7)
        num = label(str(n), "badge")
        num.set_valign(Gtk.Align.CENTER)
        b.set_child(hbox(avatar(x["name"], 38, sum(map(ord, x["name"])) % 2, x.get("pic")), vbox(name, label(txt, "m", "sm", ellipsize=True), spacing=0, hexpand=True, valign=Gtk.Align.CENTER),
                         num if n else None, spacing=10))
        b.connect("clicked", lambda *_: self._fr_goto(("chat", x["secret"])))
        return b

    # ---------- Chat ----------
    def _fr_input(self):
        """Eingabe: mehrzeilig, wächst mit dem Text (bis ca. 6 Zeilen). Enter sendet, Umschalt+Enter = neue Zeile."""
        tv = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, top_margin=6, bottom_margin=6, left_margin=10, right_margin=10)
        tv.add_css_class("chat-input")
        sw = Gtk.ScrolledWindow(propagate_natural_height=True, max_content_height=150, hscrollbar_policy=Gtk.PolicyType.NEVER, vscrollbar_policy=Gtk.PolicyType.EXTERNAL, child=tv)
        sw.add_css_class("chat-input-box")
        self._chat_tv = tv
        self._chat_ph = label("", "m", ellipsize=True)
        self._chat_ph.set_can_target(False)
        margins(self._chat_ph, 0, 11)
        over = Gtk.Overlay(child=sw, hexpand=True)
        over.add_overlay(self._chat_ph)
        tv.get_buffer().connect("changed", lambda b: self._chat_ph.set_visible(b.get_char_count() == 0))
        keys = Gtk.EventControllerKey()

        def key(_c, kv, _kc, state):
            if kv in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not (state & Gdk.ModifierType.SHIFT_MASK):
                self._chat_send()
                return True
            return False
        keys.connect("key-pressed", key)
        tv.add_controller(keys)
        music = btn("󰝚 musik anhängen", None)
        music.connect("clicked", lambda *_: self._music_menu(music, self._chat_x(), self._send_track))
        send = btn("senden", lambda: self._chat_send(), "on")
        for b in (music, send):
            b.set_valign(Gtk.Align.END)
        self.fr_foot = vbox(hbox(music, over, send, spacing=7), label("rechtsklick auf eine nachricht: kopieren, abspielen, zurücknehmen (5 min)", "m", "sm", ellipsize=True), spacing=8)

    def _chat_x(self):
        v = self._fr_view
        return next((y for y in self.fr.friends if v and y["secret"] == v[1]), None)

    def _chat_send(self):
        buf, x = self._chat_tv.get_buffer(), self._chat_x()
        txt = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).strip()
        if x and txt and self.fr.send_msg(x, txt):
            buf.set_text("")
            self._fr_goto(self._fr_view)
            self._chat_tv.grab_focus()

    def _send_track(self, t):
        x = self._chat_x()
        if t and x and self.fr.send_msg(x, "", t):
            self.say(f"an {x['name']} geschickt")
            self._fr_goto(self._fr_view)
        else:
            self.say("kein titel zum schicken" if not t else "lokale titel lassen sich nicht schicken", error=bool(t))

    def _fill_chat(self, x, wide):
        f, box = self.fr, self.fr_chat
        focus = self._chat_tv.has_focus()
        self._chat_ph.set_label(f"nachricht an {x['name']}" if x else "")
        for w in (self.fr_msgs_sc, self.fr_foot):             # bleiben: vor dem Leeren herausnehmen, sonst werden sie freigegeben
            if w.get_parent() is box:
                box.remove(w)
        if x is None:
            tui.clear(box)
            if f.friends:
                box.append(label("wähl links jemanden aus: schreiben, titel schicken, mithören.", "empty", wrap=True))
            return
        adj = self.fr_msgs_sc.get_vadjustment()
        stay = adj.get_value() if adj.get_value() < adj.get_upper() - adj.get_page_size() - 40 else None      # hochgescrollt: dort bleiben
        tui.clear(box)
        txt, live = self._now_text(x, f)
        now = (x.get("prof") or {}).get("now")
        same = f.same_as_me(x, self.p.current)
        jt, _me = self._jam_text(x, f)
        t = fr.to_track(now, x["name"]) if now and not fr.inc_active((x.get("prof") or {}).get("inc")) else None
        more = btn("⋮", None, "q", tip="mehr")
        more.connect("clicked", lambda *_: self._person_menu(more, x))
        head = cls(hbox(btn("‹", lambda: self._fr_goto(None), "q", tip="zurück") if not wide else None,
                        two(x["name"], jt or ("hört gerade dasselbe wie du" if same else "hört " + txt[2:] if live else txt), "h2"),
                        btn("mithören" if live else "󰐊 zuletzt gehört", lambda: self.p.play_tracks([t], src=("freunde", x["name"])), "on" if live else "q", tip="diesen titel abspielen") if t else None,
                        btn("profil", lambda: self._fr_goto(("profile", x["secret"]))), more, spacing=8), "rule")
        head.set_size_request(-1, 58)
        msgs = self.fr_msgs
        tui.clear(msgs)
        ms = f.messages(x["secret"])[-80:]
        if not ms:
            msgs.append(label("noch keine nachrichten. schreib etwas oder schick ein lied.", "empty", wrap=True))
        prev = None
        for m in ms:
            new_day = prev is None or time.localtime((m.get("at") or 0) / 1000)[:3] != time.localtime((prev.get("at") or 0) / 1000)[:3]
            if new_day:
                chip = label(self._day_label(m.get("at") or 0), "m", "sm", xalign=0.5)
                msgs.append(margins(chip, 6, 0, 10))
            joined = not new_day and bool(prev.get("me")) == bool(m.get("me")) and (m.get("at") or 0) - (prev.get("at") or 0) < 5 * 60_000
            w = self._chat_msg(m, x)
            w.set_margin_top(0 if new_day else 4 if joined else 12)
            msgs.append(w)
            prev = m
        for w in (head, self.fr_msgs_sc, self.fr_foot):
            box.append(w)
        if focus:
            self._chat_tv.grab_focus()
        GLib.timeout_add(50, lambda: adj.set_value(stay if stay is not None else adj.get_upper() - adj.get_page_size()) and False)

    def _person_menu(self, anchor, x):
        pop = self.songs._popover(anchor)
        box = vbox(label(x["name"], "kp-title"), spacing=1)
        pop.set_child(box)
        add = lambda *a, **k: self.songs._item(box, pop, *a, **k)
        add("󰝚", "laufenden titel schicken", lambda: (self._fr_goto(("chat", x["secret"])), self._send_track(self.p.current)))
        add("󰀄", "profil", lambda: self._fr_goto(("profile", x["secret"])))
        self.songs._rub(box)

        def sure():
            tui.clear(box)
            box.append(label(f"{x['name']} wirklich entfernen?", "kp-head"))
            add("󰆴", "ja, entfernen", lambda: (self.fr.remove(x["secret"]), self.say(f"{x['name']} entfernt"), self._fr_goto(None)), danger=True)
            add("‹", "abbrechen", lambda: None)
        add("󰆴", "als freund·in entfernen", lambda: GLib.idle_add(lambda: sure() and False), danger=True, close=False)
        pop.popup()

    def _music_menu(self, anchor, x, send_track):
        """Menü am „musik“-Knopf: aktueller Titel oder ein anderer (Suche)."""
        pop = Gtk.Popover(has_arrow=False)
        pop.add_css_class("tpop")
        pop.add_css_class("kpop")
        pop.set_parent(anchor)
        pop.connect("closed", lambda p: GLib.idle_add(lambda: (p.unparent(), False)[1]))
        stack = Gtk.Stack(vhomogeneous=False)
        menu = vbox(spacing=2)
        cur = self.p.current

        def item(text, fn, sensitive=True):
            b = Gtk.Button(focus_on_click=False, sensitive=sensitive)
            b.add_css_class("opt")
            b.set_child(label(text, xalign=0))
            b.connect("clicked", lambda *_: fn())
            menu.append(b)
        item(("󰝚 aktueller song" + (f": {cur['title'][:28]}" if cur else "")), lambda: (pop.popdown(), send_track(cur)), bool(cur))
        item("󰍉 anderer song … (suche)", lambda: stack.set_visible_child_name("search"))
        stack.add_named(menu, "menu")
        sbox = vbox(spacing=4)
        e = tui.Entry("titel, künstler …")
        res = vbox(spacing=1)
        sbox.append(e)
        sbox.append(res)
        sbox.set_size_request(340, -1)
        gen = [0]

        def go(*_):
            q = e.get_text().strip()
            gen[0] += 1
            g = gen[0]
            if not q:
                return

            def done(r):
                if g != gen[0] or isinstance(r, Exception):
                    return
                tui.clear(res)
                for t in r[:8]:
                    b = Gtk.Button(focus_on_click=False)
                    b.add_css_class("opt")
                    b.set_child(label(f"{t['title']} – {t['artist']}", xalign=0, ellipsize=True))
                    b.connect("clicked", lambda *_, t=t: (pop.popdown(), send_track(t)))
                    res.append(b)
                if not r:
                    res.append(label("nichts gefunden", "m"))
            tui.background(lambda: [t for t in map(engine.track, self.p.music.search(q, "songs")) if t], done=done)
        e.connect("activate", go)
        stack.add_named(sbox, "search")
        pop.set_child(stack)
        pop.popup()
        stack.connect("notify::visible-child-name", lambda *_: e.grab_focus() if stack.get_visible_child_name() == "search" else None)

    @staticmethod
    def _day_label(ms):
        d = time.strftime("%Y%m%d", time.localtime(ms / 1000))
        if d == time.strftime("%Y%m%d"):
            return "heute"
        if d == time.strftime("%Y%m%d", time.localtime(time.time() - 86400)):
            return "gestern"
        return time.strftime("%d.%m.%Y", time.localtime(ms / 1000))

    def _chat_msg(self, m, x):
        """Blase: eigene rechts, fremde links; Uhrzeit und „gelesen“ klein darin. Rechtsklick oder lange drücken = genauer ansehen."""
        me = bool(m.get("me"))
        stamp = time.strftime("%H:%M", time.localtime((m.get("at") or 0) / 1000))
        if me:
            stamp += " · nicht zugestellt" if m.get("failed") else " · gelesen" if m.get("rd") else ""
        bub = cls(vbox(spacing=3), "bub", *(("me",) if me else ()))
        bub.set_halign(Gtk.Align.END if me else Gtk.Align.START)
        if m.get("x"):
            l = label(m["x"], wrap=True)
            l.set_max_width_chars(48)
            l.set_selectable(False)
            bub.append(l)
        if m.get("t"):
            e = m["t"]
            t = None if fr.is_album(e) else fr.to_track(e, None if me else x["name"])
            acts = [btn("󰐊", lambda: self.p.play_tracks([t], src=("freunde", x["name"])), tip="abspielen"), btn("»", lambda: (self.p.add(t, next_=True), self.say(f"» {t['title']}")), "q", tip="als nächstes")] if t else []
            r = self._rec_item(e, "", *acts, t=t, side=42)
            r.set_size_request(290, 46)
            bub.append(r)
            stamp += " · empfohlen"
        bub.append(label(stamp, "m", "xs"))
        for g in (Gtk.GestureClick(button=3), Gtk.GestureLongPress()):
            g.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            g.connect("pressed", lambda *_: self._msg_inspect(bub, m, x))
            bub.add_controller(g)
        return bub

    def _msg_inspect(self, widget, m, x):
        """Nachricht genauer ansehen: Zeiten, Lesestatus, Aktionen (wie Apple Nachrichten)."""
        f = self.fr
        pop = Gtk.Popover(has_arrow=False)
        pop.add_css_class("tpop")
        pop.add_css_class("kpop")
        pop.set_parent(widget)
        pop.connect("closed", lambda p: GLib.idle_add(lambda: (p.unparent(), False)[1]))
        box = vbox(spacing=2)
        me = bool(m.get("me"))
        fmt = lambda ms: time.strftime("%d.%m.%Y, %H:%M:%S", time.localtime(ms / 1000))
        box.append(label("deine nachricht" if me else f"nachricht von {x['name']}", "kp-head"))
        box.append(label(("gesendet: " if me else "empfangen: ") + fmt(m.get("at") or 0) + (" · nicht zugestellt" if m.get("failed") else ""), "kp-sub"))
        if me:
            box.append(label(f"gelesen: {fmt(m['rd'])}" if m.get("rd") else "noch nicht gelesen", "kp-sub"))

        def item(text, fn, danger=False):
            b = Gtk.Button(focus_on_click=False)
            b.add_css_class("opt")
            if danger:
                b.add_css_class("danger")
            b.set_child(label(text, xalign=0))
            b.connect("clicked", lambda *_: (pop.popdown(), GLib.idle_add(lambda: (fn(), False)[1])))
            box.append(b)
        if m.get("x"):
            item("󰆏 text kopieren", lambda: self.copy_text(m["x"], "kopiert"))
        if m.get("t") and fr.is_album(m["t"]):
            item("󰀥 öffnen", lambda: self.open_detail("playlist" if str(m["t"]["id"]).startswith("pl:") else "album", m["t"]["id"].split(":", 1)[1]))
        elif m.get("t"):
            t = fr.to_track(m["t"], None if me else x["name"])
            item("󰐊 jetzt abspielen", lambda: self.p.play_tracks([t]))
            item("» als nächstes", lambda: self.p.add(t, next_=True))
            item("+ an warteschlange anhängen", lambda: self.p.add(t))
        if me:
            if f.can_unsend(m):
                until = time.strftime("%H:%M", time.localtime(((m.get("at") or 0) + f.UNSEND_MS) / 1000))
                item(f"󰕌 zurücknehmen (noch bis {until} uhr)", lambda: (f.unsend(x, m["mid"]), self._fr_goto(("chat", x["secret"]))), danger=True)
            else:
                box.append(label("zurücknehmen ging nur 5 minuten lang", "kp-sub"))
        pop.set_child(box)
        pop.popup()

    # ---------- Rückblicke ----------
    def _fill_recaps(self):
        """Alle Rückblick-Bilder: ansehen, herunterladen (nach ~/Pictures/musicalist), Ordner öffnen."""
        rc, box = self.fr.recaps, self.fr_body
        fresh = {i["key"] for i in rc.unseen}
        rc.mark_seen()
        box.append(label("kommen von selbst: sonntags, am monatsende und am 31. dezember", "m", wrap=True))
        if not rc.items:
            box.append(label("noch keins da. es zeigt, wer am meisten gehört hat, das meistgespielte lied und die ranglisten.", "empty", wrap=True))
            return
        g = grid(3, 20)
        for it in rc.items:
            pic = Gtk.Picture(can_shrink=True, content_fit=Gtk.ContentFit.CONTAIN, height_request=300)
            try:
                pic.set_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(rc.path(it), 520, 650, True))
            except GLib.Error:
                pass
            b = cls(Gtk.Button(child=pic, focus_on_click=False, tooltip_text="ansehen"), "plain", "card")
            b.connect("clicked", lambda *_, it=it: self._recap_big(it))

            def save(it=it):
                try:
                    p = rc.save_pictures(it)
                    self.say(f"gespeichert: {p}")
                    return True
                except Exception as e:  # noqa: BLE001
                    self.say(f"speichern geht nicht: {e}", error=True)
            folder = os.path.join(os.path.expanduser("~"), "Pictures", "musicalist")
            g.append(Gtk.FlowBoxChild(focusable=False, child=vbox(
                b, two(it["title"] + (" · neu" if it["key"] in fresh else ""), f"{it['winner']} · {it['win']}"),
                hbox(btn("ansehen", lambda it=it: self._recap_big(it)), btn("󰇚", save, tip="herunterladen"),
                     btn("󰉋", lambda save=save: save() and engine.open_url(folder), tip="ordner öffnen"), spacing=6), spacing=8)))
        box.append(g)

    def _recap_big(self, it):
        rc = self.fr.recaps
        win = Gtk.Window(title=it["title"], transient_for=self if isinstance(self, Gtk.Window) else None, modal=True)
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(rc.path(it), 760, 950, True)
        pic = Gtk.Picture.new_for_pixbuf(pb)
        pic.set_size_request(pb.get_width(), pb.get_height())
        pic.set_can_shrink(False)
        win.set_child(pic)
        win.present()

    # ---------- Profil ----------
    def _profile(self, x, me=False):
        """Profil einer Person (oder das eigene, so wie andere es sehen)."""
        f, box, pr = self.fr, self.fr_body, x.get("prof") or {}
        pf, name = pr.get("pf") or {}, x["name"]
        jt, _m = self._jam_text(x, f)
        if me:
            inc = f.inc_until
            sub = "teilen ist aus, niemand sieht etwas" if not f.share else "incognito an, andere sehen nur das" if inc else f"so sehen dich deine freund·innen · umfang: {f.level}"
            ib = btn("󰗹 incognito", None, *(("on",) if inc else ()), tip="andere sehen nicht, was du hörst")
            ib.connect("clicked", lambda *_: self.incognito_menu(ib))
            pb = btn("󰄀 bild", None, tip="profilbild wählen oder entfernen")
            pb.connect("clicked", lambda *_: self.pic_menu(pb) if f.pic else self.pic_pick())
            acts = [ib, pb, btn("󰌆 freigaben ändern", lambda: self.open_settings("friends")), btn("󰄨 rückblicke", lambda: self._fr_goto(("recaps", "-")))]
        else:
            sub = jt or self._now_text(x, f)[0]
            now = pr.get("now")
            t = fr.to_track(now, name) if now and not fr.inc_active(pr.get("inc")) else None
            more = btn("⋮", None, tip="mehr")
            more.connect("clicked", lambda *_: self._person_menu(more, x))
            acts = [btn("󰍡 chat", lambda: self._fr_goto(("chat", x["secret"])), "on"),
                    btn("mithören" if f.live(x) else "󰐊 zuletzt gehört", lambda: self.p.play_tracks([t], src=("freunde", name))) if t else None, more]
        back = btn("‹", lambda: self._fr_goto(None), "q", tip="alle freund·innen")
        back.set_valign(Gtk.Align.START)
        box.append(hbox(avatar(name, 112 if self.two else 72, me or sum(map(ord, name)) % 2 == 0, f.pic if me else x.get("pic")), vbox(hbox(label(name, "h0", ellipsize=True), label("" if me else self._crown_tag(name), "crown"), spacing=10),
                                                                                       label(sub, "m", ellipsize=True), flow(7, *acts), spacing=6, hexpand=True, valign=Gtk.Align.CENTER), back, spacing=22))
        slot = vbox()
        ac = getattr(self.p, "account", None)
        if me:
            slot.append(crowns.vitrine(ac, getattr(ac, "crowns", None)))
            box.append(slot)
        elif ac is not None and ac.on and (ac.friend_crowns or {}).get(name.lower()):
            box.append(slot)
            show = lambda res: None if isinstance(res, Exception) else (tui.clear(slot), slot.append(crowns.vitrine(ac, res, name)))
            if name.lower() in ac.crowns_by_name:
                show(ac.crowns_by_name[name.lower()])
            else:
                tui.background(ac.crowns_of, name.lower(), done=show)
        kv = [("hörzeit", hmin(pf))] if pf else []
        if "n" in pf:
            kv.append(("titel / künstler·innen", f"{pf['n']} / {pf.get('ar')}"))
        for k, n, unit in (("dv", "vielfalt", " %"), ("sn", "serie", " tage"), ("pk", "lieblingsstunde", " uhr"), ("ct", "typ", ""), ("nw", "neue künstler·innen", ""), ("sk", "übersprungen", " %"),
                           ("cr", "bis zum ende gehört", " %"), ("t1", "beim liebling", " %"), ("rs", "wiederholt (3× und öfter)", " %")):
            if pf.get(k) not in (None, "") and (k != "sn" or pf[k]):
                kv.append((n, f"{pf[k]}{unit}"))
        secs = [Sec("diese woche", self._kv_more(kv) if kv else label("teilt keine zahlen" if not me else "noch nichts gehört", "m"))]
        trk = Sec("top-titel")
        for y in pf.get("trk") or []:
            trk.body.append(self._rec_item({"id": y.get("i") or "", "t": y["t"], "a": y["a"]}, f"{y['n']}×"))
        art = Sec("top-künstler·innen")
        if pf.get("art"):
            top = max(a["m"] for a in pf["art"]) or 1
            art.body.append(self._bars([(a["m"] / top, a["n"], f"{a['m'] // 60} std {a['m'] % 60} min" if a["m"] >= 60 else f"{a['m']} min",
                                         lambda a=a: self.open_artist({"artist": a["n"], "artistId": None})) for a in pf["art"]]))
        if me:                                               # nur hier liegen die genauen Zeiten vor
            when = {}
            for h in reversed(self.p.history.items):
                when[h["videoId"]] = time.strftime("%H:%M", time.localtime(h.get("at", 0)))
        rec = Sec("zuletzt gehört")
        items = pr.get("recent") or []
        tr = [fr.to_track(r, name) for r in items if not fr.is_album(r)]
        for i, t in enumerate(tr):
            r = item(Pic(34, t.get("thumb"), "󰝚"), t["title"], t["artist"], when.get(t["videoId"], "") if me else "", lambda i=i: self.p.play_tracks(tr, start=i, src=("freunde", name)))
            self.songs.attach(r, t)
            rec.body.append(r)
        emp = Sec("empfohlen")
        for r in (f.recs if me else pr.get("recs") or []):
            emp.body.append(self._rec_item(r, "", *([btn("✕", lambda r=r: (f.unrecommend(r["id"]), self.fill_friends()), "q", tip="zurücknehmen")] if me else [])))
        out = [secs[0]] + [s for s in (trk, rec, emp, art) if s.body.get_first_child() is not None]
        for i in range(0, len(out), 2):
            for s in out[i:i + 2]:
                s.set_valign(Gtk.Align.START)
            box.append(split(*out[i:i + 2], weights=(1, 1), gap=30, narrow=600))
        if x.get("error"):
            box.append(label(f"offline: {x['error']}", "m", "sm"))

    def _kv_more(self, kv, n=4):
        """Die ersten n Angaben, der Rest hinter „mehr“."""
        if len(kv) <= n:
            return self._kv(kv)
        rest = self._kv(kv[n:])
        rest.set_visible(False)
        b = btn("mehr", lambda: (rest.set_visible(not rest.get_visible()), b.set_label("weniger" if rest.get_visible() else "mehr")), "q")
        b.set_halign(Gtk.Align.START)
        return vbox(self._kv(kv[:n]), rest, b, spacing=0)

    def _fill_profile(self, x):
        self._profile(x)
        msgs, both = self.fr.messages(x["secret"]), []                 # alle Musikempfehlungen zwischen uns beiden, aus dem Chat
        for title, mine in (("von dir empfohlen", True), ("hat dir empfohlen", False)):
            items = [m for m in reversed(msgs) if bool(m.get("me")) == mine and m.get("t")]
            if items:
                sec = Sec(title, note=str(len(items)))
                sec.set_valign(Gtk.Align.START)
                for m in items:
                    sec.body.append(self._rec_item(m["t"], time.strftime("%d.%m.", time.localtime((m.get("at") or 0) / 1000)) + (" · gelesen" if mine and m.get("rd") else "")))
                both.append(sec)
        if both:
            self.fr_body.append(split(*both, weights=(1, 1), gap=30, narrow=600))

    def _fill_me(self):
        """Mein Profil: genau die Ansicht, die andere von mir haben."""
        p = self.fr._payload()
        pr = {k: p.get(k) for k in ("now", "pl", "pf", "inc", "recent", "recs")}
        self._profile({"name": self.fr.name, "prof": pr, "at": int(time.time() * 1000), "secret": "-"}, me=True)
        self.devices_to(self.fr_body)

    def pic_menu(self, anchor):
        pop = self.songs._popover(anchor)
        box = vbox(label("profilbild", "kp-head"), spacing=1)
        pop.set_child(box)
        self.songs._item(box, pop, "󰄀", "anderes bild wählen", self.pic_pick)
        self.songs._item(box, pop, "󰆴", "entfernen", lambda: (self.fr.set_pic(""), self.fill_friends()), danger=True)
        pop.popup()

    def pic_pick(self):
        dlg = Gtk.FileDialog(title="Profilbild wählen")
        flt = Gtk.FileFilter(name="Bilder")
        flt.add_pixbuf_formats()
        dlg.set_default_filter(flt)

        def done(d, res):
            try:
                self.fr.set_pic(fr.pic_encode(d.open_finish(res).get_path()))
            except GLib.Error as e:
                if not e.matches(Gtk.DialogError.quark(), Gtk.DialogError.DISMISSED):
                    self.say(f"bild ließ sich nicht öffnen: {e.message}", error=True)
                return
            except ValueError as e:
                self.say(str(e), error=True)
                return
            self.fill_friends()
            self.say("profilbild gespeichert" + ("" if self.fr.share else ". teilen ist aus, freund·innen sehen es nicht"))
        dlg.open(self, None, done)

    def incognito_menu(self, anchor):
        f = self.fr
        pop = self.songs._popover(anchor)
        u = f.inc_until
        box = vbox(label("incognito", "kp-head"), label("aus" if not u else "an, bis du es ausschaltest" if u == 1 else f"an bis {time.strftime('%H:%M', time.localtime(u))}", "kp-sub"), spacing=1)
        pop.set_child(box)
        for n, m in (("15 minuten", 15), ("30 minuten", 30), ("bis ich ausschalte", 0)) + ((("aus", None),) if u else ()):
            self.songs._item(box, pop, "󰗹", n, lambda m=m: (f.set_incognito(m), self.fill_friends(), self.fill_friend_settings()))
        pop.popup()

    def _crown_tag(self, name, me=False):
        """„󰆥 3“ hinter dem Namen, wenn die Person Kronen hat (Zahlen vom Server)."""
        ac = getattr(self.p, "account", None)
        if ac is None:
            return ""
        n = int(((ac.crowns or {}).get("total") or 0) if me else ((ac.friend_crowns or {}).get(str(name).lower()) or 0))
        return f"󰆥 {n}" if n else ""

    # ---------- Top-Liste ----------
    def _top_list(self):
        """Rangliste aus den geteilten Hörprofilen (ich + Freund·innen): je Rubrik Platz 1 und mein Platz, Klick zeigt alle."""
        f, box, art = self.fr, self.fr_body, self._top_art
        box.append(hbox(chips([("w", "woche"), ("m", "monat"), ("y", "jahr")], art, lambda a: (setattr(self, "_top_art", a), GLib.idle_add(self.fill_friends))), grow(),
                        label("neue kronen am montag", "m"), spacing=8))
        import analyse
        start = analyse.bounds(art, 0)[0] * 1000      # älterer Stand = noch nichts gehört → nicht die Zahlen vom letzten Mal zeigen
        entries = [("du", period_pf(f._payload().get("pf"), art) if f.share else None, True)] + \
            [(x["name"], period_pf((x.get("prof") or {}).get("pf"), art) if (x.get("at") or 0) >= start else None, False) for x in f.friends]
        W = (32, 18, 32, 18)
        table = vbox(cls(cols(W, {}, *[label(n, "m", "xs", xalign=a) for n, a in (("rubrik", 0), ("vorn", 0), ("wert", 0), ("dein platz", 1))]), "thead"), spacing=0)
        some = False
        for key, name, _fn, _d in RUBRIKEN:
            rows = top_rows(entries, key)
            if not rows:
                continue
            some = True
            n, t, z, me = rows[0]
            mine = next((f"{i}. du" for i, r in enumerate(rows, 1) if r[3]), "–")
            line = cols(W, {}, hbox(label(ICONS[key], "accent"), label(name, "h", ellipsize=True), spacing=8), label(n, "h", "accent" if me else "crown", ellipsize=True),
                        label(f"{t} tage" if key == "sn" else f"{t} {z}" if key in ("art", "sk", "nw") else t, "m", ellipsize=True), label(mine, "m", xalign=1))
            line.set_size_request(-1, 34)
            b = cls(Gtk.Button(child=line, focus_on_click=False, tooltip_text="alle zeigen"), "plain", "row2", "rule")
            b.connect("clicked", lambda *_, k=key: (setattr(self, "_top_open", None if self._top_open == k else k), self.fill_friends()))
            table.append(b)
            if self._top_open == key:
                for i, (n, t, z, me) in enumerate(rows, 1):
                    r = cols(W, {}, label(f"{i}.", "m", xalign=1), margins(label(n, *(("accent",) if me else ()), ellipsize=True), 0, 0, 0, 10), label(f"{t} {z}".strip(), "m", ellipsize=True), Gtk.Box())
                    r.set_size_request(-1, 28)
                    table.append(r)
        box.append(table if some else label("noch keine angaben. deine freund·innen müssen ihren stand teilen.", "empty", wrap=True))
        absent = [n for n, pf, _m in entries if not pf]
        if absent:
            box.append(label("ohne angabe: " + ", ".join(absent), "m", "sm", wrap=True))
        ac = getattr(self.p, "account", None)
        dj = (getattr(ac, "dj", None) or {}) if ac is not None and ac.on else {}
        cards = []
        for key, kind in (("week", "dj der woche"), ("total", "dj insgesamt")):
            pk = dj.get(key)
            if not pk:
                continue
            tr = crowns.dj_tracks(pk, f.friends)
            k = pk.get("crowns", 0)
            cards.append(cls(hbox(Pic(72, tr[0]["thumb"] if tr else None, "󰆥"), vbox(label(kind, "m", "sm"), label("du" if pk.get("name", "").lower() == ac.name.lower() else pk.get("name", "?"), "djn", ellipsize=True),
                                                                            label(f"{k} {'krone' if k == 1 else 'kronen'}" + (" diese woche" if key == "week" else ""), "m", ellipsize=True), spacing=0, hexpand=True, valign=Gtk.Align.CENTER),
                                  btn("󰐊 set", lambda tr=tr, n=pk.get("name"): self.p.play_tracks([dict(t) for t in tr], src=("freunde", n)), "on") if tr else label("noch kein set", "m", "sm"), spacing=12), "frame"))
            cards[-1].get_last_child().set_valign(Gtk.Align.CENTER)
        if cards:
            box.append(split(*cards, weights=(1, 1), gap=14, narrow=560))
        if ac is not None and ac.on:
            tot = [("du", int((ac.crowns or {}).get("total") or 0))] + [(x["name"], int((ac.friend_crowns or {}).get(x["name"].lower()) or 0)) for x in f.friends]
            tot = sorted((x for x in tot if x[1]), key=lambda x: -x[1])
            if tot:
                box.append(Sec("kronen insgesamt", flow(26, *[hbox(label(n, "h"), label(f"󰆥 {k}", "m"), spacing=7) for n, k in tot], rows=6)))
