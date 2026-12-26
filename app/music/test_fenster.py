"""Selbsttest der Rechnereien hinter den Seiten (ohne Fenster): python test_fenster.py – MUSICALIST_DATA auf einen leeren Ordner setzen."""
import io
import os
import tempfile

from friends_page import period_pf
from gi.repository import GdkPixbuf, GLib
import friends as fr
from queue_page import drop_slot
from library_page import last_played, lib_view, listened
from shell import layout
from start_page import PARTS, FIXED, YT, arrange, order_of

tail = PARTS[FIXED:]
assert order_of(None) == tail
own = [tail[-1], "gibt es nicht", tail[-1], tail[0]]
assert order_of(own)[:2] == [tail[-1], tail[0]] and sorted(order_of(own)) == sorted(tail)
first = next(x for x in tail if x != YT)
shelves = [("von youtube", 1), (first, 2)]
assert arrange(shelves, [first, YT], []) == [(first, 2), ("von youtube", 1)]
assert arrange(shelves, [first, YT], [YT]) == [(first, 2)]

rows = [{"at": 10, "sn": "Nachtschicht", "a": "mira solvay", "p": 40}, {"at": 20, "alid": "ALB", "a": "nova lenz, x", "p": 90, "d": 200},
        {"at": 30, "a": "nova lenz", "p": 5, "d": 200}, {"at": 40, "a": "nova lenz", "p": 60}]
last = last_played(rows)
assert last == {"nachtschicht": 10, "ALB": 20}
items = [{"kind": "playlist", "id": "P", "title": "nachtschicht"}, {"kind": "album", "id": "ALB", "title": "innenhof", "mark": True}]
assert [x["id"] for x in lib_view(items, None, "", "last", last)] == ["ALB", "P"]
assert [x["id"] for x in lib_view(items, "mark", "", "", last)] == ["ALB"]
assert [x["id"] for x in lib_view(items, None, "nacht", "", last)] == ["P"]
assert listened(rows, "Nova Lenz", 0) == (2, 1) and listened(rows, "mira solvay", 0) == (1, 2) and listened(rows, "ole", 0) == (0, 0)

assert layout(1440) == (True, False, False) and layout(480) == (False, True, True)
assert layout(820)[0] is False and layout(820)[2] is False

pf = {"h": 5, "mo": {"hm": 120, "n": 30, "ar": 9}}
assert period_pf(pf, "w") is pf and period_pf(pf, "m")["h"] == 2 and not period_pf(pf, "y")

kids = [(0, 34), (34, 46), (80, 46), (126, 46)]          # Überschrift + drei Titel
assert [drop_slot(kids, 1, d, 1) for d in (0, 20, 24, 80, 999, -999)] == [1, 1, 2, 3, 3, 1]
assert [drop_slot(kids, 3, d, 1) for d in (0, -20, -24, -80, -999)] == [3, 3, 2, 1, 1]

pic = os.path.join(tempfile.mkdtemp(), "bild.png")
GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(os.urandom(300 * 200 * 4)), 0, True, 8, 300, 200, 1200).savev(pic, "png", [], [])     # Rauschen = schwerster Fall
data = fr.pic_encode(pic)
assert len(fr.base64.b64decode(data)) <= fr.PIC_BYTES
rot = GdkPixbuf.Pixbuf.new(0, True, 8, 300, 200)
rot.fill(0xe02020ff)
rot.savev(pic, "png", [], [])
ld = GdkPixbuf.PixbufLoader()
ld.write(fr.base64.b64decode(fr.pic_encode(pic)))
ld.close()
r, g, b = ld.get_pixbuf().get_pixels()[:3]
assert r > 200 and g < 60 and b < 60 and ld.get_pixbuf().get_width() == 96
sent = {}
fr.relay_open = lambda req, timeout=0: (sent.update(m=req.data.decode()), io.BytesIO())[1]
fr._publish("A" * 16, {"k": "pic", "v": 1, "ts": 5, "d": data})
assert len(sent["m"]) <= 4096 and fr.Friends.pic_in("A" * 16, [{"message": sent["m"]}]) == data
assert fr.Friends.pic_in("A" * 16, []) is None
print("ok")
