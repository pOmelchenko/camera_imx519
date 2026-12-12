# Camera package

- Describe the current camera, available files and verified configurations.
  Keep chronology in Git history and dated source/validation records.
- Use `docs/reference/` for module specifications, pinout and driver contracts;
  `docs/vendor/` for original documents and provenance; `docs/development/`
  for development status/acceptance; `docs/guides/` for physically verified recipes.
- Keep one target route under `target/sbc/<board>/` or
  `target/mcu/<board>/`, with its commands, code, patches and results.
  Record the exact board, connector/cable, OS/kernel, driver/device tree,
  userspace and observed capture result.
  Source review, successful build and physical capture are separate statuses.
- Preserve original document bytes, URLs, versions, retrieval dates, licenses
  and hashes. Do not normalize source files under `docs/vendor/`.
- Keep camera-specific SBC/MCU integration here; link to the board repository for
  OS installation, boot firmware and generic board interfaces.
- Add tools/patches only for actual work, organized by target platform. Keep local
  dependency checkouts, builds, captures, caches and logs out of Git.
- Keep the repository useful on its own; do not depend on a parent checkout,
  viewer, recorder or other product source. Use external links for board docs.

## Tracking component work

- Check the current default branch, open and closed issues, PRs and hardware
  evidence before planning work. Reuse an existing outcome. For authorized
  changes, track each independent result in this repository with context,
  acceptance, prerequisites, a verification method and a source link. Link
  the issue from the relevant record. Keep questions and local work read-only.
- When working with Scann3r, verify the original issue and PR separately in
  [Project 3](https://github.com/users/pOmelchenko/projects/3). Check by full
  URL before adding missing items. Verify Status, Priority and one Subproject
  by outcome (usually Hardware). Preserve manual choices. If access is limited,
  report missing fields. A repository link alone does not add cards.
- Use native sub-issues for independent parts and blocking links for required
  inputs. Check for cycles. Reference consumer work by full URL. Leave product
  integration, pinned revisions and scanner acceptance with the consumer.
  This package must work without a consumer checkout.
- Target `main`. Use `Refs #N` for intermediate PRs. Use `Closes #N` only when
  merge satisfies all criteria. Keep pending physical checks open in
  Verification. Separate offline tests from measurements on the named fixture.
  Link the exact revision and results before closing and check Done afterward.
  Do not publish private configurations, raw logs or device identifiers.
