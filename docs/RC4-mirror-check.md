# U1FA 2.0.21-RC4: collaudo del mirror / mirror acceptance test

## Italiano

1. Prima di aprire la RC4, chiudi entrambe le versioni di Orca. Salva una copia delle due cartelle dei preset utente e dello storico `.u1fa` nella cartella filamenti di OrcaSlicer standard. Non occorre collegare o aggiornare la stampante.
2. In U1FA, apri **Gestisci profili Orca Slicer** e verifica l’account selezionato. Il mirror deve essere attivo. Un preset già gestito, con portata cambiata soltanto in OrcaSlicer standard, deve risultare **OrcaSlicer → Snapmaker Orca** nell’anteprima, a meno che il monitor non l’abbia già sincronizzato.
3. Premi **Sincronizza ora**, riapri Snapmaker Orca e controlla portata, temperatura, flow ratio e Adaptive PA del preset. L’anteprima Adaptive PA in U1FA deve mostrare la nuova portata senza dover avviare la calibrazione. La temperatura della calibrazione rimane quella che scegli nell’anteprima.
4. Per verificare l’altra direzione, modifica un solo parametro condiviso in Snapmaker Orca, salvalo, chiudi lo slicer e sincronizza. Riapri OrcaSlicer standard e verifica il valore.
5. Se l'anteprima segnala un conflitto, esamina entrambi i valori e scegli quale mantenere prima di sincronizzare di nuovo. Non cancellare nessuno dei due preset per risolverlo; non allargare le maschere delle testine.
6. In **Verifica tutti i collegamenti**, controlla lo stato per ciascun filamento. Un collegamento non identificabile in modo univoco non è riparabile automaticamente. Per provare la diagnosi non occorre modificare Spoolman.

## English

1. Close both slicers and back up both user preset folders, including the `.u1fa` history in the standard OrcaSlicer filament folder. No printer connection or update is needed.
2. Open **Manage Orca Slicer profiles** in U1FA and check the account and mirror status. A managed preset whose volumetric limit changed only in standard OrcaSlicer should show **OrcaSlicer → Snapmaker Orca** unless the monitor already synced it.
3. Click **Sync now**, reopen Snapmaker Orca and check volumetric flow, temperature, flow ratio and Adaptive PA. The U1FA Adaptive PA preview should show the updated volumetric limit without running a calibration. Calibration temperature is still the temperature selected in preview.
4. Verify the other direction by changing one shared setting in Snapmaker Orca. Save, close the slicer, sync and reopen standard OrcaSlicer to check the value.
5. For a conflict, review both values and decide which to keep before syncing again. Do not delete either preset or widen its toolhead mask to clear a conflict.
6. Open **Check all links** to see a status per Spoolman filament. A link that cannot be identified uniquely is not eligible for automatic repair. Inspecting the audit does not require changing Spoolman.
