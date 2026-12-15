# musicalist – Bibliothek: Konto, Playlists, Künstler, Detailseiten, Rückblick, lokale Musik (Teil von MusicWindow, siehe ui.py). Methoden greifen auf self (das Hauptfenster) zu.
import os
import time, random

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Graphene, Gtk, Pango, PangoCairo

import tui
from tui import label, hbox, vbox, esc
import engine
import searchrank
from engine import fmt
from rows import track_row, coll_row, artist_link


class LibraryMixin:

    # ---------- Bibliothek ----------
    def build_lib(self):
        self.lib_stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT, transition_duration=120)
        home = vbox(spacing=8)
        self.lib_home_box = home
        home.set_margin_top(6)
        self.login_panel = tui.Panel("󰀄 konto  ›  mein profil")
        self.login_body = vbox(spacing=8)
        self.login_body.add_css_class("loginbox")
        self.login_panel.body.append(self.login_body)
        home.append(self.login_panel)
        if hasattr(self, "open_profile"):          # Kasten anklicken → mein Profil (Knöpfe darin behalten ihren Klick)
            self.login_panel.set_cursor_from_name("pointer")
            self.login_panel.set_tooltip_text("mein profil öffnen")
            gc = Gtk.GestureClick()
            gc.connect("released", lambda *_: self.open_profile() if self.fr is not None else None)
            self.login_panel.add_controller(gc)
            if self.fr is not None:
                self.login_panel.body.append(coll_row("󰀄", "mein profil und konto", "öffnen ›", self.open_profile))
        self.coll_panel = tui.Panel("sammlung")
        self.coll = vbox(spacing=0)
        self.coll_panel.body.append(self.coll)
        home.append(self.coll_panel)
        self.local_panel = tui.Panel("󰉋 lokale musik")
        self.local_box = vbox(spacing=0)
        self.local_panel.body.append(self.local_box)
        self.local_panel.set_visible(False)
        home.append(self.local_panel)
        self.stat_panel = tui.Panel("󰄨 hörverhalten")
        self.stat_panel.body.append(coll_row("󰄨", "hörverhalten und rückblick – woche, monat, jahr", "öffnen ›",
                                             lambda: self.show_tab("stats")))
        home.append(self.stat_panel)
        self.ll_panel = tui.Panel("󰋑 lieblingssongs")
        self.ll_box = vbox(spacing=0)
        self.ll_panel.body.append(self.ll_box)
        home.insert_child_after(self.ll_panel, self.login_panel)
        self.update_local_likes()
        # Alben, Playlists und Künstler „liken“ (Herz auf ihrer Seite): erscheinen hier – auch ohne Anmeldung
        self.sam_panel = tui.Panel("󰋕 gemerkt")
        self.sam_box = vbox(spacing=0)
        self.sam_panel.body.append(self.sam_box)
        home.insert_child_after(self.sam_panel, self.ll_panel)
        self.update_sammlung()
        # gemeinsame Playlists: wer den Code hat, kann Titel dazulegen (Freund·innen)
        self.shl_panel = tui.Panel("󰡉 gemeinsame playlists")
        self.shl_box = vbox(spacing=0)
        self.shl_panel.body.append(self.shl_box)
        home.insert_child_after(self.shl_panel, self.sam_panel)
        self.update_shared()
        self.lib_stack.add_named(home, "home")

        detail = vbox(spacing=8)
        detail.set_margin_top(6)
        self.detail_panel = tui.Panel("")
        self.detail_box = vbox(spacing=0)
        self.detail_panel.body.append(hbox(
            self._sh(tui.Button("‹ zurück", self.lib_home), "‹ zurück", "‹"),
            label("", hexpand=True),
            self._sh(tui.Button("󰐊 abspielen", lambda: self.p.play_tracks(self.detail_tracks)), "󰐊 abspielen", "󰐊"),
            self._sh(tui.Button("󰒝 zufällig", self.detail_shuffle),
                       "󰒝 zufällig", "󰒝"),
            self._sh(tui.Button("+ alle anhängen", lambda: [self.p.add(t) for t in self.detail_tracks]),
                       "+ alle anhängen", "+ alle"), spacing=8))
        self.detail_tools = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=8, row_spacing=6,
                                        max_children_per_line=8, homogeneous=False, halign=Gtk.Align.START)
        self.detail_tools.add_css_class("opts")
        self.detail_tools.set_margin_top(6)
        self.detail_tools.set_margin_bottom(6)
        self.detail_panel.body.append(self.detail_tools)
        self.detail_panel.body.append(self.detail_box)
        detail.append(self.detail_panel)
        self.lib_stack.add_named(detail, "detail")
        self.add_page("lib", self.lib_stack)

    def update_sammlung(self):
        tui.clear(self.sam_box)
        for kind, name, glyph in (("album", "alben", "󰀥"), ("playlist", "playlists", "󰲸"), ("artist", "künstler·innen", "󰠃")):
            n = len(engine.sammlung(kind))
            self.sam_box.append(coll_row(glyph, name, str(n) if n else "", lambda k=kind: self.open_detail("m_" + k, "")))

    def heart_tool(self, kind, ident, title, sub=""):
        """Herz für Album/Playlist/Künstler·in: merken = erscheint in „gemerkt“ (immer lokal; angemeldet auch bei YouTube Music)."""
        b = tui.Button("", None)
        state = {"on": engine.sammlung_has(kind, ident)}

        def paint():
            b.set_label("󰋑 gemerkt" if state["on"] else "󰋕 merken")
            (b.add_css_class if state["on"] else b.remove_css_class)("on")
        paint()

        def toggle(*_):
            state["on"] = not state["on"]
            engine.sammlung_set(kind, ident, title, sub, state["on"])
            paint()
            self.update_sammlung()
            self.say(f"„{title}“ ist jetzt in deiner bibliothek (gemerkt)" if state["on"] else f"„{title}“ aus der bibliothek genommen")
            if self.account is not None:
                want = state["on"]
                tui.background(self.p.music.collection_sync, kind, ident, want,
                               done=lambda r: self.say(f"bei youtube music nicht gespeichert: {engine.explain(r)}", error=True) if isinstance(r, Exception) else None)
        b.connect("clicked", toggle)
        return b

    def update_local_likes(self):
        """Ohne Anmeldung: Herzen nur lokal – als eigene Zeile in der Bibliothek."""
        tui.clear(self.ll_box)
        n = len(engine.local_likes())
        show = self.account is None
        self.ll_panel.set_visible(show)
        if show:
            self.ll_box.append(coll_row("󰋑", "lieblingssongs (nur hier)", str(n) if n else "herz drücken zum merken",
                                        lambda: self.open_detail("locallikes", "")))

    def refresh_account(self):
        authed = os.path.exists(engine.BROWSER_JSON)
        self.p.music.reset()
        if not authed:
            self.account = None
            self.fill_login()
            self.update_local_likes()
            return
        self.acct_lbl.set_label("󰀄 …")
        tui.background(engine.account_name, done=self.account_done)

    def account_done(self, res):
        if isinstance(res, Exception):
            self.account = None
            if not self.login_expired and time.time() - getattr(self, "_relogin_tried", 0) > 600:
                # abgelaufen: leise im Browser-Profil nachsehen – ist man dort noch angemeldet, geht es von allein weiter
                self._relogin_tried = time.time()
                self.login_expired = True
                tui.background(engine._login_once, done=lambda r: self.account_done(r))
                return
            self.login_expired = True
            self.say("anmeldung abgelaufen – einstellungen (,) → anmeldung neu einlesen, "
                     "vorher in zen/firefox bei music.youtube.com einloggen", error=True, seconds=20)
        else:
            self.account = res
            self.login_expired = False
            self._relogin_tried = 0
        self.fill_login()
        self.update_local_likes()
        if self.account:
            if engine.local_likes():
                tui.background(engine.push_local_likes, self.p.music,
                               done=lambda n: isinstance(n, int) and n and self.say(f"{n} lokale herzen zu youtube music übernommen"))
            self.load_library()

    def auto_relogin(self):
        """Alle 30 min: hat der Browser neuere YouTube-Cookies, still übernehmen (keine Meldung, kein Browserfenster)."""
        if os.path.exists(engine.BROWSER_JSON) or self.login_expired:
            def work():
                if not (self.login_expired or engine.browser_login_newer()):
                    return None
                return engine._login_once()

            def done(r):
                if r is not None and not isinstance(r, Exception):
                    self.p.music.reset()
                    self.p.resolver.reset()
                    self.account_done(r)
            tui.background(work, done=done)
        return True

    def fill_login(self):
        self.fill_settings_account()
        tui.clear(self.login_body)
        if self.account:
            # Kontoname wird bewusst nirgends angezeigt – nur der Status
            self.acct_lbl.set_label("󰀄 ●")
            self.acct_lbl.set_tooltip_text("Angemeldet")
            self.login_body.append(hbox(label("● angemeldet", "accent", hexpand=True),
                                        tui.Button("neu einlesen", self.login),
                                        tui.Button("abmelden", self.do_logout, danger=True), spacing=8))
        elif self.login_expired:
            self.acct_lbl.set_label("󰀄 !")
            self.acct_lbl.set_tooltip_text("Anmeldung abgelaufen – Einstellungen → Anmeldung neu einlesen")
            self.login_body.append(label("⚠ die anmeldung ist abgelaufen. in zen/firefox bei music.youtube.com "
                                         "einloggen, dann hier neu einlesen.", "err", wrap=True))
            self.login_body.append(hbox(tui.Button("󰑐 anmeldung neu einlesen", self.login), spacing=8))
            tui.clear(self.coll)
            self.coll_panel.set_visible(False)
        else:
            self.acct_lbl.set_label("󰀄 ○")
            self.acct_lbl.set_tooltip_text("Nicht angemeldet")
            self.login_body.append(label(
                "melde dich in zen oder firefox bei music.youtube.com an und klicke dann hier. der player übernimmt die "
                "anmeldung aus dem browser – dein passwort sieht er nie. ohne anmeldung gehen suche und abspielen trotzdem.",
                "dim", wrap=True))
            self.login_body.append(hbox(tui.Button("󰈹 mit zen/firefox anmelden", self.login), spacing=8))
            tui.clear(self.coll)
            self.coll_panel.set_visible(False)

    def login(self):
        self.say("lese anmeldung aus dem browser … (falls nötig öffnet sich der browser zum einloggen)", seconds=240)

        def done(res):
            if isinstance(res, Exception):
                self.say(str(res), error=True, seconds=15)
                return
            self.say("angemeldet")
            self.p.music.reset()
            self.p.resolver.reset()
            self.account_done(res)
        tui.background(lambda: engine.login_from_browser(
            progress=lambda t: GLib.idle_add(lambda: self.say(t, seconds=240) and False)), done=done)

    def do_logout(self):
        engine.logout()
        self.login_expired = False
        self.p.music.reset()
        self.p.resolver.reset()
        self.account = None
        self.fill_login()
        self.say("abgemeldet")

    def load_library(self):
        self.coll_panel.set_visible(True)
        tui.clear(self.coll)
        self.coll.append(coll_row("󰋑", "lieblingssongs", "", lambda: self.open_detail("playlist", "LM")))
        self.coll.append(coll_row("󰋚", "verlauf", "", lambda: self.open_detail("history", "")))
        self.coll.append(coll_row("󰠃", "abonnierte künstler", "", lambda: self.open_detail("subs", "")))
        self.coll.append(coll_row("󰎈", "neu von deinen künstlern", "", lambda: self.open_detail("new", "")))
        self.coll.append(coll_row("󰦖", "podcasts", "", lambda: self.open_detail("podlib", "")))
        # Playlists durchsuchen: blendet nicht passende Playlist-Zeilen aus
        pl_q = tui.Entry("󰍉 playlists suchen", activate=lambda: None)
        pl_q.set_margin_top(6)

        def pl_filter(*_):
            q = pl_q.get_text().strip()
            row = self.coll.get_first_child()
            while row is not None:
                if getattr(row, "_pl_row", False):
                    row.set_visible(not q or searchrank.name_match(q, row._pl_title) >= 0.45)
                row = row.get_next_sibling()
        pl_q.connect("changed", pl_filter)
        self.coll.append(pl_q)
        new_pl = tui.Button("󰐒 neue playlist", lambda: self.new_playlist_popover(new_pl),
                            tooltip="Leere Playlist in YouTube Music anlegen")
        new_pl.set_halign(Gtk.Align.START)
        new_pl.set_margin_top(6)
        self.coll_newpl = new_pl

        shown = {"res": None}

        def render(res):
            # Playlists erst zeigen, wenn sich etwas geändert hat (der Cache kam schon vorher)
            if shown["res"] == res:
                return
            shown["res"] = res
            while True:                       # alte Playlist-Zeilen (nach den festen Einträgen) wegräumen
                last = self.coll.get_last_child()
                if last is None or getattr(last, "_pl_row", False) is False and last is not self.coll_newpl:
                    break
                self.coll.remove(last)
            self.editable_ids = {pl["id"] for pl in res if pl["id"] not in ("LM", "SE")}
            self.lib_playlists = res
            for pl in res:
                if pl["id"] == "LM":
                    continue
                row = coll_row("󰲸", pl["title"], str(pl["count"] or ""), lambda i=pl["id"]: self.open_detail("playlist", i))
                row._pl_row = True
                row._pl_title = pl["title"]
                self.coll.append(row)
            self.coll.append(self.coll_newpl)
            pl_filter()

        # zuletzt bekannte Liste sofort (vorher kam sie erst nach dem Netz-Abruf), danach im Hintergrund erneuern
        cached = self.p.music.library_cached()
        if cached:
            render(cached)

        def done(res):
            if isinstance(res, Exception):
                self.say(f"bibliothek: {engine.explain(res)}", error=True)
                return
            render(res)
        tui.background(self.p.music.library, done=done)

    def new_playlist_popover(self, anchor):
        pop = self.songs._popover(anchor)
        box = vbox(spacing=4)
        pop.set_child(box)
        box.append(label("󰐒  neue playlist", "kp-head"))
        entry = tui.Entry("name …")
        box.append(entry)

        def create():
            name = entry.get_text().strip()
            if not name:
                return
            pop.popdown()
            self.say(f"lege „{name}“ an …")

            def done(res):
                if isinstance(res, Exception):
                    self.say(f"playlist anlegen: {engine.explain(res)}", error=True)
                    return
                self.say(f"playlist „{name}“ angelegt")
                self.load_library()
            tui.background(self.p.music.create_playlist, name, [], done=done)
        entry.connect("activate", lambda *_: create())
        pop.popup()
        entry.grab_focus()

    def open_artist(self, t):
        """Künstlerseite zum Titel t – ohne gespeicherte ID per Suche nach dem Namen."""
        if not t:
            return
        if t.get("podcastId"):            # Podcast-Folge: der „Künstler“ ist der Podcast (Kanal-Seiten gibt es nicht)
            self.open_detail("podcast", t["podcastId"])
            return
        if t.get("artistId"):
            self.open_detail("artist", t["artistId"])
            return
        self.say(f"suche künstler {t['artist']} …")

        def done(res):
            if isinstance(res, Exception) or not res:
                self.say(f"künstler nicht gefunden: {t['artist']}", error=True)
                return
            t["artistId"] = res
            self.open_detail("artist", res)
        tui.background(self.p.music.artist_id, t["artist"], t.get("videoId"), done=done)

    def fill_artist(self, ident, d):
        """Künstlerseite: Top-Titel, dann Alben, Singles, ähnliche Künstler."""
        self.detail_names[("artist", ident)] = d["name"]
        tracks = d["tracks"]
        self.detail_tracks = tracks
        sub = f" · {d['subscribers']} abonnenten" if d["subscribers"] else ""
        self.detail_panel.set_title(f"󰠃 {esc(d['name'])} <span alpha='60%'>künstler{esc(sub)}</span>", markup=True)
        box = self.detail_box
        btns = hbox(spacing=8)
        if d.get("all_songs"):
            btns.append(tui.Button("󰒝 zufällig", lambda: self.play_artist(ident, shuffle=True)))
        if d.get("radio"):
            btns.append(tui.Button("󰐹 radio", lambda: (setattr(self.p, "ctx_once", ("radio", d["name"])),
                                                       self.play_playlist_id(d["radio"], "radio")),
                                   tooltip="Mix aus diesem Künstler und ähnlicher Musik"))
        if d.get("all_songs"):
            btns.append(tui.Button("󰝚 alle titel · aufrufe und jahre ›", lambda: self.open_detail("artist_songs", ident)))
        if d.get("channelId") and self.account is not None:
            sub = tui.Button("", None)
            state = {"on": d.get("subscribed")}

            def paint():
                sub.set_label("󰄬 abonniert" if state["on"] else "󰐕 abonnieren")
                (sub.add_css_class if state["on"] else sub.remove_css_class)("on")
            paint()

            def toggle(*_):
                want = not state["on"]
                sub.set_sensitive(False)

                def done(res):
                    sub.set_sensitive(True)
                    if isinstance(res, Exception):
                        self.say(f"abonnieren: {engine.explain(res)}", error=True)
                        return
                    state["on"] = want
                    paint()
                    self.say(("abonniert: " if want else "abo beendet: ") + d["name"])
                tui.background(self.p.music.subscribe, d["channelId"], want, done=done)
            sub.connect("clicked", toggle)
            btns.append(sub)
        if self.account is None or not d.get("channelId"):
            btns.append(self.heart_tool("artist", ident, d["name"], ""))
        box.append(btns)

        def head(txt):
            h = label(txt, "accent", xalign=0)
            h.set_margin_top(10)
            box.append(h)
        if tracks and d.get("all_songs"):
            top = tui.Button("top-titel ›", lambda: self.open_detail("artist_songs", ident), tooltip="alle titel")
            top.set_halign(Gtk.Align.START)
            top.set_margin_top(10)
            box.append(top)
        elif tracks:
            head("top-titel")
        for i, t in enumerate(tracks):
            play = (lambda i=i, t=t: self.play_artist(ident, t["videoId"])) if d.get("all_songs") else \
                (lambda i=i: self.p.play_tracks(tracks, start=i))
            row = track_row(t, play,
                            [("+", "An Warteschlange anhängen", lambda t=t: self.p.add(t)),
                             ("»", "Als nächstes spielen", lambda t=t: self.p.add(t, next_=True))],
                            menus=self.songs, known=t.get("plays") or "")
            row.mark.set_label(str(i + 1))
            box.append(row)
        for key, title, glyph, kind in (("albums", "alben", "󰀥", "album"), ("singles", "singles & eps", "󰀥", "album"),
                                        ("related", "ähnliche künstler", "󰠃", "artist")):
            if d.get(key):
                head(title)
                for c in d[key]:
                    box.append(coll_row(glyph, c["title"], c["sub"], lambda k=kind, i=c["id"]: self.open_detail(k, i)))

    def play_artist(self, cid, vid=None, shuffle=False):
        """Alle Titel der Künstler:in als Warteschlange, ab vid – nichts Fremdes dahinter."""
        def done(res):
            if isinstance(res, Exception) or not res[1]:
                self.say("künstler-titel ließen sich nicht laden", error=True)
                return
            name, tracks = res
            start = next((i for i, t in enumerate(tracks) if t["videoId"] == vid), 0)
            self.p.play_tracks([dict(t) for t in tracks], start=start, shuffle=shuffle, src=("künstler", name))
        tui.background(self.p.music.artist_all, cid, done=done)

    artist_sort = "plays"

    def fill_artist_songs(self, ident, name, tracks):
        """Alle Titel: nach Aufrufen oder chronologisch (Jahres-Überschriften)."""
        self.detail_names[("artist_songs", ident)] = name
        self.detail_tracks = tracks
        self.detail_panel.set_title(f"󰠃 {esc(name)} <span alpha='60%'>alle titel · {len(tracks)}</span>", markup=True)
        box = self.detail_box
        tui.clear(box)
        chrono = self.artist_sort == "year"
        btns = hbox(spacing=8)
        for key, text in (("plays", "󰈸 aufrufe"), ("year", "󰃭 chronologisch")):
            def pick(key=key):
                self.artist_sort = key
                self.fill_artist_songs(ident, name, tracks)
            b = tui.Button(text, pick)
            if self.artist_sort == key:
                b.add_css_class("on")
            btns.append(b)
        shown = sorted(tracks, key=lambda t: -int(t.get("year") or 0)) if chrono else tracks
        btns.append(tui.Button("󰐊 abspielen", lambda: self.p.play_tracks([dict(t) for t in shown], src=("künstler", name))))
        btns.append(tui.Button("󰒝 zufällig", lambda: self.p.play_tracks([dict(t) for t in shown], shuffle=True,
                                                                       src=("künstler", name))))
        box.append(btns)
        year = None
        for i, t in enumerate(shown):
            if chrono and t.get("year") != year:
                year = t.get("year")
                h = label(year or "ohne jahr", "accent", xalign=0)
                h.set_margin_top(10)
                box.append(h)
            row = track_row(t, lambda i=i: self.p.play_tracks([dict(x) for x in shown], start=i, src=("künstler", name)),
                            [("+", "An Warteschlange anhängen", lambda t=t: self.p.add(t)),
                             ("»", "Als nächstes spielen", lambda t=t: self.p.add(t, next_=True))],
                            menus=self.songs, known=t.get("plays") or "")
            row.mark.set_label(str(i + 1))
            box.append(row)

    def play_playlist_id(self, pid, name):
        def done(res):
            if isinstance(res, Exception) or not res[1]:
                self.say(f"{name}: nichts gefunden", error=True)
                return
            self.p.play_tracks(res[1], start=0)
        tui.background(self.p.music.watch_list, pid, done=done)

    COLL_KINDS = {"m_album": ("󰀥 gemerkte alben", "album", "󰀥"), "m_playlist": ("󰲸 gemerkte playlists", "playlist", "󰲸"),
                  "m_artist": ("󰠃 gemerkte künstler·innen", "artist", "󰠃"),
                  "subs": ("󰠃 abonnierte künstler", "artist", "󰠃"),
                  "podlib": ("󰦖 podcasts", "podcast", "󰦖"),
                  "new": ("󰎈 neu von deinen künstlern", "album", "󰀥")}
    DETAIL_NAMES = {"album": "album", "artist": "künstler", "artist_songs": "alle titel", "history": "verlauf", "podcast": "podcast",
                    "subs": "abos", "podlib": "podcasts", "new": "neu", "local": "lokal", "stats": "rückblick"}
    LOCAL_SHOWN, LOCAL_QUEUE = 150, 300

    def _merged(self, kind):
        """Gemerkte (lokal) plus – angemeldet – die der YouTube-Music-Bibliothek, ohne Doppelte."""
        mine = [{"id": x["id"], "title": x["title"], "sub": x.get("sub", "")} for x in engine.sammlung(kind)]
        if self.account is not None and kind == "album":
            try:
                mine += [a for a in self.p.music.library_albums() if a["id"] not in {m["id"] for m in mine}]
            except Exception:  # noqa: BLE001 – Netz weg: wenigstens die lokalen
                pass
        elif self.account is not None and kind == "artist":
            try:
                mine += [a for a in self.p.music.subscriptions() if a["id"] not in {m["id"] for m in mine}]
            except Exception:  # noqa: BLE001
                pass
        return mine

    def detail_shuffle(self):
        pool = self.detail_pool or self.detail_tracks
        if len(pool) > self.LOCAL_QUEUE:
            pool = random.sample(pool, self.LOCAL_QUEUE)
        self.p.play_tracks(pool, shuffle=True)

    def copy_text(self, text, msg="link kopiert"):
        Gdk.Display.get_default().get_clipboard().set_content(Gdk.ContentProvider.new_for_value(text))
        self.say(msg)

    @staticmethod
    def detail_url(kind, ident):
        base = "https://music.youtube.com/"
        if kind == "playlist":
            return f"{base}playlist?list={ident}"
        if kind == "podcast":
            return f"{base}playlist?list={ident[4:] if ident.startswith('MPSP') else ident}"
        if kind in ("artist", "artist_songs"):
            return f"{base}channel/{ident}"
        if kind == "album":
            return f"{base}browse/{ident}"
        return None

    def set_tools(self, *widgets):
        tui.clear(self.detail_tools)
        for w in widgets:
            self.detail_tools.append(w)
        self.detail_tools.set_visible(bool(widgets))

    def update_shared(self):
        import sharedlist
        box = self.shl_box
        tui.clear(box)
        for x in sharedlist.mine():
            box.append(coll_row("󰡉", x["name"], "code " + x["code"], lambda c=x["code"]: self.open_detail("shared", c)))
        name = tui.Entry("name für eine neue liste")
        code = tui.Entry("code einer freundin / eines freundes", width=14)

        def mk(*_):
            me = (self.fr.name if self.fr is not None else "") or "ich"
            tui.background(sharedlist.create, name.get_text() or "gemeinsame playlist", me,
                           done=lambda r: (self.say(str(r), error=True) if isinstance(r, Exception) else
                                           (self.copy_text(r), self.say(f"liste angelegt – code {r} kopiert, schick ihn deinen freund·innen"),
                                            self.update_shared())))

        def jn(*_):
            tui.background(sharedlist.join, code.get_text(),
                           done=lambda r: (self.say(str(r), error=True) if isinstance(r, Exception) else
                                           (self.say(f"„{r[1]}“ beigetreten"), self.update_shared())))
        name.connect("activate", mk)
        code.connect("activate", jn)
        box.append(hbox(name, tui.Button("󰐕 neu", mk), spacing=8))
        box.append(hbox(code, tui.Button("beitreten", jn), spacing=8))

    def open_detail(self, kind, ident):
        if kind == "stats":            # alter Rückblick (z. B. aus dem 2fz-Verlauf) → jetzt Tab „analyse“
            return self.show_tab("stats")
        self.detail_key = (kind, ident)
        self.show_tab("lib")
        self.lib_stack.set_visible_child_name("detail")
        self.nav_note()
        self.detail_panel.set_title("lädt …")
        tui.clear(self.detail_box)
        self.detail_pool = None
        self.detail_tracks = []
        url = self.detail_url(kind, ident)
        self.set_tools(*([tui.Button("󰆏 link", lambda: self.copy_text(url), tooltip="Link in die Zwischenablage")]
                         if url else []))
        if kind == "local":
            self.fill_local(ident)
            return
        fn = {"playlist": self.p.music.playlist, "album": self.p.music.album, "podcast": self.p.music.podcast,
              "artist": self.p.music.artist, "artist_songs": self.p.music.artist_all,
              "history": lambda _i: ("verlauf", self.p.music.history()),
              "subs": lambda _i: self.p.music.subscriptions(), "podlib": lambda _i: self.p.music.podcast_library(),
              "new": lambda _i: self.p.music.new_releases(),
              "m_album": lambda _i: self._merged("album"), "m_playlist": lambda _i: self._merged("playlist"),
              "m_artist": lambda _i: self._merged("artist"),
              "locallikes": lambda _i: ("lieblingssongs (nur hier)", engine.local_likes()),
              "shared": lambda i: (lambda r: ("󰡉 " + (r[0] or "gemeinsame playlist"), r[1]))(__import__("sharedlist").load(i))}[kind]

        def done(res):
            if self.detail_key != (kind, ident):     # inzwischen woanders hin
                return
            if isinstance(res, Exception):
                self.say(f"laden: {engine.explain(res)}", error=True)
                self.detail_panel.set_title("fehler")
                return
            if kind == "artist":
                self.fill_artist(ident, res)
                return
            if kind == "artist_songs":
                self.fill_artist_songs(ident, *res)
                return
            if kind in self.COLL_KINDS:
                title, opens, glyph = self.COLL_KINDS[kind]
                self.detail_names[(kind, ident)] = title.split(" ", 1)[1]
                self.detail_panel.set_title(f"{esc(title)} <span alpha='60%'>{len(res)}</span>", markup=True)
                for c in res:
                    self.detail_box.append(coll_row(glyph, c["title"], c["sub"],
                                                    lambda k=opens, i=c["id"]: self.open_detail(k, i)))
                if not res:
                    self.detail_box.append(label("nichts da" + ("" if kind != "new" else
                                                                " – erst künstler abonnieren (auf der künstlerseite)"),
                                                 "empty", xalign=0.5))
                return
            title, tracks = res
            self.detail_names[(kind, ident)] = title
            self.detail_tracks = tracks
            total = sum(t["duration"] or 0 for t in tracks)
            self.detail_panel.set_title(f"{esc(title)} <span alpha='60%'>{len(tracks)} · {fmt(total)}</span>",
                                        markup=True)
            editable = kind == "playlist" and ident in self.editable_ids
            tools = [tui.Button("󰆏 link", lambda: self.copy_text(url))] if url else []
            if editable:
                tools += [self.pl_tool("✎ umbenennen", lambda b: self.rename_playlist(b, ident, title)),
                          self.pl_tool("󰆴 löschen", lambda b: self.delete_playlist(b, ident, title), danger=True)]
            if kind in ("album", "playlist") and ident:
                tools.append(self.heart_tool(kind, ident, title, ""))
            if tracks and kind != "history":
                tools.append(self.offline_tool(tracks))
            if kind == "shared":
                import sharedlist
                tools += [tui.Button("󰆏 code", lambda: (self.copy_text(ident), self.say(f"code {ident} kopiert"))),
                          tui.Button("verlassen", lambda: (sharedlist.forget(ident), self.update_shared(), self.lib_home()), danger=True,
                                     tooltip="Liste hier ausblenden (die anderen behalten sie)")]
            self.set_tools(*tools)
            def make(i, t):
                acts = [("+", "An Warteschlange anhängen", lambda t=t: self.p.add(t)),
                        ("»", "Als nächstes spielen", lambda t=t: self.p.add(t, next_=True))]
                holder = []
                if kind == "shared":
                    import sharedlist
                    me = (self.fr.name if self.fr is not None else "") or "ich"
                    acts.append(("✕", f"Aus der gemeinsamen Playlist entfernen (hinzugefügt von {t.get('by') or '?'})",
                                 lambda t=t: tui.background(sharedlist.remove, ident, t["videoId"], me,
                                                            done=lambda _r: self.open_detail("shared", ident))))
                if editable and t.get("setVideoId"):
                    acts.append(("✕", "Aus der Playlist entfernen",
                                 lambda t=t, h=holder: self.remove_from_playlist(ident, t, h[0])))
                row = track_row(t, lambda i=i: self.p.play_tracks(tracks, start=i), acts, menus=self.songs)
                holder.append(row)
                row.mark.set_label(str(i + 1))
                return row
            self.rows_chunked(self.detail_box, tracks, make)
        tui.background(fn, ident, done=done)

    def offline_tool(self, tracks):
        """„󰇚 offline speichern“ für die ganze Liste; ist schon alles gemerkt, entfernt der Knopf sie wieder."""
        off = self.p.offline
        shown = tracks[:off.PIN_MAX]
        btn = tui.Button("", None)

        def paint():
            allp = all(off.is_pinned(t["videoId"]) for t in shown)
            btn.set_label("󰇚 offline entfernen" if allp else f"󰇚 offline speichern ({len(shown)})")
            btn.set_tooltip_text("Alle Titel dieser Liste behalten – auch ohne Internet" if not allp else
                                 "Die gemerkten Titel dieser Liste wieder freigeben")
        paint()

        def click(*_):
            if all(off.is_pinned(t["videoId"]) for t in shown):
                off.unpin([t["videoId"] for t in shown])
                self.say("offline: freigegeben")
            else:
                n = off.pin(shown)
                self.say(f"offline: {n} titel werden geladen …" if n else "offline: nichts Neues")
            paint()
            self.update_offline()
        btn.connect("clicked", click)
        return btn

    @staticmethod
    def pl_tool(text, fn, danger=False):
        b = tui.Button(text, None, danger=danger)
        b.connect("clicked", lambda *_: fn(b))
        return b

    def rename_playlist(self, anchor, pid, old):
        pop = self.songs._popover(anchor)
        box = vbox(spacing=4)
        pop.set_child(box)
        box.append(label("✎  umbenennen", "kp-head"))
        entry = tui.Entry("neuer name …")
        entry.set_text(old)
        box.append(entry)

        def go():
            name = entry.get_text().strip()
            if not name or name == old:
                pop.popdown()
                return
            pop.popdown()

            def done(res):
                if isinstance(res, Exception):
                    self.say(f"umbenennen: {engine.explain(res)}", error=True)
                    return
                self.say(f"umbenannt: {name}")
                self.detail_names[("playlist", pid)] = name
                if self.detail_key == ("playlist", pid):
                    self.open_detail("playlist", pid)
                self.load_library()
            tui.background(self.p.music.rename_playlist, pid, name, done=done)
        entry.connect("activate", lambda *_: go())
        pop.popup()
        entry.grab_focus()
        entry.select_region(0, -1)

    def delete_playlist(self, anchor, pid, title):
        pop = self.songs._popover(anchor)
        box = vbox(spacing=4)
        pop.set_child(box)
        box.append(label("󰆴  playlist löschen?", "kp-head"))
        t = label(f"„{title}“ wird bei youtube music gelöscht – das geht nicht rückgängig.", "kp-sub", wrap=True)
        t.set_max_width_chars(34)
        box.append(t)
        self.songs._item(box, pop, "󰆴", "ja, löschen", lambda: self._do_delete_playlist(pid, title), danger=True)
        self.songs._item(box, pop, "‹", "abbrechen", lambda: None)
        pop.popup()

    def _do_delete_playlist(self, pid, title):
        def done(res):
            if isinstance(res, Exception):
                self.say(f"löschen: {engine.explain(res)}", error=True)
                return
            self.say(f"„{title}“ gelöscht")
            if self.detail_key == ("playlist", pid):
                self.lib_home()
            self.load_library()
        tui.background(self.p.music.delete_playlist, pid, done=done)

    def remove_from_playlist(self, pid, t, row):
        def done(res):
            if isinstance(res, Exception):
                self.say(f"entfernen: {engine.explain(res)}", error=True)
                return
            self.say(f"entfernt: {t['title']}")
            if t in self.detail_tracks:
                self.detail_tracks.remove(t)
            if row.get_parent() is not None:
                row.get_parent().remove(row)
        tui.background(self.p.music.remove_from_playlist, pid, [t], done=done)

    # ---------- lokale Musik ----------
    def update_local_panel(self):
        on = engine.setting("local")
        self.local_panel.set_visible(bool(on))
        tui.clear(self.local_box)
        if not on:
            return
        lib = self.p.locallib
        n = len(lib.tracks)
        sub = f"{n} titel" if self.local_scanned else "…"
        self.local_box.append(coll_row("󰉋", os.path.basename((lib.root or "").rstrip("/")) or "musikordner", sub,
                                       lambda: self.open_detail("local", "")))

    def rescan_local(self, say_done=False):
        if not engine.setting("local"):
            self.update_local_panel()
            return

        def done(res):
            self.local_scanned = True
            if isinstance(res, Exception):
                self.say(f"lokale musik: {res}", error=True)
            elif say_done:
                self.say(f"lokale musik: {len(res)} titel in {self.p.locallib.root}")
            self.update_local_panel()
            if hasattr(self, "local_info"):
                self.update_local_info()
            if self.detail_key == ("local", "") and hasattr(self, "local_list"):
                self.render_local()
        self.p.scan_local(done)
        return False

    def fill_local(self, _ident):
        self.detail_names[("local", "")] = "lokal"
        self.local_entry = tui.Entry("filtern (titel, künstler, album) …")
        self.local_entry.connect("changed", lambda *_: self.render_local())
        self.local_list = vbox(spacing=0)
        self.detail_box.append(self.local_entry)
        self.detail_box.append(self.local_list)
        if not self.local_scanned:
            self.detail_panel.set_title("󰉋 lokale musik <span alpha='60%'>liest ein …</span>", markup=True)
            self.rescan_local()
        else:
            self.render_local()

    def render_local(self):
        lib = self.p.locallib
        q = self.local_entry.get_text()
        tr = lib.search(q)
        self.detail_pool = tr
        self.detail_tracks = tr[:self.LOCAL_QUEUE]
        total = sum(t["duration"] or 0 for t in tr)
        self.detail_panel.set_title(f"󰉋 lokale musik <span alpha='60%'>{len(tr)} · {fmt(total)}</span>",
                                    markup=True)
        tui.clear(self.local_list)
        for i, t in enumerate(tr[:self.LOCAL_SHOWN]):
            row = track_row(t, lambda i=i: self.p.play_tracks(tr[i:i + self.LOCAL_QUEUE]),
                            [("+", "An Warteschlange anhängen", lambda t=t: self.p.add(t)),
                             ("»", "Als nächstes spielen", lambda t=t: self.p.add(t, next_=True))],
                            menus=self.songs)
            row.mark.set_label(str(i + 1))
            self.local_list.append(row)
        if len(tr) > self.LOCAL_SHOWN:
            self.local_list.append(label(f"… {len(tr) - self.LOCAL_SHOWN} weitere – oben filtern", "empty",
                                         xalign=0.5))
        if not tr:
            self.local_list.append(label("nichts gefunden" if q else
                                         f"keine musikdateien in {lib.root} – ordner in den einstellungen ändern",
                                         "empty", xalign=0.5))
