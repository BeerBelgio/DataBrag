# Removal evidence and correlation

0.7.0 CANDIDATE. DB-EVID-001, private offline scope.

A delivery identifies receipt, not an occurrence or a resource incarnation. The Journal preserves a normalized explicit-removal input (including ref, source time, delivery ID), input digest, correlation outcome, reason and optional observation links in the reserved `removal_receipt/v1` channel of `evidence_log`. The row records observed time and fingerprint. No original wire body or source authentication is claimed. `verified=True` remains a caller assertion.

Use `Journal.removal_receipts(repo, kind, rid)` for private inspection and `Journal.apply_observed` for receipt, delivery, state/observation, checkpoint and coverage in one transaction. Low-level experimental Memory retains its legacy contract. The generic append_evidence interface cannot write this reserved channel.

| Condition | Outcome |
|---|---|
| No prior observed resource | NO_PRIOR_OBSERVATION; no invented creation |
| Branch has REAPPEARED in history | REVIEW_REQUIRED / INCARNATION_UNPROVEN |
| Missing source time | REVIEW_REQUIRED / SOURCE_TIME_MISSING |
| Source time not strictly after the known observation/source bound | REVIEW_REQUIRED / ORDER_UNPROVEN |
| Other valid input with satisfied order bound | CALLER_ASSERTION_ONLY / ORDER_BOUND_SATISFIED; existing state rules |

Same-state proof is retained without a second state transition. A repeated identical delivery within a repo and kind does not duplicate a receipt; a conflicting fingerprint fails atomically. Distinct deliveries in separate batches can share a second; the existing one-removal-per-resource-per-batch constraint remains. No automatic promotion of ambiguous receipts. A receipt in REVIEW_REQUIRED is not necessarily a resource state: a delta can preserve PRESENT; independently verified complete absence can yield REVIEW_REQUIRED or UNREACHABLE, not a deletion inferred from polling or 404. Replay does not suppress such independent absence. Consult removal receipts, not only view.review_ids.

The eight-table SQLite schema and Chronicle 0.2 are unchanged. Receipts are private, excluded from Chronicle. Private Archive 0.2 validates receipt consistency and retains legacy delivery hashes without fabricated backfill. See [PRIVATE-ARCHIVE.md](PRIVATE-ARCHIVE.md) for version compatibility and rollback. Provider identity, authenticity, completeness, definitive incarnation correlation and production migration are not established.

Offline tests: `python3 -B -m unittest -v test_db_evid`. The legacy fixture is fictional and contains no real acquired data. No network or new dependency. Live acquisition remains separately gated.
