# CityJSON Corpus Distribution: Geodepot Implementation Plan

## Summary

Keep Geodepot's canonical per-data archive layout unchanged. The breaking
index cleanup — replacing SHA-1 with SHA-256, removing the unused case hash,
and recording archive hashes and sizes — is already implemented on this
branch. Geodepot is the snapshot producer and its verified index is the single
source of artifact integrity. Corpus-specific identity, suites, licensing, and
provenance live in the corpus-owned `release.json`. Consumer retrieval is
provided by `geodepot-api`'s hardened `geodepot-get` executable.

There is no compatibility layer or migration tool. Existing indexes with SHA-1
fields are rejected rather than upgraded.

## Completed Changes

The following work from the original plan is already committed:

- `Data.sha1`/`data_sha1` renamed to SHA-256 fields; the unused `Case.sha1`
  member and `case_sha1` index field removed.
- Required `data_size`, `archive_sha256`, and `archive_size` recorded for every
  data item, written through the existing transaction only after all values
  are available.
- Files hashed as raw bytes; directories hashed with the corpus digest
  algorithm: sorted UTF-8 relative POSIX paths, each prefixed by its eight-byte
  big-endian path length and followed by its eight-byte big-endian file size
  and file bytes. Symlinks and special files rejected when adding directory
  data.
- `geodepot check` verifies file and directory content plus archive size and
  SHA-256.
- Repository tests reject SHA-1 indexes on init, index load, and get.

Do not reintroduce SHA-1 aliases, dual-write fields, fallback readers,
migrations, or format-version branches.

## Repository Layout

Preserve the current repository structure:

```text
<working-directory>/
└── .geodepot/
    ├── config.json
    ├── index.geojson
    └── cases/<case>/<data>.tar
```

For published corpus snapshots, the local configuration is omitted and the
same repository is embedded under the immutable release root:

```text
<release-root>/
├── release.json
├── cityjson-corpus.lock
└── .geodepot/
    ├── index.geojson
    └── cases/<case-id>/payload.tar
```

Keep all of these existing behaviors:

- One canonical archive per data item at `cases/<case>/<data>.tar` inside
  `.geodepot`.
- The existing `init`, `add`, `check`, `fetch`, `pull`, `push`, and `get`
  behavior.
- Current transaction rollback, atomic index writes, archive-layout checks,
  and repository consistency checks.
- Current local configuration and remote semantics for maintainers.

Archive paths remain derived from case and data names. Do not add
`format_version`, `repository_id`, `archive_path`, or `data_path` fields.

## Remaining Work

### Corpus Payload Verification

Verify the result against the corpus producer contract with a representative
corpus payload directory added as `<case-id>/payload`:

- Run `geodepot check` and confirm it validates the payload's content and
  archive metadata.
- Retrieve the payload through the current local and HTTP paths.
- Confirm its archive remains at `.geodepot/cases/<case-id>/payload.tar` with
  one `payload` top-level member.

The corpus release builder independently computes only the SHA-256 of
`.geodepot/index.geojson` for the consumer lock. It validates that every index
entry contains the required integrity metadata instead of copying those values
into `release.json`.

### Integration Test Coverage

The Docker integration suite must exercise real workflows against the
containerized remote repository, adapting the existing integration tests
rather than creating a parallel suite. It must use the actual HTTP and SSH
transports, the real CLI and repository implementation, and no mocked
connection or repository objects. Cover at least:

- Initializing clean clients and configuring the Docker remote.
- Fetching the remote index, pulling data, resolving it with `get`, and running
  `check` successfully.
- Adding, updating, and removing data locally, pushing those changes to the
  remote, and verifying the remote index and canonical per-data archives.
- Pulling the pushed state into a second clean client to prove the complete
  remote round trip rather than only inspecting server files directly.
- Verifying SHA-256 content and archive metadata across the push/pull round
  trip, including a directory payload matching the corpus digest convention.

### Documentation

Update `docs/` where index fields, hashing, or `check` behavior are described
so they reflect the SHA-256 metadata and the corpus snapshot layout above.

## Test Plan

Prefer adapting existing tests over adding test files.

- Keep the adapted SHA-256 data, repository, collaboration, CLI, and `check`
  tests; do not retest already-covered transaction and archive-layout behavior.
- Extend the closest existing directory-data test to use the corpus digest
  vector and verify content size, archive hash, and archive size.
- Use a fixture produced by this Geodepot release for `geodepot-api`'s test
  suite; do not invent another repository format.

## Acceptance Criteria

Acceptance requires all of the following commands to run successfully from the
Geodepot repository root:

```text
just format
just lint
just test
just test-integration
```

`just test-integration` must bring up the repository's Docker setup, run the
real remote-workflow integration tests described above, and shut the setup down
afterward. Unit tests or transport mocks do not substitute for this gate. Any
failure in formatting, linting, unit tests, Docker startup, remote operations,
or integration assertions blocks acceptance.

## Explicitly Out Of Scope

- Any Geodepot repository format v2, compatibility reader, or migration path.
- Moving archives to `.geodepot/archives` or extracted data outside the
  existing repository structure.
- Retaining SHA-1 or supporting both digest algorithms.
- Adding snapshot identity, suites, or release provenance to the Geodepot
  index.
- Reworking Geodepot transactions, pull/push, or archive-layout validation
  beyond the SHA-256 metadata changes.
- Deterministic tar output; archive bytes are hashed after creation and pinned.
- General history, branches, merge semantics, cache pruning, signatures,
  installers, or additional API language bindings.

## Assumptions

- The current Geodepot per-data archive layout remains the producer contract;
  only its digest metadata changed from SHA-1 to required SHA-256.
- Mutable Geodepot collaboration remains supported and independent from the
  immutable corpus release protocol.
- Published snapshot identity is the pinned index SHA-256 plus the immutable
  release URL; no repository-format identifier is introduced.
- The corpus-owned `release.json` is authoritative for suites and release
  metadata; the pinned Geodepot index is authoritative for artifact integrity.
- Existing uncommitted changes in all repositories are user-owned and must be
  reconciled rather than reset or overwritten.
