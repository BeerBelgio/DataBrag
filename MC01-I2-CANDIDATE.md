# MC01-I2 / Candidate.2 — isolated integration seam

11 December 2026. Parent Candidate.1 `06ddb075644195823f93f37c3c9fa23409a9543b`.
**PARTIAL / STABLE EVIDENCE FIX PASS / INTEGRATION QUALIFICATION REQUIRED.**
No production entrypoint or grant. Candidate.1 remains a direct ancestor.

## Origin vs observation

`mc01-origin/2` domain separates original PR evidence from the changing graph
pin. All other origin fields, original enrollment, and original decision time
remain immutable. PR inventory, manifest, original receipt and exact parent
identities still bind decisions. Personal, release and Pages origin hashes
are versioned too; the release and Pages fact fingerprint excludes mutable
observation metadata. Re-observe with independent current pins; replay of
an original requires an exact existing credit and a valid current enrollment.
A successor authority never re-issues an old receipt under a new digest.
Missing, mutated or conflicting origin/current proof holds the lane. No
Candidate.1 credit migration is required: that candidate never entered LIVE.

## Acquisition and remaining proof trust

`mc01_adapters` reuses Recovery Adapter.pages (bounded pagination, stable
identity, compare totals) and independently reads Git objects/old parents.
DES PR path uses existing GitHubProofs.merge (original AG03 log, authenticated
owner merge and exact-head CI, pinned policy/verifier/probe/CI), checks the
manifest bytes, complete branch inventory, author/committer, signature and
coauthor metadata. The initial lane requires a single chain from the exact
base; ambiguous transferred/heterogeneous history, squash and rebase hold.
Exact-head provenance is a declared mandate, not proof of physical authorship.
Release path reuses GitHubProofs.publication and re-resolves the current tag,
with original release run/receipt and authorized reusable workflow bytes;
no cached proof alone qualifies a moved tag. Personal path uses the existing
SSH/GPG classifier with independent standing and key lookup. Operation-specific
enrollments must bind the relevant verifier; do not share an unrelated pin.
Graph coverage is derived from all objects and explicit dispositions, not a
standalone complete flag. Independent authentication of exclusions remains a
precondition. No actual candidate authority exists.

Cross-repo is intentionally fail-closed. Proposed coordinated DES contract:
versioned source proof workflow, pinned base-side verifier and immutable
manifest; receipt binds repo ID, base/head, manifest and ordered inventory
hash, scope, actor, workflow revision, run/job/attempt and explicit ambiguous
exceptions. Only the exact original pre-merge receipt and owner-authenticated
signed merge plus independent Git/CI readback qualify the proof. Source
workflows must not execute untrusted PR code with credentials. INDEX, HUB and
B4~M4L need separate enrollment and versioned caller/verifier approval;
legacy DES AG03/AG04, policy, probe, verifier and document CI are untouched.
Release caller receipts and full publication/reconciliation coverage likewise
require qualification; enumeration alone cannot prove unseen/deleted events.
Pages needs independent deployment-success/run/head binding; a successful
workflow alone is not sufficient. BUILDS stays FROZEN without local coverage.

## Historical crosswalk

Existing Q/Q2 membership and I partial diagnostic preserved. Full join still
requires the original B2 `payload/resources.ndjson` and
`payload/pages-groups.ndjson` in local custody and original tag/native ID/target
binding. No new credit from 57 commits, 4 releases or 10 Pages groups.
DESp identity remains distinct from DES public; historical represented/review
identities and all transition observations remain outside any new domain.
Only a separately approved positive frontier/anchor/inventory proves delta 0.
Do not repeat original integrity preflight. Crosswalk and authority NOT_RUN.

## Storage and rollback

`mc01_recovery` calls the existing reader/prepare through a versioned seam,
keeps two existing storage files and reuses local GitFiles CAS. The extension
retains normalized immutable proof envelopes and validates their exact binding
to the credit map. The original reader cannot read a migrated checkpoint
straight through; it receives a validated legacy view in memory only. Do not
strip the durable archive or reset refs. Fallback uses the versioned reader,
legacy MERGES-only prepare and no new lanes; forward transactions preserve
credits and archives. No change of legacy migration/standing is accepted by
this isolated seam; actual successor authority requires a separate qualified
migration and forward rollback gate. No production writer is connected.

`test_mc01_adapters` replays public DES #21/#22 graph and original receipt
hashes checked independently via GitHub readback. The proof provider in the
fixture is a replay, not execution of AG03/AG04. Counterfactual enrollment;
5 then 9 commit objects in shadow only. `test_mc01_storage` uses a minimal
fixture codec. `test_mc01_actual_storage` is prepared for the real Recovery
reader, GitFiles CAS and exact #20/21/22 checkpoint copies on a local bare
ref. Its historical prepared snapshots simulate the legacy preservation seam;
it is not a new real prepare acquisition or a real authority migration.

Hosted qualification workflow candidate: branch push only, contents read,
no secrets, isolated local refs, exact accepted seed and checkpoints. Existing
Recovery suite plus candidate tests. A skipped/pending workflow is not PASS.
Consumer MC-C01–07 unchanged, actual DiGEST execution NOT_RUN.

## Remaining gates

Full independent cross-repo verifier/caller integration, B2 normalized join,
release complete-domain proof, Pages deployment proof and local coverage,
actual integrated acquisition/migration with approved successor authority,
complete hosted and DiGEST qualification. Prioritize RELEASES and COMMITS;
local REVISIONS/TEST SESSIONS deferred, Native Evidence Receipt HOLD.
No merge, live relay activation, actual metric credit or cutover authorized.
