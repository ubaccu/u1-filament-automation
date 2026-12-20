# U1FA 2.0.21-RC5: verifica del mirror / mirror acceptance test

## Italiano

1. Chiudi la RC4 e i due slicer. Prima della prova conserva una copia delle due cartelle dei preset utente, compreso lo storico del mirror nella cartella filamenti di OrcaSlicer standard. Non occorre toccare la stampante.
2. Avvia la RC5 e apri **Gestisci profili Orca Slicer**. Sul preset Bianco già gestito, verifica che l'anteprima non segnali più un cambio di materiale o compatibilità se la base e lo storico sono verificabili. Premi **Sincronizza ora**, prima di fare altre modifiche: la prima registrazione conserva le impostazioni preesistenti di ciascuno slicer.
3. Per provare il verso OrcaSlicer → Snapmaker Orca, modifica un solo valore come la **portata volumetrica massima** nella variante **Direct Drive Standard** di OrcaSlicer. Salva il preset, chiudi lo slicer, sincronizza e verifica il nuovo valore in Snapmaker Orca. Non avviare una calibrazione per questa prova.
4. Per il verso opposto, ripeti con una modifica dello stesso campo in Snapmaker Orca, dopo aver verificato il primo verso. Controlla in OrcaSlicer che sia cambiata solo la variante Standard; la variante High Flow deve rimanere invariata. I due identificativi e le maschere testine non devono cambiare.
5. Con il collegamento automatico a Spooler disattivato, apri **Verifica tutti i collegamenti** nella stessa pagina. La verifica manuale non attiva Spooler e non modifica i dati Spoolman; un'eventuale riparazione va selezionata e confermata separatamente.
6. Se un preset non ha uno storico verificabile o compare un conflitto, non sostituire i preset o la maschera delle testine per forzarlo. Il blocco protegge i dati dei due slicer.

## English

1. Close RC4 and both slicers. Back up both user preset folders, including the mirror history in the standard OrcaSlicer filament folder. No printer connection or update is needed.
2. Start RC5 and open **Manage Orca Slicer profiles**. If the stock parent and history can be verified, the already managed White preset should no longer show a material or compatibility change. Click **Sync now** before making any more edits: initial tracking keeps each slicer's existing values.
3. To verify OrcaSlicer → Snapmaker Orca, edit one shared value such as **maximum volumetric speed** in OrcaSlicer's **Direct Drive Standard** variant. Save, close the slicer, sync and check the new value in Snapmaker Orca. Do not start a calibration for this test.
4. Verify the reverse direction by changing the same field in Snapmaker Orca after the first direction passes. Only the Standard variant in OrcaSlicer should change; High Flow must stay unchanged. Both identifiers and explicit toolhead masks must also stay unchanged.
5. With automatic Spooler linking off, open **Check all filament links** on the same page. This audit neither enables the plugin nor changes Spoolman data. A repair still requires separate selection and confirmation.
6. If the preset history cannot be verified or a conflict is reported, do not overwrite either preset or change toolhead masks to force a sync.
