# Native Owner Publication — isolated preparation

17 December 2026. **PREPARATION / NO_CREDIT / MERGE HOLD.**

Owner publishes an ordinary GitHub release or pre-release; the system observes
and verifies it. Preserve the App-controlled path and its existing journal.
No modification to production entrypoints or controls in this tranche.

## Exact existing constraints

R2 storage currently accepts only App intent/attempt/resolution origins.
`mc01_prod_milestone.Lane.observe` reserves other published IDs and tags as
`ALTERNATIVE_NO_CREDIT`. `mc01_milestone_hosted.receipt` returns without an
original credit receipt for a publication not in that journal. A manual
release today cannot be credited. Existing tombstones must remain immutable.
The Intake workflow is dispatch-only. Its App relay must not be confused with
the release Publisher App.

## Candidate

`mc01_owner_release.py` is a pure event and independent original-proof
verification seam; `test_mc01_owner_release.py` uses fictional data only.
It emits a distinct schema, checks original run/job and pinned caller/reusable,
and checks the original release class, tag target and main ancestry.
No token or writer. Passing the test does not qualify native transport,
durable adoption, production authority, relay or publication.

## Remaining integration gates

1. Version the R2 state with an additive owner-origin lane; preserve all
   existing history, credits, journal and reservations. Do not synthesize
   App intent/attempt/resolution. Use repository ID plus release ID and tag
   as cross-path uniqueness keys. Preserve tombstones including INDEX 0.26.0.
2. Independently authorize a prospective owner-publication window on the
   existing eight-repository registry. Separate this from App arming and
   Standing 03. Bind original provider/caller/reusable bytes, start, expiry
   and control generation; zero migration must preserve RELEASES 25 and
   every other metric and qualitative state. No historical credit.
3. Extend the existing source receipt entrypoint for native owner events.
   Independently enumerate complete original attempt-1 run/job logs and
   verify exact pinned source, release ID, tag, target and native actor.
   Handle pagination, ambiguity, incomplete/pending proof, revoked authority,
   stale inventory, retention and drift fail-closed. No false proof generated
   from REST author or tag alone. Do not reserve a prospective pending owner
   candidate as permanent alternative before original proof is resolved.
4. Integrate with the same Intake CAS, output and DiGEST chain; no new
   storage writer. Test concurrent App/manual events, replay, edited and
   promoted pre-release, deleted/recreated release, reused ID/tag, conflicts,
   original log absence, and unchanged snapshots on zero migration. Preserve
   existing credited pre-release promotion semantics.
5. Qualify an automatic notice route using the existing scoped Intake App
   relay (not the Publisher App), or a separately approved bounded central
   polling path if needed. No contents-write token on source. No publication
   or release credit from the notice itself. Ensure receipt completion before
   adoption and safe retry/recovery. Do not assume the current DiGEST receipt
   caller dispatches Intake.
6. Hosted isolated qualification against exact production checkpoint, full
   cumulative regressions, explicit merge/activation/rebind, then first real
   owner publication: DiGEST 0.16.0, pre-release, expected RELEASES 25 -> 26.
   No artificial production release or historical recovery.

## Rollback

This branch is isolated. Drop or supersede it before merge if qualification
fails. For subsequent activation, revoke/pause the new owner authority
without removing durable credits; preserve the App path and last-good
snapshot. Production merge and activation require separate owner GO.

## Tranche 2 — candidate durable state and local Intake

The R2 envelope retains its existing schema and adds explicitly versioned
`owner_publications` custody, absent on all historical states. It has a
separate prospective control chain, immutable original-proof records and
cross-path identity/tag guards. The existing credit projection is unchanged
for old states and combines distinct origins only after validation.
An injected OwnerLane exercises the actual Intake and local CAS; hosted
Services does not yet construct this adapter. Incomplete prospective proofs
are deferred rather than permanently reserved. Revocation preserves adopted
credits. No owner receipt, source discovery, relay, or live control wiring
is installed in this tranche. Exact RELEASES 25 checkpoint is checked in
memory and must preserve public snapshot bytes and all credits.

## Tranche 3 — candidate native transport and typed notice

The existing pinned reusable receipt workflow can record owner evidence using
the exact new provider checkout. The owner source job records only original
native event metadata; it never consults or modifies storage and cannot grant
credit. Existing App receipt handling remains separate. Central acquisition
reads the original attempt-1 log using the independent source reader, checks
complete stable run enumeration, caller and reusable pins, exact public
release/tag readback, and main ancestry. The independent owner control is
read through the existing separate control credential and its exact digest.
A prospective candidate ID/tag is retained before proof so deletion/recreation
cannot free its identity. The dedicated milestone-owner notice is a run ID
locator, accepted only from the existing Intake App on live R2 with configured
owner control; it does not extend the ordinary source or standing registry.
The source relay is a separate workflow_run route after receipt success;
no privileged checkout or publisher capability.

Deployment is still HOLD: confirm hosted credentials and eight producer pins,
reader/consumer rebind, source relay configuration (first DiGEST), exact
control and zero seal, then a real owner publication. No live mutation or
production credit is authorized by this branch.


## Technical provider rebind — 24 December 2026

A prospective original owner receipt may arrive after an owner-approved
provider-only technical rebind. Its workflow provider is the one actually
recorded in the original successful attempt, not the current provider.
Verify the unmodified receipt against the matching configuration in the
contiguous, admitted milestone history: all other source and authority
fields must remain identical, both controls active, and every intervening
successor technical. A non-technical change, unknown provider, missing log,
changed proof bytes or ambiguity cannot authorize a credit.

The durable origin retains the exact historical configuration and milestone
pin; the current milestone and owner controls still gate admission and CAS.
No new schema, retrospective grant, fabricated receipt or replacement run.
The source registry, journal, reservations, existing credits, live workflow
and COMMITS acquisition remain unchanged. The real DES 0.6.0 receipt
(provider generation 14) is a read-only qualification example; production
adoption remains separate from candidate testing and owner merge.
