# -*- coding: utf-8 -*-
"""Fallback schedule detection when decoded audio features cannot separate PC and Mic."""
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
    del chunks[30]  # one microphone chunk is absent; the following phase must recover

    truth = np.concatenate([
        np.full(period - mic_len if source else mic_len, source, dtype=np.int8)
        for source in chunks
    ])
    n = len(truth)

    # The decoded L/R and loudness clues overlap; audio-only detection must not
    # confidently invent a schedule for this deliberately ambiguous case.
    s = np.where(truth == 1, 0.40, 0.44) + rng.normal(0, 0.02, n)
    m = np.full(n, 20.0)
    payload = np.where(truth == 1, 195, 110) + rng.normal(0, 40, n)
    H = np.stack([np.zeros(n), np.zeros(n), np.zeros(n),
                  np.clip(payload, 0, 255)], axis=1).astype(np.uint8)

    assert core.find_schedule(s, m) is None
    est = core.find_schedule(s, m, H)
    assert est is not None, "payload fallback did not find the repeated schedule"
    P, Lm, mono_pc = est
    assert abs(P - period) <= 2, est
    assert 40 <= Lm <= 52, est
    assert mono_pc is True, est

    coarse = core.lattice_labels(s, m, P, Lm, mono_pc=mono_pc)
    hv = H[:, 3] > core.H3_CUT
    separation = float(hv[coarse == 1].mean() - hv[coarse == 0].mean())
    assert separation >= core.H3_MIN_SEP, separation
    h3 = core.h3_vote(H)
    labels, _ = core.segment_labels(s, m, P, Lm, mono_pc=mono_pc,
                                    prior=coarse, h3=h3)
    accuracy = float(np.mean(labels == truth))
    print("payload schedule:", est, "H3 separation:", round(separation, 3),
          "packet agreement:", round(accuracy, 3))
    assert accuracy > 0.90, accuracy


if __name__ == "__main__":
    main()
