# Development Chronicle — private archive

Source distribution 0.9.0 retains the 0.8.0 archive engine unchanged. Format `private-journal-archive/0.2` preserves the logical rows and row IDs of the eight current journal tables, including observations, evidence, coverage, approvals, corrections and checkpoints. It also preserves the overlap configuration in the manifest. This is a private, unencrypted export, not the minimized consumer projection.

```python
import hashlib
from private_archive import export_private, restore_to_directory

# journal is an existing Journal; private_parent already exists with mode 0700.
data, manifest = export_private(journal, confirm_private=True)
# Keep this digest separately via a trusted channel before transferring the archive.
trusted = hashlib.sha256(manifest).hexdigest()
path = restore_to_directory(data, manifest, trusted_manifest_sha256=trusted,
                            destination=private_parent / 'restored',
                            source_root=source_checkout)
```

The export returns NDJSON and JSON manifest bytes; the caller explicitly stores and protects them outside the checkout. The manifest is not a secret or signature. A digest computed from an untrusted incoming manifest does not authenticate it.

Restore validates the archive in memory, then creates a fresh owner-only directory, copies the database into an incomplete staging file, checks logical equivalence, closes it, rejects unexpected sidecars, reopens it read-only in verified DELETE journaling mode, verifies again and renames it to `journal.sqlite`. Normal Journal use subsequently enables WAL. See [SQLITE-RUNTIME-COMPAT.md](SQLITE-RUNTIME-COMPAT.md). Existing destinations are refused. On a handled failure the new directory is removed; after abrupt termination before rename an incomplete directory may remain and must not be used. No automatic replacement of the active database. The original `restore-manifest.json` records overlap and receipt; read its overlap when opening the restored Journal. It is not a current-state receipt after subsequent acquisitions. `restore_private` remains available for an in-memory restore.

## Engine compatibility

The logical format and SQLite schema remain 0.2 and eight tables respectively. The 0.8.0 candidate reader accepts trusted 0.6.0, 0.7.0, 0.7.1 and 0.8.0 manifests only. Restoration verifies identical logical rows and manifest fields, except that a fresh export uses `engine_version: 0.8.0`. A synthetic fixture emitted by the actual 0.7.1 writer exercises this transition (see `legacy_071/README.md` and `test_archive_080.py`). The original on-disk restore receipt is retained unchanged. A 0.6.0 delivery without a receipt remains incomplete; no backfill or inferred proof. The reserved private `removal_receipt/v1` channel is validated against deliveries and linked observations. Keep the pre-intervention archive and its trusted digest separately. Old-writer downgrade is unsupported; restore the original archive into a fresh destination with the original engine, never overwrite the new journal. See [EVIDENCE.md](EVIDENCE.md).

## Limits

- 64 MiB NDJSON, 200,000 total rows, 16 KiB manifest; validation and restore still use memory, not a hard process-memory limit. No streaming or automatic backup schedule.
- Exact current journal schema; experimental format 0.1 is not accepted. No general cross-version migration or restoration of arbitrary SQLite databases. No original wire bodies that were never collected, no proof of source authenticity, no claim of exhaustive history.
- Private archive may contain source messages, account and evidence fields. Never publish it. SQLite and archive are unencrypted; credentials should never be placed in journal payloads. No automatic secret scrubbing of this full-fidelity archive.
- Cooperative POSIX filesystem only; no hostile concurrent filesystem changes, power-loss guarantee or Windows portability claim. The exact 0.7.0 candidate passed its offline suite on Linux and macOS M5, including persistent restore and legacy archive compatibility. B04/B05 on the pinned 0.7.1 source also verified bounded local real-data sealing and restore on Intel; see [REAL-ACQUISITION.md](REAL-ACQUISITION.md). Cross-host portability, live 0.8.0 and real-data 0.8.0 migration remain untested.

## Offline verification

`python3 -B -m unittest -v test_memory test_adapters test_integrity test_chronicle test_private_archive test_db_evid`
