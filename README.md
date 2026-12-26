# ShadowPlay Track Splitter v2 — clean-room workbench

This branch contains a new v2 alpha source package. It is independent of the legacy application implementation. Download the source ZIP below, extract it, and follow its README.

- [Source package](./ShadowPlayTrackSplitter-v2.0.0-alpha.1-source.zip)
- App scope: inspect AAC packet structure, create provisional alternating blocks from a user-confirmed anchor, manually review, and export AAC packets without re-encoding.
- It does not yet claim fully automatic PC/Mic classification. Silence is not interpreted as missing data. Video duration fitting is out of scope.

The workflow builds a Windows x64 executable as a GitHub Actions artifact. This branch does not modify main or any previous release.
