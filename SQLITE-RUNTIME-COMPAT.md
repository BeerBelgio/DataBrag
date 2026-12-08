# SQLite restore runtime compatibility — offline candidate

> The historical 0.8.0 native matrix below remains valid at its exact tested pin. No new native matrix or generalized portability claim is made. See [FC08-PRODUCTION.md](FC08-PRODUCTION.md) for the accepted FC08 status. No fresh authority is implied.


The restored database is published as a standalone SQLite file in DELETE journaling mode. Only the private staging path uses this mode. Existing Journal/Memory runtime behavior remains WAL; opening a restored file through Journal enables WAL as before. DELETE is an SQLite journaling policy, not deletion of data.

The restore still validates the trusted manifest and all logical rows in memory. It exclusively creates a 0600 staging file in the newly reserved 0700 destination directory; the staging connection verifies DELETE and FULL synchronous, backs up the validated memory database, and checks logical equality with the expected re-export. After closing, it rejects WAL, SHM and rollback journal sidecars (including symlinks), reopens using SQLite URI mode=ro without invoking the normal WAL-configuring Journal, repeats archive validation (schema, integrity_check, foreign_key_check, logical rows), closes and again rejects sidecars. It then writes the original restore receipt and renames the stage to the final name. No manual sidecar deletion or unsafe immutable/read-without-WAL shortcut. Exceptions clean only the newly reserved directory; existing destinations remain protected. Cooperative private local filesystem assumption is unchanged.

The original SQLite overlay preserved the writer marker. Consolidation assigns 0.7.1; the reader explicitly retains 0.6.0 and 0.7.0 and accepts 0.7.1. New exports identify 0.7.1; archive schema 0.2 and logical rows are unchanged. Old-writer downgrade remains unsupported. No claim of support for untested Python/SQLite/platform combinations.

Observed 2026-11-30: Python 3.9.6 / SQLite 3.51.0 arm64 had the same six sidecar restore errors in baseline 0.7.0 and in the DB-QUOTA-001 candidate. Python 3.12.14 / SQLite 3.53.1 arm64 passed 222/222 for DB-QUOTA-001. SQLite allows WAL persistence after connection close; exact provider/VFS reason on this host was not established. The new staging design avoids relying on WAL deletion on close. Both M5 runtime gates passed all 228 tests on the identical pre-version candidate. The versioned candidate has a separate acceptance gate. At that historical checkpoint B03 and public visibility were not authorized. Subsequent approvals and bounded real evidence are recorded in [REAL-ACQUISITION.md](REAL-ACQUISITION.md). 0.8.0 CANDIDATE retains the restore mechanism and expands the explicit reader allowlist to include 0.7.1 and 0.8.0; no new general runtime compatibility claim.

## 0.8.0 native regression matrix — 2026-11-30

Tested staging tree `35b2f00851b5b8cbdf1f48b5c1a3f0699397c694`, source manifest 48/48.

| Host | Python | SQLite | Result |
|---|---|---|---|
| Linux x86_64 | 3.13.5 | 3.46.1 | 237/237 PASS |
| macOS Intel x86_64 | 3.9.6 | 3.43.2 | 237/237 PASS |
| macOS M5 arm64 | 3.9.6 | 3.51.0 | 237/237 PASS (0.936 s) |
| macOS M5 arm64 | 3.12.14 | 3.53.1 | 237/237 PASS (0.727 s) |

Owner-operated native transcripts report identical demo output, source integrity before/after, exit 0 and M5_MATRIX_PASS. Durations are test-suite timings, not a performance benchmark. This validates the tested synthetic restore/compatibility contracts, not cross-host real archive transfer or real-data B04/B05 execution on M5. Candidate consolidation preserves the tested executable code, fixtures, tests and version; only documentation and its checksum manifest change. No migration or further live execution authorized.
