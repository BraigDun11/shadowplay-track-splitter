"""Double block: after it the loudness alone gives swapped chunks; the payload byte must fix them."""
import os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import core

rng = np.random.default_rng(1)
P, Lm = 94, 46
types = []                      # chunk types: 1 = PC, 0 = mic; one chunk is missing -> parity break
for k in range(40):
    types += [1, 0]
del types[30]                   # two mic chunks in a row (a double block)
lab_true = np.concatenate([np.full(P - Lm if t else Lm, t) for t in types])
n = len(lab_true)
# PC is mono and about as loud as the mic: loudness says nothing
s = np.where(lab_true == 1, 0.40, 0.44) + rng.normal(0, 0.02, n)
m = np.full(n, 20.0)
H3 = np.where(lab_true == 1, 195, 110) + rng.normal(0, 40, n)
h3 = core.h3_vote(np.stack([np.zeros(n)] * 3 + [np.clip(H3, 0, 255)], 1))
lab, runs = core.segment_labels(s, m, P, Lm, mono_pc=True, prior=None, h3=h3)
ok = float(np.mean(lab == lab_true))
print("agreement", round(ok, 3))
assert ok > 0.9, ok
lab0, _ = core.segment_labels(s, m, P, Lm, mono_pc=True, prior=None)
print("without the byte", round(float(np.mean(lab0 == lab_true)), 3))
print("H3 OK")
