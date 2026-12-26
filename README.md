# ShadowPlay Track Splitter v2 — clean-room workbench

This branch records the v2 clean-room prototype. Legacy 1.x code and releases on `main` are unchanged.

The runnable alpha source archive is attached separately in the project conversation as:
`ShadowPlayTrackSplitter-v2.0.0-alpha.1-source.zip`

## Scope of this alpha

- Open repaired M4A/AAC and inspect packet-level features.
- Estimate a repeated block length as a navigation hint (not a source decision).
- Let the operator mark a known block as PC or Mic, suggest alternation, review/edit boundaries, save a project and export assigned AAC packets without re-encoding.
- Treat silence as valid content. Do not infer missing data from silence.
- Do not alter video timestamps, fit audio duration, or insert silence to equalize tracks.

## Status

This is an engineering workbench, not a fully automatic splitter. Alternating labels are provisional and must be reviewed. The sample-derived estimate of about 47 AAC packets per block is uncertain; nearby candidates also occur. A successful byte-preservation export validates the remuxing path, not the correctness of PC/Mic classification.

To run on Windows, extract the attached source archive and follow its `README.md`. Python dependencies and FFmpeg are required. This branch is intentionally kept separate from all previous versions.
