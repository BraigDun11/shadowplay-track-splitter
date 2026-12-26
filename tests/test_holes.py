# -*- coding: utf-8 -*-
"""A missing alternating source block is restored as silence at that point in its timeline."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import core


P, Lm = 94, 46
runs = []
pos = 0
for _ in range(3):
    runs.append((pos, pos + 48, 1)); pos += 48
    runs.append((pos, pos + 46, 0)); pos += 46
runs.append((pos, pos + 96, 1)); pos += 96  # two PC blocks; the Mic block between them is absent
runs.append((pos, pos + 46, 0)); pos += 46
runs.append((pos, pos + 48, 1)); pos += 48
runs.append((pos, pos + 46, 0)); pos += 46
n = pos
data = bytes(i % 251 for i in range(n))
frames = [(i, 1) for i in range(n)]
sil = b"\xfe"

st, mo, filled = core.build_tracks(data, frames, runs, n, P, Lm, sil)
assert filled[0] == 47, filled
assert filled[1] == 0, filled

exp_pc = bytearray()
exp_mic = bytearray()
for k, (b, e, t) in enumerate(runs):
    if t == 1:
        pb, pe = b, (n if e >= n else e - 1)
        if pe > pb:
            exp_pc.extend(data[pb:pe])
    else:
        pb, pe = max(b - 1, 0), e
        if pe > pb:
            exp_mic.extend(data[pb:pe])
    if 0 < k < len(runs) - 1 and t == 1 and e - b >= 2 * (P - Lm) - 2:
        exp_mic.extend(sil * 47)

assert bytes(st) == bytes(exp_pc)
assert bytes(mo) == bytes(exp_mic)
assert bytes(mo).count(sil) == 47
print("PC", len(st), "Mic", len(mo), "filled", filled)
print("OK")
