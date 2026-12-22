<div align="center">

# U1 Filament Automation

### Spoolman → Snapmaker Orca → Adaptive Pressure Advance

**Desktop companion for Snapmaker U1 by Bottega3DLab**  
Manage real filament spools, generate or safely reuse Snapmaker Orca profiles, optionally synchronize verified profiles in both directions with standard OrcaSlicer, guide Adaptive PA calibration, and keep application updates separate from printer firmware.

[![Release v2.0.21](https://img.shields.io/badge/release-v2.0.21-blue)](https://github.com/ubaccu/u1-filament-automation/releases/tag/v2.0.21)
![Platforms](https://img.shields.io/badge/platform-macOS%20%7C%20Windows%20%7C%20Linux-4c8bf5)
![License](https://img.shields.io/badge/license-GPL--3.0-blue)
![Status](https://img.shields.io/badge/status-stable-brightgreen)
[![Discord](https://img.shields.io/badge/Discord-Join%20the%20Community-5865F2?logo=discord&logoColor=white)](https://discord.gg/VVf7ubPdAT)

**[Download U1FA 2.0.21](https://github.com/ubaccu/u1-filament-automation/releases/tag/v2.0.21)** · **[Report a bug](https://github.com/ubaccu/u1-filament-automation/issues/new/choose)** · **[Documentation](docs/PRINTER_SETUP.md)** · **[Italiano](README.it.md)**

<a href="https://www.buymeacoffee.com/riccelliiv9" target="_blank" rel="noopener noreferrer"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me a Coffee" height="50"></a>

</div>

## What’s new in 2.0.21

- **Optional bidirectional mirroring** between Snapmaker Orca and standard OrcaSlicer. Changes to shared settings in verified profiles travel both ways; conflicting edits are not overwritten.
- **Spoolman checks without Spooler.** Manual verification distinguishes correct, incorrect, ambiguous and unverifiable links. Repairs require confirmation.
- **U1 0.4 mm Silk and multicolor presets.** Preset creation uses a PLA base verified for the U1, not the generic A250/A350 profile. Existing presets are not rewritten automatically.
- **No firmware or Adaptive PA algorithm changes.**

**Upgrading from 2.0.20:** an already enabled mirror can now propagate changes back to Snapmaker Orca. Close both slicers and back up your presets before upgrading. Disable the mirror if you do not want bidirectional synchronization. See the [changelog](CHANGELOG.md).

## What’s new in 2.0.20

Eligible Snapmaker U1 Standard 0.4 mm profiles now receive a missing four-head printability mask during creation or mirroring to standard OrcaSlicer. U1FA preserves explicit masks and reports new restrictions that conflict with an existing mirror. See the [changelog](CHANGELOG.md).

## What’s new in 2.0.19

U1FA 2.0.19 enables protected first-time GUI setup on Snapmaker U1 printers running official firmware `2.2.0.262_20261207151246`. Setup works from a stock configuration without PAXX, Bespok3D, an existing APA macro or an existing include.

- SSH preflight checks the build and SHA-256 fingerprints of the components distributed by Snapmaker. Stock firmware and the previously validated custom configuration follow separate paths. Unknown combinations remain blocked.
- After confirmation, setup creates macro 220 and inserts the missing include before `SAVE_CONFIG`, preserving calibration data. It verifies backups of replaced files and rolls back completed writes if the transaction fails.
- Recognized 2.0.18 installations remain compatible. The 220 calibrator and macro carry over the 2.0.18 thermal fix and Adaptive PA behavior.
- RC1 passed a hardware trial on a U1 running firmware 2.2.0.262. The 141 regression tests cover first-time setup, migration and rollback.

---

## What is U1FA?

U1 Filament Automation is an independent community desktop application for the **Snapmaker U1**. It connects the filament data stored in **Spoolman** with user profiles in **Snapmaker Orca**, then guides **Adaptive Pressure Advance** calibration and writes validated PA results back to the selected Orca profile after creating a backup.

The public repository is the official **distribution, documentation and support channel**. Development is maintained separately. Public releases include installers for supported platforms, SHA-256 checksums and a version-matched GPL corresponding-source archive.

## Highlights

- **Real Spoolman workflow** — create or reuse vendors and filaments, then create real spools with colour, weight, tare, temperatures, storage location and lot information.
- **Single and multicolour spools** — 2 to 8 HEX colours are preserved in generated Orca profiles.
- **Persistent IT/EN interface** — the selected language is remembered after closing and reopening U1FA.
- **Alphabetical colour-aware calibration picker** — calibration selectors are ordered A → Z and show the colour information stored in Spoolman.
- **Automatic U1 discovery** — the first-setup workflow can discover a compatible Snapmaker U1/Moonraker endpoint on the local network with read-only checks before anything is saved.
- **Automatic Snapmaker Orca profile selection** — material and technical name determine the compatible Snapmaker base profile.
- **Duplicate-safe profile handling** — an existing exact profile is reused; one conservatively recognized equivalent legacy profile can also be reused without creating a duplicate.
- **Filament-specific calibration envelope** — automatic mode reads Orca's inherited maximum volumetric speed and can apply stricter manufacturer limits.
- **Adaptive PA workflow** — guided calibration, automatic result recovery, profile backup and PA write-back.
- **Snapmaker Orca 2.4 compatibility** — Snapmaker hides the Adaptive PA controls from the GUI, but the configuration keys and slicing logic remain; U1FA enables `adaptive_pressure_advance` directly and stores the calibrated model in the filament profile.
- **Clear post-creation choice** — after creating a spool, calibrate it immediately or create more spools and use the multi-spool queue later.
- **Sequential 2–4 spool queue** — prepare multiple spools and calibrate them strictly one at a time, saving each profile before the next starts and stopping at the first error.
- **Optional standard Orca Slicer mirror** — Snapmaker Orca remains primary; when standard Orca is detected unambiguously you can explicitly enable a protected U1FA profile mirror.
- **Printer setup checks** — U1FA AutoPA Mod installation and recovery are guarded by file validation, printer-state checks and explicit confirmation.
- **Built-in updater** — application packages are selected by platform and verified with SHA-256. Updating U1FA does **not** update U1 firmware.

## Download

Open **[GitHub Releases](https://github.com/ubaccu/u1-filament-automation/releases)** and choose the package for your computer:

| Platform | Package | Notes |
|---|---|---|
| macOS Apple Silicon | `macOS-arm64.dmg` | Apple Silicon Macs |
| macOS Intel | `macOS-x86_64.dmg` | Intel Macs |
| Windows | `Windows-x64-Setup.exe` | Windows 10/11 x64 |
| Linux | `Linux-x86_64.AppImage` | x86_64 AppImage |
| Source | `Source.zip` | Version-matched GPL corresponding source |

Every release also includes **`SHA256SUMS.txt`**.

### macOS first launch

Current macOS packages are not Apple-notarized. After copying **U1 Filament Automation** to **Applications**, use **right-click / Control-click → Open → Open** on first launch. If macOS still blocks it, use **System Settings → Privacy & Security → Open Anyway**.

### Linux

```bash
chmod +x U1-Filament-Automation-*-Linux-x86_64.AppImage
./U1-Filament-Automation-*-Linux-x86_64.AppImage
```

`openssh-client` is required only for protected printer-configuration tasks.

## How it works

> **IMPORTANT — Snapmaker Orca 2.4:** the dedicated **Adaptive Pressure Advance** toggle is no longer visible in the slicer UI. Snapmaker hides it from the interface, but the feature remains in the slicing engine. After calibration U1FA writes `adaptive_pressure_advance = 1` and the calibrated Adaptive PA model directly into the filament profile. Therefore **Adaptive PA can be enabled and working even though no dedicated toggle is visible in the slicer**. Real-U1 validation confirmed dynamically changing `pressure_advance` values during printing.

### Adaptive PA — real U1 demonstration

🎥 **[Watch the real-printer demo](https://github.com/ubaccu/u1-filament-automation/releases/download/v2.0.0/U1FA-2.0-Adaptive-PA-Dynamic-Demo.mp4)** — recorded on a physical Snapmaker U1. The Fluidd/Klipper console shows `pressure_advance` changing dynamically during the print even though the dedicated Adaptive PA control is hidden in the Snapmaker Orca 2.4 UI.

1. Enter or select the physical spool in U1FA.
2. U1FA creates or reuses the Spoolman vendor and filament, then creates the spool.
3. U1FA creates the matching Snapmaker Orca user profile only when needed. Existing exact profiles are reused; one safely recognized equivalent legacy profile can also be reused.
4. After creation, choose whether to **calibrate that spool now** or **create more spools and calibrate 2–4 of them sequentially later**.
5. U1FA calculates the recommended calibration envelope from the profile's inherited volumetric-flow limit and shows the planned speeds, flows and actions before confirmation.
6. When calibration finishes, U1FA backs up the selected Orca JSON and writes the validated PA values to that same profile.
7. In a multi-spool queue, U1FA waits for the printer to return to idle before the next calibration. It stops if the printer does not become idle or a preset or transfer fails. If the calibration was saved but the mirror failed, retry the PA transfer from the result page without printing again.
8. The optional mirror syncs shared settings for verified U1FA profiles between Snapmaker Orca and standard OrcaSlicer. Different edits to the same setting are reported as conflicts without overwriting them. Snapmaker Orca remains the reference for profile creation and calibration.

**Moving from Snapmaker Orca to OrcaSlicer.** In U1FA, open **Manage Orca Slicer profiles**, check the folder and preview, then select **Enable Orca Slicer mirror**. U1FA copies compatible filament profiles from your inventory, including inherited settings and saved Adaptive PA models. Creating a spool then prepares its profile in OrcaSlicer too. If you use Spooler, select **Automatically link filaments to Spooler**. You can disable the mirror later and keep using the transferred copies.

For normal use, choose **Automatic from filament profile**. Advanced manual mode remains available for experienced users.

## Safety by design

U1FA can modify printer configuration files and can start calibration movements and heating, so safeguards are deliberately strict:

- printer checks begin in **read-only** mode;
- unknown firmware/files are blocked;
- configuration changes require explicit confirmation and an idle printer;
- original files are validated before replacement and backups are created first;
- existing Orca profiles are not overwritten during spool/profile creation;
- Orca profiles are backed up before PA values are written;
- the SSH password is not stored;
- application updates are verified by size and SHA-256;
- updating U1FA never installs or modifies Snapmaker U1 firmware;
- U1FA never performs an automatic printer restart during setup.

Keep U1FA open and Snapmaker Orca closed during calibration. Do not send unrelated commands from Fluidd or the touchscreen while a calibration is active.

## First U1 setup

Before protected printer configuration, enable on the U1 touchscreen:

1. **Settings → Maintenance → Advanced Mode → Agree → Enable**
2. **Settings → Maintenance → Root Access → Agree → Open**

Then use **Check printer setup** inside U1FA. The application can first discover the U1/Moonraker endpoint on the local network using read-only checks; manual configuration remains available. After any U1 firmware update, run the setup check again before calibrating.

### Firmware compatibility

- **Snapmaker 2.2.0.262** · U1FA 2.0.19 enables protected first-time GUI setup on Snapmaker U1 printers running official firmware `2.2.0.262_20261207151246`. Setup works from a stock configuration without PAXX, Bespok3D, an existing APA macro or an existing include. [Dettagli / Details](docs/FIRMWARE_COMPATIBILITY.md).
- **Snapmaker 1.5.2 and 2.0.0.205** · Existing protected paths remain available for previously verified configurations.
- **PAXX 12-21, 12-22 and 12-24** · Each build requires its own version and hash combination. Unknown configurations remain blocked.

See the full guides:

- [Printer setup and recovery](docs/PRINTER_SETUP.md)
- [U1 firmware compatibility](docs/FIRMWARE_COMPATIBILITY.md)
- [Application updates](docs/APP_UPDATES.md)
- [Support and bug reporting](SUPPORT.md)

## Supported filament profile families

U1FA generates filament profiles for the **Snapmaker U1 with a 0.4 mm nozzle**. Supported families include PLA/PETG variants, **ASA**, **ABS**, **TPU**, **PEBA 90A** and **PLA Rainbow**.

ASA and ABS use the official `Snapmaker ASA @U1` and `Snapmaker ABS @U1` bases. TPU, PEBA 90A and PLA Rainbow use their official U1 0.4 mm bases. Initial values in the new-spool screen follow the Snapmaker 2.4.0 presets, while the Adaptive PA envelope is still calculated from the real profile's `filament_max_volumetric_speed`.

On U1 firmware 2.0.0.205, TPU and PEBA also use the firmware filament-table K range **0.15–0.45** instead of the default PLA/PETG range 0.005–0.040. PLA Rainbow keeps the normal 0.005–0.040 range.

New 2.4.0 presets that exist only for 0.2/0.6/0.8 mm nozzles are not claimed as supported by U1FA. Orca **process/print presets** do not require a separate PA calibration: U1FA calibrates and updates the **filament** profile.

Examples:

- standard PLA → **Snapmaker PLA Basic**
- Rapid / Hyper / High Speed / HS / HF PLA → **Snapmaker PLA SnapSpeed**
- PLA Silk → **Snapmaker PLA Silk**
- PETG families → corresponding compatible **Snapmaker PETG** profile
- ASA → **Snapmaker ASA @U1**
- ABS → **Snapmaker ABS @U1**
- TPU → **Snapmaker TPU @U1 0.4 nozzle**
- PEBA 90A → **Snapmaker PEBA 90A @U1 0.4 nozzle**
- PLA Rainbow → **Snapmaker PLA Rainbow @U1 0.4 nozzle**

For **PLA Rapid**, U1FA uses the rapid family to select **Snapmaker PLA SnapSpeed**, while storing the canonical **PLA** runtime material in Spoolman. The **RAPID** marker is retained in the technical name when needed, keeping Snapmaker Orca/U1 aligned on the `PLA` type without losing SnapSpeed routing during later synchronization.

Profile-equivalence matching is intentionally conservative. If more than one equivalent profile is found, U1FA blocks the automatic choice instead of guessing.

## Support and bug reports

Found a bug? Use **[GitHub Issues](https://github.com/ubaccu/u1-filament-automation/issues/new/choose)** and include the U1FA version, operating system, U1 firmware version, Snapmaker Orca version, what you expected, what happened, and screenshots or sanitized logs when useful.

For security-sensitive problems, do **not** publish credentials, private IP addresses, complete logs or personal data. Follow [SECURITY.md](.github/SECURITY.md) instead.

See [SUPPORT.md](SUPPORT.md) for the complete support policy.

## Privacy

U1FA is designed for local use. Credentials are not stored and user addresses or spool data are not sent to Bottega3DLab. Network access is used only for the services you configure and for the public application update channel.

## License and credits

U1 Filament Automation is distributed under the **GNU General Public License v3.0**. See [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

The Adaptive PA integration is derived from [U1 Adaptive Pressure Advance Auto Calibration](https://github.com/djsplice/u1-adaptive-pa-autocal) by djsplice and contributors, also distributed under GNU GPL v3.0. Credit is retained for the Snapmaker U1 flow calibrator, OrcaSlicer Adaptive Pressure Advance and the upstream methodological work documented in the notices.

Klipper, Snapmaker firmware, Moonraker, OrcaSlicer and Spoolman remain under their respective licences. This project does not relicense them.

## Disclaimer

U1FA is independent community software for calibration and experimentation. It is **not affiliated with or endorsed by Snapmaker, OrcaSlicer or the other projects mentioned above**.

Use it only on a printer you own or are authorised to operate. Keep verified backups, make sure the printer is idle before configuration, supervise calibrations and stop if anything is unclear. The software is provided **without warranty** as described by GPLv3 sections 15 and 16.
