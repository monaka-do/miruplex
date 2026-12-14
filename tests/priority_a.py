"""Finite specification examples for v0.7. No engine or Lean proof is assumed."""
history, cache = {}, set()
def put(i, displayed=None):
    cache.add(i)
    if displayed is not None:
        history[i] = displayed

put(1, 1)
put(50, 2)
cache.remove(1)
put(100, 3)
put(1)
assert history[1] == 1 and 1 in cache  # CT-26
cache = {"X", "Z"}
cache.remove("X")  # independent reclamation
baseline = cache.copy()
trial = baseline - {"Z"}
if 25 <= 20:  # candidate too large
    cache = trial | {"Y"}
assert cache == baseline == {"Z"}  # CT-27
used, capacity = 48, 64
used -= 16
assert (used, capacity, capacity-used) == (32,64,32)  # CT-28
print("OK: CT-26, CT-27, CT-28 finite examples")
