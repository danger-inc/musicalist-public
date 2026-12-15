"""Selbsttest Warteschlangen-Blöcke: venv/bin/python test_queue.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import engine

P = next(c for c in vars(engine).values() if isinstance(c, type) and "queue_slot" in vars(c))


class Q(P):
    def __init__(self, ids):
        self.queue, self.index, self._mirror, self.started = [{"videoId": i} for i in ids], 0, None, False
        self.radio_pool = engine.taste.RadioPool()

    def emit(self, *_):
        pass

    def prefetch(self):
        pass

    def load(self, resume=0):
        self.current.pop("_q", None)

    def jam_route(self, *_a, **_k):
        return False

    def _src(self):
        return None

    current = property(lambda s: s.queue[s.index] if 0 <= s.index < len(s.queue) else None)

    def ids(self):
        return "".join(t["videoId"] for t in self.queue)


q = Q("abcd")
q.add({"videoId": "x"}), q.add({"videoId": "y"}), q.add({"videoId": "n"}, next_=True)
assert q.ids() == "anxybcd", q.ids()
for _ in range(20):
    q.shuffle_queue()
    assert q.ids()[:4] == "anxy", q.ids()
q.queue[4:] = [{"videoId": i} for i in "bcd"]
q.jump(q.ids().index("c"))                       # Eingereihte wandern hinter das Ziel
assert q.ids() == "abcnxyd" and q.index == 2, (q.ids(), q.index)
q.queue.append({"videoId": "e"})
q.move(6, 3)                                     # d in Block 2 ziehen
assert q.queue[3]["videoId"] == "d" and q.queue[3].get("_q")
q.move(3, 7)                                     # und wieder heraus (hinter e)
assert q.ids() == "abcnxyed" and not q.queue[7].get("_q") and len(q.queued()) == 3
q.play_tracks([{"videoId": i} for i in "PQR"])
assert q.ids() == "PnxyQR", q.ids()
print("ok")
