> Attribution — Echo Local / Intel / Qwen 3.8 27B Q4_K_M · DES Attribution Policy 1.0 · Documentation-only memorandum, not an activation or a work-order.

# DES — Echo Analytics × DataBrag
30 dicembre 2026 — Memorandum / proposta per futura Work Queue

**Stato:** pianificato, non attivato. Nessun nuovo ID assegnato; nessuna modifica remota autorizzata.

## Obiettivo
Consolidare le statistiche di utilizzo locale e cloud di Intel e M5 attraverso Echo Local Manager, DataBrag e, successivamente, DiGEST/Spatophillium. Entrambe le macchine devono poter consultare l'ultimo aggregato disponibile anche quando l'altra è spenta.

## Prerequisiti
- Echo Local Manager qualificato sulle due macchine; raccolta Analytics, Save/Clear, cutoff e deduplicazione verificati.
- Fonti OpenCode e runtime documentate; semantica dei contatori verificata per provider.
- Attivazione produttiva esplicita owner: tutti i dati precedenti sono di collaudo, esclusi dal patrimonio produttivo.

## Architettura proposta
Registro locale indipendente dal runtime; esportazioni incrementali versionate con identificativi stabili, manifest e checksum. DataBrag acquisisce idempotentemente, restituisce ricevute e produce aggregati per macchina e cumulativi. Echo Local Manager legge gli aggregati e distingue dati consolidati da quelli locali ancora pendenti, senza doppio conteggio. DiGEST riceve soltanto gli indicatori pubblici approvati. Nessuna comunicazione produttiva prima del mandato DES.

## Dati e metriche
Timestamp, macchina, modello, provider, runtime, local/cloud, identificativo richiesta, esito, provenienza, input totale/nuovo/cache letta e scritta, output/reasoning senza sovrapposizioni, tempi e copertura. Nessun prompt, risposta, contenuto file, titolo conversazione o credenziale. Conservare valori mancanti distinti da zero. Heatmap, streak, richieste, token, medie giornaliere, variazione, prefill, generazione, TTFT, cache efficiency con copertura. Local computing ratio e machine activity ratio: quote di token registrati, non misure di potenza o qualità. Definire denominatori e fuso orario prima dell'attivazione.

## Verifiche richieste
Replay dello stesso pacchetto senza incremento; pacchetti sovrapposti, fuori ordine e interrotti; conflitti di identità; riconciliazione ricevute; Clear senza reimportazione; esclusione dei dati di test; verifica privacy; lettura offline dell'ultimo aggregato; rollback. Distinguere misure, stime e dati assenti. Verificare che gli indicatori pubblici non espongano metadati privati.

## Prossimo incarico DES
Quando Intel sarà qualificato, leggere la governance e la Work Queue autorevoli, verificare eventuali attività equivalenti e proporre l'inserimento di questo cantiere con dipendenze e criteri di accettazione. Nessun ID inventato, nessuna attivazione, nessun merge autonomo. Eventuali modifiche documentali tramite mandato e PR secondo i gate DES vigenti.
