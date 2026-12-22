<div align="center">

# U1 Filament Automation

### Spoolman → Snapmaker Orca → Adaptive Pressure Advance

**Companion desktop per Snapmaker U1 by Bottega3DLab**  
Gestisce bobine reali, genera o riutilizza in sicurezza i profili Snapmaker Orca, può sincronizzare i profili verificati in entrambe le direzioni con OrcaSlicer standard, guida la calibrazione Adaptive PA e mantiene gli aggiornamenti dell'app separati dal firmware della stampante.

[![Release v2.0.21](https://img.shields.io/badge/release-v2.0.21-blue)](https://github.com/ubaccu/u1-filament-automation/releases/tag/v2.0.21)
![Piattaforme](https://img.shields.io/badge/platform-macOS%20%7C%20Windows%20%7C%20Linux-4c8bf5)
![Licenza](https://img.shields.io/badge/license-GPL--3.0-blue)
![Stato](https://img.shields.io/badge/status-stabile-brightgreen)
[![Discord](https://img.shields.io/badge/Discord-Entra%20nella%20Community-5865F2?logo=discord&logoColor=white)](https://discord.gg/VVf7ubPdAT)

**[Scarica U1FA 2.0.21](https://github.com/ubaccu/u1-filament-automation/releases/tag/v2.0.21)** · **[Segnala un bug](https://github.com/ubaccu/u1-filament-automation/issues/new/choose)** · **[Documentazione](docs/INSTALLAZIONE_STAMPANTE.md)** · **[English](README.md)**

<a href="https://www.buymeacoffee.com/riccelliiv9" target="_blank" rel="noopener noreferrer"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me a Coffee" height="50"></a>

</div>

## Novità della 2.0.21

- **Mirror bidirezionale opzionale** tra Snapmaker Orca e OrcaSlicer standard. Le modifiche ai parametri condivisi dei profili verificati passano in entrambi i sensi; i conflitti non vengono sovrascritti.
- **Verifica Spoolman anche senza Spooler.** Il controllo manuale distingue collegamenti corretti, errati, ambigui e non verificabili. Le eventuali correzioni richiedono conferma.
- **Preset Silk e multicolore per U1 0,4 mm.** La creazione usa una base PLA verificata per la U1, non il preset generico A250/A350. I preset già esistenti non vengono riscritti automaticamente.
- **Firmware e Adaptive PA invariati.**

**Se aggiorni dalla 2.0.20:** un mirror già attivo ora può propagare anche verso Snapmaker Orca. Chiudi entrambi gli slicer e conserva un backup dei preset prima dell’aggiornamento. Se non vuoi la sincronizzazione bidirezionale, disattiva il mirror. Vedi il [changelog](CHANGELOG.md).

## Novità della 2.0.20

Durante la creazione o il mirror verso OrcaSlicer standard, U1FA completa la maschera delle quattro testine nei profili Snapmaker U1 Standard da 0,4 mm idonei. Conserva le maschere esplicite e segnala nuove restrizioni in conflitto con il preset di destinazione. Vedi il [changelog](CHANGELOG.md).

## Novità della 2.0.19

U1FA 2.0.19 abilita dalla GUI la prima installazione protetta sulla Snapmaker U1 con firmware ufficiale `2.2.0.262_20261207151246`. Puoi partire senza PAXX, Bespok3D, macro APA o include preesistenti.

- Il controllo SSH verifica build e SHA-256 dei componenti distribuiti da Snapmaker. La configurazione stock e la variante personalizzata già verificata seguono percorsi distinti. Le combinazioni sconosciute restano bloccate.
- Dopo conferma, l’installer crea la macro 220 e aggiunge l’include mancante prima del blocco `SAVE_CONFIG`, preservandone i dati. Conserva backup verificati dei file sostituiti e ripristina le scritture completate se la transazione fallisce.
- Le installazioni 2.0.18 già riconosciute restano compatibili. Il calibratore e la macro 220 conservano la correzione termica e il comportamento Adaptive PA della 2.0.18.
- La RC1 è stata collaudata su una U1 con firmware 2.2.0.262. La suite contiene 141 test di regressione, inclusi prima installazione, migrazioni e rollback.

---

## Cos'è U1FA?

U1 Filament Automation è un'applicazione desktop community indipendente per **Snapmaker U1**. Collega i dati filamento presenti in **Spoolman** ai profili utente di **Snapmaker Orca**, poi guida la calibrazione **Adaptive Pressure Advance** e salva il risultato validato nel profilo selezionato dopo aver creato un backup.

Il repository pubblico è il canale ufficiale per **distribuzione, documentazione e supporto**. Lo sviluppo viene mantenuto separatamente. Le release pubbliche includono installer per le piattaforme supportate, checksum SHA-256 e un archivio sorgente GPL corrispondente alla stessa versione.

## Funzioni principali

- **Workflow Spoolman reale** — crea o riutilizza vendor e filamenti, poi crea bobine reali con colore, peso, tara, temperature, posizione di stoccaggio e lotto.
- **Bobine mono e multicolore** — da 2 a 8 colori HEX vengono mantenuti nel profilo Orca generato.
- **Interfaccia IT/EN persistente** — la lingua scelta viene ricordata anche dopo la chiusura e il riavvio di U1FA.
- **Selettore calibrazione alfabetico con colore** — i profili/bobine sono ordinati A → Z e mostrano le informazioni colore salvate in Spoolman.
- **Rilevamento automatico U1** — il primo setup può rilevare in rete locale un endpoint Snapmaker U1/Moonraker compatibile tramite controlli in sola lettura prima di salvare qualsiasi configurazione.
- **Scelta automatica del profilo base Snapmaker Orca** — materiale e nome tecnico determinano il profilo compatibile.
- **Gestione anti-doppione dei profili** — un profilo esatto già esistente viene riutilizzato; anche un singolo profilo legacy equivalente riconosciuto in modo prudente può essere riutilizzato senza crearne un secondo.
- **Envelope di calibrazione specifico per filamento** — la modalità automatica legge il flusso volumetrico massimo ereditato da Orca e può applicare limiti produttore più prudenziali.
- **Workflow Adaptive PA** — calibrazione guidata, recupero risultati, backup profilo e scrittura automatica PA.
- **Compatibilità Snapmaker Orca 2.4** — Snapmaker ha nascosto dalla GUI i controlli Adaptive PA, ma configurazione e logica di slicing restano presenti; U1FA abilita direttamente `adaptive_pressure_advance` e salva il modello calibrato nel profilo filamento.
- **Scelta chiara dopo la creazione** — dopo aver creato una bobina puoi calibrarla subito oppure crearne altre e usare successivamente la coda multi-bobina.
- **Coda sequenziale 2–4 bobine** — prepara più bobine e le calibra rigorosamente una alla volta, salvando ogni profilo prima di passare alla successiva e fermandosi al primo errore.
- **Orca Slicer standard opzionale** — Snapmaker Orca resta lo slicer principale; se Orca Slicer standard viene rilevato in modo univoco puoi attivare esplicitamente un mirror protetto dei profili U1FA.
- **Controllo configurazione stampante** — installazione e ripristino di U1FA AutoPA Mod protetti da validazione file, controllo stato stampante e conferme esplicite.
- **Updater integrato** — seleziona il pacchetto corretto per la piattaforma e lo verifica tramite SHA-256. Aggiornare U1FA **non aggiorna il firmware U1**.

## Download

Apri **[GitHub Releases](https://github.com/ubaccu/u1-filament-automation/releases)** e scegli il pacchetto corretto:

| Piattaforma | Pacchetto | Note |
|---|---|---|
| macOS Apple Silicon | `macOS-arm64.dmg` | Mac Apple Silicon |
| macOS Intel | `macOS-x86_64.dmg` | Mac Intel |
| Windows | `Windows-x64-Setup.exe` | Windows 10/11 x64 |
| Linux | `Linux-x86_64.AppImage` | AppImage x86_64 |
| Sorgente | `Source.zip` | Sorgente GPL corrispondente alla versione |

Ogni release include anche **`SHA256SUMS.txt`**.

### Primo avvio su macOS

Le build macOS attuali non sono notarizzate da Apple. Dopo aver trascinato **U1 Filament Automation** in **Applicazioni**, al primo avvio usa **tasto destro / Control-click → Apri → Apri**. Se macOS continua a bloccarla, vai in **Impostazioni di Sistema → Privacy e Sicurezza → Apri comunque**.

### Linux

```bash
chmod +x U1-Filament-Automation-*-Linux-x86_64.AppImage
./U1-Filament-Automation-*-Linux-x86_64.AppImage
```

`openssh-client` serve soltanto per le operazioni protette di configurazione stampante.

## Come funziona

> **IMPORTANTE — Snapmaker Orca 2.4:** non vedrai più il pulsante/interruttore grafico di **Adaptive Pressure Advance** nello slicer. Snapmaker lo ha nascosto dall'interfaccia, ma la funzione resta nel motore di slicing. Dopo la calibrazione U1FA scrive direttamente nel profilo filamento `adaptive_pressure_advance = 1` e il modello Adaptive PA calibrato. Quindi **Adaptive PA può essere attiva e funzionare anche se nello slicer non compare alcun toggle dedicato**. La validazione su U1 reale ha confermato valori `pressure_advance` dinamici durante la stampa.

### Adaptive PA — dimostrazione su U1 reale

🎥 **[Guarda la dimostrazione su stampante reale](https://github.com/ubaccu/u1-filament-automation/releases/download/v2.0.0/U1FA-2.0-Adaptive-PA-Dynamic-Demo.mp4)** — registrata su una Snapmaker U1 fisica. Nella console Fluidd/Klipper si vedono i valori `pressure_advance` cambiare dinamicamente durante la stampa anche se il controllo Adaptive PA dedicato è nascosto nell'interfaccia di Snapmaker Orca 2.4.

1. Inserisci o seleziona la bobina fisica in U1FA.
2. U1FA crea o riutilizza vendor e filamento in Spoolman, quindi crea la bobina.
3. Crea il relativo profilo utente Snapmaker Orca soltanto se serve. I profili esatti già esistenti vengono riutilizzati; anche un singolo profilo legacy equivalente riconosciuto in sicurezza può essere riutilizzato.
4. Dopo la creazione scegli se **calibrare subito quella bobina** oppure **crearne altre e calibrare 2–4 bobine in sequenza più tardi**.
5. U1FA calcola l'envelope consigliato partendo dal limite di flusso volumetrico ereditato dal profilo e mostra velocità, flussi e operazioni previste prima della conferma.
6. A calibrazione conclusa crea un backup del JSON Orca e scrive i valori PA validati nello stesso profilo.
7. Nella coda multi-bobina U1FA aspetta che la stampante torni inattiva prima della calibrazione successiva. La coda si ferma se la U1 non torna pronta o se un profilo o il trasferimento fallisce. Se il PA è stato salvato ma il mirror non riesce, riprova solo il trasferimento del PA dalla pagina del risultato, senza ristampare.
8. Il mirror opzionale sincronizza le impostazioni condivise dei profili U1FA verificati fra Snapmaker Orca e OrcaSlicer standard. Se cambi lo stesso parametro in modi diversi, il mirror segnala il conflitto senza sovrascriverlo. Snapmaker Orca resta il riferimento per creare i profili e per la calibrazione.

**Passare da Snapmaker Orca a OrcaSlicer.** In U1FA apri **Gestisci profili Orca Slicer**, verifica la cartella e l’anteprima, poi seleziona **Abilita mirror Orca Slicer**. U1FA copia i profili filamento compatibili del tuo inventario, inclusi i valori ereditati e il modello Adaptive PA salvato. Da quel momento **Crea bobina** prepara il profilo anche in OrcaSlicer. Se usi Spooler, scegli **Collega automaticamente i filamenti a Spooler**. Puoi disattivare il mirror quando vuoi e continuare a usare le copie già trasferite.

Per l'uso normale è consigliata la modalità **Automatico dal profilo filamento**. La modalità manuale avanzata resta disponibile per utenti esperti.

## Sicurezza progettata nell'app

U1FA può modificare file di configurazione della stampante e può avviare movimenti e riscaldamento durante la calibrazione, quindi le protezioni sono volutamente rigide:

- i controlli stampante iniziano in modalità **sola lettura**;
- firmware e file sconosciuti vengono bloccati;
- le modifiche richiedono conferma esplicita e stampante completamente inattiva;
- i file originali vengono validati e viene creato un backup prima della sostituzione;
- i profili Orca esistenti non vengono sovrascritti durante la creazione bobina/profilo;
- i profili Orca vengono salvati prima di scrivere i valori PA;
- la password SSH non viene memorizzata;
- gli aggiornamenti dell'app vengono verificati tramite dimensione e SHA-256;
- aggiornare U1FA non installa né modifica il firmware Snapmaker U1;
- durante il setup U1FA non esegue riavvii automatici della stampante.

Durante una calibrazione lascia U1FA aperta e Snapmaker Orca chiuso. Non inviare comandi non collegati al test da Fluidd o dal touchscreen.

## Prima configurazione della U1

Prima della configurazione protetta abilita dal touchscreen:

1. **Impostazioni → Manutenzione → Modalità avanzata → Accetto → Abilita**
2. **Impostazioni → Manutenzione → Accesso Root → Accetto → Apri**

Poi usa **Controlla configurazione stampante** dentro U1FA. L'app può prima rilevare automaticamente in rete locale l'endpoint U1/Moonraker tramite controlli in sola lettura; la configurazione manuale resta disponibile. Dopo ogni aggiornamento firmware U1, esegui nuovamente il controllo prima di calibrare.

### Compatibilità firmware

- **Snapmaker 2.2.0.262** · U1FA 2.0.19 abilita dalla GUI la prima installazione protetta sulla Snapmaker U1 con firmware ufficiale `2.2.0.262_20261207151246`. Puoi partire senza PAXX, Bespok3D, macro APA o include preesistenti. [Dettagli / Details](docs/COMPATIBILITA_FIRMWARE.md).
- **Snapmaker 1.5.2 e 2.0.0.205** · Restano disponibili i percorsi protetti specifici per le configurazioni già convalidate.
- **PAXX 12-21, 12-22 e 12-24** · Ogni build richiede la propria combinazione di versione e hash. Le configurazioni sconosciute restano bloccate.

Guide complete:

- [Installazione e ripristino della stampante](docs/INSTALLAZIONE_STAMPANTE.md)
- [Compatibilità firmware U1](docs/COMPATIBILITA_FIRMWARE.md)
- [Aggiornamenti dell'app](docs/AGGIORNAMENTI_APP.md)
- [Supporto e segnalazione bug](SUPPORT.it.md)

## Famiglie profilo filamento supportate

U1FA genera profili filamento per **Snapmaker U1 con ugello 0,4 mm**. Le famiglie supportate includono varianti PLA/PETG, **ASA**, **ABS**, **TPU**, **PEBA 90A** e **PLA Rainbow**.

ASA e ABS usano le basi ufficiali `Snapmaker ASA @U1` e `Snapmaker ABS @U1`. TPU, PEBA 90A e PLA Rainbow usano le rispettive basi ufficiali U1 0,4 mm. I valori iniziali della schermata nuova bobina seguono i preset Snapmaker 2.4.0; l'envelope Adaptive PA continua invece a essere calcolato dal `filament_max_volumetric_speed` del profilo reale.

Su firmware U1 2.0.0.205, TPU e PEBA usano inoltre l'intervallo K **0,15–0,45** previsto dalla tabella filamenti del firmware, invece dell'intervallo PLA/PETG predefinito 0,005–0,040. PLA Rainbow usa il normale intervallo 0,005–0,040.

I nuovi preset 2.4.0 disponibili soltanto per ugelli 0,2/0,6/0,8 mm non vengono dichiarati supportati da U1FA. I preset di **processo/stampa** di Orca non richiedono una calibrazione PA separata: U1FA calibra e aggiorna il profilo **filamento**.

Esempi:

- PLA standard → **Snapmaker PLA Basic**
- PLA Rapid / Hyper / High Speed / HS / HF → **Snapmaker PLA SnapSpeed**
- PLA Silk → **Snapmaker PLA Silk**
- famiglie PETG → relativo profilo compatibile **Snapmaker PETG**
- ASA → **Snapmaker ASA @U1**
- ABS → **Snapmaker ABS @U1**
- TPU → **Snapmaker TPU @U1 0.4 nozzle**
- PEBA 90A → **Snapmaker PEBA 90A @U1 0.4 nozzle**
- PLA Rainbow → **Snapmaker PLA Rainbow @U1 0.4 nozzle**

Per **PLA Rapid**, U1FA usa la famiglia rapida per scegliere **Snapmaker PLA SnapSpeed**, ma salva in Spoolman il materiale runtime canonico **PLA**. Il marker **RAPID** viene mantenuto nel nome tecnico quando serve, così Snapmaker Orca/U1 restano allineati sul tipo `PLA` senza perdere il routing SnapSpeed nelle sincronizzazioni successive.

Il riconoscimento dei profili equivalenti è volutamente prudente. Se U1FA trova più di un profilo equivalente, blocca la scelta automatica invece di indovinare.

## Supporto e segnalazione bug

Hai trovato un bug? Usa **[GitHub Issues](https://github.com/ubaccu/u1-filament-automation/issues/new/choose)** e indica versione U1FA, sistema operativo, versione firmware U1, versione Snapmaker Orca, cosa ti aspettavi, cosa è successo e, quando utili, screenshot o log ripuliti da dati sensibili.

Per problemi di sicurezza non pubblicare credenziali, indirizzi IP privati, log completi o dati personali. Segui invece [SECURITY.md](.github/SECURITY.md).

Consulta [SUPPORT.it.md](SUPPORT.it.md) per la procedura completa.

## Privacy

U1FA è pensato per uso locale. Le credenziali non vengono memorizzate e indirizzi o dati bobina non vengono inviati a Bottega3DLab. L'accesso di rete viene usato solo per i servizi configurati dall'utente e per il canale pubblico degli aggiornamenti dell'app.

## Licenza e crediti

U1 Filament Automation è distribuito sotto **GNU General Public License v3.0**. Vedi [LICENSE](LICENSE) e [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

L'integrazione Adaptive PA deriva da [U1 Adaptive Pressure Advance Auto Calibration](https://github.com/djsplice/u1-adaptive-pa-autocal) di djsplice e contributori, anch'esso distribuito sotto GNU GPL v3.0. Restano inoltre i crediti al calibratore Snapmaker U1, OrcaSlicer Adaptive Pressure Advance e al lavoro metodologico upstream indicato nelle note di terze parti.

Klipper, firmware Snapmaker, Moonraker, OrcaSlicer e Spoolman mantengono le rispettive licenze. Questo progetto non li rilicenzia.

## Disclaimer

U1FA è software community indipendente per calibrazione e sperimentazione. **Non è affiliato né approvato da Snapmaker, OrcaSlicer o dagli altri progetti citati.**

Usalo soltanto su una stampante di tua proprietà o per la quale sei autorizzato. Conserva backup verificati, assicurati che la stampante sia inattiva prima della configurazione, sorveglia le calibrazioni e fermati se qualcosa non è chiaro. Il software viene fornito **senza garanzia**, come previsto dalle sezioni 15 e 16 della GPLv3.
