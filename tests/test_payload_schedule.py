# -*- coding: utf-8 -*-
"""Regression: a repeating AAC payload pattern rescues an ambiguous interleaved stream."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import core  # noqa: E402


def main():
    rng = np.random.default_rng(1)
    period, mic_len = 94, 46
    chunks = []
    for _ in range(40):
        chunks.extend((1, 0))
    del chunks[30]  # one microphone chunk is absent

    truth = np.concatenate([
        np.full(period - mic_len if source else mic_len, source, dtype=np.int8)
        for source in chunks
    ])
    n = len(truth)

    # Deliberately indistinguishable decoded levels and channel balance.
    s = np.where(truth == 1, 0.40, 0.44) + rng.normal(0, 0.02, n)
    m = np.full(n, 20.0)
    payload = np.where(truth == 1, 195, 110) + rng.normal(0, 40, n)
    H = np.stack([np.zeros(n), np.zeros(n), np.zeros(n),
                  np.clip(payload, 0, 255)], axis=1).astype(np.uint8)

    assert core.find_schedule(s, m) is None
    result = core.find_schedule(s, m, H)
    assert result is not None, "payload fallback did not find a schedule"
    P, Lm, mono_pc = result
    assert abs(P - period) <= 2, result
    assert 40 <= Lm <= 52, result
    assert mono_pc is True, result

    h3 = core.h3_vote(H)
    assert h3 is not None
    labels, _ = core.lattice_labels(s, m, P, Lm, mono_pc=mono_pc, h3=h3)
    accuracy = float(np.mean(labels == truth))
    print("schedule:", P, Lm, "packet agreement:", round(accuracy, 3))
    assert accuracy > 0.95, accuracy


if __name__ == "__main__":
    main()
