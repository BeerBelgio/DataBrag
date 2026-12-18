# DES31 · Verifica coordinata di Patrimony

Questa diramazione di DataBrag #40 serve soltanto per la prova. Non va unita a main.
Nessuno dei comandi qui sotto scrive su GitHub, autorizza un credito o esegue un merge.

## Prove ripetibili

Usare la radice della revisione di prova verificata, Python 3 e GitHub CLI.
Il job Actions legge i dati pubblici con il token temporaneo del repository.
Confronta le tre PR e i run indicati in `REV`, il checkpoint R2, lo snapshot,
la ricevuta DiGEST, i due SVG, gli otto chiamanti e il verificatore condiviso.
Simula MILESTONE 9 → 10 con e senza aggregato R3. COMMITS usa un controllo sintetico
nei test. AG-01 controlla la dichiarazione DES con il verificatore della base e
l'identità owner attesa. La ricevuta indipendente AG-03 resta necessaria.

```sh
python3 -B -m patrimony.rebind
```

Solo in un Codespace privato dell'owner con accesso in lettura alle variabili
degli otto repository, dopo aver verificato il codice e la revisione del kit,
usare una delle verifiche seguenti. La seconda è successiva ai due merge tecnici
e precede ogni modifica dei 16 valori. Il controllo privato è escluso da Actions.

```sh
python3 -B -m patrimony.rebind --owner-check
python3 -B -m patrimony.rebind --after-owner-merges
```

La prima produce impronte provvisorie sulle revisioni di prova. La seconda richiede
i commit effettivi su main. Entrambe mostrano soltanto nomi e SHA-256 dei valori
proposti. Nessun segreto o contenuto dei controlli va riportato nelle PR.
Ogni HOLD, variazione della base, scadenza, dato mancante o nuovo evento
richiede riconciliazione e una nuova prova sulla base aggiornata.

## Finestra MC01 riservata all'owner

1. Prima della pausa, completare la revisione, le verifiche di protezione e le
   ricevute previste per ciascuna PR, su base e testa esatte. Solo l'owner
   promuove le Draft. Verificare i controlli reali e salvare privatamente i valori
   originali, le politiche e lo stato dei relay. Preparare e verificare la
   procedura di scrittura e ripristino separata prima di entrare nella finestra.
2. Solo con GO esplicito, sospendere le fonti attive (`RECOVERY_SOURCE_ENABLED`)
   e `MC01_OWNER_RELAY_ENABLED` di DiGEST. Fermare le pubblicazioni e le scritture
   ordinarie, attendere lo svuotamento delle code e ricontrollare la base.
3. Merge owner DataBrag #40, poi DiGEST #32. Verificare per ciascuno firma valida,
   genitori [base, testa] in ordine e albero qualificato. Niente squash o rebase.
   DES #31 resta aperta. Eseguire il controllo post-merge. Mai usare le SHA di prova.
4. Con autorizzazione alla scrittura, confrontare ogni valore prima della modifica
   e rileggerlo subito dopo. In ordine, aggiornare i due controlli di
   `recovery-databrag` (RUNTIME e MILESTONE) e i due digest di repository,
   gli otto `MC01_MILESTONE_PROVIDER_HEAD`, i due pin DiGEST `RECOVERY_DB_HEAD`
   e `RECOVERY_DG_HEAD`, poi `RECOVERY_RUNTIME_WORKFLOW_SHA256` di DataBrag
   (`def15bec0f676c68db627302d8260332bd6562e029c736709893fe09d1de0898`).
   Aggiornare `RECOVERY_DB_HEAD` di DataBrag per ultimo. Conservare autorità,
   scadenze, sorgenti armate, controllo owner di generazione 1, credenziali e protezioni.
5. Con Patrimony ancora disabilitato, eseguire un solo Intake owner senza input.
   Verificare le cinque metriche, il registro RELEASES, le ricevute e il Garden.
   Fermarsi per qualsiasi perdita o variazione inattesa. Ripristinare per ultimi
   i soli relay prima attivi. Riconciliare gli eventuali eventi rimasti in attesa.
6. DES #31 per ultima, con CI e prova AG-03 PASS sull'esatta coppia prima del
   merge owner, a relay operativo. Il merge può produrre eventi validi MERGES
   e COMMITS. Accertarne l'esito senza presupporre credito. Aggiornare la base.

## Acquisizione, visualizzazione e ritorno al pannello precedente

- Nella finestra autorizzata, isolare di nuovo le scritture e i relay. Con GO owner
  sostituire la sola branch ammessa in `patrimony-shadow` da
  `echo/mc02-patrimony-shadow-r3` a `main`. Conservare il reader dedicato
  in sola lettura. Su DataBrag impostare `PATRIMONY_DB_HEAD` alla SHA approvata
  di main. Qualificare con Intake un censimento fresco 9/9, aggregato valido
  e cinque metriche invariate rispetto alla nuova base, col pannello ancora storico.
- Solo con GO di cutover, impostare su DiGEST `PATRIMONY_GARDEN_BINDING` a
  `active:<sha-db>:<sha-dg>`. Riconciliare, verificare ricevute e SVG del profilo.
  Ripristinare i relay per ultimi. Il censimento segue gli Intake idonei del
  Garden, senza cron separato.
- In caso di errore sospendere le scritture, confrontare col salvataggio e
  mantenere una coppia codice/controlli coerente. Dopo l'attivazione, per tornare
  indietro fermare le acquisizioni, mantenere il lettore compatibile e selezionare
  esplicitamente `legacy:<sha-db>:<sha-dg>`. Riconciliare con autorizzazione.
  La semplice rimozione del binding non basta. Ripristinare la politica isolata.
  Un eventuale ripristino esatto dell'SVG richiede il percorso autorizzato in avanti.
  Mai riavvolgere lo storage o cancellare crediti intervenuti.
