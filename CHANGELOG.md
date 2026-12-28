# Changelog

## 2.0.23

### Italiano

- **OrcaSlicer 2.5.5.** Il mirror e la verifica dei collegamenti Spoolman riconoscono le basi PLA U1 da 0,4 mm rimaste identiche dopo l’aggiornamento delle librerie. Lo storico 2.0.22 viene migrato automaticamente quando verificabile. Le modifiche alle basi restano bloccate.
- **Interfaccia.** Il collegamento automatico a Spooler passa in **Opzioni avanzate**. La verifica manuale resta visibile e le preferenze esistenti vengono conservate.

### English

- **OrcaSlicer 2.5.5.** Mirroring and Spoolman link checks recognize unchanged U1 0.4 mm PLA parent profiles after library updates. U1FA migrates verifiable 2.0.22 history automatically and blocks sync if a parent changes.
- **Interface.** Automatic Spooler linking moves to **Advanced options**. Manual link checks stay visible and existing preferences are preserved.

## 2.0.22

### Italiano

- **Testine U1 da 0,4 mm.** Verifica T0–T3 nei preset OrcaSlicer e nelle basi ereditate, anche senza Spooler.
- **Riparazione selettiva.** Anteprima, conferma, backup e ripristino. Le correzioni riguardano solo Standard e preservano High Flow e calibrazioni. Le maschere ambigue restano in sola lettura.
- **Guida aggiornata** per i conflitti di alias con il plugin Spooler.

### English

- **U1 0.4 mm printheads.** Review T0–T3 in OrcaSlicer presets and inherited profiles, even without Spooler.
- **Selective repair.** Preview, confirm, back up and restore. Repairs update Standard only, preserving High Flow and calibrations. Ambiguous masks remain read-only.
- **Updated guidance** for alias conflicts with the Spooler plugin.

## 2.0.21

### Italiano

- **Mirror bidirezionale opzionale.** Sincronizza le impostazioni condivise dei preset U1FA verificati fra Snapmaker Orca e OrcaSlicer standard. Funziona con **Sincronizza ora** e con il monitor. Se lo stesso parametro cambia in modo diverso nei due slicer, i valori restano intatti e il conflitto viene segnalato.
- **Aggiornamento dalla 2.0.20.** Se il mirror è già attivo, ora può propagare anche da OrcaSlicer verso Snapmaker Orca. Prima dell’aggiornamento chiudi gli slicer, conserva una copia dei preset e disattiva il mirror se non vuoi la sincronizzazione bidirezionale.
- **Compatibilità dei preset.** Riconosce alias e preset già gestiti, anche in `filament/base`, e segnala le collisioni senza creare doppioni automaticamente. Per i preset ereditati U1 0,4 mm verificati, sincronizza solo i parametri espliciti della variante Standard supportati; non riscrive High Flow, PA, identificativi o maschere esplicite.
- **PLA Silk e multicolore.** La creazione verifica una base PLA per Snapmaker U1 0,4 mm prima di scrivere. Non usa più la base Silk generica riservata ad A250/A350; non riscrive automaticamente i preset esistenti.
- **Verifica Spoolman.** Distingue collegamenti corretti, errati, non verificabili e ambigui anche con il collegamento automatico a Spooler disattivato. La riparazione richiede conferma esplicita, backup e rilettura. Non è necessario eliminare bobine archiviate o vecchi record.
- **Firmware e Adaptive PA invariati.** Mantiene il percorso protetto per la build Snapmaker 2.2.0 già supportata, con le verifiche di compatibilità e la conferma esistenti. Non introduce un aggiornamento del firmware.

### English

- **Optional bidirectional mirroring.** Syncs shared settings for verified U1FA presets between Snapmaker Orca and standard OrcaSlicer, from **Sync now** or the monitor. Conflicting edits to the same setting are reported without overwriting either value.
- **Upgrading from 2.0.20.** An already enabled mirror can now propagate edits back from OrcaSlicer to Snapmaker Orca. Close both slicers and back up your presets before upgrading. Disable mirroring if you do not want bidirectional synchronization.
- **Preset compatibility.** Recognizes aliases and already managed presets, including those in `filament/base`, and reports collisions without automatically creating duplicates. For verified inherited U1 0.4 mm presets, only supported explicit Standard-variant settings are synced; High Flow, PA, identifiers and explicit masks are not rewritten.
- **Silk and multicolor PLA.** Creation verifies a Snapmaker U1 0.4 mm PLA base before writing. It no longer selects the generic A250/A350 Silk base and does not automatically rewrite existing presets.
- **Spoolman link audit.** Reports correct, incorrect, unverifiable and ambiguous links even when automatic Spooler linking is off. Repairs require explicit confirmation, backup and readback. Archived spools and old records do not need to be removed.
- **No firmware or Adaptive PA algorithm changes.** The established protected setup path for the supported Snapmaker 2.2.0 build keeps the existing compatibility checks and confirmation.

macOS Intel and Apple Silicon, Windows x64, Linux x86_64, corresponding source and SHA-256 checksums. The macOS application is signed ad hoc and is not notarized.

## 2.0.21-RC6 (test)

### Italiano

- I nuovi preset Silk e PLA multicolore per Snapmaker U1 usano una base PLA verificata per la U1 da 0,4 mm. La base Silk generica riservata ad A250/A350 non è più accettata. I preset già esistenti non vengono riscritti automaticamente.

### English

- New Silk and multicolor PLA presets for Snapmaker U1 use a PLA base verified for the 0.4 mm U1. The generic A250/A350 Silk base is no longer accepted for this route. Existing presets are not rewritten automatically.

## 2.0.21-RC5 (test)

### Italiano

- Per i preset PLA U1 0,4 mm ereditati già associati e verificabili, il mirror controlla la base Orca effettiva e sincronizza soltanto le modifiche esplicite della variante Standard. L’iscrizione iniziale conserva i valori distinti e non riscrive High Flow, PA, identificatori o maschere.
- La verifica manuale Spoolman è disponibile anche quando il collegamento automatico a Spooler è disattivato.

### English

- For previously tracked U1 0.4 mm PLA inherited presets with verifiable provenance, the mirror checks the actual Orca stock parent and syncs only explicit edits to the Standard variant. Initial enrollment keeps each side’s values and does not rewrite High Flow, PA, identifiers, or masks.
- The manual Spoolman link audit is available when automatic Spooler linking is disabled.

## 2.0.21-RC4 (test)

### Italiano

- Mirror opzionale bidirezionale per i profili U1FA già verificati. Le impostazioni condivise modificate in uno slicer vengono propagate nell’altro; modifiche incompatibili vengono segnalate senza sovrascriverle.
- Il monitor ricontrolla i profili esistenti anche senza nuove bobine. Firmware e algoritmo di calibrazione invariati.
- Verifica dei collegamenti Spoolman con esiti distinti per collegamenti corretti, errati, ambigui e non verificabili.

### English

- Optional bidirectional mirroring for verified U1FA profiles. Shared settings edited in one slicer propagate to the other; conflicting edits are reported without being overwritten.
- The monitor rechecks existing profiles even when there are no new spools. Firmware and the calibration algorithm are unchanged.
- Spoolman link audit distinguishes correct, incorrect, ambiguous and unverifiable links.

## 2.0.20

### Italiano

- La creazione e il mirror verso OrcaSlicer standard completano la maschera delle quattro testine sui preset U1 Standard da 0,4 mm idonei.
- Le maschere esplicite restano intatte. Il mirror segnala nuove restrizioni in conflitto con il preset di destinazione.
- Le verifiche isolate coprono la regola per T3 e T4 e la conservazione del limite T1/T2. La riselezione grafica resta da collaudare.

### English

- Preset creation and mirroring to standard OrcaSlicer fill in a missing four-head mask on eligible U1 Standard 0.4 mm profiles.
- Explicit masks are preserved. Mirroring reports new restrictions that conflict with the destination preset.
- Isolated tests cover the T3/T4 check and preservation of the T1/T2 restriction. GUI reselection is still awaiting validation.

## 2.0.19

### Italiano

U1FA 2.0.19 abilita dalla GUI la prima installazione protetta sulla Snapmaker U1 con firmware ufficiale `2.2.0.262_20261207151246`. Puoi partire senza PAXX, Bespok3D, macro APA o include preesistenti.

- Il controllo SSH verifica build e SHA-256 dei componenti distribuiti da Snapmaker. La configurazione stock e la variante personalizzata già verificata seguono percorsi distinti. Le combinazioni sconosciute restano bloccate.
- Dopo conferma, l’installer crea la macro 220 e aggiunge l’include mancante prima del blocco `SAVE_CONFIG`, preservandone i dati. Conserva backup verificati dei file sostituiti e ripristina le scritture completate se la transazione fallisce.
- Le installazioni 2.0.18 già riconosciute restano compatibili. Il calibratore e la macro 220 conservano la correzione termica e il comportamento Adaptive PA della 2.0.18.
- La RC1 è stata collaudata su una U1 con firmware 2.2.0.262. La suite contiene 141 test di regressione, inclusi prima installazione, migrazioni e rollback.

Pacchetti per macOS Intel e Apple Silicon, Windows x64 e Linux x86_64, archivio sorgente e SHA256SUMS.

### English

U1FA 2.0.19 enables protected first-time GUI setup on Snapmaker U1 printers running official firmware `2.2.0.262_20261207151246`. Setup works from a stock configuration without PAXX, Bespok3D, an existing APA macro or an existing include.

- SSH preflight checks the build and SHA-256 fingerprints of the components distributed by Snapmaker. Stock firmware and the previously validated custom configuration follow separate paths. Unknown combinations remain blocked.
- After confirmation, setup creates macro 220 and inserts the missing include before `SAVE_CONFIG`, preserving calibration data. It verifies backups of replaced files and rolls back completed writes if the transaction fails.
- Recognized 2.0.18 installations remain compatible. The 220 calibrator and macro carry over the 2.0.18 thermal fix and Adaptive PA behavior.
- RC1 passed a hardware trial on a U1 running firmware 2.2.0.262. The 141 regression tests cover first-time setup, migration and rollback.

Packages for macOS Intel and Apple Silicon, Windows x64 and Linux x86_64, source archive and SHA256SUMS.

## 2.0.18

### Italiano

**Compatibilità e migrazione**

- Aggiunto alla GUI il percorso protetto per la build Snapmaker U1 `2.2.0.262_20261207151246` senza `BUILD_VERSION`. La prima installazione su firmware completamente stock resta bloccata. Servono gli hash verificati, compresa la variante personalizzata di `print_task_config.py`, e un include esistente che copra la macro APA.
- Con calibratore originale e precedente macro 205 riconosciuta si aggiornano entrambi i file. Con RC1 o RC2 e macro 220 si aggiorna solo il calibratore. La coppia RC3 è già allineata. La migrazione 220 lascia invariati `printer.cfg`, `print_task_config.py`, `purifier.py` e i file Bespok3D.
- Mantenute le verifiche separate per Snapmaker 1.5.2, 2.0.0.205 e PAXX 12-21, 12-22 e 12-24. Conservati controllo SSH, conferma, backup dei file sostituiti, scritture atomiche per file, verifica SHA-256 e rollback in caso di errore.

**Adaptive PA**

- Portate sul calibratore Snapmaker 2.2.0 le sequenze `CHAIN` e `CHAIN_LAST`, le misure `APA_MEASURE_ONLY`, la stabilizzazione `APA_STABILIZE` e la chiusura `FLOW_CHAIN_CLOSE`. Conservata la selezione nativa degli algoritmi Standard e High Flow. Un reset nativo del PA invalida i valori precedenti da ripristinare.
- Eliminato `M104 S170` durante le pulizie intermedie delle misure APA concatenate. Il target rimane quello scelto anche tra gruppi. Preservati movimenti, ventola, pause, protezioni e raffreddamento finale. Le calibrazioni native mantengono la sequenza originale.
- Corretto il conflitto con `loop` in Jinja per le macro precedenti, conservando il riconoscimento degli hash precedenti per gli aggiornamenti.

**OrcaSlicer e Spoolman**

- Completata la variante estrusore mancante nei preset autonomi U1 0,4 mm idonei per PLA, PETG, ASA, ABS e TPU. Le varianti esplicite e le configurazioni multiple riconosciute restano invariate.
- Il mirror può riparare le copie gestite compatibili alla sincronizzazione, mantenendo impostazioni locali e dati PA. I profili estranei alla gestione U1FA non vengono migrati in blocco.
- Aggiunta una diagnosi esplicita per Spoolman irraggiungibile. Le anteprime identiche riutilizzano la conferma in sospeso. Le richieste di creazione sono serializzate e la ripetizione dell’ultima conferma riuscita nella sessione restituisce la ricevuta.

**Distribuzione e verifiche**

- Windows x64, macOS Intel e Apple Silicon, Linux x86_64, sorgenti e checksum. Verificata la selezione dell’aggiornamento da 2.0.17 e dalle tre RC.
- 129 test superati su ciascuno dei quattro runner, con Jinja2 obbligatorio nei test di rilascio. Prova fisica RC3 su macOS Intel e U1 2.2.0.262, T2, 220 °C e 20 mm³/s. Salvati PA statico e cinque punti adattivi. Calibratore e macro identici alla stabile.

### English

**Compatibility and migration**

- Added a protected GUI migration path for Snapmaker U1 build `2.2.0.262_20261207151246` without `BUILD_VERSION`. First-time setup on a completely stock printer remains blocked. Verified hashes, including the custom `print_task_config.py` variant, and an existing include covering the APA macro are required.
- The original calibrator with the recognized previous 205 macro requires both files to be updated. RC1 or RC2 with macro 220 requires only the calibrator. The RC3 pair is current. Migration on 220 leaves `printer.cfg`, `print_task_config.py`, `purifier.py` and Bespok3D files unchanged.
- Retained separate checks for Snapmaker 1.5.2, 2.0.0.205 and PAXX 12-21, 12-22 and 12-24. SSH preflight, confirmation, backups of replaced files, per-file atomic writes, SHA-256 verification and rollback on failure remain in place.

**Adaptive PA**

- Ported `CHAIN`, `CHAIN_LAST`, `APA_MEASURE_ONLY`, `APA_STABILIZE` and `FLOW_CHAIN_CLOSE` to the Snapmaker 2.2.0 calibrator. Retained native Standard and High Flow algorithm selection. A native PA reset invalidates previously saved values for restoration.
- Removed `M104 S170` from intermediate wipes during chained APA measurements. The target stays constant across groups. Motion, fan operation, dwell times, safety checks and final cooldown remain in place. Native calibration keeps its original sequence.
- Fixed the Jinja `loop` conflict in earlier macros and retained recognition of previous hashes for upgrades.

**OrcaSlicer and Spoolman**

- Filled in missing extruder variant metadata for eligible standalone U1 0.4 mm profiles for PLA, PETG, ASA, ABS and TPU. Explicit variants and recognized multi-entry layouts remain unchanged.
- Sync can repair compatible managed mirrors while preserving local settings and PA data. There is no bulk migration of unrelated profiles.
- Added a clear error for unreachable Spoolman services. Identical previews reuse pending confirmations. Creation requests are serialized and repeating the last successful confirmation in the session returns its receipt.

**Distribution and validation**

- Windows x64, macOS Intel and Apple Silicon, Linux x86_64, source and checksums. Verified updater selection from 2.0.17 and all three release candidates.
- 129 tests passed on each of four runners, with Jinja2 required for release tests. Physical RC3 test on macOS Intel and U1 2.2.0.262, T2 at 220 °C and 20 mm³/s. Static PA and five adaptive points saved. The stable release ships the same calibrator and macro.

## 2.0.17 — Affidabilità della coda Adaptive PA e del mirror

- La coda Adaptive PA attende fino a 90 secondi tra due bobine solo durante la transizione post-calibrazione riconosciuta. Non attende in presenza di una stampa attiva o di altri stati non sicuri e non salta il controllo finale di inattività.
- Nomi interni e duplicati dei preset vengono verificati prima di calibrare e di nuovo prima di salvare; una riscrittura concorrente non viene sovrascritta.
- Il risultato distingue il PA salvato in Snapmaker Orca dalla copia verificata in OrcaSlicer standard. Se la copia non riesce, si può riprovare solo il trasferimento del PA della calibrazione corrente, senza G-code o modifiche ai parametri locali del preset di destinazione.
- Su macOS, un avviso segnala il vecchio servizio `com.ivan.spoolman-orca-sync` quando è caricato; l'app non lo disattiva automaticamente.

## 2.0.16 — Recupero profili mirror precedenti

- Quando manca lo storico della 2.0.14, si può mantenere il profilo OrcaSlicer e riprendere la sincronizzazione, anche senza un PA importabile. I profili con valori identici vengono riconosciuti automaticamente.

## 2.0.15 — Mirror OrcaSlicer

- Il mirror aggiorna il PA calibrato conservando le modifiche locali negli altri campi. I conflitti permettono di importare il solo PA con backup.
- Il pannello offre la sincronizzazione immediata e riconosce le basi PLA Basic e SnapSpeed U1 da 0,4 mm anche nei vecchi profili.

## 2.0.14 — Profili calibrati in OrcaSlicer e collegamenti Spooler

- Con il mirror attivo, «Crea bobina» prepara subito il profilo anche in OrcaSlicer standard e mostra il percorso. Se il collegamento Spooler è attivo, U1FA associa subito il preset al filamento.
- Il mirror opzionale copia in OrcaSlicer i profili filamento U1FA, risolve i valori ereditati e conserva il modello Adaptive PA.
- Il collegamento automatico associa i filamenti Spoolman al preset Orca tramite il campo `orca_filament_preset`. Il pannello consente di verificare tutti i collegamenti.
- Il rilevamento della cartella considera gli account Orca con Spooler. Un profilo bloccato viene segnalato individualmente.

## 2.0.13 — ASA/ABS U1 0.4 profile discovery hotfix

- Corretto il falso avviso di ambiguità nella preview ASA/ABS quando Snapmaker Orca contiene più child preset U1 per ugelli diversi (0,2 / 0,4 / 0,6 / 0,8 mm).
- Per U1FA, che genera profili per **Snapmaker U1 (0.4 nozzle)**, `Snapmaker ASA @U1 0.4 nozzle` e `Snapmaker ABS @U1 0.4 nozzle` vengono ora trattati come alias locali esatti delle rispettive basi logiche.
- I preset 0,2 / 0,6 / 0,8 mm non vengono considerati equivalenti esatti e non possono più causare il messaggio “U1FA non sceglie automaticamente” quando è presente il child 0,4 mm.
- La preview mostra quindi la corrispondenza 0,4 mm effettivamente usata dal percorso di creazione profilo.
- Nessuna modifica a MVF, temperature, Adaptive PA, Spoolman, profili già calibrati o compatibilità firmware/PAXX.

## 2.0.12 — Preserve local ASA/ABS U1 profile values

- Corretto il comportamento introdotto nella 2.0.11 che poteva sovrascrivere il valore reale di `filament_max_volumetric_speed` del preset ASA/ABS U1 installato localmente.
- Se Snapmaker Orca contiene un preset U1 ASA/ABS reale, anche con nome file diverso, U1FA ora ne preserva tutti i valori effettivi risolti localmente. Per esempio, un preset ASA locale con MVF **15 mm³/s** resta a **15 mm³/s**.
- Gli override U1 di fallback vengono applicati solo quando manca completamente un preset U1 locale e U1FA deve partire dalla catena generica ASA/ABS.
- Nessuna modifica ai profili già calibrati, ai valori PA/flow esistenti, a Spoolman o alla compatibilità firmware/PAXX.

## 2.0.11 — ASA/ABS local Orca preset fallback hotfix

- Corretto il blocco `Profilo base Snapmaker non trovato: Snapmaker ASA @U1` / `ABS @U1` quando il pacchetto locale di Snapmaker Orca non contiene il child preset con quel nome esatto.
- U1FA cerca prima eventuali alias U1 0,4 mm realmente installati, quindi una base U1 locale; se necessario usa la catena generica ASA/ABS installata localmente.
- Quando viene usato il fallback locale, U1FA applica i parametri effettivi ufficiali U1 per ASA/ABS, inclusi `filament_type`, compatibilità U1 0,4 mm, MVF 8 mm³/s e override U1 specifici.
- Il fallback non scarica profili da Internet e non crea un profilo dal nulla: se sul computer non esiste alcuna base ASA/ABS valida, la creazione resta bloccata prima di scrivere in Spoolman.
- Aggiunti test specifici per preset U1 rinominato, child U1 mancante, fallback generico ASA/ABS e blocco sicuro quando manca ogni base locale.
- Nessuna modifica ai profili già calibrati, ai materiali PLA/PETG/TPU/PEBA, al firmware o al supporto PAXX.

## 2.0.10 — ASA & ABS filament support

- Aggiunte le famiglie **ASA** e **ABS** alla creazione bobina U1FA.
- ASA viene associato alla base ufficiale **Snapmaker ASA @U1**; ABS alla base ufficiale **Snapmaker ABS @U1** per Snapmaker U1 con ugello 0,4 mm.
- Spoolman conserva i materiali runtime canonici `ASA` e `ABS`; non vengono creati alias o tipi filamento personalizzati.
- I profili materializzati mantengono il `filament_type` ufficiale Snapmaker Orca (`ASA` / `ABS`) e il limite volumetrico della base U1, attualmente **8 mm³/s**.
- Valori iniziali nella schermata nuova bobina: densità **1,04 g/cm³**, ugello **255 °C**, piano **110 °C**; restano modificabili secondo le specifiche del filamento reale.
- Adaptive PA continua a usare il range K standard per ASA/ABS; il range esteso 0,15–0,45 resta riservato a TPU/PEBA.
- Aggiunti test di regressione per routing, Spoolman, materializzazione profilo e tipo runtime.
- Nessuna modifica alla compatibilità firmware, al supporto PAXX, ai profili già esistenti o ai valori PA/flow già calibrati.

## 2.0.9 — PAXX 12-24 compatibility & Windows OpenSSH first-connect fix

- Aggiunto supporto fail-closed per **PAXX v2.0.0-paxx12-24**, basata sul firmware Snapmaker U1 2.0.0.205.
- Convalidato il nuovo SHA-256 di `print_task_config.py` segnalato dalla release PAXX 12-24: `8298babc42526ef4a4026207927e91c52fd1ca5f1e1afe6b1f08b0dbdced82c0`. Gli altri componenti richiesti devono continuare a corrispondere agli hash 2.0.0.205 già validati.
- PAXX 12-24 viene accettata solo con `VERSION=2.0.0`, `FULLVERSION=2.0.0-paxx12-24` e con tutti gli hash dei componenti previsti; varianti future o file differenti restano bloccati.
- Migliorato il primo collegamento SSH su Windows: OpenSSH usa ora `StrictHostKeyChecking=accept-new`, così una nuova chiave host può essere registrata senza un prompt interattivo che bloccava U1FA. Una chiave host già nota ma cambiata continua invece a essere rifiutata.
- Aumentato il margine del timeout totale SSH per evitare falsi timeout durante l'avvio di `SSH_ASKPASS` nelle build Windows.
- Aggiunti test di regressione per PAXX 12-24, fail-closed su hash non riconosciuti, AutoPA già installato e gestione OpenSSH.
- Nessuna modifica agli algoritmi Adaptive PA, ai valori PA/flow, ai profili Orca, ai dati Spoolman o al firmware della stampante.

## 2.0.8 — Discord shortcut & guided calibration safety check

- Aggiunto il pulsante **Discord U1FA** direttamente nell'app, sia nell'area community sia accanto al collegamento **Buy me a Coffee** nella sidebar. Il collegamento ufficiale è `https://discord.gg/VVf7ubPdAT`.
- Migliorato il blocco di sicurezza prima della prima calibrazione di ogni sessione: se non è stato ancora eseguito **Controlla configurazione stampante**, U1FA mostra ora un avviso evidente con pulsante diretto **Controlla ora**.
- L'avviso specifica chiaramente che nessun comando di calibrazione è stato inviato e vale sia per la calibrazione singola sia per la coda 2–4 bobine.
- Il controllo firmware/AutoPA resta obbligatorio una volta per ogni avvio dell'app; non è stata ridotta o aggirata alcuna protezione.
- Nessuna modifica ad Adaptive PA, ai profili Orca, ai dati Spoolman, alla compatibilità firmware, a PAXX o ai comandi Moonraker.

## 2.0.7 — PLA Rapid Spoolman material routing fix

- Corretta la creazione delle bobine **PLA Rapid**: U1FA salva ora in Spoolman il materiale runtime canonico **PLA**, evitando il mismatch con Snapmaker U1/Snapmaker Orca durante l'invio della stampa.
- **PLA Rapid** resta una famiglia di routing U1FA e continua a selezionare la base **Snapmaker PLA SnapSpeed**.
- Se il nome tecnico non contiene già un indicatore rapido, U1FA mantiene **RAPID** nel nome così le sincronizzazioni future continuano a scegliere SnapSpeed anche leggendo solo i dati Spoolman.
- Le bobine già corrette con **Materiale = PLA** e **RAPID** nel nome continuano a essere riconosciute; restano compatibili anche le vecchie voci Spoolman con materiale **PLA RAPID**.
- Nessuna modifica agli algoritmi Adaptive PA, ai valori PA/flow già calibrati, alla compatibilità firmware, a PAXX o ai comandi Moonraker.

## 2.0.6 — filament picker language hotfix

- Corretto il campo di ricerca del selettore filamenti della calibrazione: con **IT** mostra solo **“Cerca filamento…”**, con **EN** solo **“Search filament…”**.
- Corretto anche il messaggio quando la ricerca non trova risultati: **“Nessun filamento trovato”** in IT e **“No filament found”** in EN.
- Restano invariati l'ordinamento alfabetico A → Z e la visualizzazione dei colori Spoolman introdotti nella 2.0.5.
- Nessuna modifica ad Adaptive PA, profili Orca, logica di scrittura Spoolman, compatibilità firmware o supporto PAXX.

## 2.0.5 — language persistence, translation coverage & filament picker

- La lingua scelta nell'interfaccia (**IT** o **EN**) viene ora salvata e ripristinata anche dopo la chiusura completa e il riavvio di U1FA.
- Richieste lingua mancanti o non valide non riportano più silenziosamente l'app in italiano.
- Completata la copertura inglese dei messaggi dinamici di calibrazione, stato, coda, retry/recovery Moonraker, preview e principali errori tecnici mostrati dalla GUI.
- Estesa la traduzione ai percorsi di setup stampante, diagnostica firmware mostrata dalla GUI, envelope/profilo, Spoolman/Orca e cancellazione filamenti, eliminando i casi noti di testo misto IT/EN.
- I selettori dei profili/bobine per la calibrazione sono ora ordinati alfabeticamente **A → Z**.
- Il colore memorizzato in Spoolman viene mostrato accanto al profilo selezionato; i filamenti multicolore mostrano più valori HEX.
- Nessuna modifica alla logica Adaptive PA, alle regole di compatibilità firmware U1, alla scrittura dei profili Orca, alla logica di scrittura Spoolman o al supporto PAXX.

## 2.0.4 — automatic update visibility

- Il controllo delle nuove versioni resta automatico e non bloccante all'avvio di U1FA.
- Se la Home viene aperta mentre il controllo è ancora in corso, si aggiorna automaticamente appena possibile: non serve premere **Controlla ora**.
- Quando è disponibile una nuova versione, la Home mostra un avviso evidente con il collegamento diretto alla pagina aggiornamenti.
- Download, verifica SHA-256 e apertura dell'installer restano separati e richiedono le conferme già previste.

## 2.0.3 — Snapmaker Orca filament type regression fix

- Corretta la regressione introdotta nella 2.0.2: U1FA non forza più sottotipi inventati nel campo `filament_type` dei profili materializzati.
- I profili veloci/speciali mantengono il tipo dichiarato dalla base ufficiale Snapmaker Orca: SnapSpeed/Silk/Wood/Translucent restano `PLA`, PETG HF/Translucent restano `PETG`; i profili CF conservano i loro tipi ufficiali `PLA-CF` e `PETG-CF`.
- La scelta della base di stampa resta separata dal tipo: parole come RAPID/HYPER/HS/HF nel vendor, materiale o nome continuano a selezionare SnapSpeed/HF senza alterare `filament_type`.
- Correzione verificata contro i profili ufficiali Snapmaker Orca e contro il caso reale U1 che rifiutava `FILAMENT_TYPE=PLA RAPID` come comando non valido.
- Aggiunti test di regressione per PLA SnapSpeed, PLA Silk/Wood/Translucent, PETG HF/Translucent e famiglie CF.

## 2.0.2 — PLA Rapid runtime type hotfix

- Corretto il tipo runtime dei profili basati su `Snapmaker PLA SnapSpeed`: U1FA ora scrive `PLA RAPID` invece di `PLA HIGH SPEED`.
- La base di stampa resta `Snapmaker PLA SnapSpeed`; non cambiano velocità, temperature, portata volumetrica o altri parametri ereditati dal profilo.
- Spoolman resta invariato e continua a registrare il materiale come `PLA RAPID`.
- Fix verificato su U1 firmware 2.0.0.205: con `PLA RAPID` il controllo pre-stampa di Snapmaker Orca non segnala più il mismatch con lo slot della stampante.
- Aggiunto test di regressione dedicato. `PETG HF` non viene modificato finché non viene verificato sulla U1 reale.


## 2.0.1 — Windows setup & Spoolman HTTPS hotfix

- Corretto il problema Windows che poteva convertire gli asset protetti Adaptive PA in CRLF, causando un errore SHA-256 durante il setup della stampante.
- Corretto l'accesso HTTPS a Spoolman usando il trust store di sistema + certifi, mantenendo attiva la verifica TLS.
- Aggiunti controlli di regressione e packaging per impedire che gli asset protetti vengano alterati nelle build Windows.
- Nessuna modifica alla compatibilità firmware, alla logica Adaptive PA o ai profili Orca.


## 2.0.0 — PAXX 12-22 compatibility milestone

- Aggiunto supporto fail-closed per la release stabile PAXX `v1.6.0-paxx12-22`, validata direttamente dal firmware ufficiale pubblicato da PAXX.
- Identità esatta accettata: `VERSION=1.6.0`, `FULLVERSION=1.6.0.267_20260815150420`, `BUILD_VERSION=1.6.0-paxx12-22-31c5a38`, profilo `extended`.
- Convalidati gli SHA-256 reali di `flow_calibrator.py`, `filament_parameters.py`, `machine_state_manager.py` e `print_task_config.py` estratti dal firmware ufficiale PAXX 12-22.
- Verificato byte-per-byte che il `flow_calibrator.py` stock di PAXX 12-22 è identico al calibratore stock Snapmaker 2.0.0.205 già usato come base del porting AutoPA U1FA.
- Verificata la superficie API richiesta dal porting AutoPA 2.0 e completata con successo un'installazione U1FA in sandbox sul rootfs PAXX 12-22 estratto.
- PAXX 12-22 usa quindi il porting AutoPA 2.0 già protetto da SHA-256; qualsiasi build o componente diverso resta bloccato.
- PAXX 12-21 resta supportato separatamente per gli utenti che lo utilizzano ancora.
- Nessun supporto generico a build PAXX future: ogni nuova release deve essere acquisita e validata prima di essere autorizzata.


## 1.8.4 — PAXX first-setup hotfix

- Corretto l'identificatore esatto della build PAXX 12-21: `1.5.2-paxx12-21-2a88932`.
- Gli hash dei componenti Klipper PAXX già convalidati restano invariati.
- L'assenza di `adaptive_pa_macro.cfg` prima del primo setup non viene più segnalata come file firmware mancante: la macro viene creata da U1FA durante l'installazione protetta.
- Migliorata la diagnostica quando il `BUILD_VERSION` PAXX non corrisponde.
- Nessuna modifica agli asset AutoPA, alla logica Adaptive PA, ai profili Orca o al supporto firmware 2.0.0.205 rispetto alla 1.8.3.


## 1.8.3 — release preparation

- Mantiene invariati grafica, stile e flusso principale della 1.8.2.
- Supporto separato e fail-closed per Snapmaker U1 1.5.2, PAXX 1.5.2-paxx12-21-2a88932 e firmware 2.0.0.205.
- Asset firmware 2.0.0.205 byte-per-byte identici ai file validati sulla U1 reale.
- Convalidata anche la variante Adaptive PA di `print_task_config.py` rilevata sulla U1 reale (SHA-256 `3770801d…`) mantenendo il fail-closed per qualsiasi altro hash.
- Coda Adaptive PA da 2 a 4 bobine con esecuzione strettamente sequenziale e stop al primo errore.
- Dopo la creazione di una bobina la GUI offre ora due percorsi espliciti: calibrare subito quella bobina oppure crearne altre e usare successivamente la coda multi-bobina.
- Supporto opzionale a Orca Slicer standard tramite mirror protetto con opt-in esplicito, SHA-256 e backup.
- Aggiornati i mapping filamento per Snapmaker Orca 2.4.0 su U1 0,4 mm: aggiunti TPU, PEBA 90A e PLA Rainbow con le rispettive basi ufficiali.
- Verificato il comportamento Snapmaker Orca 2.4.0: i controlli Adaptive PA sono stati nascosti intenzionalmente dalla GUI, mentre chiavi di configurazione e logica di slicing restano nel codice. U1FA continua quindi ad abilitarli direttamente nel JSON del profilo e ora lo segnala chiaramente nella GUI.
- Validazione end-to-end completata su U1 reale con Snapmaker Orca 2.4.0: durante una stampa Fluidd/Klipper ha mostrato valori `pressure_advance` variabili nel tempo (es. `0.015340 → 0.016000 → 0.015000 → 0.010000 → 0.011000`), confermando che il modello Adaptive PA scritto da U1FA viene effettivamente utilizzato in slicing e applicato dalla stampante.
- TPU e PEBA usano un intervallo Adaptive PA K 0,15–0,45 coerente con la tabella filamenti del firmware U1 2.0.0.205; PLA Rainbow mantiene 0,005–0,040.
- I preset Orca 2.4.0 disponibili soltanto per ugelli 0,2/0,6/0,8 mm restano fuori dallo scope della 1.8.3; i preset processo/stampa non vengono trattati come profili PA.
- Aggiunto il badge **Orca Slicer** nella testata della Home per rendere visibile la compatibilità opzionale senza cambiare il ruolo primario di Snapmaker Orca.
- Corretto il packaging Windows LF/CRLF degli asset protetti e migliorata la diagnostica SSH.
- Corretto l'avvio desktop quando resta attiva una vecchia 1.8.2: la 1.8.3 non la riapre più come se fosse la nuova versione.
- Updater verificato da 1.8.2 stabile a 1.8.3 stabile; le beta restano escluse dal canale stabile.
- Aggiornati README italiano/inglese, guide incluse nel DMG e note di release per descrivere il nuovo flusso singolo/multi-bobina e la compatibilità Orca Slicer.
- Pacchetti verificati su Windows x64, Linux x86_64, macOS Intel e Apple Silicon; archivio sorgente GPL verificato.

## 1.8.3b4 — standard Orca Slicer profile mirroring

- Aggiunto backend fail-closed per il mirror dei profili U1FA da Snapmaker Orca a Orca Slicer standard.
- Vengono copiati soltanto profili U1FA completamente materializzati, senza dipendenze `inherits`.
- Profili Orca Slicer esistenti non gestiti da U1FA non vengono mai sovrascritti.
- Profili identici possono essere adottati e poi aggiornati solo se lo SHA-256 del target corrisponde allo stato registrato.
- Una modifica manuale al profilo mirror blocca gli aggiornamenti successivi.
- Ogni aggiornamento gestito crea un backup e usa sostituzione atomica.
- Aggiunta gestione opzionale dalla GUI con opt-in esplicito: Snapmaker Orca resta sempre lo slicer principale.
- Dopo l'attivazione, nuovi profili e risultati PA vengono riportati anche nel mirror standard; un conflitto o una modifica manuale blocca il mirror invece di sovrascrivere.

## 1.8.3b3 — Orca discovery + sequential calibration foundation

- Grafica, stile e navigazione esistenti mantenuti invariati; le nuove funzioni vengono aggiunte senza ridisegnare l'app.
- Aggiunto rilevamento separato di Snapmaker Orca e Orca Slicer standard, senza sostituire automaticamente il percorso Snapmaker.
- Aggiunta coda di calibrazione da 1 a 4 bobine con slot fisici e profili univoci.
- Aggiunto un ingresso secondario nella schermata di calibrazione esistente per preparare una coda da 2 a 4 bobine, senza ridisegnare l'interfaccia.
- La coda usa l'envelope automatico già esistente, calcolato separatamente dal profilo Orca di ogni bobina; il flusso singolo e la modalità manuale avanzata restano invariati.
- Collegata la coda al backend Adaptive PA: le calibrazioni vengono eseguite una alla volta, aggiornando il profilo prima di passare alla successiva.
- La coda si ferma al primo errore e non avvia automaticamente le bobine restanti.
- Ereditati i controlli firmware 1.5.2, PAXX v21 e 2.0.0.205 dalla 1.8.3b2.
- Gli asset firmware 2.0.0.205 incorporati ora sono byte-per-byte identici ai file validati sulla U1 reale (calibratore SHA-256 `6225503b…`, macro SHA-256 `a1e8ec08…`).
- Fast Max Flow automatico resta escluso.

## 1.8.3b2 — firmware compatibility + AutoPA 2.0 validation

- Integrati nella build privata i file AutoPA realmente validati su U1 firmware 2.0.0.205.
- Adaptive PA usa una CHAIN a 5 punti con LOOP=6 e selezione algoritmo firmware-aware.
- La calibrazione U1FA usa la modalità MEASURE-ONLY: restituisce i cinque K senza sovrascrivere il Flow K nativo Snapmaker.
- Aggiunta stabilizzazione termica di 3 secondi prima di ogni campione K; il cleanup stock a 170 °C resta invariato e il target viene ripristinato tra le celle della CHAIN.
- Aggiornati gli SHA-256 protetti degli asset firmware 2.0; firmware o file non riconosciuti restano bloccati.
- Confermata l'acquisizione automatica dei cinque risultati Adaptive PA per il successivo write-back nel profilo Orca.
- Corretto il packaging Windows: gli asset protetti della stampante restano LF e mantengono lo SHA-256 atteso anche nell'installer Windows.
- Aggiunto un messaggio diagnostico chiaro quando PAXX/Windows mostra Root Access attivo ma il servizio SSH rifiuta la connessione.
- Convalidata in modo fail-closed la build PAXX `1.5.2-paxx12-21-2a88932`: viene accettata soltanto con identità build esatta e hash dei componenti Klipper verificati.
- La linea firmware Snapmaker 1.5.2 resta supportata separatamente dalla nuova linea 2.0.0.205.

## 1.8.3b1 — private compatibility test

- Aggiunto il riconoscimento read-only del firmware U1 2.0.0.205 tramite
  versione completa e SHA-256 dei componenti Klipper.
- Abilitata l'installazione protetta del porting AutoPA dedicato solo sulla build
  2.0.0.205 esatta e con tutti gli hash delle dipendenze convalidati.
- La calibrazione 2.0.0 resta bloccata finché modulo AutoPA e macro non risultano
  entrambi riconosciuti; versioni future e componenti sconosciuti restano bloccati.
- Aggiunti fixture del firmware 1.5.2 e 2.0.0.205, calibratore stock 2.0.0.205
  e porting AutoPA dedicato con test di selezione, backup e ripristino sandbox.
- Lo stato macchina mancante o non interpretabile non è più considerato sicuro.

## 1.8.2 — 2026-09-13

- Nuova eliminazione guidata di filamenti e bobine collegate.
- Possibilità di rimandare la calibrazione PA dopo la creazione di una bobina.
- Nuova Home e navigazione multipiattaforma.
- Selettore filamenti e gestione profili Orca migliorati.
- Correzioni generali di stabilità.

## 1.8.0b14 — 2026-09-09

- Corretto `SSLCertVerificationError` nelle applicazioni compilate: U1FA unisce
  i certificati attendibili del sistema con un archivio CA incorporato per
  controllare e scaricare le release GitHub tramite HTTPS senza disattivare la
  verifica di sicurezza.
- Il self-test delle build verifica anche la presenza dei certificati prima di
  creare i pacchetti desktop e blocca la pubblicazione se non sono disponibili.
- La schermata di errore degli aggiornamenti offre un collegamento diretto alle
  release GitHub come alternativa manuale, oltre al pulsante per riprovare.
- Il collegamento esterno viene aperto separatamente e non modifica né aggiorna
  automaticamente l'app o il firmware della stampante.

## 1.8.0b13 — 2026-09-09

- Aumentato da 4 a 15 secondi il tempo disponibile per interrogare GitHub,
  evitando falsi errori sulle connessioni più lente.
- Il messaggio di errore degli aggiornamenti ora distingue timeout ed errori
  HTTP, così un problema di rete non viene più mostrato senza spiegazione.
- La schermata di errore offre direttamente il pulsante per riprovare il
  controllo, senza obbligare a tornare prima alla home.

## 1.8.0b12 — 2026-09-09

- La riparazione del campione bicolore viene eseguita anche sui profili già
  gestiti da U1FA, mantenendo comunque rispettata la cancellazione manuale del
  file da parte dell'utente.

## 1.8.0b11 — 2026-09-09

- I profili multicolore riportano sia `default_filament_colour` sia
  `filament_colour`, così Orca/Snapmaker mostra i colori della bobina invece
  del campione bianco predefinito.
- Se un profilo U1FA esistente contiene ancora solo il campione bianco, la
  sincronizzazione lo ripara usando i colori presenti in Spoolman senza
  sovrascrivere modifiche colore già deliberate.

## 1.8.0b10 — 2026-09-09

- Un timeout HTTP durante l'avvio della macro Adaptive PA non viene più mostrato
  come fallimento se la U1 può aver già accettato il comando: U1FA continua a
  monitorare la calibrazione senza reinviare G-code e mantiene il recupero sicuro.
- Aggiunto **PLA Silk** alla scelta del materiale, con profilo base Snapmaker PLA
  Silk e temperatura ugello predefinita di 230 °C.

## 1.8.0b9 — 2026-09-09

- Corretto l'errore Spoolman HTTP 422 nella creazione delle bobine multicolore:
  ora viene inviata anche la direzione richiesta dall'API.
- Aggiunta la scelta tra **bicolore affiancati (coassiale)** e **cambio lungo il
  filo**. Per Snapmaker Silk Sunset Ember usare la prima opzione.

## 1.8.0b8 — 2026-09-09

- Aggiunti selettori grafici per i colori delle bobine multicolore: due colori
  iniziali, pulsante per aggiungerne fino a otto e codici HEX sincronizzati.
- Le bobine PLA multicolore usano automaticamente il profilo base **Snapmaker
  PLA Silk**, anche quando il nome commerciale non contiene `Silk`.

## 1.8.0b7 — 2026-09-09

- Aggiunto il materiale PLA Silk: il profilo base Silk viene scelto quando il
  nome del filamento contiene `Silk`, con compatibilità per i nomi Orca nuovi e legacy.
- Aggiunto il tipo colore **Multicolore** nella creazione bobina: da 2 a 8 HEX
  vengono salvati in Spoolman e riportati nell'ordine corretto nel profilo Orca.
- La sincronizzazione automatica gestisce anche bobine multicolore create
  direttamente dal sito Spoolman, senza sovrascrivere profili esistenti.

## 1.8.0b6 — 2026-09-08

- Gli errori transitori di lettura Moonraker, compreso `HTTP 504`, vengono
  ritentati con attese progressive senza reinviare i comandi di calibrazione.
- Ridotto il carico sul registro Moonraker: 750 risposte ogni 3 secondi e timeout
  breve per la singola richiesta, separato dal limite complessivo del test.
- Aggiunto nella schermata d'errore il recupero dell'ultima calibrazione completa:
  è una lettura sicura, non invia G-code e aggiorna soltanto il profilo selezionato
  dopo aver creato il consueto backup.
- Il recupero confronta l'orario della suite con l'avvio del test e blocca risultati
  appartenenti a calibrazioni precedenti.
- Rafforzati in GUI e documentazione gli avvisi bilingui per lasciare U1FA aperta
  e Snapmaker Orca completamente chiuso fino al completamento.

## 1.8.0b5 — 2026-09-08

- Sostituito l'envelope fisso della GUI con la modalità automatica consigliata,
  calcolata dal `filament_max_volumetric_speed` realmente ereditato in Orca.
- Aggiunti limiti lineari min/max facoltativi dichiarati dal produttore e una
  modalità manuale avanzata entro i limiti U1FA.
- L'anteprima mostra origine del flusso, fattore limitante, velocità, flussi dei
  tre punti e un avviso quando un limite prudente può ridurre il segnale.
- La selezione mantiene il materiale Spoolman e continua a verificare profilo,
  slot fisico, temperatura e limiti prima di inviare comandi alla U1.

## 1.8.0b4 — 2026-08-30

- Se Spoolman/Docker è spento all'avvio, il monitor resta in attesa e riprova
  automaticamente ogni 10 secondi invece di dichiararsi attivo senza funzionare.
- La home distingue chiaramente tra sincronizzazione attiva e sincronizzazione
  in attesa.
- Aggiunto un self-test del runtime desktop al pacchetto Windows compilato.
- Documentazione pubblica organizzata con README inglese principale, README
  italiano completo e istruzioni stampante separate nelle due lingue.
- Aggiunto un avviso bilingue di sicurezza, assenza di garanzia e limitazione
  di responsabilità nei README e prima di qualsiasi modifica della stampante.
- Rimosse dalla documentazione pubblica le note interne sui vecchi esperimenti;
  licenza, attribuzioni e crediti upstream restano completi.

## 1.8.0b3 — 2026-08-30

- Sostituita l'apertura nel browser con una vera finestra desktop U1FA basata
  sui componenti nativi di macOS, Windows e Linux.
- L'indirizzo locale `127.0.0.1:8765` resta un dettaglio interno e non viene più
  mostrato nella barra del browser.
- La chiusura della finestra arresta in modo ordinato il servizio locale e
  consente di riaprire normalmente l'app.
- Anche il pulsante di chiusura della Home termina insieme finestra, monitor e
  processo desktop, evitando istanze residue al riavvio.
- Ripristinata l'icona U1FA nel Dock di macOS e mantenuto il blocco della chiusura
  durante una calibrazione attiva.

## 1.8.0b2 — 2026-08-30

- Rimossa dalla GUI la copia duplicata del profilo nella sandbox: per ogni
  filamento viene creato un solo profilo reale in Snapmaker Orca.
- Al termine della calibrazione PA viene aggiornato soltanto il profilo Orca
  selezionato, dopo averne creato un backup verificato.
- Le modalità sandbox dei comandi tecnici da terminale restano disponibili per
  sviluppo e collaudo, ma non fanno parte del flusso desktop destinato agli utenti.

## 1.8.0b1 — 2026-08-29

- Aggiunto il controllo automatico non bloccante delle release U1FA all'avvio.
- La home mostra se l'app è aggiornata oppure se è disponibile una nuova versione,
  con testi completi in italiano e inglese.
- Selezione automatica del pacchetto corretto per macOS Apple Silicon/Intel,
  Windows x64 e Linux x86_64.
- Aggiunta una pagina di conferma con versione, note, dimensione e SHA-256 prima
  del download.
- Il pacchetto viene conservato soltanto se dimensione e SHA-256 coincidono con
  i dati della release GitHub; un download incompleto o alterato viene eliminato.
- L'installer verificato viene aperto soltanto dopo un'ulteriore conferma. U1FA
  non sostituisce sé stessa mentre è in esecuzione.
- Separati esplicitamente aggiornamento dell'app e firmware U1: il controllo
  release non invia comandi alla stampante e non installa firmware.
- Il canale beta riceve beta e release stabili; il canale stabile ignora le
  pre-release. Non vengono richiesti né salvati token GitHub personali.
- Le build multipiattaforma vengono eseguite anche a ogni aggiornamento di
  `main`, così i collaudatori possono scaricare gli artefatti prima di creare una
  release; soltanto un tag `v*` pubblica la release.

## 1.7.0b1 — 2026-08-29

- Prima beta desktop privata multipiattaforma, destinata al collaudo prima della
  pubblicazione stabile.
- Aggiunto un unico workflow GitHub Actions che esegue tutti i test e produce due
  DMG macOS, un installer Windows x64 e un'AppImage Linux x86_64; i tag beta
  vengono pubblicati come pre-release.
- Aggiunto l'installer Windows bilingue per utente, senza richiesta di privilegi
  amministrativi e con runtime Python incorporato.
- Aggiunta l'AppImage Linux portabile con logo, desktop entry e runtime Python
  incorporato.
- Unificato l'avvio desktop e le cartelle dati/log personali per macOS, Windows e
  Linux; nessun percorso contiene il nome o l'IP dell'ambiente di sviluppo.
- Su Windows la richiesta password SSH usa l'eseguibile U1FA in modalità interna:
  la password resta nell'ambiente temporaneo del processo, non compare nel comando
  e non viene salvata. Se manca OpenSSH Client viene mostrata un'istruzione chiara.
- Aggiunto un avviso visibile di beta privata e una checklist bilingue per i
  collaudatori.
- Confermata in tutte le distribuzioni l'installazione automatica protetta di
  `adaptive_pa_macro.cfg` e del relativo include, insieme al calibratore.
- Trasformata la configurazione stampante in un flusso esplicito di ripristino
  post-aggiornamento: reinstalla mod, macro e include soltanto su originali
  riconosciuti. Il nuovo firmware U1 1.6.0 resta bloccato in attesa di convalida.

## 1.6.0 — 2026-08-29

- Rimossa dal progetto e dalla distribuzione la vecchia bozza sperimentale
  Bespok3D: non era utilizzata dall'app standalone e poteva creare confusione.
- Aggiunto l'entrypoint macOS compilabile come vera applicazione grafica autonoma,
  con runtime Python incorporato, log e sandbox nelle cartelle personali.
- Aggiunto il generatore macOS che crea un DMG con l'app e il collegamento alla
  cartella Applicazioni; l'utente finale non deve aprire il Terminale né installare
  Python.
- Aggiunto un workflow GitHub Actions per produrre DMG separati Intel `x86_64` e
  Apple Silicon `arm64` e allegarli automaticamente alle release con tag.
- I file tecnici indispensabili continuano a essere validati separatamente nella
  cartella `vendor`; un eventuale plugin Bespok3D sarà un progetto futuro distinto.

## 1.5.0 — 2026-08-29

- Aggiunta l'app macOS `U1 Filament Automation.app`: avvia la GUI con doppio
  clic, trova automaticamente un Python 3.10 o superiore e apre il browser.
- Il launcher non contiene IP personali: usa la configurazione delle connessioni
  già salvata dall'utente e mantiene la sandbox in `Application Support`.
- Se U1FA è già in esecuzione, un nuovo doppio clic riapre semplicemente la pagina
  senza avviare una seconda istanza.
- Aggiunto alla home il comando bilingue `Chiudi applicazione / Close application`.
  La chiusura è bloccata durante una calibrazione, così il risultato PA non può
  andare perso interrompendo accidentalmente il monitor.
- Numero della versione visibile accanto al marchio Bottega3DLab.
- Documentata la prima apertura tramite `tasto destro → Apri` richiesta dalle
  build di test macOS non ancora firmate e notarizzate.

## 1.4.2 — 2026-08-29

- Quando U1FA AutoPA Mod è già completa, l'anteprima non mostra più password,
  checkbox o pulsante di applicazione: presenta soltanto l'esito del controllo e
  i pulsanti per tornare alla home o ripetere la verifica.
- Sostituita nella GUI la dicitura tecnica “catena già installata” con il nome
  pubblico `U1FA AutoPA Mod`.
- Il file rilevato viene descritto come “controllato” quando non deve essere
  sostituito, evitando un avviso inutilmente allarmante.

## 1.4.1 — 2026-08-29

- Il campo Spoolman può essere lasciato vuoto: l'app prova automaticamente il
  servizio sul computer corrente (`127.0.0.1`), gli endpoint dichiarati da
  Moonraker/PAXX e il servizio sulla U1 alla porta standard `7912`.
- Chiarito nella GUI che `127.0.0.1` significa sempre “questo computer” e non è
  l'indirizzo personale del computer di sviluppo.
- L'indirizzo Spoolman resta compilabile per consentire una configurazione
  manuale quando il servizio usa un host o una porta non standard.

## 1.4.0 — 2026-08-29

- Eliminata la dipendenza da un IP U1 inserito nel comando: al primo avvio la
  GUI chiede IP/hostname della stampante e indirizzo Spoolman.
- La verifica delle connessioni usa soltanto richieste di lettura, ricava
  automaticamente l'endpoint SSH `root@HOST` e non invia G-code.
- Gli indirizzi verificati vengono salvati nella configurazione personale
  dell'utente; password SSH e altri segreti non vengono mai memorizzati.
- Il comando `gui` accetta ora `--moonraker-url` e `--spoolman-url` come opzioni
  facoltative, mantenendole disponibili per utenti avanzati e automazioni.
- Aggiunta una pagina bilingue per modificare gli indirizzi quando cambia l'IP
  della U1 o quando Spoolman è fornito localmente, da PAXX o da un altro host.

## 1.3.2 — 2026-08-29

- Corretti i percorsi mostrati nella configurazione della stampante: la modalità
  italiana usa soltanto le etichette italiane e la modalità inglese soltanto le
  etichette inglesi, senza più mescolare le due lingue.
- Migliorato il titolo inglese della pagina in `Stock Snapmaker U1 setup`.
- Aggiunto sotto il campo SSH un promemoria bilingue della password predefinita
  `snapmaker`, senza precompilarla né salvarla.

## 1.3.1 — 2026-08-29

- Nome pubblico ufficiale della modifica: `U1FA AutoPA Mod`, sviluppata e
  integrata nel progetto di Ivan Riccelli / Bottega3DLab.
- `CHAIN v6` resta esclusivamente un identificatore tecnico interno per mantenere
  compatibili macro, file recuperati e comandi già validati.
- I crediti upstream di djsplice restano separati e riguardano il progetto
  Adaptive PA di partenza distribuito sotto GPLv3.
- GUI e README indicano una durata orientativa di circa 10 minuti e ricordano di
  non spegnere, riavviare o comandare la U1 durante la calibrazione.

## 1.3.0 — 2026-08-29

- GUI completa selezionabile in Italiano o English tramite i pulsanti IT/EN.
- Aggiunto un avviso obbligatorio con i due prerequisiti distinti sul display:
  `Settings → Maintenance → Advanced Mode` per Fluidd e
  `Settings → Maintenance → Root Access` per SSH.
- L'anteprima indica esplicitamente che l'installazione sostituisce il vero
  `/home/lava/klipper/klippy/extras/flow_calibrator.py`, solo dopo backup,
  controllo SHA-256, stato stampante inattivo e seconda conferma.
- Il monitor Spoolman è ora integrato nella GUI e attivo ogni 10 secondi: rileva
  anche bobine aggiunte manualmente dal sito Spoolman e crea automaticamente i
  profili mancanti nella cartella reale di Snapmaker Orca.
- Il monitor non sovrascrive profili esistenti e mantiene lo stato dei profili già
  gestiti, rispettando una successiva cancellazione manuale in Orca.
- Stato dell'ultima sincronizzazione visibile nella pagina iniziale e nuovo
  parametro `--sync-interval` (minimo 5 secondi).
- Aggiunti test locali per entrambe le lingue, prerequisiti stampante e creazione
  automatica di un profilo derivato da una bobina Spoolman esterna.

## 1.2.0 — 2026-08-29

- La GUI crea direttamente il nuovo profilo nella cartella reale di Snapmaker
  Orca: non è più necessario installare lo script di sincronizzazione precedente.
- La scrittura reale è limitata al profilo appena confermato; un profilo con lo
  stesso nome non viene mai sovrascritto. Rimane anche una copia nella sandbox.
- Al termine della calibrazione PA vengono aggiornati sia il profilo sandbox sia
  quello reale selezionato, creando il backup prima della modifica.
- Aggiunta alla GUI la configurazione iniziale U1 Stock con controllo in sola
  lettura, seconda conferma e password SSH non memorizzata.
- L'installatore completo gestisce `flow_calibrator.py`, la macro ULTRA v6 e
  l'include in `printer.cfg`; riconosce anche include glob come `*.cfg`.
- File sconosciuti, stato macchina attivo o cambiamenti fra anteprima e conferma
  bloccano ogni operazione. Scritture parziali vengono annullate con rollback.
- Nessun riavvio viene inviato automaticamente: dopo modifiche alla U1 resta
  obbligatorio lo spegnimento completo per 10–15 secondi.
- Test completamente locali per profilo Orca reale simulato, installazione,
  backup, rollback, script SSH e doppia conferma GUI.

## 1.1.1 — 2026-08-28

- Corretto il selettore colore che Chrome su macOS mostrava come una sottile
  striscia grigia nonostante il valore scelto fosse valido.
- Aggiunti campo HEX visibile, campione colore separato e sincronizzazione in
  tempo reale tra selettore, codice e anteprima.
- Verificato il caso reale rosa RGB `210,144,223` → `#D290DF` senza modifiche al
  valore inviato a Spoolman.

## 1.1.0 — 2026-08-28

- Aggiunta alla GUI la creazione completa della bobina: vendor, filamento e spool
  tramite gli endpoint REST ufficiali di Spoolman.
- Vendor e filamento corrispondenti vengono riutilizzati senza duplicarli; una
  bobina nuova viene invece creata esplicitamente per ogni conferma.
- Nuovo modulo di anteprima che mostra profilo Orca e base Snapmaker prima di
  qualsiasi scrittura; dati non supportati o base assente bloccano l'operazione.
- Ticket di conferma monouso contro doppi invii e ricaricamenti della pagina.
- Dopo la creazione, il profilo viene generato esclusivamente nella sandbox e la
  GUI passa direttamente alla selezione dello slot e alla calibrazione PA.
- Inserimento guidato di marca, materiale, nome tecnico, colore, densità, diametro,
  peso nominale/rimasto, tara, temperature, posizione e lotto.
- Aggiunti test con Spoolman simulato: nessuna scrittura su servizi reali, payload
  verificati, riuso degli oggetti e conferma monouso.
- Corretto il pacchetto installabile affinché includa anche il logo PNG.

## 1.0.1 — 2026-08-28

- Integrato il logo ufficiale U1FA scelto per il progetto, derivato dal marchio
  Bottega3DLab.
- Logo mostrato nell'intestazione di tutte le schermate e utilizzato come favicon.
- PNG con trasparenza reale incluso negli asset del pacchetto e verificato dai test.

## 1.0.0 — 2026-08-28

- Nuova interfaccia locale nel browser con selezione del profilo Spoolman,
  estrusore fisico 1–4, temperatura ed envelope U1 convalidato.
- Mapping protetto e visibile: slot fisico `1→0`, `2→1`, `3→2`, `4→3` per il
  parametro Klipper `EXTRUDER`.
- Doppia conferma tramite anteprima dei comandi prima dell'invio.
- Preflight obbligatorio: stampante inattiva, macro `APA_COIL_SET_ENVELOPE` e
  `APA_COIL_RUN_ULTRA` caricate, profilo esatto presente nella sandbox.
- Acquisizione automatica della nuova suite completa e aggiornamento del profilo
  selezionato, con backup, scrittura atomica, PA ponti e nessuna scrittura nei
  profili Orca reali.
- Server vincolato a `127.0.0.1`, token di sessione e blocco degli input fuori
  intervallo.

## 0.9.3 — 2026-08-28

- Corretto `adaptive_pressure_advance_bridges`: è un valore numerico, non un
  interruttore booleano.
- Il valore ponti viene ora calcolato automaticamente come metà del fallback PA
  statico, arrotondato a sei decimali, seguendo il punto iniziale consigliato da
  OrcaSlicer.
- Per il Deeplee PLA PRO RAPID BLUE calibrato a `0.013635`, il valore ponti è
  `0.006818`.

## 0.9.2 — 2026-08-28

- Corretto il riepilogo di `pa-profile`, `pa-auto` e `pa-latest`: quando viene
  indicato `--profile-name`, l'associazione è dichiarata esplicitamente e un
  eventuale ID bobina precedente rimasto nella cache Moonraker non viene più
  mostrato come se avesse scelto il profilo.
- Nessun cambiamento ai valori PA già calcolati e nessuna necessità di ripetere
  la calibrazione.

## 0.9.1 — 2026-08-28

- Nuovo comando di recupero `pa-latest`: legge l'ultima suite completa ancora
  presente nella cache Moonraker senza richiedere una nuova calibrazione.
- Controllo dell'età tramite timestamp Moonraker; risultati troppo vecchi o con
  orologio incoerente vengono bloccati.
- Possibilità di indicare esplicitamente il profilo di destinazione quando il nome
  generico restituito dal firmware non coincide con il nome tecnico Spoolman.
- Il recupero usa soltanto `GET /server/gcode_store`, non invia G-code e mantiene
  tutte le protezioni sandbox, backup e scrittura atomica della v0.9.0.
- Aggiunti test di recupero completo, timestamp, destinazione esplicita e blocco
  della scrittura reale prima di qualsiasi collegamento.

## 0.9.0 — 2026-08-28

- Nuovo comando `pa-auto`: monitora in sola lettura la cache ufficiale delle
  risposte G-code Moonraker e riconosce automaticamente una nuova suite ULTRA v6.
- Usa esclusivamente `GET /server/gcode_store`; non apre SSH, non invia G-code e
  non avvia, interrompe o riavvia la stampante.
- Tutti i messaggi già presenti all'avvio vengono marcati come vecchi e ignorati:
  una calibrazione precedente non può essere riapplicata per errore.
- Rilevamento incrementale compatibile con lo scorrimento FIFO della cache; perdita
  di continuità o azzeramento della coda bloccano l'operazione.
- Una suite incompleta non produce file e resta in attesa dei cinque punti.
- Al completamento riusa l'associazione sicura Spoolman → profilo Orca della v0.8,
  con backup, scrittura atomica e sandbox separata.
- La scrittura reale continua a essere bloccata prima di qualsiasi connessione se
  mancano contemporaneamente `--apply` e `--confirm-orca-write`.
- Aggiunti test con cache vecchia più calibrazione nuova, coda invariata,
  scorrimento FIFO, discontinuità e verifica dell'unico endpoint HTTP utilizzato.

## 0.8.0 — 2026-08-28

- Nuovo comando `pa-profile`: legge un log ULTRA v6 già salvato, estrae i cinque
  punti e li associa automaticamente al profilo Orca derivato da Spoolman.
- Associazione prioritaria tramite `Spoolman id` presente nel log; ripiego sul nome
  del filamento consentito soltanto quando individua un unico profilo.
- Ambiguità, bobina assente, profilo mancante e JSON non valido bloccano ogni
  scrittura invece di scegliere automaticamente un risultato incerto.
- Aggiornamento limitato ai sei campi Pressure Advance ufficiali di OrcaSlicer;
  tutti gli altri valori del profilo vengono conservati.
- La mediana dei cinque punti viene salvata come fallback PA statico, mentre le
  cinque righe `PA,flusso,accelerazione` formano il modello Adaptive PA.
- Anteprima predefinita senza alterazione di contenuto, hash o data del profilo.
- Applicazione con backup datato in `.u1fa/backups`, JSON validato e sostituzione
  atomica; un secondo passaggio identico non riscrive e non crea altri backup.
- Test completo in sandbox: nessuna scrittura nella cartella Orca reale e nessun
  collegamento alla stampante.

## 0.7.0 — 2026-08-28

- Nuovo comando `watch`: sorveglia Spoolman e crea automaticamente soltanto i
  profili Orca mancanti quando vengono aggiunte nuove bobine.
- Monitoraggio idempotente: nessun profilo esistente viene modificato o sovrascritto.
- Stato locale atomico: un profilo eliminato volontariamente da Orca non viene
  ricreato automaticamente dal ciclo successivo.
- Sandbox obbligatoriamente separata da Orca disponibile anche per il monitoraggio.
- Scrittura reale ancora protetta da `--apply` più `--confirm-orca-write`.
- Rilevamento opzionale di Spoolman dalla configurazione Moonraker o dalla stessa U1;
  supporta installazioni esterne/PAXX senza richiederle sulla U1 Stock.
- Nessun collegamento SSH e nessuna modifica alla stampante durante `sync` o `watch`.

## 0.6.1 — 2026-08-28

- Corretto un errore nella documentazione: la U1 reale usata per la verifica è
  Stock e non ha PAXX installato.
- `/home/lava/printer_data/config` è trattato come percorso configurazione
  Klipper/Moonraker osservato sulla U1 Stock, non come prova della presenza di PAXX.
- Chiarito che l'app è standalone; PAXX e Bespok3D restano soltanto compatibilità
  future e opzionali.

## 0.6.0 — 2026-08-28

- `printer-check` controlla ora l'intera catena Adaptive PA in sola lettura.
- Aggiunta validazione SHA-256 esatta di
  `/home/lava/printer_data/config/adaptive_pa_macro.cfg`.
- Aggiunta verifica Moonraker che `APA_COIL_RUN_ULTRA` sia realmente caricata da
  Klipper, non soltanto presente sul disco.
- La catena è completa solo con calibratore CHAIN v6, macro ULTRA v6 e macro runtime
  caricata; file assenti o sconosciuti restano bloccati.
- Percorso della macro verificato sulla U1 Stock reale dell'autore senza alcuna
  scrittura.

## 0.5.2 — 2026-08-28

- Aggiunta l'opzione `--ask-ssh-password` per chi non vuole autorizzare una chiave
  permanente sulla stampante.
- Password richiesta in modo nascosto, mai inserita negli argomenti del processo e
  mai salvata nei file; viene mantenuta soltanto durante il comando corrente.
- Autenticazione password limitata a un tentativo e helper temporaneo eliminato
  immediatamente dopo ogni collegamento SSH.
- La modalità predefinita continua a rifiutare richieste interattive impreviste.

## 0.5.1 — 2026-08-28

- Corretto il controllo dello stato proprietario Snapmaker: il firmware U1 espone
  `MachineMainState.IDLE` tramite Moonraker come valore numerico `0`.
- `printer-check` accetta esclusivamente `0` oppure `IDLE` come stato macchina
  inattivo e continua a bloccare tutti gli stati numerici da `1` a `13`.
- Aggiunti test sul valore reale osservato sulla U1 e su tutti gli stati macchina
  attivi definiti dal firmware ufficiale Snapmaker.

## 0.5.0 — 2026-08-28

- Nuovi comandi `printer-check`, `printer-install` e `printer-restore`.
- Installazione standalone del `flow_calibrator.py` CHAIN v6 recuperato dal backup.
- Controllo obbligatorio di Klipper, `print_stats`, virtual SD, `idle_timeout` e
  stato macchina Snapmaker tramite Moonraker.
- Blocco completo quando la U1 stampa, è in pausa o il firmware è sconosciuto.
- Doppia conferma obbligatoria per ogni scrittura reale sulla stampante.
- Backup esclusivo datato, scrittura temporanea, sostituzione atomica e verifica
  SHA-256 mantenendo permessi e proprietario del file originale.
- Controllo sintattico Python prima della sostituzione.
- Nessun soft restart automatico: il master backup dimostra che sulla U1 non
  ricarica questo modulo; viene richiesto un power cycle di 10–15 secondi.
- Ripristino compatibile con i backup creati dall'app e con il backup storico
  `flow_calibrator.py.BACKUP_ORIGINALE_20260824`.
- Sandbox stampante locale che non apre connessioni SSH o HTTP.
- Asset originali e v6 incorporati nel pacchetto con hash verificato a runtime.

## 0.4.0 — 2026-08-28

- Recuperato dai progetti salvati il pacchetto completo `APA_CHAIN_v6_SAFE.zip`.
- Conservati senza modifiche macro v6, `flow_calibrator.py` v6, copia originale,
  diff e note, con SHA-256 verificabili.
- Nuovo parser offline `pa-parse`: estrae cinque punti PA da un log già salvato,
  produce le righe per la tabella Adaptive PA e calcola la mediana di fallback.
- Il parser non contatta stampante, Moonraker, Spoolman o Snapmaker Orca.
- Aggiunta la sorgente sperimentale del plugin Bespok3D; non è ancora pubblicata né
  installabile perché identità repository e adapter U1 devono essere validati.
- Test che applica il diff alla copia originale e ricostruisce esattamente la v6.
- Corretto il documento di recupero che dichiarava erroneamente mancanti i file v6.

## 0.3.2 — 2026-08-28

- `sync --apply` da solo viene bloccato per impedire scritture accidentali nei
  profili reali di Snapmaker Orca.
- Nuovo `--sandbox-dir`: genera i JSON in una cartella di prova separata.
- La scrittura reale richiede una seconda conferma esplicita.
- Rimossa dall'anteprima l'indicazione che invitava ad aggiungere semplicemente
  `--apply`.

## 0.3.1 — 2026-08-27

- Correzione basata sull'anteprima reale delle nove bobine dell'utente.
- Il nome registrato in Spoolman resta la sorgente del profilo Orca.
- Rimossi vendor e materiale duplicati, per esempio `Deeplee ... DEEPLEE ...` e
  `R3d R3D ...`.
- Rimossa l'aggiunta automatica di `PLA Plus` ai Deeplee Rapid quando Spoolman
  dichiara il materiale come `PLA`.
- Il controllo dei profili esistenti ignora le sole differenze di maiuscole e
  minuscole, senza bloccare profili realmente diversi.

## 0.3.0 — 2026-08-27

- Ripristinata integralmente la logica del precedente
  `spoolman_to_snapmaker_orca_v2.py` per la scelta dei profili base Snapmaker.
- Nuovo comando `sync`: anteprima predefinita e creazione esplicita con `--apply`.
- Generazione dei file Orca `.json` e `.info` con nome e colore da Spoolman.
- Nessuna sovrascrittura: i profili con lo stesso nome vengono lasciati intatti.
- I profili soltanto simili non bloccano la creazione; i doppioni possono essere
  eliminati direttamente nello slicer.
- Adozione del suffisso reale `@Snapmaker U1 (0.4 nozzle)` osservato nei profili.
- Riconoscimento sicuro di maiuscole, punteggiatura e ordine diverso delle parole.
- Nuovi stati `EQUIVALENTE` e `AMBIGUO`.
- `PLA` e `PLA+` restano materiali distinti.
- Soglia dei profili simili resa più conservativa per non confondere i colori.
- Test sui nove abbinamenti reali osservati nel report dell'utente.
- `doctor` e `sync` restano in sola lettura; soltanto `sync --apply` crea file
  nuovi senza sovrascrivere quelli esistenti.

## 0.2.0 — 2026-08-28

- Pulizia automatica dei nomi duplicati provenienti da Spoolman.
- Confronto in sola lettura con i profili JSON esistenti.
- Stati `ESISTE`, `SIMILE` e `MANCANTE`.
- Report JSON con contatori espliciti delle scritture, tutti impostati a zero.
- Test di non alterazione: contenuto, SHA-256 e data del profilo restano invariati.
- Nessuna funzione di scrittura nella cartella Snapmaker Orca.

## 0.1.0 — 2026-08-27

- Prima diagnostica in sola lettura.
- Rilevamento multipiattaforma delle cartelle Snapmaker Orca.
- Collegamento agli endpoint REST vendor, filament e spool di Spoolman.
- Ricerca dello Spoolman locale su porta 7912.
- Estrazione di possibili URL Spoolman dalla configurazione Moonraker.
- Anteprima deduplicata dei profili tecnici per filamento e ugello.
- Aggiunti test automatici, licenza GPL v3 e attribuzioni upstream.

La versione 0.1.0 non incorporava ancora il modulo Adaptive PA; l'integrazione
successiva mantiene licenza, crediti e tracciabilità delle modifiche.

