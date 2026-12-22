# Garden collector · strato portabile

Primo strato del collector Development Garden, portato dal DES privato storico il 22/12/2026.

- `metric-change.mjs`: confronto deterministico delle metriche (i timestamp non sono attività).
- `temporal-model.mjs`: modello temporale degli eventi, finestra UTC di tre mesi.
- `des-repository.mjs`: identità della repo DES **pubblica** (`BeerBelgio/Digital-EcoSystem`, ID 1478953693).
- `provenance-fingerprint.mjs`, `mixed-project-provenance.mjs`: impronte canoniche e provenienza mista.

Test: `npm test` (Node 24). Richiede `--test-concurrency=1` perché i test condividono una fixture temporanea; l'isolamento è il prossimo miglioramento.

Non ancora portati: orchestrazione `collect-metrics`, attribuzione owner/mandati, shadow, recovery, workflow.
