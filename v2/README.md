# ShadowPlay Track Splitter — v2 clean-slate prototype

This directory is a new implementation. It must not import, copy, or call the
v1.x classification, schedule, segmentation, or track-assembly functions.
The v1.x code and reports are historical evidence and regression references only.

## Scope of the first milestone

The only goal is to separate the interleaved PC and microphone AAC content
reliably and preserve their relative source timeline.

Out of scope:
- matching total audio duration to video duration;
- stretching video timestamps;
- fitting or time-stretching either audio track;
- unrelated GUI redesign or updater changes.

The input remains an MP4 repaired by untrunc. The first prototype should write
two audio outputs and a diagnostic report. Video should not be modified.

## Processing model

1. **Packet-preserving input**
   - Read the AAC packet stream without re-encoding.
   - Keep packet offsets, lengths, and timing metadata.
   - Decode a parallel analysis signal; never use decoded samples as the output.

2. **Per-recording feature model**
   - Calculate several independent acoustic clues per packet/window:
     channel difference/correlation, energy, spectral shape, and temporal context.
   - Keep AAC payload fingerprints as an optional clue, not a universal rule.
   - Estimate each source's feature distribution from the current recording instead
     of relying on fixed global thresholds.

3. **Adaptive sequence segmentation**
   - Infer PC, microphone, and uncertain/silent regions jointly.
   - Use the observed alternation as a soft prior, not a fixed 94-packet grid.
   - Allow variable chunk lengths, missing chunks, repeated same-source chunks,
     and local rhythm changes without forcing a global phase swap.
   - Score complete segments as well as individual packets so isolated noisy
     packets do not create false source changes.

4. **Start/end and gap reconstruction**
   - Treat the first and last partial chunks as special, censored segments.
   - Recover each source's leading offset, internal missing intervals, and ending
     offset independently.
   - Distinguish actual recorded silence from a missing source block.
   - Do not insert silence merely to make two output files have equal byte counts;
     preserve the common source timeline.

5. **Confidence and diagnostics**
   - Record why each segment was assigned to a source.
   - Flag uncertain boundaries instead of pretending they are certain.
   - Report source leakage indicators, partial first/last chunks, and inferred gaps.
   - Keep an auditable per-packet/segment map for listening and manual comparison.

6. **Bit-preserving export**
   - Concatenate the original AAC packets selected for each source.
   - Add only correctly formed silence packets where timeline reconstruction
     proves a source interval is absent.
   - Do not re-encode the separated audio in this milestone.

## Acceptance criteria for milestone 1

- No global PC/Mic swaps on the reference recordings.
- No audible cross-source leakage in reviewed sections.
- No unexplained leading silence or lost initial audio.
- Correct handling of partial first/last chunks.
- Internal gaps are represented at the correct source-time position.
- Both tracks retain their intended relative timing.
- The output video and its timestamps remain untouched.

## Test material

Keep a small reference set with:
- original untrunc-repaired MP4 input;
- v1.3/v1.4.35/v1.5.2 reports and feature archives where available;
- manually reviewed time ranges that demonstrate PC, microphone, silence,
  cross-source leakage, partial starts, and missing chunks.

Historical versions may be run as comparisons, but no v1.x algorithm code is
the implementation base for v2.
