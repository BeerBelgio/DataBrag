# Consumer interface — Chronicle snapshots

> This is the separate Chronicle reader (chronicle-projection/0.2), not the FC08 aggregate consumer. Its original evidence remains unchanged. See [FC08-PRODUCTION.md](FC08-PRODUCTION.md) for the accepted FC08 status. No fresh authority is implied.


Contract introduced in 0.6.0 CANDIDATE; unchanged in 0.8.0 CANDIDATE. The independent consumer contract is `chronicle-projection/0.2`, using UTF-8 NDJSON plus a JSON manifest. `consumer.py` uses only the Python standard library; it does not import the acquisition engine, SQLite or Git. Other languages can implement the same contract. No HTTP server or automatic synchronization is included.

```python
from consumer import load_snapshot

# data and manifest are the received bytes; expected comes from a trusted channel.
metadata, records = load_snapshot(data, manifest, trusted_manifest_sha256=expected)
# Replace the consumer's previous view only after validation succeeds.
```

## Contract

The manifest contains `schema`, `mode`, `lineage`, `record_count`, `data_sha256`, `coverage` and `limitations`. Each coverage entry declares a source scope, kind, checkpoint revision and cutoff, and its revision-ordered coverage windows. Records are observations or corrections. Observations contain `scope`, `kind`, `id`, `resource`, `action`, `observed_at`, `source_at` and `previous`, plus `type`. Corrections contain `scope`, `kind`, `id`, `target`, `recorded_at` and `type`. See [CHRONICLE.md](CHRONICLE.md) for producer semantics.

The reader validates canonical JSON, version, field allowlists, independently trusted manifest digest, body digest, count, scope and kind, coverage revisions, timestamps, duplicate IDs, observation chains and correction targets. Invalid input raises `ValueError` without returning a partial view. The caller handles retention of its previous valid snapshot. A private archive is not accepted. This checks the format and integrity, not the truth or completeness of the original source.

## Identity and update rules

- Pseudonymous mode uses opaque 64-character hexadecimal IDs; stability depends on the same lineage and key. Scope IDs are per repository and kind, not a cross-kind project grouping mechanism. A consumer may maintain its own explicit approved labels or mapping.
- Local mode uses `repo:<numeric-id>:<kind>`, `observation:<sequence>`, `resource:<first-observation-sequence>` and `<scope>:correction:<ordinal>`. These references are archive-local; correction ordinals are snapshot-local. Do not use them as cross-archive merge keys.
- Treat each export as a snapshot of the selected scopes, not an incremental delivery stream. Replace a view only on success; missing scopes are not evidence of deletion. No implicit union of snapshots, automatic deduplication across exports or event counters.
- An observation is not necessarily a newly created source event. Preserve `FIRST_OBSERVED`, `REMOVED`, `UNREACHABLE`, `REVIEW_REQUIRED` and correction distinctions; never infer attribution, eligibility, graphical meaning or a complete source history.

## Limits and verification

The reader accepts up to 32 MiB combined serialized input, 100,000 records and 100,000 coverage windows, with at most 1,000 scopes. It parses in memory and does not promise a hard memory bound. Both identity modes can reveal activity patterns; local mode exposes numeric repository IDs. Explicit sharing and a separately trusted manifest digest are the caller's responsibility.

Offline tests cover both modes, standalone execution in another process, rejection of corrupted or unsupported input, and equivalence after persistent private restore and resumed synthetic acquisition. B05-CONSUMER-01 additionally verified a private real-data projection with the independent reader on the pinned 0.7.1 Intel runtime (see [REAL-ACQUISITION.md](REAL-ACQUISITION.md)). The 0.8.0 candidate gate compares both synthetic identity modes against exact projection digests produced by 0.7.1. No real DES or renderer integration, stable real identity policy, live transport, cross-language implementation or public export is certified.

`python3 -B -m unittest -v test_memory test_adapters test_integrity test_chronicle test_private_archive test_consumer`
