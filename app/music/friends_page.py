"""Freunde-Seite (unter Bibliothek): eigener Code, Freund hinzufügen, was sie hören / empfehlen."""
import os
import time

from gi.repository import GLib, Gtk

import tui
import engine
from tui import label, hbox, vbox
from rows import track_row, coll_row
from widgets import DotCover
import friends as fr


def hmin(pf):
    """Hörzeit der Woche als „2h 16min“ (hm = Minuten; ältere Geräte senden nur h = Stunden auf 0,1 gerundet)."""
    m = int(pf["hm"]) if "hm" in pf else int(round(float(pf.get("h") or 0) * 60))
    h, mm = divmod(m, 60)
    return f"{h}h {mm}min" if h and mm else (f"{h}h" if h else f"{mm}min")


def prof_lines(pf):
    out = [f"diese woche: {hmin(pf)}" + (f" · {pf['n']} titel · {pf.get('ar')} künstler" if "n" in pf else "")]
    if pf.get("art"):
        out.append("top künstler: " + " · ".join(f"{a['n']} ({a['m']} min)" for a in pf["art"]))
    if pf.get("trk"):
        out.append("top titel: " + " · ".join(f"{t['t']} {t['n']}×" for t in pf["trk"]))
    if "pk" in pf:
        out.append(f"am liebsten um {pf['pk']} uhr · überspringt {pf.get('sk', 0)} %")
    if "dv" in pf:
        l = [f"typ: {pf['ct']}" if pf.get("ct") else "", f"vielfalt {pf['dv']} %", f"{pf.get('t1', 0)} % beim lieblingskünstler",
             f"{pf.get('rs', 0)} % wiederholt (3×+)", f"{pf.get('nw', 0)} neue künstler"]
        if "cr" in pf:
            l.append(f"{pf['cr']} % bis zum ende gehört")
        if pf.get("sn"):
            l.append(f"{pf['sn']} tage in folge")
        out.append(" · ".join(x for x in l if x))
    return out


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
            ("ar", "künstler", _v_ar, True), ("art", "lieblingskünstler", _v_art, True), ("sk", "durchhörer", _v_skip, False),
            ("dv", "vielfalt", _num("dv", " %", "wie breit gestreut"), True), ("nw", "entdecker", _num("nw", "", "neue künstler"), True),
            ("sn", "serie", _num("sn", "", "tage in folge"), True)]


ICONS = {"h": "󰥔", "rep": "󰑖", "n": "󰝚", "ar": "󰠃", "art": "󰋑", "sk": "󰒭", "dv": "󰏘", "nw": "󰍉", "sn": "󰃭"}


def top_summary(ranks, names):
    """Eingeklappte Top-Liste in einer Zeile (wie Handy topSummary): wer die meisten Rubriken anführt + mein bester Platz.
    ranks: je Rubrik [(name, ich?)] in Rangfolge."""
    wins = {}
    for r in ranks:
        if r:
            wins[r[0]] = wins.get(r[0], 0) + 1
    if not wins:
        return "noch keine angaben"
    lead, n = max(wins.items(), key=lambda kv: kv[1])
    who = "du führst" if lead[1] else f"{lead[0]} führt"
    mine = min(((next(i for i, x in enumerate(r) if x[1]), names[k]) for k, r in enumerate(ranks) if any(x[1] for x in r)), default=None)
    me = f" · du: platz {mine[0] + 1} ({mine[1]})" if mine and not lead[1] else ""
    return f"󰆥 {who} in {n} von {sum(1 for r in ranks if r)}{me}"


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
    def build_friends(self):
        self.fr_open = set()
        page = vbox(spacing=8)
        page.set_margin_top(6)
        self.fr_head = tui.Panel("󰡉 freunde")
        self.fr_body = vbox(spacing=8)
        self.fr_head.body.append(self.fr_body)
        page.append(self.fr_head)
        self.friends_page = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.EXTERNAL, child=page, vexpand=True)
        # feste Kopfzeile (im Chat: zurück + was der Freund hört) – bleibt oben stehen, während der Verlauf scrollt
        self.fr_pin = tui.Panel("󰡉 freunde")
        self.fr_pin.set_margin_top(6)
        self.fr_pin.set_visible(False)
        self.friends_root = vbox(spacing=0)
        self.friends_root.append(self.fr_pin)
        self.friends_root.append(self.friends_page)
        self._fr_timer = 0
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
        dlg = Gtk.Window(title="anmeldename", modal=True, transient_for=self if isinstance(self, Gtk.Window) else None, resizable=False)
        if first:
            dlg.set_deletable(False)
        dlg.set_default_size(380, 10)
        box = vbox(spacing=8)
        for m in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{m}")(16)
        box.append(label("wähle deinen anmeldenamen" if first else "anmeldenamen ändern", "accent"))
        box.append(label("damit meldest du dich an, und so finden dich freund·innen. 3–20 zeichen: buchstaben, ziffern, . _ -  \n"
                         "alle deine geräte (handy/pc) nutzen denselben namen.", "dim", wrap=True))
        e = tui.Entry("anmeldename", text=f.name if (f.named and not first) else "")
        status = label("", "dim", wrap=True)
        ok = tui.Button("festlegen")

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
                if getattr(self, "fr_name_lbl", None) is not None:
                    self.fr_name_lbl.set_label(f.name)
                for fn in ("update_peers", "update_handy"):           # Geräteliste zeigt „name (gerät)“
                    getattr(self, fn, lambda: None)()
            tui.background(f.set_username, txt, done=done)
        e.connect("activate", go)
        ok.connect("clicked", go)
        row = hbox(ok, spacing=8)
        if not first:
            row.append(tui.Button("abbrechen", lambda: (setattr(self, "_name_dlg", None), dlg.destroy())))
        box.append(e)
        box.append(status)
        box.append(row)
        ac = getattr(self.p, "account", None)
        if first and ac is not None:
            # schon ein Konto (anderes Gerät)? Anmelden statt neuen Namen wählen – der Anmeldename gilt auf allen Geräten
            box.append(label("— oder —", "dim"))
            box.append(label("du hast schon ein konto (z. b. auf dem handy)? oben den anmeldenamen, hier das passwort – "
                             "freund·innen, chats und einstellungen kommen mit.", "dim", wrap=True))
            pw = tui.Entry("passwort", password=True)
            pst = label("", "dim", wrap=True)
            pb = tui.Button("󰍂 anmelden")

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
        dlg.set_child(box)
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
        dlg = Gtk.Window(title="konto", modal=True, transient_for=self if isinstance(self, Gtk.Window) else None, resizable=False)
        dlg.set_deletable(False)
        dlg.set_default_size(420, 10)
        box = vbox(spacing=8)
        for m in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{m}")(16)
        box.append(label("󰒋 konto bei musicalist", "accent"))
        box.append(label("jede·r braucht ein konto. damit laufen freunde, chats und marmelade über den server, und nichts geht verloren, "
                         "wenn du den rechner oder das handy wechselst. nutzername und passwort (mindestens 10 zeichen) – vergisst du es, "
                         "setzt der server-betreiber das passwort zurück.", "dim", wrap=True))
        nm = tui.Entry("nutzername", text=(getattr(self.fr, "uname", "") if self.fr is not None else "") or "")
        pw = tui.Entry("passwort", password=True)
        inv = tui.Entry("einladungscode (nur falls der server einen verlangt)")
        status = label("", "dim", wrap=True)
        create = tui.Button("󰐕 konto erstellen")
        login = tui.Button("󰍂 ich habe schon eins")
        later = tui.Button("später (offline)")
        later.set_visible(False)
        busy = {"on": False}

        def go(make):
            if busy["on"]:
                return
            busy["on"] = True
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
            tui.background(work, done=done)
        create.connect("clicked", lambda *_: go(True))
        login.connect("clicked", lambda *_: go(False))
        pw.connect("activate", lambda *_: go(True))
        later.connect("clicked", lambda *_: (setattr(self, "_acct_dlg", None), dlg.destroy()))
        box.append(nm)
        box.append(pw)
        box.append(inv)
        box.append(hbox(create, login, later, spacing=8))
        box.append(status)
        dlg.set_child(box)
        dlg.connect("close-request", lambda *_: True)           # nicht schließbar
        dlg.connect("destroy", lambda *_: setattr(self, "_acct_dlg", None))
        self._acct_dlg = dlg
        dlg.present()
        nm.grab_focus()

    def friends_visible(self):
        return self.current_tab() == "friends"

    def _fr_changed(self):
        if self.friends_visible():
            self.fill_friends()
        if hasattr(self, "st_live_box"):
            self.st_fill_live()            # Startseite: „freund·innen hören“ aktuell halten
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

    def open_friends(self):
        self.show_tab("friends")

    def friends_shown(self):
        """Tab „freunde“ wurde geöffnet: Stand holen, dann alle 25 s auffrischen, solange er offen ist."""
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
            view = getattr(self, "_fr_view", None)
            if view and view[0] == "chat":
                return self._fr_goto(view)
            self.fill_friends()

    def open_profile(self):
        """Eigenes Profil (aus Bibliothek-Konto, Kontomenü oder Freunde-Liste)."""
        self.show_tab("friends")
        self._fr_goto(("me", "-"))

    def _fr_goto(self, view, note=True):
        """None = Liste · ("chat", code) · ("profile", code)."""
        self._fr_view = view
        if note:
            self.nav_note()
        if view and view[0] == "chat":
            self.fr.mark_read(view[1])
        self.fill_friends()
        end = bool(view and view[0] == "chat")

        def scroll():
            adj = self.friends_page.get_vadjustment()
            adj.set_value(adj.get_upper() - adj.get_page_size() if end else 0)
            return False
        GLib.timeout_add(60, scroll)

    def _detach_entry(self):
        e = getattr(self, "_chat_entry", None)
        if e is not None and e.get_parent() is not None:
            e.get_parent().remove(e)

    def fill_friends(self):
        f = self.fr
        box = self.fr_body
        self._detach_entry()
        tui.clear(box)
        tui.clear(self.fr_pin.body)
        self.fr_pin.set_visible(False)
        self.fr_head.head.set_visible(True)
        if f is None:
            box.append(label("freunde nicht verfügbar", "dim"))
            return
        view = getattr(self, "_fr_view", None)
        if view and view[0] == "recaps":
            return self._fill_recaps()
        if view and view[0] == "me":
            return self._fill_me()
        x = next((x for x in f.friends if view and x["secret"] == view[1]), None)
        if view and x is None:
            view = self._fr_view = None
        if view and view[0] == "chat":
            return self._fill_chat(x)
        if view and view[0] == "profile":
            return self._fill_profile(x)
        rc = getattr(f, "recaps", None)
        adding = getattr(self, "_fr_add", False) or not f.friends
        top = hbox(label(f"{f.name}{self._crown_tag(f.name, True)}", "accent", ellipsize=True),
                   label("· so finden dich andere" if f.share else "· teilen ist aus", "dim", hexpand=True, ellipsize=True),
                   *([tui.Button("󰄨 rückblicke", lambda: self._fr_goto(("recaps", "-")),
                                 tooltip="Wochen-, Monats- und Jahresbild")] if rc is not None else []),
                   tui.Button("󰀄 profil", self.open_profile, tooltip="mein profil ansehen und einstellen"),
                   tui.Button("󰀓 +", lambda: (setattr(self, "_fr_add", not adding), self.fill_friends()), tooltip="freund·in hinzufügen"),
                   tui.Button("󰑐", self.refresh_friends, tooltip="neu abfragen"), spacing=8)
        box.append(top)
        new = rc.unseen[0] if rc is not None and rc.unseen else None
        if new is not None:               # neues Rückblick-Bild: Hinweis ganz oben
            kinds = {"w": "wochenrückblick", "m": "monatsrückblick", "y": "jahresrückblick"}
            b = Gtk.Button(hexpand=True)
            b.add_css_class("rowhead")
            b.add_css_class("frlive")
            b.set_child(hbox(vbox(label(f"󰄨 neu: {kinds.get(new['k'], 'rückblick')}", "accent"),
                                  label(f"{new['winner']} hat am meisten gehört · {new['win']} – ansehen und herunterladen", "dim", wrap=True),
                                  spacing=2), label("›", "accent"), spacing=10))
            b.connect("clicked", lambda *_: self._fr_goto(("recaps", "-")))
            box.append(b)
        # --- Anfragen an mich ---
        reqs = f.requests
        if reqs:
            rb = vbox(spacing=4)
            rb.append(label(f"󰀓 freundschaftsanfragen · {len(reqs)}", "accent"))
            for r in reqs:
                line = hbox(label(f"{r['name']}  ({r['uname']})", hexpand=True, ellipsize=True), spacing=8)

                def acc(r=r):
                    def done(res):
                        self.say(f"{res} ist jetzt dein freund" if not isinstance(res, Exception) else str(res), error=isinstance(res, Exception))
                        self.fill_friends()
                    tui.background(f.accept, r, done=done)
                line.append(tui.Button("annehmen", acc))
                line.append(tui.Button("ablehnen", lambda r=r: (f.decline(r), self.fill_friends()), danger=True))
                rb.append(line)
            box.append(rb)
        # --- hinzufügen (eingeklappt, „󰀓 +“ oben; ohne Freunde immer offen) ---
        if adding:
            add = vbox(spacing=6)
            add.append(label("󰀓 freund·in hinzufügen", "accent"))
            e = tui.Entry("nutzername der person")

            def go(*_):
                txt = e.get_text()

                def done(res):
                    if isinstance(res, Exception):
                        self.say(str(res), error=True)
                    else:
                        self.say(f"anfrage an {res} geschickt – sobald die person annimmt, seid ihr befreundet")
                        e.set_text("")
                    self.fill_friends()
                tui.background(f.request, txt, done=done)
            e.connect("activate", go)
            add.append(hbox(e, tui.Button("anfrage senden", go), spacing=8))
            box.append(add)
        for x in f.friends_sent:          # offene Anfragen bleiben sichtbar, auch eingeklappt
            box.append(hbox(label(f"󰔛 an {x['name']} geschickt – wartet auf bestätigung", "dim", hexpand=True, ellipsize=True),
                            tui.Button("✕", lambda u=x["uname"]: (f.cancel_sent(u), self.fill_friends()), tooltip="Anfrage zurückziehen"), spacing=8))
        # --- Freunde: wer gerade hört oben, dann nach letzter Meldung ---
        if not f.friends:
            box.append(label("noch niemand – oben einen nutzernamen eintragen und „anfrage senden“.", "dim"))
        else:
            box.append(label(f"󰡉 deine freund·innen · {len(f.friends)}", "accent"))
        for x in sorted(f.friends, key=lambda x: (not self._now_text(x, f)[1], -(x.get("at") or 0))):
            box.append(self._friend_row(x))
        # --- Eingang: direkt geschickte Empfehlungen ---
        ib = f.inbox
        if ib:
            inbox = vbox(spacing=2)
            inbox.append(label("󰋑 für dich empfohlen", "accent"))
            for i, e in enumerate(ib):
                inbox.append(label(f"von {e['from']}", "dim"))
                if self._album_row(e) is not None:
                    inbox.append(self._album_row(e))
                    continue
                t = fr.to_track(e, e["from"])
                inbox.append(track_row(t, lambda t=t: self.p.play_tracks([t]),
                                       [("✕", "Ausblenden", lambda i=i: (f.dismiss(i), self.fill_friends()))], menus=self.songs))
            box.append(inbox)
        if f.friends:
            box.append(self._top_list())
        if f.recs:
            mine = vbox(spacing=2)
            mine.append(label("󰋑 meine empfehlungen", "accent"))
            for i, r in enumerate(f.recs):
                if self._album_row(r) is not None:
                    mine.append(self._album_row(r))
                    continue
                t = fr.to_track(r)
                row = track_row(t, lambda t=t: self.p.play_tracks([t]),
                                [("✕", "Empfehlung zurücknehmen", lambda r=r: (f.unrecommend(r["id"]), self.fill_friends()))],
                                menus=self.songs)
                mine.append(row)
            box.append(mine)

    def _album_row(self, e):
        """Von Freunden empfohlenes Album → Zeile (öffnen; Rechtsklick: speichern, abspielen …) oder None bei normalen Titeln."""
        if not fr.is_album(e):
            return None
        if str(e["id"]).startswith("pl:"):
            row = coll_row("󰲸", e.get("t") or "?", "playlist", lambda b=e["id"][3:]: self.open_detail("playlist", b[2:] if b.startswith("VL") else b))
            return row
        alb = {"browseId": e["id"][4:], "title": e.get("t"), "artist": e.get("a"), "thumb": e.get("th")}
        row = coll_row("󰀥", e.get("t") or "?", "album", lambda b=alb["browseId"]: self.open_detail("album", b), artist=(e.get("a") or "", None))
        self.songs.attach_album(row, alb)
        return row

    @staticmethod
    def _now_text(x, f):
        """Aktuelles Lied als Text („titel – künstler“) oder Status."""
        pr = x.get("prof") or {}
        now = pr.get("now")
        if fr.inc_active(pr.get("inc")):
            until = int(pr.get("inc") or 0)
            return "󰗹 incognito" + (f" · bis {time.strftime('%H:%M', time.localtime(until))}" if until > 1 else ""), False
        if now and f.live(x):
            return f"󰝚 {now.get('t')} – {now.get('a')}", True
        if x.get("error") and not x.get("at"):
            return x["error"], False
        if not x.get("at"):
            return "noch nichts gesehen – hat er das teilen an?", False
        return f"hört gerade nichts · {ago(x.get('at'))}", False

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

    def _friend_row(self, x):
        """Container in der Liste: Name + aktuelles Lied (ohne Bild); Klick öffnet den Chat."""
        f = self.fr
        txt, live = self._now_text(x, f)
        row = Gtk.Box()
        row.add_css_class("row")
        row.add_css_class("trk")
        head = Gtk.Button(hexpand=True)
        head.add_css_class("rowhead")
        if live:
            row.add_css_class("frlive")        # Farben umgekehrt: Füllung in der Akzentfarbe
        n = f.unread(x["secret"])
        name = label(("● " if live else "") + x["name"] + self._crown_tag(x["name"]), "accent")
        song = label(txt, "dim", ellipsize=True, hexpand=True, xalign=0)
        jt, with_me = self._jam_text(x, f)
        col = vbox(name, song, spacing=1)
        if f.same_as_me(x, self.p.current):
            col.append(label("󰓃 hört gerade dasselbe wie du", "accent", ellipsize=True, xalign=0))
        if jt:
            col.append(label(jt, "accent" if with_me else "dim", ellipsize=True, xalign=0))
        inner = hbox(label("󰍡", "glyph"), col, spacing=10)
        inner.get_last_child().set_hexpand(True)
        if n:
            inner.append(label(f"{n} neu", "accent"))
        inner.append(label("›", "accent"))
        head.set_child(inner)
        head.connect("clicked", lambda *_: self._fr_goto(("chat", x["secret"])))
        row.append(head)
        return row

    @staticmethod
    def _clock(ms):
        t = time.localtime(ms / 1000)
        today = time.localtime()
        if (t.tm_year, t.tm_yday) == (today.tm_year, today.tm_yday):
            return time.strftime("%H:%M", t)
        return time.strftime("%d.%m. %H:%M", t)

    def _fill_chat(self, x):
        f = self.fr
        box = self.fr_body
        sec = x["secret"]
        pin = self.fr_pin.body                       # fester Kopf oberhalb des scrollenden Verlaufs
        self.fr_pin.set_visible(True)
        self.fr_head.head.set_visible(False)
        pin.append(hbox(tui.Button("‹ freunde", lambda: self._fr_goto(None)), label("", hexpand=True),
                        tui.Button("󰑐", self.refresh_friends, tooltip="neu abfragen"), spacing=8))
        # Kopf: Name + aktuelles Lied mit Bild, Klick → Profil
        txt, live = self._now_text(x, f)
        now = (x.get("prof") or {}).get("now")
        cover = DotCover(56)
        cover.set_content_height(56)
        cover.set_valign(Gtk.Align.START)
        t = fr.to_track(now, x["name"]) if now and not fr.inc_active((x.get("prof") or {}).get("inc")) else None
        cover.show(t["thumb"] if t and t.get("thumb") else None)
        tile = Gtk.Box(valign=Gtk.Align.START)          # Kachel in der Hintergrundfarbe: das akzentfarbene Raster bliebe auf dem gefüllten Kopf unsichtbar
        tile.add_css_class("frcover")
        tile.append(cover)
        head = Gtk.Button(hexpand=True)
        head.add_css_class("rowhead")
        head.add_css_class("frhead")
        if live:
            head.add_css_class("frlive")
        col = vbox(label(("● " if live else "") + x["name"] + self._crown_tag(x["name"]), "accent"), label(txt, "dim", ellipsize=True, xalign=0),
                   label("profil ›", "dim"), spacing=2)
        col.set_hexpand(True)
        head.set_child(hbox(tile, col, spacing=12))
        head.connect("clicked", lambda *_: self._fr_goto(("profile", sec)))
        pin.append(head)
        # Verlauf (Telegram-Stil: Uhrzeit in der Blase, gleiche Person eng beieinander, Tagestrenner)
        msgs = vbox(spacing=0)
        ms = f.messages(sec)[-80:]
        if not ms:
            msgs.append(label("noch keine nachrichten – schreib etwas oder schick ein lied (󰝚 musik).", "dim", wrap=True))
        prev = None
        for m in ms:
            day = time.strftime("%Y%m%d", time.localtime((m.get("at") or 0) / 1000))
            new_day = prev is None or day != time.strftime("%Y%m%d", time.localtime((prev.get("at") or 0) / 1000))
            if new_day:
                chip = label(self._day_label(m.get("at") or 0), "dim")
                chip.add_css_class("day-chip")
                chip.set_halign(Gtk.Align.CENTER)
                chip.set_margin_top(6)
                chip.set_margin_bottom(6)
                msgs.append(chip)
            joined = (not new_day and prev is not None and bool(prev.get("me")) == bool(m.get("me"))
                      and (m.get("at") or 0) - (prev.get("at") or 0) < 5 * 60_000)
            w = self._chat_msg(m, x, joined)
            w.set_margin_top(0 if (prev is None or new_day) else (2 if joined else 8))
            msgs.append(w)
            prev = m
        box.append(msgs)
        # Eingabe: mehrzeilig, wächst mit dem Text (bis ca. 6 Zeilen). Enter sendet, Umschalt+Enter = neue Zeile
        if getattr(self, "_chat_entry", None) is None:
            tv = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, top_margin=8, bottom_margin=8, left_margin=10, right_margin=10)
            tv.add_css_class("chat-input")
            sw = Gtk.ScrolledWindow(hexpand=True, propagate_natural_height=True, min_content_height=50, max_content_height=150,
                                    hscrollbar_policy=Gtk.PolicyType.NEVER, child=tv)
            sw.add_css_class("chat-input-box")
            self._chat_tv, self._chat_entry = tv, sw

            def send(*_):
                cur = getattr(self, "_fr_view", None)
                buf = self._chat_tv.get_buffer()
                txt2 = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).strip()
                fx = next((y for y in self.fr.friends if cur and y["secret"] == cur[1]), None)
                if fx and txt2 and self.fr.send_msg(fx, txt2):
                    buf.set_text("")
                    self._fr_goto(cur)
                    self._chat_tv.grab_focus()
            self._chat_send = send
            keys = Gtk.EventControllerKey()

            def key(_c, kv, _kc, state):
                from gi.repository import Gdk
                if kv in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not (state & Gdk.ModifierType.SHIFT_MASK):
                    send()
                    return True
                return False
            keys.connect("key-pressed", key)
            tv.add_controller(keys)

        def send_track(tr):
            if tr and f.send_msg(x, "", tr):
                self.say(f"an {x['name']} geschickt")
                self._fr_goto(("chat", sec))
            else:
                self.say("kein titel zum schicken" if not tr else "lokale titel lassen sich nicht schicken", error=bool(tr))
        music = tui.Button("󰝚 musik")
        music.connect("clicked", lambda *_: self._music_menu(music, x, send_track))
        send = tui.Button("senden", lambda: self._chat_send())
        for b in (music, send):                   # Knöpfe unten, so hoch wie das leere Feld
            b.set_valign(Gtk.Align.END)
            b.set_size_request(-1, 50)
        row = hbox(self._chat_entry, music, send, spacing=8)
        row.set_valign(Gtk.Align.END)
        box.append(row)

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
                    res.append(label("nichts gefunden", "dim"))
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

    def _chat_msg(self, m, x, joined=False):
        """Eigene Nachrichten rechts gefüllt (Akzentfarbe), fremde links mit Rahmen; Uhrzeit und ○/● (gelesen) klein in der Blase.
        Rechtsklick oder lange drücken = genauer ansehen."""
        me = bool(m.get("me"))
        stamp = time.strftime("%H:%M", time.localtime((m.get("at") or 0) / 1000))
        state = (" ✕" if m.get("failed") else (" ●" if m.get("rd") else " ○")) if me else ""
        col = vbox(spacing=2)
        col.set_halign(Gtk.Align.END if me else Gtk.Align.START)
        targets = []
        if m.get("x"):
            bub = Gtk.Box(spacing=8)
            bub.add_css_class("bub-me" if me else "bub-o")
            if joined:
                bub.add_css_class("joined")
            l = label(m["x"], wrap=True, xalign=0.0)
            l.set_max_width_chars(48)
            tm = label(stamp + state, "dim")
            tm.add_css_class("bub-time")
            tm.set_valign(Gtk.Align.END)
            bub.append(l)
            bub.append(tm)
            bub.set_halign(Gtk.Align.END if me else Gtk.Align.START)
            col.append(bub)
            targets.append(bub)
        if m.get("t"):
            arow = self._album_row(m["t"])
            t = None if arow is not None else fr.to_track(m["t"], None if me else x["name"])
            if not m.get("x"):
                col.append(label("du empfiehlst" if me else "empfiehlt", "dim", xalign=1.0 if me else 0.0))
            row = arow if arow is not None else track_row(t, lambda t=t: self.p.play_tracks([t]),
                            [("+", "An Warteschlange anhängen", lambda t=t: self.p.add(t)),
                             ("»", "Als nächstes spielen", lambda t=t: self.p.add(t, next_=True))], menus=self.songs)
            wrap = Gtk.Box()
            wrap.add_css_class("bub-me-song" if me else "bub-o-song")
            wrap.append(row)
            row.set_hexpand(True)
            col.append(wrap)
            if not m.get("x"):
                tm = label(stamp + state, "dim", xalign=1.0)
                tm.add_css_class("bub-time-out")
                col.append(tm)
            targets.append(wrap)
        for w in targets:                         # Rechtsklick / langes Drücken → genauer ansehen
            g = Gtk.GestureClick(button=3)
            g.connect("pressed", lambda g_, n, px, py, w=w: self._msg_inspect(w, m, x))
            w.add_controller(g)
            lp = Gtk.GestureLongPress()
            lp.connect("pressed", lambda g_, px, py, w=w: self._msg_inspect(w, m, x))
            w.add_controller(lp)
        return col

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
        box.append(label("deine nachricht" if me else f"nachricht von {x['name']}", "accent"))
        box.append(label(("gesendet: " if me else "empfangen: ") + fmt(m.get("at") or 0) + (" · nicht zugestellt" if m.get("failed") else ""), "dim"))
        if me:
            box.append(label(f"gelesen: {fmt(m['rd'])}" if m.get("rd") else "noch nicht gelesen", "dim"))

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
                box.append(label("zurücknehmen ging nur 5 minuten lang", "dim"))
        pop.set_child(box)
        pop.popup()

    @staticmethod
    def _bar(frac):
        m = tui.Meter(maximum=100, interactive=False, mark=False, flush=True)
        m.set_value(max(0, min(100, round(frac * 100))))
        m.set_hexpand(True)
        return m

    def _profile_graphic(self, pf):
        """Hörprofil als Grafik: große Hörzeit, Balken für Künstler und Titel, Meter und Kennzahlen (größere Schrift)."""
        box = vbox(spacing=6)
        box.append(label("󰄨 hörprofil · diese woche", "dim"))
        big = label("", "accent")
        big.set_markup(f"<span size='xx-large' weight='bold'>{hmin(pf)}</span>")
        box.append(big)
        box.append(label("hörzeit" + (f" · {pf['n']} titel · {pf.get('ar')} künstler" if "n" in pf else ""), wrap=True))

        # Themen als Blöcke: bei genug Breite zwei nebeneinander (Balken nur halb so lang), im halben Bildschirm untereinander
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, min_children_per_line=1, max_children_per_line=2, homogeneous=True,
                           column_spacing=28, row_spacing=12, hexpand=True, valign=Gtk.Align.START, activate_on_single_click=False)

        def block(title, rows, unit):
            if not rows:
                return
            b = vbox(spacing=3)
            b.set_size_request(300, -1)          # schmaler als 2×300 px → ein Thema je Zeile
            b.append(label(title, "dim"))
            top = max(v for _n, v in rows) or 1
            for n, v in rows:
                b.append(hbox(label(n, hexpand=True, ellipsize=True), label(unit(v), "dim"), spacing=8))
                b.append(self._bar(v / top))
            flow.append(b)
        block("top künstler", [(a["n"], a["m"]) for a in pf.get("art") or []],
              lambda m: f"{m // 60}h {m % 60}min" if m >= 60 else f"{m}min")
        block("top titel", [(f"{t['t']} – {t['a']}", t["n"]) for t in pf.get("trk") or []], lambda n: f"{n}×")
        meters = vbox(spacing=3)
        meters.set_size_request(300, -1)
        meters.append(label("so hörst du", "dim"))
        have = False
        for key, name in (("sk", "übersprungen"), ("dv", "vielfalt"), ("t1", "beim lieblingskünstler"), ("rs", "wiederholt (3×+)"),
                          ("cr", "bis zum ende gehört")):
            if key in pf:
                v = max(0, min(100, int(pf[key])))
                meters.append(hbox(label(name, hexpand=True), label(f"{v} %", "accent"), spacing=8))
                meters.append(self._bar(v / 100))
                have = True
        if have:
            flow.append(meters)
        if flow.get_first_child() is not None:
            box.append(flow)
        chips = []
        if "pk" in pf:
            chips.append(f"{pf['pk']} uhr · lieblingsstunde")
        if pf.get("ct"):
            chips.append(f"typ: {pf['ct']}")
        if "nw" in pf:
            chips.append(f"{pf['nw']} neue künstler")
        if pf.get("sn"):
            chips.append(f"{pf['sn']} tage in folge")
        if chips:
            box.append(label("  ·  ".join(chips), "accent", wrap=True))
        return box

    def _fill_recaps(self):
        """Alle Rückblick-Bilder: ansehen, herunterladen (nach ~/Pictures/musicalist), Ordner öffnen."""
        f = self.fr
        rc = f.recaps
        box = self.fr_body
        box.append(hbox(tui.Button("‹ freunde", lambda: self._fr_goto(None)), label("󰄨 rückblicke", "accent", hexpand=True), spacing=8))
        fresh = {i["key"] for i in rc.unseen}
        rc.mark_seen()
        if not rc.items:
            box.append(label("jeden sonntagabend entsteht dein wochenrückblick, am monatsletzten der monatsrückblick, an silvester der "
                             "jahresrückblick – mit der farbe der person mit der meisten hörzeit, ihrem meistgespielten lied und den ranglisten "
                             "deiner freunde. unter einstellungen → freunde kannst du die bilder automatisch herunterladen lassen.", "dim", wrap=True))
        from gi.repository import GdkPixbuf
        for it in rc.items:
            row = hbox(spacing=12)
            row.add_css_class("bub-me-song" if it["key"] in fresh else "bub-o-song")
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(rc.path(it), 160, 200, True)
                pic = Gtk.Picture.new_for_pixbuf(pb)
                pic.set_size_request(pb.get_width(), pb.get_height())
                pic.set_can_shrink(False)
                row.append(pic)
            except Exception:  # noqa: BLE001
                pass
            col = vbox(spacing=2)
            col.set_hexpand(True)
            col.append(label(it["title"], "accent", wrap=True))
            col.append(label(it["range"], "dim"))
            col.append(label(f"{it['winner']} · {it['win']}" + ("  · neu" if it["key"] in fresh else ""), "accent" if it["key"] in fresh else ""))

            def save(it=it):
                try:
                    p = rc.save_pictures(it)
                    self.say(f"gespeichert: {p}")
                except Exception as e:  # noqa: BLE001
                    self.say(f"speichern geht nicht: {e}", error=True)
            col.append(hbox(tui.Button("ansehen", lambda it=it: self._recap_big(it)), tui.Button("󰇚 herunterladen", save),
                            tui.Button("󰉋 ordner", lambda it=it: (save(), engine.open_url(os.path.join(os.path.expanduser("~"), "Pictures", "musicalist")))),
                            spacing=8))
            row.append(col)
            box.append(row)

    def _recap_big(self, it):
        from gi.repository import GdkPixbuf
        rc = self.fr.recaps
        win = Gtk.Window(title=it["title"], transient_for=self if isinstance(self, Gtk.Window) else None, modal=True)
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(rc.path(it), 760, 950, True)
        pic = Gtk.Picture.new_for_pixbuf(pb)
        pic.set_size_request(pb.get_width(), pb.get_height())
        pic.set_can_shrink(False)
        win.set_child(pic)
        win.present()

    def _fill_profile(self, x):
        box = self.fr_body
        box.append(hbox(tui.Button("‹ chat", lambda: self._fr_goto(("chat", x["secret"]))), label("", hexpand=True), spacing=8))
        box.append(self._friend_card(x))
        # alle Musikempfehlungen zwischen uns beiden, aus dem Chat
        msgs = self.fr.messages(x["secret"])
        for title, mine in (("󰋑 von dir empfohlen", True), ("󰋑 hat dir empfohlen", False)):
            items = [m for m in reversed(msgs) if bool(m.get("me")) == mine and m.get("t")]
            if not items:
                continue
            sec = vbox(spacing=2)
            sec.append(label(f"{title} · {len(items)}", "accent"))
            tracks = [fr.to_track(m["t"], x["name"]) for m in items if not fr.is_album(m["t"])]
            ti = -1
            for m in items:
                sec.append(label(time.strftime("%d.%m.%Y, %H:%M", time.localtime((m.get("at") or 0) / 1000)) +
                                 (" · gelesen" if mine and m.get("rd") else ""), "dim"))
                if fr.is_album(m["t"]):
                    sec.append(self._album_row(m["t"]))
                    continue
                ti += 1
                i, t = ti, tracks[ti]
                sec.append(track_row(t, lambda i=i, tr=tracks: self.p.play_tracks(tr, start=i),
                                     [("+", "An Warteschlange anhängen", lambda t=t: self.p.add(t)),
                                      ("»", "Als nächstes spielen", lambda t=t: self.p.add(t, next_=True))], menus=self.songs))
            box.append(sec)

    def _fill_me(self):
        """Mein Profil: genau die Ansicht, die Freunde von mir haben – darunter die Profil-Einstellungen."""
        f, box = self.fr, self.fr_body
        box.append(hbox(tui.Button("‹ freunde", lambda: self._fr_goto(None)), label("", hexpand=True), spacing=8))
        p = f._payload()
        inc = bool(f.inc_until)
        pr = {"now": p.get("now"), "pl": p.get("pl"), "recent": p.get("recent") or [], "recs": p.get("recs") or [],
              "pf": p.get("pf"), "inc": p.get("inc")}
        me = {"name": f.name, "prof": pr, "at": int(time.time() * 1000), "secret": "-"}
        if not f.share:
            box.append(label("teilen ist aus – so siehst nur du dein profil, freunde sehen nichts.", "dim", wrap=True))
        elif inc:
            box.append(label("incognito an – freunde sehen nur, dass du incognito bist.", "dim", wrap=True))
        box.append(self._friend_card(me, me=True))
        box.append(self._crown_box())
        box.append(self._me_settings())

    def _crown_tag(self, name, me=False):
        """„  󰆥 3“ hinter dem Namen, wenn die Person Kronen hat (Zahlen vom Server)."""
        ac = getattr(self.p, "account", None)
        if ac is None:
            return ""
        n = int(((ac.crowns or {}).get("total") or 0) if me else ((ac.friend_crowns or {}).get(str(name).lower()) or 0))
        return f"  󰆥 {n}" if n else ""

    def _crown_box(self):
        """Kronen: jede Woche eine je Rubrik der Top-Liste, in der man vorn liegt (der Server wertet am Wochenanfang aus)."""
        sb = vbox(spacing=3)
        sb.set_margin_top(10)
        ac = getattr(self.p, "account", None)
        cr = getattr(ac, "crowns", None) if ac is not None else None
        sb.append(label(f"󰆥 kronen · {int((cr or {}).get('total') or 0)}", "accent"))
        if ac is None or not ac.on:
            sb.append(label("kronen gibt es mit konto (einstellungen → konto).", "dim", wrap=True))
            return sb
        if cr is None:
            sb.append(label("wird geladen …", "dim"))
            return sb
        sb.append(label("pro woche eine krone in jeder rubrik der top-liste, in der du vorn liegst. ausgewertet wird montags für die woche davor – "
                        "gleichstand: beide bekommen sie. was man damit kaufen kann, kommt später.", "dim", wrap=True))
        weeks = cr.get("weeks") or []
        if not weeks:
            sb.append(label("noch keine – hör diese woche viel und teile dein profil, dann klappt es vielleicht." if cr.get("last_period") else
                            "noch keine auswertung gelaufen.", "dim", wrap=True))
        for w in weeks[:12]:
            sb.append(hbox(label(w["period"], "dim"), label("󰆥 " + " · ".join(w.get("names") or []), hexpand=True, wrap=True, xalign=0), spacing=8))
        return sb

    def _me_settings(self):
        f = self.fr
        sb = vbox(spacing=6)
        sb.set_margin_top(10)
        sb.append(label("profil-einstellungen", "accent"))
        sb.append(tui.Check("meinen stand mit freunden teilen (läuft gerade, zuletzt gehört, empfehlungen)", f.share,
                            lambda on: (f.set_share(on), self.fill_friends()),
                            tooltip="Nur für Freunde, die du bestätigt hast."))
        sb.append(label("aus – niemand sieht etwas." if not f.share else "freunde sehen dein profil wie oben.", "dim", wrap=True))
        sb.append(label("anmeldename", "dim"))
        nm = label("", "accent")
        nm.set_markup(f"<span size='x-large' weight='bold'>{GLib.markup_escape_text(f.name + self._crown_tag(f.name, True))}</span>")
        sb.append(nm)
        if getattr(self.p, "account", None) is not None and self.p.account.on:
            sb.append(label("ändern unter „konto & server“ (braucht das passwort).", "dim", wrap=True))
        else:
            sb.append(hbox(tui.Button("✎ ändern", self.ask_username), spacing=8))
        sb.append(label("freunde suchen dich mit diesem namen und schicken dir eine anfrage, die du bestätigst.", "dim", wrap=True))
        sb.append(label("umfang – was freunde sehen", "dim"))
        row = hbox(spacing=6)
        btns = {}

        def paint():
            for k, b in btns.items():
                (b.add_css_class if k == f.level else b.remove_css_class)("on")
        for k in f.LEVELS:
            b = tui.Button(k, lambda k=k: (f.set_level(k), paint(), self.fill_friends()))
            btns[k] = b
            row.append(b)
        paint()
        sb.append(row)
        sb.append(label("minimal: läuft gerade, letzte 5 titel, hörzeit der woche · normal: dazu empfehlungen, top künstler/titel, "
                        "lieblingsstunde, skip-rate · mehr: dazu typ, vielfalt, wiederholer, neue künstler, durchhör-quote, serie.",
                        "dim", wrap=True))
        sb.append(tui.Check("lesebestätigungen senden („gelesen“ bei den anderen)", f.read_receipts,
                            lambda on: f.set_read_receipts(on)))
        rc = getattr(f, "recaps", None)
        if rc is not None:
            sb.append(label("󰄨 rückblick-bilder: sonntags ein wochenbild, am monatsletzten ein monatsbild, an silvester ein jahresbild",
                            "dim", wrap=True))
            sb.append(tui.Check("bilder automatisch herunterladen (~/Pictures/musicalist)", rc.auto, lambda on: rc.set_auto(on)))

            def test_recap():
                def done(res):
                    if isinstance(res, Exception):
                        self.say(f"rückblick: {res}", error=True)
                    else:
                        self.say("fertig – unter freunde → 󰄨 rückblicke" if res else "noch keine zahlen für diese woche")
                tui.background(lambda: rc.make("w", force=True), done=done)
            sb.append(hbox(tui.Button("󰄨 wochenbild jetzt testweise", test_recap),
                           tui.Button("󰄨 rückblicke ansehen", lambda: self._fr_goto(("recaps", "-"))), spacing=8))
        sb.append(label("󰗹 incognito – andere sehen nicht, was du hörst (nur dass du incognito bist)", "dim", wrap=True))
        state = label("", "dim", wrap=True)

        def paint_inc():
            u = f.inc_until
            state.set_label("aus." if not u else ("an, bis du es ausschaltest." if u == 1
                                                  else f"an bis {time.strftime('%H:%M', time.localtime(u))}."))
        inc = hbox(spacing=6)
        for txt, mins in (("15 min", 15), ("30 min", 30), ("bis ich ausschalte", 0)):
            inc.append(tui.Button(txt, lambda m=mins: (f.set_incognito(m), paint_inc(), self.fill_friends())))
        inc.append(tui.Button("aus", lambda: (f.set_incognito(None), paint_inc(), self.fill_friends())))
        paint_inc()
        sb.append(inc)
        sb.append(state)
        sb.append(self._acct_panel())
        return sb

    # ---------- Konto bei musicalist-server ----------
    def _acct_panel(self):
        ac = getattr(self.p, "account", None)
        box = vbox(spacing=6)
        box.set_margin_top(14)
        if ac is None:
            return box
        self._acct_box = box
        if not getattr(self, "_acct_hooked", False):
            self._acct_hooked = True
            ac.listeners.append(lambda: GLib.idle_add(lambda: (self._acct_fill() if self._acct_box.get_mapped() else None, False)[1]))
        self._acct_form = getattr(self, "_acct_form", None)
        self._acct_fill()
        return box

    def _acct_fill(self):
        box, ac = getattr(self, "_acct_box", None), self.p.account
        if box is None:
            return
        tui.clear(box)
        box.append(label("󰀄 konto & server", "accent"))
        info = label("", "dim", wrap=True)

        def say(msg, err=False):
            info.set_label(msg)
            (info.add_css_class if err else info.remove_css_class)("err")

        def run(fn, ok_msg=None, *args):
            def done(res):
                if isinstance(res, Exception):
                    say(str(res), True)
                else:
                    say(res if isinstance(res, str) and res else (ok_msg or ""))
                self._acct_fill()
            say("einen moment …")
            tui.background(fn, *args, done=done)

        if ac.on:
            box.append(label(f"● anmeldename: {ac.name}", "accent"))
            box.append(label("gesichert und zwischen deinen geräten abgeglichen werden: freunde, einstellungen, hörprotokoll, chats. "
                             "das passwort steht nie auf diesem rechner – nur eine sitzung.", "dim", wrap=True))
            if ac.busy:
                box.append(label("gleicht ab …", "dim"))
            elif ac.last_result:
                box.append(label("letzter abgleich: " + ac.last_result, "dim", wrap=True))
            box.append(hbox(tui.Button("󰑐 jetzt abgleichen", lambda: run(lambda: (ac.sync(force=True) or {}).get("error") or "abgleich fertig")),
                            tui.Button("abmelden", lambda: run(lambda: (ac.logout(), "abgemeldet – das konto bleibt auf dem server")[1])), spacing=8))
            box.append(label("nachrichten an freunde und marmelade laufen über den server – geht er einmal nicht, nimmt musicalist automatisch ntfy.sh.",
                             "dim", wrap=True))
            if getattr(self, "_acct_form", None) == "name":
                nn, pw = tui.Entry("neuer anmeldename (3–20 zeichen: a–z, 0–9, . _ -)", text=ac.name), tui.Entry("passwort zur bestätigung", password=True)
                box.append(nn)
                box.append(pw)
                box.append(hbox(tui.Button("umbenennen", lambda: run(lambda: (ac.rename(nn.get_text(), pw.get_text()), setattr(self, "_acct_form", None),
                                                                              f"anmeldename: {ac.name} – freund·innen sehen den neuen namen")[2])),
                                tui.Button("abbrechen", lambda: (setattr(self, "_acct_form", None), self._acct_fill())), spacing=8))
            elif getattr(self, "_acct_form", None) == "pw":
                old, new = tui.Entry("altes passwort", password=True), tui.Entry("neues passwort (mind. 10 zeichen)", password=True)
                box.append(old)
                box.append(new)
                box.append(hbox(tui.Button("ändern", lambda: run(lambda: (ac.change_password(old.get_text(), new.get_text()),
                                                                          "passwort geändert – die anderen geräte sind abgemeldet")[1])),
                                tui.Button("abbrechen", lambda: (setattr(self, "_acct_form", None), self._acct_fill())), spacing=8))
            elif getattr(self, "_acct_form", None) == "del":
                pw = tui.Entry("passwort zur bestätigung", password=True)
                box.append(label("das löscht das konto und alle gesicherten daten auf dem server (hier bleibt alles).", "err", wrap=True))
                box.append(pw)
                box.append(hbox(tui.Button("endgültig löschen", lambda: run(lambda: (ac.delete_from_server(pw.get_text()), "konto gelöscht")[1]), danger=True),
                                tui.Button("abbrechen", lambda: (setattr(self, "_acct_form", None), self._acct_fill())), spacing=8))
            else:
                box.append(hbox(tui.Button("✎ anmeldename ändern", lambda: (setattr(self, "_acct_form", "name"), self._acct_fill())),
                                tui.Button("passwort ändern", lambda: (setattr(self, "_acct_form", "pw"), self._acct_fill())),
                                tui.Button("konto löschen …", lambda: (setattr(self, "_acct_form", "del"), self._acct_fill()), danger=True), spacing=8))
        else:
            box.append(label("kein konto. mit einem konto bleiben freunde, chats und hörprotokoll beim gerätewechsel erhalten und "
                             "sind auf pc und handy gleich.", "dim", wrap=True))
            nm, pw = tui.Entry("nutzername"), tui.Entry("passwort (mind. 10 zeichen)", password=True)
            inv = tui.Entry("einladungscode (nur falls der server einen verlangt)")
            box.append(nm)
            box.append(pw)
            box.append(inv)
            box.append(hbox(tui.Button("neu anlegen", lambda: run(lambda: (ac.create(nm.get_text(), pw.get_text(), inv.get_text()), "konto angelegt")[1])),
                            tui.Button("ich habe schon eins – anmelden", lambda: run(lambda: ac.login(nm.get_text(), pw.get_text()))), spacing=8))
        import jam as jm
        box.append(label("anzeigename dieses geräts", "dim"))
        dn = tui.Entry(jm.host_name(), text=engine.setting("device_name") or "")
        box.append(hbox(dn, tui.Button("speichern", lambda: (engine.set_setting("device_name", dn.get_text().strip().lower()[:30]),
                                                             say(f"anzeigename: {jm.host_name()}"))), spacing=8))
        box.append(label("nur für deine eigenen geräte, z. b. „flo laptop“ – steht in der marmelade und in der geräteliste. leer = automatisch.", "dim", wrap=True))
        srv = tui.Entry("server-adresse", text=ac.st.get("server") or "")
        srv.set_placeholder_text("server-adresse (leer = standard)")
        box.append(label("server", "dim"))
        box.append(hbox(srv, tui.Button("speichern", lambda: (ac.set_server(srv.get_text()), say("gespeichert"))), spacing=8))
        box.append(info)

    def _top_list(self):
        """Wochen-Topliste aus den geteilten Hörprofilen (ich + Freunde): alle Rubriken mit Platz 1, eine Rubrik anklicken = alle Teilnehmenden."""
        f = self.fr
        cat = getattr(self, "_fr_cat", "") or "h"
        menu = getattr(self, "_fr_menu", False)
        panel = vbox(spacing=3)
        mini = bool(engine.setting("top_min"))
        tgl = tui.Button("󰅀 ausklappen" if mini else "󰅃 einklappen", lambda: (engine.set_setting("top_min", not mini), self.fill_friends()))
        panel.append(hbox(label("󰔷 top-liste · diese woche", "accent", hexpand=True), tgl, spacing=8))
        entries = []
        mine = f._payload().get("pf") if f.share else None
        entries.append((f.name + " (ich)", mine, True))
        import analyse
        week = analyse.bounds("w", 0)[0] * 1000      # Wochenbeginn (Mo 4 Uhr, wie bei meiner eigenen Rechnung)
        for x in f.friends:
            # Profil-Stand ist ein Schnappschuss vom letzten Senden: älter als diese Woche = noch nichts gehört → nicht die Stunden der Vorwoche zeigen
            fresh = (x.get("at") or 0) >= week
            entries.append((x["name"], (x.get("prof") or {}).get("pf") if fresh else None, False))
        if mini:                          # eingeklappt: eine Zeile, anklicken klappt auf
            b = Gtk.Button(hexpand=True)
            b.add_css_class("rowhead")
            b.set_child(label(top_summary([[(n, me) for n, _t, _z, me in top_rows(entries, k)] for k, *_ in RUBRIKEN],
                                          [nm for _k, nm, *_ in RUBRIKEN]), ellipsize=True, xalign=0))
            b.connect("clicked", lambda *_: (engine.set_setting("top_min", False), self.fill_friends()))
            panel.append(b)
            return panel
        # alle Rubriken untereinander, je nur Platz 1; anklicken klappt die ganze Rangliste dieser Rubrik auf
        if not any(top_rows(entries, k) for k, *_ in RUBRIKEN):
            panel.append(label("noch keine Angaben – Freunde müssen teilen (umfang normal/mehr für alles außer hörzeit; vielfalt, entdecker, serie nur bei „mehr“).", "dim", wrap=True))
        for key, name, _fn, _d in RUBRIKEN:
            rows = top_rows(entries, key)
            is_open = menu and key == cat
            b = Gtk.Button(hexpand=True)
            b.add_css_class("rowhead")
            if is_open:
                b.add_css_class("on")
            if rows:
                n, t, _z, me = rows[0]
                right = hbox(label(f"󰆥 {n}{self._crown_tag(n, me)} · {t}", *(("accent",) if me else ())), label("󰅃" if is_open else "󰅀", "dim"), spacing=8)
            else:
                right = label("–", "dim")
                b.set_sensitive(False)
            ic = label(ICONS.get(key, ""), "accent")
            ic.set_width_chars(2)
            b.set_child(hbox(ic, label(name, "dim", hexpand=True, xalign=0), right, spacing=10))
            b.connect("clicked", lambda *_, k=key, o=is_open: (setattr(self, "_fr_cat", k), setattr(self, "_fr_menu", not o), self.fill_friends()))
            panel.append(b)
            if is_open:
                for i, (n, t, z, me) in enumerate(rows, 1):
                    cls = ("accent",) if me else ()
                    line = hbox(label(f"{i}.", "accent" if me else "dim"), label(n + self._crown_tag(n, me), *cls, hexpand=True, ellipsize=True),
                                label(t, *cls), spacing=8)
                    line.set_margin_start(16)
                    panel.append(line)
                    if z:
                        panel.append(label("        " + z, "dim", wrap=True))
        absent = [n for n, pf, _m in entries if not pf]
        if absent:
            panel.append(label("ohne Angabe: " + ", ".join(absent), "dim", wrap=True))
        return panel

    def _friend_card(self, x, me=False):
        f = self.fr
        pr = x.get("prof") or {}
        card = vbox(spacing=3)
        live = f.live(x)
        card.append(label(("● " if live else "") + x["name"] + (self._crown_tag(x["name"], me) if True else ""), "accent"))
        now = pr.get("now")
        if now and (live or x.get("at")):
            card.append(label("spielt gerade" if live else f"zuletzt gespielt · {ago(x.get('at'))}", "accent" if live else "dim"))
            t = fr.to_track(now, x["name"])
            card.append(track_row(t, lambda t=t, n=x["name"]: self.p.play_tracks([t]),
                                  [("+", "An Warteschlange anhängen", lambda t=t: self.p.add(t)),
                                   ("»", "Als nächstes spielen", lambda t=t: self.p.add(t, next_=True))], menus=self.songs))
        else:
            card.append(label("hörst gerade nichts" if me else
                              x.get("error") or "noch nichts gesehen – hat er das teilen an?" if not x.get("at")
                              else f"hört gerade nichts · {ago(x.get('at'))}", "dim"))

        def section(title, items):
            if not items:
                return
            card.append(label(title, "dim"))
            for r in items:
                if self._album_row(r) is not None:
                    card.append(self._album_row(r))
            tracks = [fr.to_track(r, x["name"]) for r in items if not fr.is_album(r)]
            for i, t in enumerate(tracks):
                card.append(track_row(t, lambda i=i, tr=tracks: self.p.play_tracks(tr, start=i),
                                      [("+", "An Warteschlange anhängen", lambda t=t: self.p.add(t)),
                                       ("»", "Als nächstes spielen", lambda t=t: self.p.add(t, next_=True))], menus=self.songs))
        section("empfiehlt", pr.get("recs"))
        rec = pr.get("recent") or []
        if rec:
            section(f"zuletzt gehört · {len(rec)}", rec)
        if pr.get("pf"):
            card.append(self._profile_graphic(pr["pf"]))
        if x.get("error") and x.get("at"):
            card.append(label(f"offline: {x['error']}", "dim"))
        if not me:
            # Entfernen nur hier im Profil (nicht mehr in der Freundesliste), mit Rückfrage
            rm = tui.Button("󰆴 als freund entfernen", None, danger=True)
            st = {"armed": False, "id": 0}

            def rm_click(*_, s=x["secret"], n=x.get("name") or "freund"):
                if st["armed"]:
                    if st["id"]:
                        GLib.source_remove(st["id"])
                    f.remove(s)
                    self.say(f"{n} ist kein freund mehr")
                    self._fr_goto(None)
                    return
                st["armed"] = True
                rm.set_label(f"wirklich {n} entfernen? nochmal klicken")

                def disarm():
                    st["armed"], st["id"] = False, 0
                    rm.set_label("󰆴 als freund entfernen")
                    return False
                st["id"] = GLib.timeout_add(4000, disarm)
            rm.connect("clicked", rm_click)
            card.append(hbox(rm, spacing=8))

        return card
