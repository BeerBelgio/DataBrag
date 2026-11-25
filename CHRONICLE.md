# Development Chronicle — minimized export

0.5.0 CANDIDATE. `chronicle-projection/0.2` is an experimental consumer format, not a backup, import format or public publication mechanism.

```python
from chronicle import project, verify
import hashlib

# journal is an existing Journal; select specific observed source scopes.
data, manifest = project(journal.db, [('101', 'pr')], mode='local')
expected = hashlib.sha256(manifest).hexdigest()
verify(data, manifest, expected_manifest_sha256=expected)
```

The example uses a fictional repository ID. In pseudonymous mode (default), pass `key=` (at least 32 secret bytes, supplied by the caller) and `lineage=` (stable caller-assigned identifier). Use a separate key per consumer; keep both outside the checkout. A new key or lineage changes all pseudonyms. Explicit `mode='local'` needs neither; it exposes the numeric repository ID and local observation references, not the original resource IDs. Local references are meaningful only within the same archive; correction ordinals are snapshot-local and may change between exports. Neither mode is anonymous.

## What is included

- NDJSON: observation and correction records, selected source scopes, resource references, action, observation/source timestamps and links to previous observations or correction targets.
- Manifest JSON: format version, mode, lineage pseudonym (or null), record count, body SHA-256, checkpoint revisions and coverage windows, declared gaps and limitations.
- No source payload, repository/branch name, commit SHA, messages, account details, correction reasons, approval records, raw evidence or credentials. Local numeric repository IDs can identify repositories; dates and activity patterns can identify work. Keep sharing deliberate and review the actual output.

`FIRST_OBSERVED` is not necessarily creation, `UNREACHABLE` is not deletion, `REVIEW_REQUIRED` is not a verified removal. No metrics or attribution are generated. Account-association updates and detailed evidence records are not exported by this projection. History between polls may be missing; coverage does not prove exhaustive acquisition.

## Behavior and limits

A read transaction gives a consistent snapshot of the selected scopes; an existing transaction is refused. Unknown scopes, invalid timestamps, broken history links and missing coverage fail without returning an export. The prototype caps selection at 1,000 scopes, observation/correction records and coverage windows at 100,000 each, and total serialized output at 32 MiB. Output is assembled in memory; these are output limits, not strict process-memory limits.

`verify` checks the body digest and record count against a manifest whose SHA-256 is supplied independently by a trusted caller. It does not validate all record semantics, authenticate the source or establish GitHub evidence. Recomputing both digests after tampering is not prevented if the expected digest is untrusted. The example demonstrates integrity only, not authentication.

No disk writer, scheduler, automatic disclosure or network access is included. Consumers must protect output files and decide what to share. Private lossless archive, persistent restore, streaming, live acquisition and production equivalence remain separate gates.

## Offline verification

`python3 -B -m unittest -v test_memory test_adapters test_integrity test_chronicle`
