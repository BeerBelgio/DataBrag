# Garden collector · strato portabile

Primo strato del collector Development Garden, portato dal DES privato storico il 22/12/2026.

- `metric-change.mjs`: confronto deterministico delle metriche (i timestamp non sono attività).
- `temporal-model.mjs`: modello temporale degli eventi, finestra UTC di tre mesi.
- `des-repository.mjs`: identità della repo DES **pubblica** (`BeerBelgio/Digital-EcoSystem`, ID 1478953693).
- `provenance-fingerprint.mjs`, `mixed-project-provenance.mjs`: impronte canoniche e provenienza mista.
- `collect-core.mjs`: nucleo puro del collector (riduzione risposte GitHub, composizione metriche, change detection).
- `collector-run.mjs`: orchestrazione con dipendenze iniettate (paginazione, identità repo, validazione registro, scrittura solo su cambiamento, artefatti temporali idempotenti).

Test: `npm test` (Node 24). Usare il glob `tests/*.mjs`: la forma con la sola directory non è supportata da `node --test`.

Non ancora portati: orchestrazione `collect-metrics`, attribuzione owner/mandati, shadow, recovery, workflow.
