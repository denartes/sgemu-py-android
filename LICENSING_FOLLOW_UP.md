# Android evaluation build: licensing follow-up

This APK is intended for private engineering evaluation using the locally
authorized server code and game data. It is not a public redistribution grant.
The existing [`NOTICE.md`](NOTICE.md) and [`LICENSE`](LICENSE) remain
authoritative and are included with the repository; this checklist records
questions that must be resolved before publishing or redistributing an APK.

- Confirm the applicable license and redistribution rights for upstream code
  inherited through the Go and Python projects.
- Confirm redistribution rights and provenance for the XML files in `bin/` and
  `login_server/faction_blob.bin`.
- Review all third-party runtime and build-tool license/notice requirements
  before distributing an APK.
- Update the notices and APK distribution terms after those reviews are
  complete.
