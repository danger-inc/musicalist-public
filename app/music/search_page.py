# musicalist – Suche (Vorschläge, Treffer, „meine“) (Teil von MusicWindow, siehe ui.py). Methoden greifen auf self (das Hauptfenster) zu.
import time

from gi.repository import Gdk, GLib, Gtk

import tui
from tui import label, hbox, vbox
import engine
from engine import fmt
import localmusic
import searchrank
import myplaylists
from parts import Pic, Sec, btn, chips, cls, flow, split
from rows import artist_link, coll_row, track_head, track_row

KINDS = ("alles", "songs", "alben", "künstler", "playlists", "videos", "podcasts", "lokal", "meine")


class SearchMixin:

    # ---------- Suche ----------
    # Beim Tippen: nach 120 ms Vorschläge (erster groß, Tab übernimmt ihn), nach 380 ms schon Ergebnisse.
    # Enter sucht sofort. Ergebnisse bleiben 10 min im Speicher; veraltete Antworten werden verworfen.
    def build_search(self):
        self.query = tui.Entry("titel, künstler·in, album …", activate=lambda: self.do_search(now=True))
        self.query.set_hexpand(True)
        self.query.connect("changed", lambda *_: self.on_query_changed())
        qk = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        qk.connect("key-pressed", self.on_query_key)
        self.query.add_controller(qk)
        field = cls(hbox(label("/", "accent", "h2"), self.query, label("esc leert", "m", "xs"), spacing=8), "sfield")
        self.kind = "alles"
        self.kind_chips = chips([(k, k) for k in KINDS], "alles", self.set_kind)
        self.sugg_row = flow(6, rows=2)
        self.sugg_row.set_visible(False)
        self.s_note = label("tippen reicht, enter sucht sofort", "empty")
        self.top_box = vbox()
        self.top_panel = Sec("wahrscheinlich gemeint", self.top_box)
        self.all_songs, self.all_side = vbox(spacing=16), vbox(spacing=14)
        self.all_left = vbox(self.top_panel, self.all_songs, spacing=16)
        self.all_box = split(self.all_left, self.all_side, weights=(1.7, 1), narrow=700)
        self.results = vbox(spacing=0)
        self.results_panel = Sec("ergebnisse", self.results)
        self.close_search = self.page_head("suchen")
        self.add_page("search", self.page_box(self.close_search, vbox(field, self.sugg_row, self.kind_chips, spacing=12), self.s_note, self.all_box, self.results_panel))
        for w in (self.top_panel, self.all_box, self.results_panel):
            w.set_visible(False)
        self.search_gen = 0
        self.search_cache = {}        # (q, art) → (zeit, ergebnisse)
        self.top_cache = {}
        self.album_cache = {}
        self.suggs = []
        self._sugg_id = self._search_id = None
        self._sugg_skip = None        # Text, für den keine Vorschläge mehr gezeigt werden (nach Enter/Klick)
        self.shown_q = None

    def set_kind(self, k):
        self.kind = k
        self.do_search(now=True)

    def on_query_changed(self):
        q = self.query.get_text().strip()
        for sid in ("_sugg_id", "_search_id"):
            if getattr(self, sid):
                GLib.source_remove(getattr(self, sid))
                setattr(self, sid, None)
        if len(q) < 2:
            self.show_suggestions(q, [])
            if not q:                                  # leer: Ergebnisse weg
                self.search_gen += 1
                self.shown_q = None
                for w in (self.all_box, self.results_panel):
                    w.set_visible(False)
                self.s_note.set_label("tippen reicht, enter sucht sofort")
                self.s_note.set_visible(True)
            return
        if q != self._sugg_skip:
            self._sugg_id = GLib.timeout_add(120, self.load_suggestions)
        self._search_id = GLib.timeout_add(380, lambda: (setattr(self, "_search_id", None), self.do_search())[0])

    def load_suggestions(self):
        self._sugg_id = None
        q = self.query.get_text().strip()

        def done(res):
            if q == self.query.get_text().strip() and q != self._sugg_skip:
                self.show_suggestions(q, [] if isinstance(res, Exception) else res[:7])
        tui.background(self.p.music.suggestions, q, done=done)
        return False

    def show_suggestions(self, q, items):
        self.suggs = [x for x in items if x.strip().lower() != q.lower()] if items else []
        if items and items[0].strip().lower() == q.lower():
            self.suggs = items[:1] + self.suggs            # genau getroffen: trotzdem vorn (= Enter-Ziel)
        words = q.lower().split()
        old = next((f"{t.get('artist') or ''} {t['title']}".strip() for t in self.p.history.items
                    if t.get("title") and words and all(w in f"{t.get('artist')} {t['title']}".lower() for w in words)), None)
        tui.clear(self.sugg_row)
        if self.suggs:
            self.sugg_row.append(label("tab ⇥", "m"))
        for i, text in enumerate(self.suggs):
            self.sugg_row.append(btn(("󰍉 " if i == 0 else "") + text, lambda t=text: self.take_suggestion(t), "on" if i == 0 else "q"))
        if self.suggs and old and old not in self.suggs:
            self.sugg_row.append(btn("󰋚 " + old, lambda: self.take_suggestion(old), "q", tip="schon mal gehört"))
        self.sugg_row.set_visible(bool(self.suggs))

    def take_suggestion(self, text):
        self._sugg_skip = text
        self.query.set_text(text)
        self.query.set_position(-1)
        self.show_suggestions(text, [])
        self.do_search(now=True)
        self.query.grab_focus()
        self.query.select_region(-1, -1)

    def on_query_key(self, _c, kv, _code, state):
        if kv in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab) and self.suggs and not state & Gdk.ModifierType.SHIFT_MASK:
            self.take_suggestion(self.suggs[0])
            return True
        if kv == Gdk.KEY_Escape and self.query.get_text():
            self.query.set_text("")
            return True
        if kv == Gdk.KEY_Down:
            first = self.all_box if self.all_box.get_visible() else self.results
            if first.get_mapped():
                first.child_focus(Gtk.DirectionType.TAB_FORWARD)
                return True
        return False

    def do_search(self, now=False):
        q = self.query.get_text().strip()
        if not q:
            return
        if now:
            self._sugg_skip = q
            self.show_suggestions(q, [])
            if self._search_id:
                GLib.source_remove(self._search_id)
                self._search_id = None
        kind = self.kind
        if (q, kind) == self.shown_q and not now:
            return
        self.search_gen += 1
        gen = self.search_gen
        key = (q.lower(), kind)
        hit = self.search_cache.get(key)
        self.s_note.set_visible(False)
        if kind == "alles":                  # alles parallel; wahrscheinlichster Treffer groß, Rest daneben
            self.results_panel.set_visible(False)
            self.shown_q = (q, kind)
            self.search_all(q, gen)
            return
        self.all_box.set_visible(False)
        if kind == "meine":                  # kein Netz: Verlauf, Bibliothek, offline, lokal
            self.show_results(self.search_mine(q), kind, q, gen)
        elif kind == "lokal":                # kein Netz: Musikordner durchsuchen
            if not self.p.locallib.tracks:
                self.say("lokale musik: noch nichts eingelesen – einstellungen (,) → klang & qualität")
            self.show_results(self.p.locallib.search(q)[:100], kind, q, gen)
        elif hit and time.monotonic() - hit[0] < 600:
            self.show_results(hit[1], kind, q, gen)
        else:
            self.results_panel.set_visible(True)
            self.results_panel.note.set_label(f"sucht „{q}“ …")

            def done(res):
                if not isinstance(res, Exception):
                    self.search_cache[key] = (time.monotonic(), res)
                    if len(self.search_cache) > 80:
                        self.search_cache.pop(next(iter(self.search_cache)))
                self.show_results(res, kind, q, gen)
            tui.background(self.p.music.search, q, kind, done=done)
        # bester Treffer und Alben (eigene Anfragen, parallel) – nur bei „songs“, dort sucht man meist nach etwas Bestimmtem
        if kind != "songs":
            return
        self.top_panel.set_visible(False)
        for w in (self.all_songs, self.all_side):
            tui.clear(w)
        for cache, fn, show in ((self.top_cache, self.p.music.top_result, lambda r: self.show_top(r, q, gen)),
                                (self.album_cache, self.p.music.search_albums, lambda r: self.show_albums(r, gen))):
            old = cache.get(q.lower())
            if old and time.monotonic() - old[0] < 600:
                show(old[1])
                continue

            def got(res, cache=cache, show=show):
                if not isinstance(res, Exception):
                    cache[q.lower()] = (time.monotonic(), res)
                show(res)
            tui.background(fn, q, done=got)

    # ---------- „alles“: wahrscheinlichster Treffer + Kästen je Art ----------
    FOLD, MAXROWS = {"song": 7, "artist": 1}, 20

    def search_all(self, q, gen):
        m = self.p.music
        hit = self.search_cache.get((q.lower(), "alles"))
        if hit and time.monotonic() - hit[0] < 600:
            return self.show_all(hit[1], q, gen)

        def work():
            import concurrent.futures as cf
            jobs = {"song": "songs", "album": "alben", "artist": "künstler", "playlist": "playlists", "podcast": "podcasts"}
            with cf.ThreadPoolExecutor(5) as ex:
                futs = {k: ex.submit(m.search, q, v) for k, v in jobs.items()}
            out = {}
            for k, f in futs.items():
                try:
                    out[k] = f.result(timeout=25) or []
                except Exception:  # noqa: BLE001
                    out[k] = []
            return out

        def done(res):
            if not isinstance(res, Exception):
                self.search_cache[(q.lower(), "alles")] = (time.monotonic(), res)
            self.show_all(res, q, gen)
        if not self.all_box.get_visible():       # beim Weitertippen bleiben die alten Treffer stehen, bis neue da sind
            self.s_note.set_label(f"sucht „{q}“ …")
            self.s_note.set_visible(True)
        tui.background(work, done=done)

    @staticmethod
    def _names(r):
        return ", ".join(a["name"] for a in r.get("artists") or [] if a.get("name"))

    def show_all(self, res, q, gen):
        if gen != self.search_gen:
            return
        self.s_note.set_visible(False)
        for w in (self.all_songs, self.all_side):
            tui.clear(w)
        self.top_panel.set_visible(False)
        self.all_box.set_visible(not isinstance(res, Exception))
        if isinstance(res, Exception):
            self.say(f"suche: {engine.explain(res)}", error=True)
            return
        picks = dict(engine.setting("search_picks") or {})
        myplaylists.load()
        mine = {k: e["l"] for k, e in myplaylists.by_id.items()}
        mylists = {p["id"] for p in myplaylists.lists}
        st = (searchrank.stats(list(self.p.stats.rows), picks, mine, mylists) if getattr(self.p, "stats", None)
              else ({}, {}, picks, mine, mylists))
        # Titel aus meinen Playlists, die YouTube nicht geliefert hat, und eigene Playlists, deren Name passt
        res = dict(res)
        have = {r.get("videoId") for r in res.get("song", [])}
        res["song"] = list(res.get("song", [])) + [
            {"videoId": t["videoId"], "title": t["title"], "artists": [{"name": t.get("artist") or "", "id": t.get("artistId")}],
             "album": {"name": t.get("album") or "", "id": t.get("albumId")}, "duration_seconds": t.get("duration") or 0,
             "thumbnails": [{"url": t.get("thumb") or ""}]} for t in myplaylists.matches(q) if t["videoId"] not in have]
        plhave = {str(r.get("browseId") or "").removeprefix("VL") for r in res.get("playlist", [])}
        res["playlist"] = list(res.get("playlist", [])) + [
            {"browseId": "VL" + p["id"], "title": p["title"], "author": "deine playlist", "itemCount": ""}
            for p in myplaylists.playlist_hits(q) if p["id"] not in plhave]
        if not res["playlist"]:
            res.pop("playlist")
        self._rank_st = st
        cands = []                                   # (punkte, art, ergebnis)
        for kind, lst in res.items():
            for i, r in enumerate(lst):
                name = r.get("artist") if kind == "artist" else r.get("title")
                sub = self._names(r) or (r.get("author") if isinstance(r.get("author"), str) else "")
                if not name:
                    continue
                ident = r.get("videoId") or r.get("browseId") or ""
                cands.append((searchrank.score(q, kind, name, sub, i, ident, st), kind, r))
        if not cands:
            self.all_songs.append(label("nichts gefunden", "empty"))
            return
        cands.sort(key=lambda c: -c[0])
        top = next((c for c in cands if c[1] != "podcast"), cands[0])
        if top[1] != "podcast":
            r = dict(top[2])
            r.setdefault("resultType", top[1])
            self.show_top(r, q, gen)
        topid = top[2].get("videoId") or top[2].get("browseId")
        order = []
        for _s, kind, _r in cands:
            if kind not in order:
                order.append(kind)
        titles = {"song": "songs", "album": "alben", "artist": "künstler·innen", "playlist": "playlists", "podcast": "podcasts"}
        for kind in order:
            rows = [r for r in res.get(kind, []) if (r.get("videoId") or r.get("browseId")) != topid]
            if kind == "song":              # bekannte Titel (gehört / neulich gesucht) zuerst, sonst Reihenfolge von YouTube
                rows = sorted(rows, key=lambda r: -searchrank.favor("song", r.get("videoId"), st))
            widgets = self._all_rows(kind, rows[:self.MAXROWS])
            if widgets:
                self._fold(self.all_songs if kind == "song" else self.all_side, titles[kind], widgets, self.FOLD.get(kind, 2), kind == "song")
        loc = self.p.locallib.search(q)[:self.MAXROWS] if engine.setting("local") else []
        if loc:
            rows = []
            for t in loc:
                r = coll_row("󰉋", t["title"], t["artist"] or "󰉋 lokale datei", lambda t=t: self.p.play_now(t))
                self.songs.attach(r, t)
                rows.append(r)
            self._fold(self.all_side, "lokal", rows, 2)

    @staticmethod
    def _fold(box, title, widgets, n, table=False):
        """Abschnitt mit den ersten n Zeilen; „mehr“ klappt den Rest auf."""
        sec = Sec(title, spacing=0 if table else 4)
        if table:
            sec.body.append(track_head())
        for w in widgets[:n]:
            sec.body.append(w)
        rest = widgets[n:]
        if rest:
            extra = vbox(*rest, spacing=0 if table else 4, visible=False)
            sec.body.append(extra)
            more = btn(f"mehr ({len(rest)})", None, "q")

            def toggle(*_):
                extra.set_visible(not extra.get_visible())
                more.set_label("weniger" if extra.get_visible() else f"mehr ({len(rest)})")
            more.connect("clicked", toggle)
            sec.acts.append(more)
        box.append(sec)

    def _all_rows(self, kind, rows):
        out = []
        if kind == "song":
            tracks = [t for t in map(engine.track, rows) if t]
            return [self.song_row(t, tracks) for t in tracks]
        for a in rows:
            thumb = engine.pic_of(a)
            who = self._names(a)
            if kind == "album" and a.get("browseId"):
                row = coll_row("󰀥", a.get("title", "?"), " · ".join(x for x in (who, str(a.get("year") or "")) if x), lambda b=a["browseId"]: self.open_detail("album", b), thumb=thumb)
                self.songs.attach_album(row, a)
            elif kind == "artist" and a.get("browseId"):
                n = a.get("subscribers") or ""
                row = coll_row("󰠃", a.get("artist", "?"), f"{n} abos" if n else "künstler·in", lambda b=a["browseId"]: self.open_detail("artist", b), thumb=thumb, round_=True)
            elif kind == "playlist" and a.get("browseId"):
                au, n = a.get("author"), a.get("itemCount")
                au = au.get("name", "") if isinstance(au, dict) else str(au or "")
                row = coll_row("󰲸", a.get("title", "?"), " · ".join(x for x in ("󰲸 deine" if au == "deine playlist" else au, f"{n} titel" if n else "") if x),
                               lambda b=a["browseId"]: self.open_detail("playlist", b[2:] if b.startswith("VL") else b), thumb=thumb)
            elif kind == "podcast" and (a.get("browseId") or a.get("playlistId")):
                au = a.get("author")
                row = coll_row("󰦖", a.get("title", "?"), au.get("name", "") if isinstance(au, dict) else str(au or ""),
                               lambda b=(a.get("browseId") or a.get("playlistId")): self.open_detail("podcast", b), thumb=thumb)
            else:
                continue
            out.append(row)
        return out

    def show_albums(self, res, gen):
        if gen != self.search_gen or isinstance(res, Exception) or not res:
            return
        rows = self._all_rows("album", res)
        if rows:
            self._fold(self.all_side, "alben", rows, 3)
            self.all_box.set_visible(True)

    def show_top(self, r, q, gen):
        if gen != self.search_gen:
            return
        tui.clear(self.top_box)
        self.top_panel.set_visible(False)
        if not r or isinstance(r, Exception):
            return
        rtype, bid = (r.get("resultType") or "").lower(), r.get("browseId")
        arts, t, notes = self._names(r), None, []
        if rtype in ("song", "video") and r.get("videoId"):
            t = engine.track(r)
            title, sub = t["title"], ["song" if rtype == "song" else "video", arts or t["artist"], t.get("album"), fmt(t["duration"]) if t.get("duration") else ""]
            open_fn = lambda: (self._note_pick(t), self.p.play_now(t), self.p.start_radio(t) if self.p.autoplay else None)
            add = btn("󰐒", None, tip="zu playlist")
            add.connect("clicked", lambda *_: self.songs.picker(add, [t]))
            acts = [btn("󰐊 abspielen", open_fn, "on"), btn("» danach", lambda: (self.p.add(t, next_=True), self.say(f"» {t['title']}")), tip="als nächstes"),
                    btn("+", lambda: (self.p.add(t), self.say(f"+ {t['title']}")), tip="anhängen"), add]
            n = sum(1 for x in self.p.stats.rows if x[1] == t["videoId"])
            lists = (myplaylists.by_id.get(t["videoId"]) or {}).get("l") or []
            notes = [f"󰋚 schon {n}× gehört" if n else "", f"󰲸 in „{lists[0]}“" + (f" und {len(lists) - 1} weiteren" if len(lists) > 1 else "") if lists else ""]
        elif rtype in ("artist", "album", "playlist") and bid:
            title = (r.get("artist") if rtype == "artist" else r.get("title")) or arts or "?"
            sub = [{"artist": "künstler·in"}.get(rtype, rtype), f"{r['subscribers']} abos" if r.get("subscribers") else "", "" if rtype == "artist" else arts, str(r.get("year") or "")]
            ident = bid[2:] if rtype == "playlist" and bid.startswith("VL") else bid
            open_fn = lambda: self.open_detail(rtype, ident)
            acts = [btn("öffnen", open_fn, "on")]
            if rtype != "artist":
                acts.append(btn("󰐊 abspielen", lambda: tui.background(getattr(self.p.music, rtype), ident, done=lambda x: self.say("ließ sich nicht laden", error=True)
                                                                      if isinstance(x, Exception) else self.p.play_tracks(x[1], src=(rtype, title)))))
        else:
            return
        pic = cls(Gtk.Button(focus_on_click=False, valign=Gtk.Align.CENTER, child=Pic(132, engine.pic_of(r), "󰝚", rtype == "artist")), "plain")
        pic.connect("clicked", lambda *_: open_fn())
        ars = [a for a in r.get("artists") or [] if a.get("name")]
        line = label(" · ".join(x for x in sub if x), "m", ellipsize=True)
        if arts and rtype != "artist":              # Künstler·in bleibt ein eigener Link
            line = artist_link(" · ".join(x for x in sub if x), next((a.get("id") for a in ars if a.get("id")), None), "m", 60)
            line.set_halign(Gtk.Align.START)
        note = "   ".join(x for x in notes if x)
        text = vbox(label(title, "top-title", ellipsize=True), line, label(note, "m", "sm", ellipsize=True) if note else None, hbox(*acts, spacing=6), spacing=5,
                    hexpand=True, valign=Gtk.Align.CENTER)
        card = cls(hbox(pic, text, spacing=18), "box")
        if t is not None:
            self.songs.attach(card, t)
        self.top_box.append(card)
        self.top_panel.set_visible(True)
        self.all_box.set_visible(True)

    def show_results(self, res, kind, q, gen=None):
        if gen is not None and gen != self.search_gen:
            return                          # inzwischen weitergetippt
        box, sec = self.results, self.results_panel
        if isinstance(res, Exception):
            self.say(f"suche: {engine.explain(res)}", error=True)
            sec.note.set_label("")
            return
        self.shown_q = (q, kind)
        tui.clear(box)
        sec.set_visible(True)
        sec.set_title("meine musik" if kind == "meine" else kind)

        def table(tracks):
            box.append(track_head())
            for t in tracks:
                box.append(self.song_row(t, tracks))
        n = len(res)
        if kind == "meine":
            n = len(res["playlists"]) + len(res["tracks"]) + len(res["local"])
            if res["playlists"]:
                box.append(label("playlists", "m", "sm"))
                for pl in res["playlists"]:
                    box.append(coll_row("󰲸", pl["title"], f"{pl['count']} titel" if pl.get("count") else "", lambda i=pl["id"]: self.open_detail("playlist", i), thumb=pl.get("thumb")))
            if res["tracks"]:
                table(res["tracks"])
            if res["local"]:
                box.append(label("lokale musik", "m", "sm"))
                table(res["local"])
            if not n:
                box.append(label("nichts gefunden. „meine“ sucht in verlauf, bibliothek, offline und lokalen dateien", "empty", wrap=True))
        elif kind == "lokal":
            table(res)
        elif kind in ("songs", "videos"):
            table([t for t in map(engine.track, res) if t])
        else:
            for w in self._all_rows({"alben": "album", "playlists": "playlist", "künstler": "artist", "podcasts": "podcast"}[kind], res):
                box.append(w)
        sec.note.set_label(f"{n} treffer")
        if not n and kind != "meine":
            tui.clear(box)
            box.append(label("nichts gefunden", "empty"))

    def search_mine(self, q, cap=40):
        """Ohne Netz: Titel, die ich gehört oder gemerkt habe, meine Playlists und lokale Dateien."""
        words = q.lower().split()
        hit = lambda *parts: all(w in " ".join(p or "" for p in parts).lower() for w in words)
        p = self.p
        seen, tracks = set(), []

        def take(t):
            vid = t.get("videoId")
            if vid and vid not in seen and not localmusic.is_local(vid) and hit(t.get("title"), t.get("artist"),
                                                                                  t.get("album")):
                seen.add(vid)
                tracks.append(t)
        for t in list(p.history.items) + [e["t"] for e in p.offline.plays.values() if e.get("t")] + \
                list(p.offline.pins.values()):
            take({**t, "artistId": t.get("artistId"), "albumId": t.get("albumId"), "liked": False,
                  "thumb": t.get("thumb") or ""})
        for at, vid, title, artist, dur in reversed(p.stats.rows):      # langes Protokoll zuletzt (älteres)
            if len(tracks) >= cap:
                break
            if vid not in seen and not localmusic.is_local(vid) and hit(title, artist):
                take(p.stats.rebuild(vid, title, artist, dur))
        pls = [pl for pl in getattr(self, "lib_playlists", []) if pl["id"] != "LM" and hit(pl["title"])]
        return {"playlists": pls[:10], "tracks": tracks[:cap], "local": p.locallib.search(q)[:30]}

    def _note_pick(self, t):
        """Aus der Suche gespielt → merken („neulich gesucht“): Titel-ID → Zeit, die letzten 300."""
        vid = t.get("videoId")
        if not vid:
            return
        picks = dict(engine.setting("search_picks") or {})
        picks[vid] = int(time.time())
        if len(picks) > 300:
            picks = dict(sorted(picks.items(), key=lambda kv: -kv[1])[:300])
        engine.set_setting("search_picks", picks)

    def song_row(self, t, context):
        st = getattr(self, "_rank_st", None)
        return track_row(t, lambda: (self._note_pick(t), self.p.play_now(t), self.p.start_radio(t) if self.p.autoplay else None),
                         [("+", "anhängen", lambda: (self.p.add(t), self.say(f"+ {t['title']}"))),
                          ("»", "als nächstes", lambda: (self.p.add(t, next_=True), self.say(f"» {t['title']}")))],
                         menus=self.songs, known=searchrank.mark(t.get("videoId"), st) if st else "")
