# MC01-I — isolated qualification kernel / candidate.1

2026-12-11. DataBrag base `ee89597e7dda21b25ca00eb6d56e7cf0c05151d7`.
DES checkpoint `c6d31f9f5afc618ddbc89ad37e6c71dafb6d3595` (not a service freeze).

**PARTIAL IMPLEMENTATION / NOT LIVE READY.** No production entrypoint or authority change.

## Contract

MC01-ATTRIBUTION-CANDIDATE/1 is not an active policy. An enrollment binds repository ID,
operations, policy and verifier SHA-256, boundary and authority SHA-256, validity.
Four registered sources only. DES merge route remains unchanged. Independent adapter must
verify original workflow/job/actor, exact-head receipt and manifest bytes, complete Git
compare, old-parent reachability, and each object's author/committer/bot/mixed/signature
metadata. Only then may it supply authenticated evidence pins. A digest alone proves
neither authenticity nor completeness. No user/notice-generated proof pins.

The pure kernel verifies the normalized exact inventory against the complete graph;
OWNER_DELEGATED and OWNER are distinct, with wrapper OWNER conditional on qualified
branch objects. Mandated manifest/document/regeneration commits are not categorically
excluded. Mixed, external, heterogeneous/ambiguous graph, squash/rebase and unsupported
lineage remain REVIEW. Existing signed personal classifier remains the direct OWNER
path. No owner signing key is used to impersonate an agent.

RELEASES reuses original publication proof and current tag target, repo/tag grouping,
native release ID and drift checks. Pages verifies workflow/run/attempt/deployment/head
and independently qualified provenance (not a COMMITS credit). Group once per repo/head.
BUILDS cannot transition as a whole in this kernel: local coverage is unqualified.

## Boundary / migration

Historic represented identities and historical review are disjoint from transition and
prospective inventory. All scopes must be covered by independent bounded complete
inventory proofs before activation, including qualified zero. Any unresolved prospective
row holds the entire lane. Exact previous credit map must survive. No retrospective
adoption. Shadow overlay preserves MERGES and structural metrics without invoking writer.

`migration_guard` is a dry compatibility check, not an authority migration or proof of
rollback. Preserve seed, frontier, merge_boundary, MERGES bounds and every old credit.
Existing standing binds old migration digest. At authorized cutover only: issue explicitly
approved successor standing and migration authority, drain queue, reconcile latest actual
checkpoint, coordinate DataBrag/DES/DiGEST pins and replay. No force-push or rewind.
Before cutover qualify old reader on proposed state shape and forward rollback; if not
compatible, require a versioned fallback reader. No live writer integration here.

## Scope and next gates

- Implemented: isolated deterministic qualification and historical replay, in-memory
  projection, duplicate/drift/coverage guards, synthetic consumer cases.
- Remaining: independent acquisition/verification adapters (including cross-repo exact
  receipt trust), complete B2/Recovery/start crosswalk, actual authority compatibility,
  storage integration and rollback, full baseline regressions and hosted/shadow consumer.
- REVISIONS, TEST SESSIONS and local BUILDS not implemented. No Native Evidence Receipt.
- Current production modules, workflows, main refs and secrets untouched. No CI dispatch.

Run the new standalone tests offline: `python3 -B -m unittest -v test_mc01_candidate test_mc01_history`.
Full existing suite requires a checkout of the pinned DataBrag tree; run the existing
operational-recovery qualification suite with its accepted seed/checkpoint fixtures plus
new tests. Do not interpret skipped workflow checks as PASS.
