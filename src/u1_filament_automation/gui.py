from __future__ import annotations

import html
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs
from urllib.parse import urlsplit

from . import __version__, head_ui
from .calibration_batch import (
    CalibrationBatchError,
    CalibrationBatchItem,
    build_calibration_batch,
)
from .config import (
    ConfigError,
    ConnectionConfig,
    normalize_service_url,
    save_connection_config,
)
from .envelope import (
    EnvelopeError,
    PA_LINE_AREA_MM2,
    U1_MAX_CALIBRATION_SPEED,
    calculate_automatic_envelope,
    resolve_max_volumetric_speed,
)
from .models import SpoolmanInventory
from .orca import discover_orca
from .slicer_discovery import standard_filament_choices, choose_standard_filament_dir
from .standard_orca import (
    StandardOrcaMirrorError,
    StandardOrcaMirrorPlan,
    apply_standard_orca_mirror,
    spooler_linking_enabled,
    set_spooler_linking,
    plan_standard_orca_mirror,
    set_standard_orca_mirror_enabled,
    standard_orca_mirror_enabled,
)
from .pa import PAParseError, last_complete_suite_span
from .pa_capture import (
    PACaptureError,
    latest_cached_suite,
    new_gcode_entries,
    parse_gcode_store,
    response_text,
)
from .pa_profile import (
    CalibrationIdentity,
    adaptive_pa_values,
    load_calibration_profile,
    PAProfileError,
    ProfileCandidate,
    find_profile_path,
    profile_candidates,
    update_pa_profile,
)
from .printer import (
    MoonrakerClient,
    PrinterInstallError,
    PrinterSetupPlan,
    PrinterSetupResult,
    SSHPrinterTarget,
    GuiPrinterTarget,
    install_printer_setup,
    plan_printer_setup,
    require_safe_printer,
)
from .spoolman import (
    NewSpoolRequest,
    ServiceError,
    SpoolCreationPlan,
    SpoolCreationResult,
    SpoolmanClient,
    candidates_from_moonraker,
    create_spool_from_plan,
    explicit_candidates,
    first_working_inventory,
    plan_spool_creation,
)
from .profile_equivalence import profile_names_equivalent
from .spooler_repair import LinkCheck, LinkRepair, audit_links, backup_repairs, plan_repairs
from .orca_profile import ProfileMaterializationError
from .sync import _filament_for_spool, base_profile_path, default_system_dir, sync_profiles
from .update import (
    DEFAULT_GITHUB_REPOSITORY,
    UpdateError,
    UpdateInfo,
    check_for_update,
    download_update,
    open_update_package,
)
from .watch import (
    WatchStateError,
    default_watch_state_path,
    load_managed_profiles,
    managed_profiles_from_report,
    save_managed_profiles,
)


@dataclass(frozen=True)
class Envelope:
    name: str
    low_speed: int
    mid_speed: int
    high_speed: int
    low_accel: int
    mid_accel: int
    high_accel: int


VALIDATED_U1_ENVELOPE = Envelope(
    name="U1 convalidato",
    low_speed=100,
    mid_speed=218,
    high_speed=336,
    low_accel=2000,
    mid_accel=6000,
    high_accel=10000,
)
LOGO_ASSET = Path(__file__).resolve().parent / "assets" / "u1fa_logo.png"
ACTIVE_CALIBRATION_STATES = frozenset({"checking", "running", "recovering", "waiting_idle", "retrying_mirror"})
CALIBRATION_STORE_COUNT = 750
MOONRAKER_READ_FAILURE_LIMIT = 8
MOONRAKER_RECOVERY_ATTEMPTS = 4
MOONRAKER_MAX_RETRY_DELAY = 30.0
BETWEEN_SPOOLS_TIMEOUT = 90.0
BETWEEN_SPOOLS_POLL = 2.0
LEGACY_MAC_SYNC = "com.ivan.spoolman-orca-sync"


def _legacy_mac_sync_loaded() -> bool:
    if sys.platform != "darwin":
        return False
    try:
        result = subprocess.run(
            ["/bin/launchctl", "print", f"gui/{os.getuid()}/{LEGACY_MAC_SYNC}"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=1, check=False,
        )
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


class GUIError(RuntimeError):
    pass


def _tr(language: str, italian: str, english: str) -> str:
    return english if language == "en" else italian


def _optional_float(values: dict[str, str], name: str) -> float | None:
    raw = values.get(name, "").strip().replace(",", ".")
    if not raw:
        return None
    try:
        return float(raw)
    except (TypeError, ValueError, OverflowError) as exc:
        raise GUIError(f"Valore numerico non valido: {name}") from exc


def _selection_from_values(
    controller: "CalibrationController",
    values: dict[str, str],
) -> "CalibrationSelection":
    mode = values.get("envelope_mode", "auto")
    manual = None
    if mode == "manual":
        try:
            manual = Envelope(
                name="Manuale / Manual",
                low_speed=int(values.get("manual_low_speed", "0")),
                mid_speed=int(values.get("manual_mid_speed", "0")),
                high_speed=int(values.get("manual_high_speed", "0")),
                low_accel=int(values.get("manual_low_accel", "0")),
                mid_accel=int(values.get("manual_mid_accel", "0")),
                high_accel=int(values.get("manual_high_accel", "0")),
            )
        except (TypeError, ValueError, OverflowError) as exc:
            raise GUIError("Valori dell'envelope manuale non validi") from exc
    return controller.selection(
        values.get("profile_name", ""),
        int(values.get("physical_slot", "0")),
        int(values.get("temperature", "0")),
        envelope_mode=mode,
        max_volumetric_speed=_optional_float(values, "max_volumetric_speed"),
        manufacturer_min_speed=_optional_float(values, "manufacturer_min_speed"),
        manufacturer_max_speed=_optional_float(values, "manufacturer_max_speed"),
        manual_envelope=manual,
    )


def _batch_selections_from_values(
    controller: "CalibrationController",
    values: dict[str, str],
) -> tuple["CalibrationSelection", ...]:
    """Build a 1-4 item batch using the existing automatic envelope logic."""

    selections: list[CalibrationSelection] = []
    for index in range(1, 5):
        profile_name = values.get(f"profile_name_{index}", "").strip()
        if not profile_name:
            continue
        try:
            physical_slot = int(values.get(f"physical_slot_{index}", "0"))
            temperature = int(values.get(f"temperature_{index}", "0"))
        except (TypeError, ValueError, OverflowError) as exc:
            raise GUIError(
                f"Valori non validi per la bobina {index}"
            ) from exc
        selections.append(
            controller.selection(
                profile_name,
                physical_slot,
                temperature,
                envelope_mode="auto",
            )
        )

    try:
        build_calibration_batch(
            CalibrationBatchItem(
                item.profile_name,
                item.physical_slot,
                item.temperature,
            )
            for item in selections
        )
    except CalibrationBatchError as exc:
        raise GUIError(str(exc)) from exc
    return tuple(selections)


@dataclass(frozen=True)
class CalibrationSelection:
    profile_name: str
    physical_slot: int
    internal_extruder: int
    temperature: int
    envelope: Envelope = VALIDATED_U1_ENVELOPE
    envelope_mode: str = "legacy"
    material: str = ""
    max_volumetric_speed: float | None = None
    max_volumetric_source: str = ""
    max_speed_from_flow: int | None = None
    manufacturer_min_speed: float | None = None
    manufacturer_max_speed: float | None = None
    limiting_source: str = ""
    weak_signal_warning: bool = False
    pa_k_min: float | None = None
    pa_k_max: float | None = None
    pa_k_source: str = ""

    @property
    def commands(self) -> tuple[str, str]:
        return build_calibration_commands(
            self.physical_slot,
            self.temperature,
            self.envelope,
            self.pa_k_min,
            self.pa_k_max,
        )


@dataclass(frozen=True)
class JobSnapshot:
    state: str
    message: str
    selection: CalibrationSelection | None = None
    report: dict[str, Any] | None = None
    started_at: float | None = None


@dataclass(frozen=True)
class PreparedSpoolCreation:
    ticket: str
    plan: SpoolCreationPlan


@dataclass(frozen=True)
class SpoolCreationReceipt:
    result: SpoolCreationResult
    real_profile_path: Path
    standard_profile_path: Path | None = None
    spooler_notice: str = ""


@dataclass(frozen=True)
class PreparedPrinterSetup:
    ticket: str
    plan: PrinterSetupPlan


@dataclass(frozen=True)
class PrinterSetupReceipt:
    result: PrinterSetupResult


@dataclass(frozen=True)
class ProfileMonitorSnapshot:
    state: str
    message_it: str
    message_en: str
    created_profiles: tuple[str, ...] = ()
    checked_at: str = ""


@dataclass(frozen=True)
class UpdateSnapshot:
    state: str
    message_it: str
    message_en: str
    info: UpdateInfo | None = None
    local_path: Path | None = None


def physical_to_internal(physical_slot: int) -> int:
    if physical_slot not in {1, 2, 3, 4}:
        raise GUIError("Lo slot fisico deve essere compreso tra 1 e 4")
    return physical_slot - 1


def validate_temperature(value: int) -> int:
    if value < 170 or value > 300:
        raise GUIError("La temperatura deve essere compresa tra 170 e 300 °C")
    return value


def _material_pa_k_range(
    material: str,
) -> tuple[float | None, float | None, str]:
    """Return the validated 0.4 mm K sweep override for soft 2.0 materials.

    The stock U1 2.0.0.205 filament table uses a much wider Dynamic Flow
    Calibration range for generic TPU and PEBA than the U1FA PLA/PETG default.
    Keeping the override material-specific avoids applying the old 0.005-0.040
    sweep to flexible profiles where the stock K is far above that range.
    """
    normalized = material.strip().upper().replace("-", " ")
    if normalized.startswith("TPU") or normalized.startswith("PEBA"):
        return (
            0.15,
            0.45,
            "Snapmaker U1 2.0.0.205 · ugello 0.4 mm",
        )
    return None, None, ""


def _moonraker_retry_delay(failure_number: int, poll_interval: float) -> float:
    """Backoff breve e limitato per errori transitori di Moonraker."""
    exponent = max(0, min(failure_number - 1, 4))
    return min(max(1.0, poll_interval) * (2 ** exponent), MOONRAKER_MAX_RETRY_DELAY)


def _is_moonraker_command_timeout(error: BaseException) -> bool:
    """Return True when Moonraker may have accepted a long-running command."""
    message = str(error).casefold()
    return any(
        marker in message
        for marker in (
            "timed out",
            "timeout",
            "http error 504",
            "gateway time-out",
            "gateway timeout",
        )
    )


def build_calibration_commands(
    physical_slot: int,
    temperature: int,
    envelope: Envelope = VALIDATED_U1_ENVELOPE,
    pa_k_min: float | None = None,
    pa_k_max: float | None = None,
) -> tuple[str, str]:
    extruder = physical_to_internal(physical_slot)
    temperature = validate_temperature(temperature)
    if not (
        0 < envelope.low_speed < envelope.mid_speed < envelope.high_speed
        and 0 < envelope.low_accel <= envelope.mid_accel <= envelope.high_accel
    ):
        raise GUIError("Envelope non valido: comando bloccato")
    if envelope.high_speed > U1_MAX_CALIBRATION_SPEED:
        raise GUIError(
            f"Envelope oltre il limite U1FA di {U1_MAX_CALIBRATION_SPEED} mm/s: comando bloccato"
        )
    if envelope.high_accel > 10000:
        raise GUIError("Envelope oltre il limite U1FA di 10000 mm/s²: comando bloccato")
    envelope_command = (
        "APA_COIL_SET_ENVELOPE "
        f"LOW_SPEED={envelope.low_speed} "
        f"MID_SPEED={envelope.mid_speed} "
        f"HIGH_SPEED={envelope.high_speed} "
        f"LOW_ACCEL={envelope.low_accel} "
        f"MID_ACCEL={envelope.mid_accel} "
        f"HIGH_ACCEL={envelope.high_accel}"
    )
    if (pa_k_min is None) != (pa_k_max is None):
        raise GUIError("Intervallo K incompleto: comando bloccato")
    k_range = ""
    if pa_k_min is not None and pa_k_max is not None:
        if not (0 <= pa_k_min < pa_k_max <= 1.0):
            raise GUIError("Intervallo K non valido: comando bloccato")
        k_range = f" MIN={pa_k_min:g} MAX={pa_k_max:g}"
    run_command = (
        f"APA_COIL_RUN_ULTRA EXTRUDER={extruder} TEMP={temperature}{k_range}"
    )
    return envelope_command, run_command


class CalibrationController:
    def __init__(
        self,
        moonraker_url: str,
        spoolman_url: str,
        sandbox_dir: Path,
        system_dir: Path,
        timeout: float = 5.0,
        poll_interval: float = 3.0,
        spoolman_client_factory: Callable[[], SpoolmanClient] | None = None,
        real_orca_dir: Path | None = None,
        standard_orca_dir: Path | None = None,
        ssh_target: str | None = None,
        ssh_port: int = 22,
        identity_file: str | None = None,
        monitor_interval: float = 10.0,
        connection_config_path: Path | None = None,
        update_checker: Callable[[], UpdateInfo | None] | None = None,
        update_dir: Path | None = None,
    ) -> None:
        self.moonraker_url = moonraker_url
        self.spoolman_url = spoolman_url
        self.sandbox_dir = sandbox_dir.expanduser().resolve()
        self.system_dir = system_dir.expanduser().resolve()
        self.real_orca_dir = (
            None if real_orca_dir is None else real_orca_dir.expanduser().resolve()
        )
        self.standard_orca_dir = (
            None
            if standard_orca_dir is None
            else standard_orca_dir.expanduser().resolve()
        )
        self._standard_orca_mirror_enabled = (
            False
            if self.standard_orca_dir is None
            else standard_orca_mirror_enabled(self.standard_orca_dir)
        )
        self.ssh_target = ssh_target
        self.ssh_port = ssh_port
        self.identity_file = identity_file
        self.monitor_interval = monitor_interval
        self.connection_config_path = connection_config_path
        self.timeout = timeout
        self.poll_interval = poll_interval
        self._spoolman_client_factory = spoolman_client_factory
        self._lock = threading.Lock()
        self._creation_lock = threading.Lock()
        self._spooler_link_lock = threading.Lock()
        self._link_repair_preview: tuple[str, str, Path, Path, dict[int, LinkRepair]] | None = None
        self._setup_lock = threading.Lock()
        self._job = JobSnapshot("idle", "Pronto")
        self.legacy_mac_sync_loaded = _legacy_mac_sync_loaded()
        self._inventory = SpoolmanInventory(url=spoolman_url)
        self._profiles: tuple[ProfileCandidate, ...] = ()
        self._completed_ticket = None
        self._pending_creation: PreparedSpoolCreation | None = None
        self._last_creation: SpoolCreationReceipt | None = None
        self._pending_setup: PreparedPrinterSetup | None = None
        self._last_setup: PrinterSetupReceipt | None = None
        # A live calibration requires a successful read-only firmware check in
        # the current session.  This prevents a retained legacy v6 file from
        # being used after the printer firmware has changed.
        self._firmware_checked = False
        self._language = "it"
        self._monitor_lock = threading.Lock()
        self._monitor_stop = threading.Event()
        self._monitor_thread: threading.Thread | None = None
        self._monitor_state_path = (
            None
            if self.real_orca_dir is None
            else default_watch_state_path(self.real_orca_dir, sandbox=False)
        )
        self._managed_profiles: set[str] = set()
        self._monitor = ProfileMonitorSnapshot(
            "idle",
            "Monitor Spoolman pronto",
            "Spoolman monitor ready",
        )
        self._update_lock = threading.Lock()
        self._update_checker = update_checker or (
            lambda: check_for_update(__version__)
        )
        self._update_dir = (
            Path.home() / "Downloads" / "U1FA Updates"
            if update_dir is None
            else update_dir.expanduser()
        ).resolve()
        self._update = UpdateSnapshot(
            "idle",
            "Controllo aggiornamenti non ancora eseguito",
            "Update check has not run yet",
        )

    def language(self) -> str:
        with self._lock:
            return self._language

    def set_language(self, language: str) -> None:
        if language not in {"it", "en"}:
            raise GUIError("Lingua non valida / Invalid language")
        with self._lock:
            self._language = language

    def standard_orca_target(self) -> Path | None:
        return self.standard_orca_dir

    def standard_orca_mirror_is_enabled(self) -> bool:
        return self._standard_orca_mirror_enabled

    def standard_orca_preview(self) -> tuple[StandardOrcaMirrorPlan, ...]:
        if self.real_orca_dir is None:
            raise GUIError("Cartella reale di Snapmaker Orca non configurata")
        if self.standard_orca_dir is None:
            raise GUIError(
                "Orca Slicer standard non rilevato su questo computer"
            )
        with self._lock:
            names = tuple(item.profile_name for item in self._profiles)
        plans: list[StandardOrcaMirrorPlan] = []
        for name in names:
            try:
                plan = plan_standard_orca_mirror(self.real_orca_dir, self.standard_orca_dir, name)
            except StandardOrcaMirrorError as exc:
                plan = StandardOrcaMirrorPlan(name, self.real_orca_dir, self.standard_orca_dir,
                                              "", "", "blocked", str(exc))
            plans.append(plan)
        return tuple(plans)

    def enable_standard_orca_mirror(self) -> tuple[StandardOrcaMirrorPlan, ...]:
        with self._lock:
            if self._job.state in ACTIVE_CALIBRATION_STATES:
                raise GUIError("Attendere la fine della calibrazione in corso")
        plans = self.standard_orca_preview()
        plans = tuple(plan for plan in plans if plan.action != "blocked")
        if not plans:
            raise GUIError("Nessun profilo compatibile da sincronizzare")
        results: list[StandardOrcaMirrorPlan] = []
        try:
            for plan in plans:
                results.append(apply_standard_orca_mirror(plan))
            if self.standard_orca_dir is None:
                raise StandardOrcaMirrorError(
                    "Cartella Orca Slicer standard non configurata"
                )
            set_standard_orca_mirror_enabled(self.standard_orca_dir, True)
        except StandardOrcaMirrorError as exc:
            raise GUIError(str(exc)) from exc
        self._standard_orca_mirror_enabled = True
        return tuple(results)

    def resolve_mirror_conflict(self, name: str, source_hash: str, target_hash: str, *, keep_local: bool) -> None:
        with self._lock:
            if self._job.state in ACTIVE_CALIBRATION_STATES:
                raise GUIError("Attendere la fine della calibrazione in corso")
            if name not in {item.profile_name for item in self._profiles} and not any(
                profile_names_equivalent(name, item.profile_name) for item in self._profiles
            ):
                raise GUIError("Profilo non presente nell’inventario")
        if not self.standard_orca_mirror_is_enabled() or not self.real_orca_dir or not self.standard_orca_dir:
            raise GUIError("Abilitare il mirror Orca Slicer")
        try:
            plan = plan_standard_orca_mirror(self.real_orca_dir, self.standard_orca_dir, name)
            permitted = plan.can_keep_local if keep_local else plan.can_import_pa
            if not permitted or (plan.source_sha256, plan.target_sha256) != (source_hash, target_hash):
                raise GUIError("Il profilo è cambiato. Riapri l’anteprima del mirror.")
            repair = plan_standard_orca_mirror(self.real_orca_dir, self.standard_orca_dir, name, import_pa=not keep_local, keep_local=keep_local)
            if (repair.source_sha256, repair.target_sha256) != (source_hash, target_hash):
                raise GUIError("Il profilo è cambiato. Riapri l’anteprima del mirror.")
            apply_standard_orca_mirror(repair)
        except StandardOrcaMirrorError as exc:
            raise GUIError(str(exc)) from exc

    def confirm_mirror_alias(self, name: str, alias: str, source_hash: str) -> None:
        with self._lock:
            if self._job.state in ACTIVE_CALIBRATION_STATES:
                raise GUIError("Attendere la fine della calibrazione in corso")
            if not any(profile_names_equivalent(name, item.profile_name) for item in self._profiles):
                raise GUIError("Profilo non presente nell’inventario")
        if not self.real_orca_dir or not self.standard_orca_dir:
            raise GUIError("Cartelle Snapmaker Orca / OrcaSlicer non disponibili")
        try:
            preview = plan_standard_orca_mirror(self.real_orca_dir, self.standard_orca_dir, name)
            if not alias or alias != preview.suggested_alias or source_hash != preview.source_sha256:
                raise GUIError("Il profilo è cambiato. Riapri l’anteprima del mirror.")
            plan = plan_standard_orca_mirror(
                self.real_orca_dir, self.standard_orca_dir, name, confirmed_alias=alias)
            if plan.original_sha256 != source_hash:
                raise GUIError("Il profilo è cambiato. Riapri l’anteprima del mirror.")
            apply_standard_orca_mirror(plan)
        except StandardOrcaMirrorError as exc:
            raise GUIError(str(exc)) from exc

    def preview_link_repairs(self) -> tuple[str, tuple[LinkCheck, ...], bool]:
        with self._spooler_link_lock:
            self._link_repair_preview = None
            client = self._spoolman_client()
            source, target = self.real_orca_dir, self.standard_orca_dir
            if source is None or target is None or not self.standard_orca_mirror_is_enabled():
                raise GUIError(_tr(self.language(), "Abilita il mirror prima della verifica.",
                                   "Enable mirroring before checking links."))
            checks = audit_links(client.inventory(), source, target)
            repairs = {entry.filament_id: entry.repair
                       for entry in checks if entry.repair is not None}
            supported = bool(repairs) and client.supports_preset_link_repair()
            if not supported:
                return "", checks, False
            ticket = secrets.token_urlsafe(24)
            self._link_repair_preview = (ticket, client.base_url, source, target, repairs)
            return ticket, checks, True

    def apply_link_repairs(self, ticket: str, selected: set[int], confirmed: bool):
        with self._spooler_link_lock:
            lang = self.language()
            if not confirmed or not selected:
                raise GUIError(_tr(lang, "Seleziona almeno un collegamento e conferma.",
                                   "Select at least one link and confirm."))
            preview = self._link_repair_preview
            client = self._spoolman_client()
            if (not preview or not secrets.compare_digest(ticket, preview[0])
                    or client.base_url != preview[1] or self.real_orca_dir != preview[2]
                    or self.standard_orca_dir != preview[3] or not selected.issubset(preview[4])
                    or not self.standard_orca_mirror_is_enabled()):
                raise GUIError(_tr(lang, "Anteprima scaduta. Ripeti la verifica.",
                                   "Preview expired. Check links again."))
            self._link_repair_preview = None
            repairs = [preview[4][key] for key in sorted(selected)]
            if not client.supports_preset_link_repair():
                raise GUIError(_tr(lang, "Il server non supporta la correzione protetta.",
                                   "The server does not support protected repairs."))
            fresh = plan_repairs(client.inventory(), preview[2], preview[3])
            if any(fresh.get(item.filament_id) != item for item in repairs):
                raise GUIError(_tr(lang, "Preset o collegamenti cambiati. Ripeti la verifica.",
                                   "Presets or links changed. Check them again."))
            backup = backup_repairs(self.sandbox_dir / "spooler-link-backups", preview[1], repairs)
            results = {}
            for item in repairs:
                try:
                    results[item.filament_id] = client.replace_preset_link(
                        item.filament_id, item.current_raw, item.proposed)
                except (ServiceError, OSError, ValueError):
                    results[item.filament_id] = "unverified"
            return backup, results

    def link_spooler_profiles(self, client: SpoolmanClient, inventory: SpoolmanInventory) -> list[str]:
        """Link exact portable U1FA profiles to their unique Spoolman filament."""
        if self.real_orca_dir is None or self.standard_orca_dir is None:
            raise GUIError("Cartelle Snapmaker Orca / OrcaSlicer non disponibili")
        spools = {item["id"]: item for item in inventory.spools if item.get("id") is not None}
        filaments = {item["id"]: item for item in inventory.filaments}
        merges = None
        results = []
        for candidate in profile_candidates(inventory):
            name = candidate.profile_name
            ids = {_filament_for_spool(spools[sid], inventory).get("id")
                   for sid in candidate.spool_ids}
            if len(ids) != 1 or next(iter(ids)) not in filaments:
                results.append(f"{name} — ID filamento ambiguo")
                continue
            filament_id = next(iter(ids))
            link = (filaments[filament_id].get("extra") or {}).get("orca_filament_preset")
            try:
                plan = plan_standard_orca_mirror(self.real_orca_dir, self.standard_orca_dir, name)
                if plan.action != "unchanged":
                    apply_standard_orca_mirror(plan)
                if link not in (None, "", '""'):
                    try:
                        existing = json.loads(link)
                    except (ValueError, TypeError):
                        existing = link
                    status = "già collegato" if existing == plan.profile_name else f"altro preset associato: {existing}"
                    results.append(f"{name} — {status}")
                    continue
                if merges is None:
                    merges = client.ensure_preset_link_field()
                status = client.link_filament_preset(filament_id, plan.profile_name, merges)
                results.append(f"{name} — {status}")
            except (StandardOrcaMirrorError, ServiceError, OSError, ValueError) as exc:
                results.append(f"{name} — {exc}")
        return results

    def disable_standard_orca_mirror(self) -> None:
        if self.standard_orca_dir is None:
            raise GUIError("Orca Slicer standard non rilevato")
        try:
            set_standard_orca_mirror_enabled(self.standard_orca_dir, False)
        except StandardOrcaMirrorError as exc:
            raise GUIError(str(exc)) from exc
        self._standard_orca_mirror_enabled = False

    def _mirror_standard_orca_profile(
        self,
        profile_name: str,
    ) -> StandardOrcaMirrorPlan | None:
        if (
            not self._standard_orca_mirror_enabled
            or self.real_orca_dir is None
            or self.standard_orca_dir is None
        ):
            return None
        try:
            plan = plan_standard_orca_mirror(
                self.real_orca_dir,
                self.standard_orca_dir,
                profile_name,
            )
            if plan.action == "blocked":
                raise StandardOrcaMirrorError(plan.reason)
            return apply_standard_orca_mirror(plan)
        except StandardOrcaMirrorError as exc:
            raise GUIError(
                f"Sincronizzazione profilo Orca non riuscita / Orca profile sync failed: {exc}"
            ) from exc

    def monitor_snapshot(self) -> ProfileMonitorSnapshot:
        with self._monitor_lock:
            return self._monitor

    def _set_monitor(self, snapshot: ProfileMonitorSnapshot) -> None:
        with self._monitor_lock:
            self._monitor = snapshot

    def update_snapshot(self) -> UpdateSnapshot:
        with self._update_lock:
            return self._update

    def _set_update(self, snapshot: UpdateSnapshot) -> None:
        with self._update_lock:
            self._update = snapshot

    def start_update_check(self) -> threading.Thread | None:
        with self._update_lock:
            if self._update.state in {"checking", "downloading"}:
                return None
            self._update = UpdateSnapshot(
                "checking",
                "Controllo aggiornamenti in corso…",
                "Checking for updates…",
            )

        def worker() -> None:
            try:
                info = self._update_checker()
                if info is None:
                    snapshot = UpdateSnapshot(
                        "current",
                        "U1FA è aggiornata",
                        "U1FA is up to date",
                    )
                else:
                    snapshot = UpdateSnapshot(
                        "available",
                        f"Nuova versione {info.version} disponibile",
                        f"Version {info.version} is available",
                        info=info,
                    )
            except (UpdateError, OSError, ValueError) as exc:
                snapshot = UpdateSnapshot(
                    "error",
                    f"Controllo aggiornamenti non disponibile: {exc}",
                    f"Update check unavailable: {exc}",
                )
            self._set_update(snapshot)

        thread = threading.Thread(
            target=worker,
            name="u1fa-update-check",
            daemon=True,
        )
        thread.start()
        return thread

    def download_available_update(self) -> Path:
        with self._update_lock:
            current = self._update
            if current.state != "available" or current.info is None:
                raise GUIError(
                    "Nessun aggiornamento disponibile / No update is available"
                )
            info = current.info
            self._update = UpdateSnapshot(
                "downloading",
                "Download e verifica SHA-256 in corso…",
                "Downloading and verifying SHA-256…",
                info=info,
            )
        try:
            path = download_update(info, self._update_dir)
        except UpdateError as exc:
            self._set_update(UpdateSnapshot(
                "error",
                f"Aggiornamento non scaricato: {exc}",
                f"Update was not downloaded: {exc}",
                info=info,
            ))
            raise GUIError(str(exc)) from exc
        self._set_update(UpdateSnapshot(
            "downloaded",
            "Pacchetto scaricato e SHA-256 verificato",
            "Package downloaded and SHA-256 verified",
            info=info,
            local_path=path,
        ))
        return path

    def open_downloaded_update(self) -> Path:
        with self._update_lock:
            current = self._update
        if current.state != "downloaded" or current.local_path is None:
            raise GUIError(
                "Nessun pacchetto verificato da aprire / No verified package to open"
            )
        try:
            open_update_package(current.local_path)
        except UpdateError as exc:
            raise GUIError(str(exc)) from exc
        return current.local_path

    def connection_config(self) -> ConnectionConfig | None:
        with self._lock:
            if not self.moonraker_url or not self.spoolman_url:
                return None
            return ConnectionConfig(self.moonraker_url, self.spoolman_url)

    def configure_connections(
        self,
        moonraker_address: str,
        spoolman_address: str,
    ) -> ConnectionConfig:
        """Verifica in sola lettura e salva gli endpoint scelti dall'utente."""
        try:
            moonraker_url = normalize_service_url(moonraker_address, "U1/Moonraker")
            MoonrakerClient(moonraker_url, timeout=self.timeout).safety_status()
            if self._spoolman_client_factory is not None:
                inventory = self._spoolman_client_factory().inventory()
                spoolman_url = normalize_service_url(inventory.url, "Spoolman")
            elif spoolman_address.strip() and spoolman_address.strip().lower() not in {
                "auto",
                "automatico",
                "automatic",
            }:
                spoolman_url = normalize_service_url(spoolman_address, "Spoolman")
                inventory = SpoolmanClient(spoolman_url, timeout=self.timeout).inventory()
            else:
                candidates = explicit_candidates()
                try:
                    discovered = candidates_from_moonraker(
                        moonraker_url,
                        timeout=self.timeout,
                    )
                except (ServiceError, ValueError):
                    discovered = []
                parsed_moonraker = urlsplit(moonraker_url)
                if parsed_moonraker.hostname:
                    host = parsed_moonraker.hostname
                    host_for_url = f"[{host}]" if ":" in host else host
                    discovered.append(f"http://{host_for_url}:7912")
                for candidate in discovered:
                    if candidate not in candidates:
                        candidates.append(candidate)
                inventory, errors = first_working_inventory(
                    candidates,
                    timeout=self.timeout,
                )
                if inventory is None:
                    detail = errors[-1] if errors else "nessun endpoint candidato"
                    raise ConfigError(
                        "Spoolman non rilevato automaticamente. "
                        "Inserire manualmente il suo indirizzo / "
                        f"Spoolman was not detected automatically. Enter its address manually: {detail}"
                    )
                spoolman_url = normalize_service_url(inventory.url, "Spoolman")
            parsed = urlsplit(moonraker_url)
            if not parsed.hostname:
                raise ConfigError("Impossibile ricavare l'host SSH / Cannot determine SSH host")
            config = ConnectionConfig(moonraker_url, spoolman_url)
            if self.connection_config_path is not None:
                save_connection_config(config, self.connection_config_path)
        except (ConfigError, PrinterInstallError, ServiceError, OSError) as exc:
            raise GUIError(str(exc)) from exc

        self.stop_profile_monitor()
        with self._lock:
            self.moonraker_url = moonraker_url
            self._pending_creation = self._completed_ticket = None
            self.spoolman_url = spoolman_url
            self.ssh_target = f"root@{parsed.hostname}"
            self._firmware_checked = False
        self._accept_inventory(inventory)
        self.start_profile_monitor()
        return config

    def sync_external_profiles(self):
        """Sincronizza anche le bobine create fuori dalla GUI, senza sovrascritture."""
        inventory = self._spoolman_client().inventory()
        self._accept_inventory(inventory)
        if self.real_orca_dir is None:
            return None
        report = sync_profiles(
            inventory,
            self.real_orca_dir,
            system_dir=self.system_dir,
            apply=True,
            ignored_profile_names=self._managed_profiles,
        )
        updated = self._managed_profiles | managed_profiles_from_report(report)
        if updated != self._managed_profiles and self._monitor_state_path is not None:
            save_managed_profiles(
                self._monitor_state_path,
                self.real_orca_dir,
                updated,
            )
        self._managed_profiles = updated
        mirror_errors = []
        with self._lock:
            mirror_names = tuple(item.profile_name for item in self._profiles)
            calibrating = self._job.state in ACTIVE_CALIBRATION_STATES
        if self._standard_orca_mirror_enabled and not calibrating:
            # Files can be edited in either slicer even when Spoolman inventory
            # has not changed. The planner checks both copies and no-op hashes.
            recent = (action.profile_name for action in report.actions
                      if action.status in {"created", "repaired"})
            for name in dict.fromkeys((*recent, *mirror_names)):
                try:
                    self._mirror_standard_orca_profile(name)
                except (GUIError, OSError, ValueError):
                    mirror_errors.append(name)
        if (self._standard_orca_mirror_enabled and not calibrating and self.standard_orca_dir
                and spooler_linking_enabled(self.standard_orca_dir, inventory.url)):
            with self._spooler_link_lock:
                self.link_spooler_profiles(self._spoolman_client(), inventory)
        created = tuple(
            action.profile_name for action in report.actions if action.status == "created"
        )
        now = time.strftime("%H:%M:%S")
        if mirror_errors:
            names = ", ".join(mirror_errors[:3]) + ("…" if len(mirror_errors) > 3 else "")
            self._set_monitor(ProfileMonitorSnapshot(
                "partial",
                f"Mirror Orca da verificare per {len(mirror_errors)} profili ({names}). "
                "Consulta l’anteprima OrcaSlicer standard.",
                f"Review Orca mirroring for {len(mirror_errors)} profiles ({names}). "
                "See the standard OrcaSlicer preview.",
                created,
                now,
            ))
        elif created:
            names = ", ".join(created)
            self._set_monitor(ProfileMonitorSnapshot(
                "created",
                f"Creati automaticamente {len(created)} nuovi profili Orca: {names}",
                f"Automatically created {len(created)} new Orca profiles: {names}",
                created,
                now,
            ))
        else:
            self._set_monitor(ProfileMonitorSnapshot(
                "ready",
                "Spoolman sincronizzato; nessun nuovo profilo da creare",
                "Spoolman synchronized; no new profiles to create",
                (),
                now,
            ))
        return report

    def start_profile_monitor(self) -> None:
        if self.real_orca_dir is None or self._monitor_thread is not None:
            return
        if self.monitor_interval < 5:
            raise GUIError("Intervallo monitor minimo 5 secondi / Minimum monitor interval is 5 seconds")
        try:
            if self._monitor_state_path is not None:
                self._managed_profiles = load_managed_profiles(
                    self._monitor_state_path,
                    self.real_orca_dir,
                )
            self.sync_external_profiles()
        except (ServiceError, ValueError, PAProfileError, OSError, WatchStateError, GUIError) as exc:
            self._set_monitor(ProfileMonitorSnapshot(
                "error",
                f"Spoolman non raggiungibile; nuovo tentativo automatico ogni "
                f"{self.monitor_interval:g} secondi: {exc}",
                f"Spoolman is unavailable; retrying automatically every "
                f"{self.monitor_interval:g} seconds: {exc}",
                (),
                time.strftime("%H:%M:%S"),
            ))
        self._monitor_stop.clear()
        self._monitor_thread = threading.Thread(
            target=self._monitor_loop,
            name="u1fa-spoolman-monitor",
            daemon=True,
        )
        self._monitor_thread.start()

    def _monitor_loop(self) -> None:
        while not self._monitor_stop.wait(self.monitor_interval):
            try:
                self.sync_external_profiles()
            except (ServiceError, ValueError, PAProfileError, OSError, WatchStateError, GUIError) as exc:
                self._set_monitor(ProfileMonitorSnapshot(
                    "error",
                    f"Monitor temporaneamente non disponibile: {exc}",
                    f"Monitor temporarily unavailable: {exc}",
                    (),
                    time.strftime("%H:%M:%S"),
                ))

    def stop_profile_monitor(self) -> None:
        self._monitor_stop.set()
        thread = self._monitor_thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=min(2.0, self.monitor_interval))
        self._monitor_thread = None

    def _printer_target(self, password: str) -> SSHPrinterTarget:
        if not self.ssh_target:
            raise GUIError("Destinazione SSH U1 non configurata")
        use_password = bool(password)
        return GuiPrinterTarget(
            self.ssh_target,
            port=self.ssh_port,
            identity_file=self.identity_file,
            ask_password=use_password,
            password_provider=(lambda: password),
            timeout=self.timeout,
        )

    def prepare_printer_setup(self, password: str) -> PreparedPrinterSetup:
        with self._setup_lock:
            with self._lock:
                if self._job.state in ACTIVE_CALIBRATION_STATES:
                    raise GUIError("Attendere la fine della calibrazione in corso")
            try:
                moonraker = MoonrakerClient(self.moonraker_url, timeout=self.timeout)
                require_safe_printer(moonraker)
                self._firmware_checked = False
                target = self._printer_target(password)
                loaded = moonraker.has_gcode_macro("APA_COIL_RUN_ULTRA")
                plan = plan_printer_setup(target, loaded_by_klipper=loaded)
                self._firmware_checked = loaded and not plan.changes_required
            except PrinterInstallError as exc:
                raise GUIError(str(exc)) from exc
            prepared = PreparedPrinterSetup(
                ticket=secrets.token_urlsafe(32),
                plan=plan,
            )
            with self._lock:
                self._pending_setup = prepared
            return prepared

    def apply_printer_setup(
        self, ticket: str, password: str
    ) -> PrinterSetupReceipt:
        with self._setup_lock:
            with self._lock:
                prepared = self._pending_setup
                if prepared is None or not secrets.compare_digest(prepared.ticket, ticket):
                    raise GUIError("Conferma installazione scaduta o già usata")
                self._pending_setup = None
                if self._job.state in ACTIVE_CALIBRATION_STATES:
                    raise GUIError("Attendere la fine della calibrazione in corso")
            try:
                moonraker = MoonrakerClient(self.moonraker_url, timeout=self.timeout)
                require_safe_printer(moonraker)
                self._firmware_checked = False
                target = self._printer_target(password)
                loaded = moonraker.has_gcode_macro("APA_COIL_RUN_ULTRA")
                current_plan = plan_printer_setup(target, loaded_by_klipper=loaded)
                if current_plan.to_dict() != prepared.plan.to_dict():
                    raise GUIError(
                        "I file o lo stato U1 sono cambiati dopo l'anteprima: operazione annullata"
                    )
                require_safe_printer(moonraker)
                result = install_printer_setup(
                    target,
                    loaded_by_klipper=loaded,
                    power_cycle_required=True,
                    confirmed_plan=prepared.plan,
                )
                self._firmware_checked = loaded and not result.power_cycle_required
            except PrinterInstallError as exc:
                raise GUIError(str(exc)) from exc
            receipt = PrinterSetupReceipt(result=result)
            with self._lock:
                self._last_setup = receipt
            return receipt

    def last_setup(self) -> PrinterSetupReceipt | None:
        with self._lock:
            return self._last_setup

    def _spoolman_client(self) -> SpoolmanClient:
        if self._spoolman_client_factory is not None:
            return self._spoolman_client_factory()
        return SpoolmanClient(self.spoolman_url, timeout=self.timeout)

    def _accept_inventory(self, inventory: SpoolmanInventory) -> tuple[ProfileCandidate, ...]:
        candidates = profile_candidates(inventory)
        with self._lock:
            self._inventory = inventory
            self._profiles = candidates
        return candidates

    def refresh_profiles(self) -> tuple[ProfileCandidate, ...]:
        inventory = self._spoolman_client().inventory()
        return self._accept_inventory(inventory)

    def _creation_inventory(self, client):
        try:
            return client.inventory()
        except (ServiceError, OSError, TimeoutError) as exc:
            raise GUIError(_tr(self.language(),
                "Spoolman non raggiungibile. Verifica Docker, il servizio Spoolman e l’indirizzo configurato. Nessuna bobina creata.",
                "Cannot reach Spoolman. Check Docker, the Spoolman service and the configured address. No spool was created.")) from exc

    def _validate_spool_creation_base(self, base: str) -> None:
        no_write = _tr(self.language(), "Nessun dato scritto in Spoolman.",
                       "No data written to Spoolman.")
        try:
            available = base_profile_path(self.system_dir, base).is_file()
        except ProfileMaterializationError as exc:
            raise GUIError(f"{exc} {no_write}") from exc
        if not available:
            not_found = _tr(self.language(), "Profilo base Snapmaker non trovato",
                            "Snapmaker base profile not found")
            raise GUIError(f"{not_found}: {base}. {no_write}")

    def prepare_spool_creation(
        self,
        request: NewSpoolRequest,
    ) -> PreparedSpoolCreation:
        with self._lock:
            if self._job.state in ACTIVE_CALIBRATION_STATES:
                raise GUIError("Attendere la fine della calibrazione in corso")
        if self.real_orca_dir is None:
            raise GUIError(
                "Cartella reale di Snapmaker Orca non configurata: "
                "nessuna bobina verrà creata"
            )
        inventory = self._creation_inventory(self._spoolman_client())
        try:
            plan = plan_spool_creation(inventory, request)
        except ValueError as exc:
            raise GUIError(str(exc)) from exc
        self._validate_spool_creation_base(plan.base_profile)
        prepared = PreparedSpoolCreation(
            ticket=secrets.token_urlsafe(32),
            plan=plan,
        )
        with self._lock:
            if self._pending_creation and self._pending_creation.plan == plan:
                return self._pending_creation
            self._pending_creation = prepared
        return prepared

    def create_prepared_spool(self, ticket: str) -> SpoolCreationReceipt:
        with self._creation_lock:
            with self._lock:
                if self._completed_ticket and secrets.compare_digest(self._completed_ticket, ticket):
                    return self._last_creation
                prepared = self._pending_creation
                if prepared is None or not secrets.compare_digest(prepared.ticket, ticket):
                    raise GUIError(
                        "Conferma scaduta o già usata: nessuna bobina creata"
                    )
                if self._job.state in ACTIVE_CALIBRATION_STATES:
                    raise GUIError("Attendere la fine della calibrazione in corso")

            client = self._spoolman_client()
            inventory = self._creation_inventory(client)
            try:
                current_plan = plan_spool_creation(inventory, prepared.plan.request)
            except ValueError as exc:
                raise GUIError(str(exc)) from exc
            self._validate_spool_creation_base(current_plan.base_profile)
            with self._lock:
                if self._pending_creation is None or self._pending_creation.ticket != ticket:
                    raise GUIError("Anteprima cambiata / Preview changed")
                self._pending_creation = None
            try:
                result = create_spool_from_plan(client, current_plan)
            except ServiceError as exc:
                raise GUIError(str(exc)) from exc
            try:
                updated_inventory = client.inventory()
                self._accept_inventory(updated_inventory)
                if self.real_orca_dir is None:
                    raise GUIError("Cartella reale di Snapmaker Orca non configurata")
                sync_profiles(
                    updated_inventory,
                    self.real_orca_dir,
                    system_dir=self.system_dir,
                    apply=True,
                    only_profile_names={result.plan.profile_name},
                )
                real_profile_path = find_profile_path(
                    self.real_orca_dir,
                    result.plan.profile_name,
                )
                mirror = self._mirror_standard_orca_profile(result.plan.profile_name)
            except (ServiceError, PAProfileError, OSError, ValueError, GUIError) as exc:
                raise GUIError(
                    f"La bobina Spoolman ID {result.spool_id} è già stata creata, "
                    f"ma la creazione del profilo Orca non è stata completata: {exc}. "
                    "Non creare di nuovo la bobina; aggiornare la pagina iniziale e riprovare la sincronizzazione."
                ) from exc
            spooler_notice = ""
            if mirror and spooler_linking_enabled(self.standard_orca_dir, updated_inventory.url):
                try:
                    with self._spooler_link_lock:
                        merges = client.ensure_preset_link_field()
                        client.link_filament_preset(result.filament_id, mirror.profile_name, merges)
                except (ServiceError, ValueError, OSError) as exc:
                    spooler_notice = str(exc)
            receipt = SpoolCreationReceipt(
                result=result,
                real_profile_path=real_profile_path,
                standard_profile_path=mirror.target_path if mirror else None,
                spooler_notice=spooler_notice,
            )
            with self._lock:
                self._completed_ticket = ticket
                self._last_creation = receipt
            return receipt

    def last_creation(self) -> SpoolCreationReceipt | None:
        with self._lock:
            return self._last_creation

    def profiles(self) -> tuple[ProfileCandidate, ...]:
        with self._lock:
            return self._profiles

    def selection(
        self,
        profile_name: str,
        physical_slot: int,
        temperature: int,
        envelope_mode: str = "auto",
        max_volumetric_speed: float | None = None,
        manufacturer_min_speed: float | None = None,
        manufacturer_max_speed: float | None = None,
        manual_envelope: Envelope | None = None,
    ) -> CalibrationSelection:
        normalized = profile_name.strip().casefold()
        with self._lock:
            matches = [
                item for item in self._profiles
                if item.profile_name.casefold() == normalized
            ]
        if len(matches) != 1:
            raise GUIError("Profilo non presente nell'inventario Spoolman corrente")
        if self.real_orca_dir is None:
            raise GUIError("Cartella reale di Snapmaker Orca non configurata")
        profile_path = self._check_calibration_profile(matches[0].profile_name)
        pa_k_min, pa_k_max, pa_k_source = _material_pa_k_range(matches[0].material)
        if envelope_mode not in {"auto", "manual"}:
            raise GUIError("Modalità envelope non valida")

        if envelope_mode == "manual":
            if manual_envelope is None:
                raise GUIError("Inserire tutti i valori dell'envelope manuale")
            # Reuse the final command validator before showing any confirmation.
            build_calibration_commands(
                physical_slot,
                temperature,
                manual_envelope,
                pa_k_min,
                pa_k_max,
            )
            envelope = manual_envelope
            resolved_value = None
            resolved_source = ""
            max_speed_from_flow = None
            limiting_source = "manual"
            weak_signal_warning = envelope.high_speed < 100
        else:
            try:
                resolved = resolve_max_volumetric_speed(
                    profile_path,
                    self.real_orca_dir,
                    self.system_dir,
                )
                if max_volumetric_speed is None:
                    if resolved is None:
                        raise GUIError(
                            "Max volumetric speed non trovato nel profilo Orca ereditato. "
                            "Inserirlo nel campo di correzione manuale."
                        )
                    resolved_value = resolved.value
                    resolved_source = f"Orca: {resolved.profile_name}"
                else:
                    resolved_value = max_volumetric_speed
                    resolved_source = "correzione manuale"
                calculated = calculate_automatic_envelope(
                    resolved_value,
                    manufacturer_min_speed,
                    manufacturer_max_speed,
                )
            except EnvelopeError as exc:
                raise GUIError(str(exc)) from exc
            envelope = Envelope(
                name=f"Automatico {matches[0].material or 'filamento'}",
                low_speed=calculated.low_speed,
                mid_speed=calculated.mid_speed,
                high_speed=calculated.high_speed,
                low_accel=2000,
                mid_accel=6000,
                high_accel=10000,
            )
            max_speed_from_flow = calculated.max_speed_from_flow
            limiting_source = calculated.limiting_source
            weak_signal_warning = calculated.weak_signal_warning
        return CalibrationSelection(
            profile_name=matches[0].profile_name,
            physical_slot=physical_slot,
            internal_extruder=physical_to_internal(physical_slot),
            temperature=validate_temperature(temperature),
            envelope=envelope,
            envelope_mode=envelope_mode,
            material=matches[0].material,
            max_volumetric_speed=resolved_value,
            max_volumetric_source=resolved_source,
            max_speed_from_flow=max_speed_from_flow,
            manufacturer_min_speed=manufacturer_min_speed,
            manufacturer_max_speed=manufacturer_max_speed,
            limiting_source=limiting_source,
            weak_signal_warning=weak_signal_warning,
            pa_k_min=pa_k_min,
            pa_k_max=pa_k_max,
            pa_k_source=pa_k_source,
        )

    def snapshot(self) -> JobSnapshot:
        with self._lock:
            return self._job

    def _set_job(self, snapshot: JobSnapshot) -> None:
        with self._lock:
            self._job = snapshot

    def _check_calibration_profile(self, name: str) -> Path:
        if self.real_orca_dir is None:
            raise GUIError("Cartella reale di Snapmaker Orca non configurata")
        path = find_profile_path(self.real_orca_dir, name)
        load_calibration_profile(path, name)
        return path

    def _wait_between_spools(self, client: MoonrakerClient) -> None:
        deadline = time.monotonic() + BETWEEN_SPOOLS_TIMEOUT
        while True:
            status = client.safety_status()
            if status.safe_to_modify:
                return
            # Only the observed post-calibration transition is retryable.
            # A real print, pause, disconnect or any other unsafe state stops the queue.
            if not (status.klippy_state.casefold() == "ready"
                    and status.print_state.casefold() in {"standby", "complete"}
                    and not status.virtual_sd_active
                    and status.idle_state.casefold() == "printing"
                    and status.machine_state == "4"):
                raise PrinterInstallError(
                    f"Stato non sicuro fra due bobine: {status.to_dict()}. Nessun comando inviato."
                )
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise PrinterInstallError("La stampante non è tornata inattiva dopo 90 secondi.")
            time.sleep(min(BETWEEN_SPOOLS_POLL, remaining))

    def _prepare_calibration(self, selection: CalibrationSelection, *, wait_for_idle=False):
        self._check_calibration_profile(selection.profile_name)

        client = MoonrakerClient(
            self.moonraker_url,
            timeout=self.timeout,
        )
        if wait_for_idle:
            self._wait_between_spools(client)
            self._check_calibration_profile(selection.profile_name)
        status = require_safe_printer(client)
        if not client.has_gcode_macro("APA_COIL_SET_ENVELOPE"):
            raise GUIError("Macro APA_COIL_SET_ENVELOPE non caricata")
        if not client.has_gcode_macro("APA_COIL_RUN_ULTRA"):
            raise GUIError("Macro APA_COIL_RUN_ULTRA non caricata")
        baseline = parse_gcode_store(
            client.gcode_store(CALIBRATION_STORE_COUNT)
        )
        return status, baseline

    def start(self, selection: CalibrationSelection) -> None:
        if self.ssh_target and not self._firmware_checked:
            message = (
                "Compatibilità firmware non verificata in questa sessione: "
                "eseguire prima il controllo configurazione stampante"
            )
            self._set_job(JobSnapshot("blocked", message, selection))
            raise GUIError(message)
        with self._lock:
            if self._job.state in ACTIVE_CALIBRATION_STATES:
                raise GUIError("Una calibrazione è già in corso")
            self._job = JobSnapshot(
                "checking",
                "Controllo stato stampante e macro…",
                selection,
            )

        try:
            status, baseline = self._prepare_calibration(selection)
        except (PrinterInstallError, PACaptureError, GUIError, PAProfileError) as exc:
            self._set_job(JobSnapshot("blocked", str(exc), selection))
            raise GUIError(str(exc)) from exc

        message = (
            "Calibrazione avviata: "
            f"slot fisico {selection.physical_slot} → "
            f"EXTRUDER={selection.internal_extruder}, "
            f"{selection.temperature} °C. "
            f"Stato iniziale: {status.print_state}/{status.idle_state}."
        )
        started_at = time.time()
        self._set_job(
            JobSnapshot("running", message, selection, started_at=started_at)
        )
        worker = threading.Thread(
            target=self._run_job,
            args=(selection, baseline, started_at),
            name="u1fa-calibration",
            daemon=True,
        )
        worker.start()

    def start_batch(self, selections: tuple[CalibrationSelection, ...]) -> None:
        if self.ssh_target and not self._firmware_checked:
            message = (
                "Compatibilità firmware non verificata in questa sessione: "
                "eseguire prima il controllo configurazione stampante"
            )
            first = selections[0] if selections else None
            self._set_job(JobSnapshot("blocked", message, first))
            raise GUIError(message)
        try:
            plan = build_calibration_batch(
                CalibrationBatchItem(
                    item.profile_name,
                    item.physical_slot,
                    item.temperature,
                )
                for item in selections
            )
        except CalibrationBatchError as exc:
            raise GUIError(str(exc)) from exc
        if plan.count != len(selections):
            raise GUIError("Coda calibrazione non valida")
        for selection in selections:
            self._check_calibration_profile(selection.profile_name)

        with self._lock:
            if self._job.state in ACTIVE_CALIBRATION_STATES:
                raise GUIError("Una calibrazione è già in corso")
            self._job = JobSnapshot(
                "checking",
                f"Preparazione coda calibrazione: {plan.count} bobine",
                selections[0],
            )

        threading.Thread(
            target=self._run_batch,
            args=(selections,),
            name="u1fa-calibration-batch",
            daemon=True,
        ).start()

    def _run_batch(
        self,
        selections: tuple[CalibrationSelection, ...],
    ) -> None:
        total = len(selections)
        for index, selection in enumerate(selections, start=1):
            try:
                if index > 1:
                    self._set_job(JobSnapshot(
                        "waiting_idle",
                        f"Attendo stampante inattiva prima della bobina {index}/{total}.",
                        selection,
                    ))
                    status, baseline = self._prepare_calibration(selection, wait_for_idle=True)
                else:
                    status, baseline = self._prepare_calibration(selection)
            except (PrinterInstallError, PACaptureError, GUIError, PAProfileError) as exc:
                self._set_job(
                    JobSnapshot(
                        "error",
                        f"Coda interrotta prima della bobina {index}/{total}: {exc}",
                        selection,
                    )
                )
                return

            started_at = time.time()
            self._set_job(
                JobSnapshot(
                    "running",
                    "Calibrazione sequenziale "
                    f"{index}/{total}: slot fisico {selection.physical_slot} → "
                    f"EXTRUDER={selection.internal_extruder}, {selection.temperature} °C. "
                    f"Stato iniziale: {status.print_state}/{status.idle_state}.",
                    selection,
                    started_at=started_at,
                )
            )
            if not self._run_job(
                selection,
                baseline,
                started_at,
                batch_index=index,
                batch_total=total,
            ):
                return

    def _complete_calibration(
        self,
        selection: CalibrationSelection,
        suite: Any,
        started_at: float,
        *,
        state: str = "completed",
        message: str | None = None,
    ) -> bool:
        if self.real_orca_dir is None:
            raise GUIError("Cartella reale di Snapmaker Orca non configurata")
        report = update_pa_profile(
            self.real_orca_dir,
            selection.profile_name,
            CalibrationIdentity(),
            suite,
            apply=True,
            manual_profile=True,
            verify_identity=True,
        )
        report_payload = report.to_dict()
        expected = adaptive_pa_values(suite)
        report_payload["expected_pa"] = expected
        self._verify_calibration_pa(report.profile_path, selection.profile_name, expected)
        mirror = None
        try:
            if self._standard_orca_mirror_enabled:
                mirror = self._transfer_calibration_pa(selection.profile_name, expected)
        except (GUIError, PAProfileError, StandardOrcaMirrorError, OSError, ValueError) as exc:
            report_payload["standard_orca_mirror_error"] = str(exc)
            self._set_job(
                JobSnapshot(
                    "mirror_pending",
                    str(exc),
                    selection,
                    report_payload,
                    started_at,
                )
            )
            return False
        if mirror is not None:
            report_payload["standard_orca_mirror"] = mirror.to_dict()
            if message and state == "running":
                message = message.replace("profilo Snapmaker Orca aggiornato con backup",
                                          "PA verificato in entrambi gli slicer")
        self._set_job(
            JobSnapshot(
                state,
                message
                or "Calibrazione completata; profilo Snapmaker Orca aggiornato con backup.",
                selection,
                report_payload,
                started_at,
            )
        )
        return True

    @staticmethod
    def _verify_calibration_pa(path: Path, name: str, expected: dict) -> None:
        data = load_calibration_profile(path, name)
        if any(data.get(key) != value for key, value in expected.items()):
            raise GUIError(f"PA non corrispondente alla calibrazione: {path.name}")

    def _transfer_calibration_pa(self, name: str, expected: dict, *, retry=False):
        if not self._standard_orca_mirror_enabled or self.standard_orca_dir is None:
            raise GUIError("Mirror Orca Slicer non attivo")
        if self.real_orca_dir is None:
            raise GUIError("Cartella Snapmaker Orca non disponibile")
        plan = plan_standard_orca_mirror(
            self.real_orca_dir, self.standard_orca_dir, name, import_pa=retry,
        )
        if plan.action == "blocked":
            raise GUIError(plan.reason)
        self._verify_calibration_pa(plan.source_path, name, expected)
        result = apply_standard_orca_mirror(plan)
        self._verify_calibration_pa(result.target_path, name, expected)
        self._verify_calibration_pa(result.source_path, name, expected)
        return result

    def retry_calibration_mirror(self) -> None:
        with self._lock:
            job = self._job
            if job.state != "mirror_pending" or job.selection is None or not job.report:
                raise GUIError("Nessuna copia del PA da riprovare")
            self._job = JobSnapshot("retrying_mirror", "Copia PA in Orca standard…",
                                    job.selection, job.report, job.started_at)
        report = dict(job.report)
        try:
            mirror = self._transfer_calibration_pa(
                job.selection.profile_name, report["expected_pa"], retry=True,
            )
        except (GUIError, PAProfileError, StandardOrcaMirrorError, OSError, ValueError) as exc:
            self._set_job(JobSnapshot("mirror_pending", str(exc), job.selection, report, job.started_at))
            return
        report.pop("standard_orca_mirror_error", None)
        report["standard_orca_mirror"] = mirror.to_dict()
        self._set_job(JobSnapshot("completed", "PA verificato in entrambi gli slicer.",
                                  job.selection, report, job.started_at))

    def _run_job(
        self,
        selection: CalibrationSelection,
        baseline,
        started_at: float | None = None,
        *,
        batch_index: int | None = None,
        batch_total: int | None = None,
    ) -> bool:
        client = MoonrakerClient(
            self.moonraker_url,
            timeout=max(15.0, self.timeout),
        )
        started_at = time.time() if started_at is None else started_at
        previous = baseline
        captured = []
        read_failures = 0
        try:
            envelope_command, run_command = selection.commands
            client.run_gcode(envelope_command)
            try:
                client.run_gcode(run_command)
            except PrinterInstallError as exc:
                if not _is_moonraker_command_timeout(exc):
                    raise
                # The request can time out while Klipper is already executing
                # the macro. Never resend it: polling below verifies whether a
                # complete suite appears in gcode_store.
                self._set_job(
                    JobSnapshot(
                        "running",
                        "Moonraker non ha confermato il comando entro il timeout; "
                        "verifico la calibrazione già avviata senza reinviarla.",
                        selection,
                        started_at=started_at,
                    )
                )
            deadline = time.time() + 3 * 60 * 60
            while time.time() < deadline:
                try:
                    current = parse_gcode_store(
                        client.gcode_store(CALIBRATION_STORE_COUNT)
                    )
                except (PrinterInstallError, PACaptureError) as exc:
                    read_failures += 1
                    if read_failures >= MOONRAKER_READ_FAILURE_LIMIT:
                        raise GUIError(
                            "Moonraker non raggiungibile dopo "
                            f"{read_failures} tentativi: {exc}"
                        ) from exc
                    delay = _moonraker_retry_delay(
                        read_failures, self.poll_interval
                    )
                    self._set_job(
                        JobSnapshot(
                            "running",
                            "Connessione Moonraker temporaneamente interrotta; "
                            f"nuovo tentativo {read_failures + 1}/"
                            f"{MOONRAKER_READ_FAILURE_LIMIT} tra {delay:g} secondi. "
                            "La calibrazione non viene riavviata.",
                            selection,
                            started_at=started_at,
                        )
                    )
                    time.sleep(delay)
                    continue

                if read_failures:
                    self._set_job(
                        JobSnapshot(
                            "running",
                            "Connessione Moonraker ripristinata; recupero dei risultati in corso.",
                            selection,
                            started_at=started_at,
                        )
                    )
                    read_failures = 0
                try:
                    captured.extend(new_gcode_entries(previous, current))
                    previous = current
                    text = response_text(captured)
                    suite, _, _ = last_complete_suite_span(text)
                except PAParseError:
                    time.sleep(self.poll_interval)
                    continue
                except PACaptureError:
                    try:
                        cached = latest_cached_suite(current)
                    except PACaptureError:
                        captured = []
                        previous = current
                        time.sleep(self.poll_interval)
                        continue
                    if cached.completed_at < started_at - 5:
                        captured = []
                        previous = current
                        time.sleep(self.poll_interval)
                        continue
                    suite = cached.suite
                is_batch = batch_index is not None and batch_total is not None
                is_last = not is_batch or batch_index == batch_total
                completion_state = "completed" if is_last else "running"
                completion_message = None
                if is_batch:
                    if is_last:
                        completion_message = (
                            f"Coda completata: {batch_total}/{batch_total} bobine calibrate; "
                            "ultimo profilo Snapmaker Orca aggiornato con backup."
                        )
                    else:
                        completion_message = (
                            f"Calibrazione {batch_index}/{batch_total} completata; "
                            "profilo Snapmaker Orca aggiornato con backup. "
                            "Avvio della bobina successiva."
                        )
                if not self._complete_calibration(
                    selection,
                    suite,
                    started_at,
                    state=completion_state,
                    message=completion_message,
                ):
                    return False
                return True
            raise GUIError("Tempo massimo superato senza una suite ULTRA completa")
        except (GUIError, PrinterInstallError, PACaptureError, PAProfileError) as exc:
            self._set_job(
                JobSnapshot(
                    "error",
                    f"{exc}. Controllare Fluidd: non viene inviato alcun riavvio automatico.",
                    selection,
                    started_at=started_at,
                )
            )
            return False

    def start_recovery(self) -> None:
        with self._lock:
            job = self._job
            if job.state in ACTIVE_CALIBRATION_STATES:
                raise GUIError("Attendere l'operazione già in corso")
            if (
                job.state != "error"
                or job.selection is None
                or job.started_at is None
            ):
                raise GUIError("Nessuna calibrazione recente da recuperare")
            selection = job.selection
            started_at = job.started_at
            self._job = JobSnapshot(
                "recovering",
                "Recupero dell'ultima suite completa da Moonraker; nessun G-code inviato.",
                selection,
                started_at=started_at,
            )
        threading.Thread(
            target=self._run_recovery,
            args=(selection, started_at),
            name="u1fa-calibration-recovery",
            daemon=True,
        ).start()

    def _run_recovery(
        self,
        selection: CalibrationSelection,
        started_at: float,
    ) -> None:
        client = MoonrakerClient(
            self.moonraker_url,
            timeout=max(15.0, self.timeout),
        )
        last_error = ""
        for attempt in range(1, MOONRAKER_RECOVERY_ATTEMPTS + 1):
            try:
                current = parse_gcode_store(
                    client.gcode_store(CALIBRATION_STORE_COUNT)
                )
                cached = latest_cached_suite(current)
                if cached.completed_at < started_at - 5:
                    raise GUIError(
                        "L'ultima suite completa è precedente alla calibrazione selezionata: "
                        "recupero bloccato"
                    )
                if not self._complete_calibration(
                    selection, cached.suite, started_at
                ):
                    return
                return
            except GUIError as exc:
                last_error = str(exc)
                break
            except PAProfileError as exc:
                last_error = str(exc)
                break
            except (PrinterInstallError, PACaptureError) as exc:
                last_error = str(exc)
                if attempt >= MOONRAKER_RECOVERY_ATTEMPTS:
                    break
                delay = _moonraker_retry_delay(attempt, self.poll_interval)
                self._set_job(
                    JobSnapshot(
                        "recovering",
                        f"Recupero non ancora riuscito ({attempt}/"
                        f"{MOONRAKER_RECOVERY_ATTEMPTS}); nuovo tentativo tra "
                        f"{delay:g} secondi. Nessun G-code inviato.",
                        selection,
                        started_at=started_at,
                    )
                )
                time.sleep(delay)
        self._set_job(
            JobSnapshot(
                "error",
                f"Recupero non riuscito: {last_error}. Nessun G-code inviato; "
                "la calibrazione non è stata ripetuta.",
                selection,
                started_at=started_at,
            )
        )


def _page(
    title: str,
    body: str,
    refresh: int | None = None,
    language: str = "it",
) -> str:
    refresh_tag = (
        "" if refresh is None
        else f'<meta http-equiv="refresh" content="{refresh}">'
    )
    return f"""<!doctype html>
<html lang="{language}"><head><meta charset="utf-8">{refresh_tag}
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" type="image/png" href="/assets/u1fa-logo.png">
<title>{html.escape(title)}</title>
<style>
body{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;background:#101318;color:#eef2f7;margin:0}}
main{{max-width:850px;margin:32px auto;padding:0 18px}}
.card{{background:#1a2029;border:1px solid #303a48;border-radius:16px;padding:22px;margin:16px 0}}
.brand{{display:flex;align-items:center;gap:16px;margin:0 0 22px}}
.brand-copy{{flex:1}}
.language{{display:flex;gap:6px;align-self:flex-start}} .language a{{padding:8px 10px;border-radius:8px;background:#273242;color:#eef2f7;text-decoration:none;font-weight:700}} .language a.active{{background:#35a7ff;color:#07111a}}
.brand img{{width:104px;height:104px;object-fit:contain;background:#fff;border-radius:50%;padding:4px;box-sizing:border-box}}
.brand strong{{display:block;font-size:21px}} .brand span{{color:#aeb9c8}}
h1{{font-size:28px}} label{{display:block;margin:14px 0 6px}}
select,input,textarea{{width:100%;box-sizing:border-box;padding:11px;border-radius:9px;border:1px solid #4a5667;background:#0f141b;color:#fff}}
input[type="color"]{{height:48px;padding:4px;cursor:pointer}}
input[type="color"]::-webkit-color-swatch-wrapper{{padding:0}}
input[type="color"]::-webkit-color-swatch{{border:0;border-radius:6px}}
.color-control{{display:grid;grid-template-columns:76px 1fr 48px;gap:10px;align-items:center}}
.color-sample{{display:block;width:48px;height:48px;border:2px solid #eef2f7;border-radius:9px;box-sizing:border-box}}
button,.button{{display:inline-block;background:#35a7ff;color:#07111a;border:0;border-radius:10px;padding:12px 18px;font-weight:700;text-decoration:none;cursor:pointer}}
.danger{{background:#ffb020}} .secondary{{background:#39485b;color:#eef2f7}} .ok{{color:#6ee7a8}} .warn{{color:#ffd166}} .muted{{color:#aeb9c8}}
pre{{white-space:pre-wrap;background:#0c1117;padding:14px;border-radius:10px;border:1px solid #303a48}}
.grid{{display:grid;grid-template-columns:1fr 1fr;gap:14px}} @media(max-width:620px){{.grid{{grid-template-columns:1fr}}.brand img{{width:82px;height:82px}}}}
</style></head><body><main><div class="brand"><img src="/assets/u1fa-logo.png" alt="Logo U1FA"><div class="brand-copy"><strong>U1 Filament Automation</strong><span>by Bottega3DLab · v{html.escape(__version__)}</span></div><div class="language"><a class="{'active' if language == 'it' else ''}" href="/language?lang=it">IT</a><a class="{'active' if language == 'en' else ''}" href="/language?lang=en">EN</a></div></div>{body}</main></body></html>"""


def _update_card(
    controller: CalibrationController,
    token: str,
    language: str,
) -> str:
    snapshot = controller.update_snapshot()
    message = snapshot.message_en if language == "en" else snapshot.message_it
    if snapshot.state == "available" and snapshot.info is not None:
        content = f"""<p class="warn"><strong>{html.escape(message)}</strong></p>
<p><a class="button danger" href="/updates">{_tr(language, 'Mostra aggiornamento', 'View update')}</a></p>"""
    elif snapshot.state == "downloaded":
        content = f"""<p class="ok"><strong>{html.escape(message)}</strong></p>
<p><a class="button" href="/updates">{_tr(language, 'Installa aggiornamento', 'Install update')}</a></p>"""
    elif snapshot.state == "checking":
        content = f'<p class="muted">{html.escape(message)}</p>'
    else:
        style = "ok" if snapshot.state == "current" else "muted"
        content = f"""<p class="{style}">{html.escape(message)}</p>
<form method="post" action="/updates/check"><input type="hidden" name="token" value="{token}">
<button class="secondary" type="submit">{_tr(language, 'Controlla ora', 'Check now')}</button></form>"""
    return f"""<div class="card"><h2>{_tr(language, 'Aggiornamenti U1FA', 'U1FA updates')}</h2>
{content}<p class="muted">{_tr(language, "Il controllo riguarda soltanto l’app sul computer: non aggiorna il firmware e non invia comandi alla U1.", "This check only concerns the computer app: it does not update firmware or send commands to the U1.")}</p></div>"""


def _updates_page(
    controller: CalibrationController,
    token: str,
    error: str = "",
    language: str = "it",
) -> str:
    snapshot = controller.update_snapshot()
    message = snapshot.message_en if language == "en" else snapshot.message_it
    error_box = "" if not error else f'<p class="warn">{html.escape(error)}</p>'
    content = f"<p>{html.escape(message)}</p>"
    if snapshot.state == "error":
        releases_url = f"https://github.com/{DEFAULT_GITHUB_REPOSITORY}/releases"
        content += f"""<form method="post" action="/updates/check">
<input type="hidden" name="token" value="{token}">
<button class="secondary" type="submit">{_tr(language, 'Riprova il controllo', 'Try checking again')}</button></form>
<p><a class="button secondary" href="{html.escape(releases_url)}" target="_blank" rel="noopener noreferrer">{_tr(language, 'Apri manualmente le release GitHub', 'Open GitHub releases manually')}</a></p>
<p class="muted">{_tr(language, "Usa questo collegamento soltanto come alternativa se il controllo automatico continua a non rispondere.", "Use this link only as a fallback if the automatic check keeps failing.")}</p>"""
    if snapshot.info is not None:
        info = snapshot.info
        notes = html.escape(info.notes or _tr(
            language,
            "Nessuna nota di versione pubblicata.",
            "No release notes were published.",
        )).replace("\n", "<br>")
        size_mb = info.asset.size / (1024 * 1024)
        details = f"""<h2>{html.escape(info.title or info.tag)}</h2>
<p><strong>{_tr(language, 'Versione', 'Version')}:</strong> {html.escape(info.version)}<br>
<strong>{_tr(language, 'Pacchetto', 'Package')}:</strong> {html.escape(info.asset.name)} ({size_mb:.1f} MB)<br>
<strong>SHA-256:</strong> <code>{html.escape(info.asset.sha256)}</code></p>
<div class="card"><strong>{_tr(language, 'Novità', 'What is new')}</strong><p class="muted">{notes}</p></div>"""
        if snapshot.state == "available":
            action = f"""<form method="post" action="/updates/download">
<input type="hidden" name="token" value="{token}">
<label><input style="width:auto" type="checkbox" name="confirm" value="yes" required> {_tr(language, 'Confermo di voler scaricare il pacchetto per questo computer', 'I confirm that I want to download the package for this computer')}</label>
<p><button class="danger" type="submit">{_tr(language, 'Scarica e verifica aggiornamento', 'Download and verify update')}</button></p></form>"""
        elif snapshot.state == "downloaded" and snapshot.local_path is not None:
            action = f"""<p class="ok"><strong>{_tr(language, 'Download completato e SHA-256 verificato.', 'Download complete and SHA-256 verified.')}</strong><br><code>{html.escape(str(snapshot.local_path))}</code></p>
<form method="post" action="/updates/open"><input type="hidden" name="token" value="{token}">
<label><input style="width:auto" type="checkbox" name="confirm" value="yes" required> {_tr(language, 'Confermo di voler aprire il pacchetto di installazione', 'I confirm that I want to open the installation package')}</label>
<p><button class="danger" type="submit">{_tr(language, 'Apri installer verificato', 'Open verified installer')}</button></p></form>"""
        else:
            action = ""
        content += details + action
    content += f"""<p><a class="button secondary" href="/">{_tr(language, 'Torna alla schermata iniziale', 'Return to home')}</a></p>
<p class="muted">{_tr(language, "U1FA non si sostituisce mentre è in esecuzione. Su macOS si apre il DMG, su Windows l’installer e su Linux la cartella dell’AppImage; l’installazione resta sempre una scelta dell’utente.", "U1FA never replaces itself while it is running. On macOS it opens the DMG, on Windows the installer, and on Linux the AppImage folder; installation always remains the user's choice.")}</p>"""
    return _page(
        _tr(language, "Aggiornamenti U1FA", "U1FA updates"),
        f"<h1>{_tr(language, 'Aggiornamenti U1FA', 'U1FA updates')}</h1><div class=\"card\">{error_box}{content}</div>",
        refresh=2 if snapshot.state in {"checking", "downloading"} else None,
        language=language,
    )


def _envelope_controls(language: str) -> str:
    return f"""
<div class="card inset"><h3>{_tr(language, 'Envelope di calibrazione', 'Calibration envelope')}</h3>
<label>{_tr(language, 'Modalità envelope', 'Envelope mode')}</label>
<select name="envelope_mode" required>
<option value="auto">{_tr(language, 'Automatico dal profilo filamento (consigliato)', 'Automatic from filament profile (recommended)')}</option>
<option value="manual">{_tr(language, 'Manuale avanzato', 'Advanced manual')}</option>
</select>
<p class="muted">{_tr(language, "In automatico l’app legge il Max volumetric speed ereditato dal profilo Snapmaker Orca. PLA/PETG determina il profilo di base; il calcolo usa il limite reale del profilo, non una velocità indovinata dal solo nome del materiale.", "In automatic mode the app reads the Max volumetric speed inherited by the Snapmaker Orca profile. PLA/PETG selects the base profile; the calculation uses the profile's real limit rather than guessing a speed from the material name alone.")}</p>
<div class="grid"><div><label>{_tr(language, 'Correzione flusso massimo mm³/s (facoltativa)', 'Max flow override mm³/s (optional)')}</label>
<input name="max_volumetric_speed" type="number" min="0.1" max="100" step="0.1" placeholder="{_tr(language, 'Automatico da Orca', 'Automatic from Orca')}"></div>
<div><label>{_tr(language, 'Velocità produttore min/max mm/s (facoltative)', 'Manufacturer min/max speed mm/s (optional)')}</label>
<div class="grid"><input name="manufacturer_min_speed" type="number" min="1" max="1000" step="1" placeholder="min"><input name="manufacturer_max_speed" type="number" min="1" max="1000" step="1" placeholder="max"></div></div></div>
<p class="muted">{_tr(language, 'I limiti del produttore sono velocità lineari di stampa: inseriscili solo quando sono dichiarati per quel filamento (esempio: 30–70 mm/s).', 'Manufacturer limits are linear print speeds: enter them only when they are specified for that filament (example: 30–70 mm/s).')}</p>
<details><summary>{_tr(language, 'Valori manuali avanzati (usati soltanto scegliendo Manuale)', 'Advanced manual values (used only when Manual is selected)')}</summary>
<div class="grid"><div><label>LOW / MID / HIGH mm/s</label><div class="grid"><input name="manual_low_speed" type="number" value="100"><input name="manual_mid_speed" type="number" value="218"><input name="manual_high_speed" type="number" value="336"></div></div>
<div><label>LOW / MID / HIGH mm/s²</label><div class="grid"><input name="manual_low_accel" type="number" value="2000"><input name="manual_mid_accel" type="number" value="6000"><input name="manual_high_accel" type="number" value="10000"></div></div></div>
<p class="warn">{_tr(language, 'Modalità esperta: i valori devono essere crescenti e non possono superare 336 mm/s o 10000 mm/s².', 'Expert mode: values must be ascending and cannot exceed 336 mm/s or 10000 mm/s².')}</p></details></div>"""


def _home(
    controller: CalibrationController,
    token: str,
    error: str = "",
    language: str = "it",
) -> str:
    profiles = controller.profiles()
    beta_box = ""
    if "b" in __version__.casefold():
        beta_box = f"""<div class="card"><p class="warn"><strong>{_tr(language, 'Versione beta privata per collaudo.', 'Private beta for testing.')}</strong> {_tr(language, 'Usa prima i controlli in sola lettura. Non applicare modifiche alla stampante mentre è in stampa e interrompi il test se compare un file non riconosciuto.', 'Run the read-only checks first. Never modify the printer while it is printing, and stop testing if an unknown file is reported.')}</p></div>"""
    spool_word = _tr(language, "bobine", "spools")
    options = "".join(
        f'<option value="{html.escape(item.profile_name, quote=True)}">'
        f'{html.escape(item.profile_name)} — {spool_word} {html.escape(str(list(item.spool_ids)))}'
        "</option>"
        for item in profiles
    )
    error_box = "" if not error else f'<p class="warn">{html.escape(error)}</p>'
    monitor = controller.monitor_snapshot()
    monitor_message = monitor.message_en if language == "en" else monitor.message_it
    monitor_class = "warn" if monitor.state in {"error", "partial"} else "ok"
    monitor_heading = _tr(
        language,
        "Sincronizzazione automatica in attesa" if monitor.state == "error" else "Sincronizzazione automatica attiva",
        "Automatic synchronization waiting" if monitor.state == "error" else "Automatic synchronization active",
    )
    monitor_time = (
        "" if not monitor.checked_at
        else f" · {_tr(language, 'ultimo controllo', 'last check')} {html.escape(monitor.checked_at)}"
    )
    connections = controller.connection_config()
    if connections is None:
        connection_box = f"""<div class="card"><h2>{_tr(language, 'Connessioni da configurare', 'Connections need setup')}</h2>
<p class="warn">{_tr(language, "Questa installazione non conosce ancora l'indirizzo della U1. Inseriscilo una sola volta e verrà verificato senza inviare comandi alla stampante.", "This installation does not know the U1 address yet. Enter it once; it will be verified without sending printer commands.")}</p>
<p><a class="button danger" href="/connections">{_tr(language, 'Configura U1 e Spoolman', 'Configure U1 and Spoolman')}</a></p></div>"""
    else:
        connection_box = f"""<div class="card"><h2>{_tr(language, 'Connessioni', 'Connections')}</h2>
<p><strong>U1 / Moonraker:</strong> <code>{html.escape(connections.moonraker_url)}</code><br>
<strong>Spoolman:</strong> <code>{html.escape(connections.spoolman_url)}</code></p>
<p><a class="button secondary" href="/connections">{_tr(language, 'Modifica indirizzi', 'Change addresses')}</a></p></div>"""
    standard_orca_box = ""
    standard_target = controller.standard_orca_target()
    if standard_target is not None:
        enabled = controller.standard_orca_mirror_is_enabled()
        status_text = _tr(
            language,
            "attivo" if enabled else "disattivato",
            "enabled" if enabled else "disabled",
        )
        status_class = "ok" if enabled else "muted"
        standard_orca_box = f"""<div class="card"><p><strong>Orca Slicer standard:</strong> <span class="{status_class}">{status_text}</span></p>
<p class="muted">{_tr(language, 'Opzionale: mantiene una copia protetta dei profili U1FA anche in Orca Slicer standard, senza sostituire Snapmaker Orca come slicer principale.', 'Optional: keeps a protected copy of U1FA profiles in standard Orca Slicer without replacing Snapmaker Orca as the primary slicer.')}</p>
<p><a class="button secondary" href="/standard-orca">{_tr(language, 'Gestisci profili Orca Slicer', 'Manage Orca Slicer profiles')}</a></p></div>"""

    else:
        label = _tr(language, "Gestisci profili Orca Slicer", "Manage Orca Slicer profiles")
        standard_orca_box = f'<div class="card"><a class="button" href="/standard-orca">{label}</a></div>'

    legacy_warning = ""
    if controller.legacy_mac_sync_loaded:
        legacy_warning = f'<p class="warn">{_tr(language, "Vecchio servizio Spoolman–Orca attivo: può sovrascrivere i profili. U1FA non lo disattiva automaticamente.", "The legacy Spoolman–Orca service is active and may overwrite profiles. U1FA does not disable it automatically.")}</p>'
    calibration_form = f"""
<form method="post" action="/preview">
<input type="hidden" name="token" value="{token}">
<label>{_tr(language, 'Bobina / profilo Spoolman', 'Spoolman spool / profile')}</label><select name="profile_name" required>{options}</select>
<div class="grid"><div><label>{_tr(language, 'Estrusore fisico', 'Physical extruder')}</label><select name="physical_slot">
<option value="1">1 → {_tr(language, 'interno', 'internal')} 0</option><option value="2">2 → {_tr(language, 'interno', 'internal')} 1</option>
<option value="3">3 → {_tr(language, 'interno', 'internal')} 2</option><option value="4">4 → {_tr(language, 'interno', 'internal')} 3</option>
</select></div><div><label>{_tr(language, 'Temperatura', 'Temperature')} °C</label><input name="temperature" type="number" min="170" max="300" value="220" required></div></div>
{_envelope_controls(language)}
<p><button type="submit">{_tr(language, 'Controlla e mostra i comandi', 'Check and show commands')}</button></p>
</form>""" if profiles else f"""<p class="muted">{_tr(language, 'Non ci sono ancora bobine utilizzabili. Creane una con il pulsante qui sopra.', 'There are no usable spools yet. Create one with the button above.')}</p>"""
    body = f"""
<h1>U1 Filament Automation</h1>
<p class="muted">{_tr(language, 'Bobina Spoolman → profilo Snapmaker Orca → calibrazione Adaptive PA.', 'Spoolman spool → Snapmaker Orca profile → Adaptive PA calibration.')}</p>
{beta_box}
{_update_card(controller, token, language)}
{connection_box}
{legacy_warning}
<div class="card"><h2>{_tr(language, '0. Configurazione o ripristino U1FA AutoPA Mod', '0. Set up or restore U1FA AutoPA Mod')}</h2>
<p>{_tr(language, "Controlla e, solo dopo due conferme, installa U1FA AutoPA Mod, la modifica Bottega3DLab per la calibrazione automatica dell’Adaptive Pressure Advance sulla Snapmaker U1. Dopo ogni aggiornamento firmware usa di nuovo questo controllo: ripristina calibratore, macro e include soltanto se l’originale Snapmaker è compatibile, crea backup verificati e blocca file sconosciuti.", "Checks and, only after two confirmations, installs U1FA AutoPA Mod, the Bottega3DLab modification for automatic Adaptive Pressure Advance calibration on the Snapmaker U1. Run this check again after every firmware update: it restores the calibrator, macro and include only when the Snapmaker original is compatible, creates verified backups and blocks unknown files.")}</p>
<p><a class="button secondary" href="/printer-setup">{_tr(language, 'Controlla configurazione stampante', 'Check printer setup')}</a></p></div>
<div class="card">{error_box}<h2>{_tr(language, '1. Nuova bobina', '1. New spool')}</h2>
<p>{_tr(language, "Inserisci i dati una volta sola: l'app crea o riusa vendor e filamento in Spoolman, crea la bobina e genera un solo nuovo profilo direttamente in Snapmaker Orca.", "Enter the data once: the app creates or reuses the vendor and filament in Spoolman, creates the spool and generates one new profile directly in Snapmaker Orca.")}</p>
<p><a class="button danger" href="/new-spool">{_tr(language, 'Aggiungi nuova bobina', 'Add new spool')}</a></p></div>
<div class="card"><h2>{_tr(language, '2. Calibra una bobina già presente', '2. Calibrate an existing spool')}</h2><p class="muted">{_tr(language, 'Durata indicativa della calibrazione Adaptive PA: circa 10 minuti.', 'Estimated Adaptive PA calibration time: approximately 10 minutes.')}</p><p class="muted">{_tr(language, 'Nota Snapmaker Orca 2.4: il comando Adaptive PA non è più mostrato nell’interfaccia di Orca. La funzione resta nel motore di slicing e U1FA la abilita direttamente nel profilo filamento insieme al modello calibrato.', 'Snapmaker Orca 2.4 note: the Adaptive PA control is no longer shown in Orca\'s interface. The feature remains in the slicing engine and U1FA enables it directly in the filament profile together with the calibrated model.')}</p><p class="warn"><strong>{_tr(language, 'Durante tutta la calibrazione lascia U1FA aperta e Snapmaker Orca completamente chiuso.', 'Keep U1FA open and Snapmaker Orca completely closed throughout the calibration.')}</strong></p>{calibration_form}<p><a class="button secondary" href="/batch-calibration">{_tr(language, 'Calibra 2–4 bobine in sequenza', 'Calibrate 2–4 spools sequentially')}</a></p></div>
<div class="card"><p><strong>{monitor_heading}</strong></p><p class="{monitor_class}">{html.escape(monitor_message)}{monitor_time}</p><p class="muted">{_tr(language, 'Anche le bobine aggiunte manualmente dal sito Spoolman vengono rilevate mentre l’app è aperta. I profili mancanti vengono creati in Orca senza sovrascrivere quelli esistenti; una cancellazione manuale viene rispettata.', 'Spools added manually from the Spoolman website are also detected while the app is open. Missing Orca profiles are created without overwriting existing ones; manual deletion is respected.')}</p></div>
{standard_orca_box}
<div class="card"><p><strong>{_tr(language, 'Protezione attiva', 'Active protection')}</strong></p><p class="muted">{_tr(language, "Il pulsante di avvio appare solo dopo l'anteprima. Prima dell'invio vengono verificati stampante inattiva, macro caricate, profilo esatto e mapping dello slot.", 'The start button appears only after the preview. Before sending commands, the app verifies that the printer is idle, the macros are loaded, the exact profile exists and the slot mapping is correct.')}</p></div>"""
    body += f"""<div class="card"><p><strong>{_tr(language, 'Applicazione', 'Application')}</strong></p>
<p class="muted">{_tr(language, "Chiude in sicurezza U1FA e il monitor Spoolman. L'operazione viene bloccata durante una calibrazione attiva.", 'Safely closes U1FA and the Spoolman monitor. Closing is blocked while a calibration is active.')}</p>
<p><a class="button secondary" href="/shutdown">{_tr(language, 'Chiudi applicazione', 'Close application')}</a></p></div>"""
    return _page("U1 Filament Automation", body, language=language)


def _batch_form(
    controller: CalibrationController,
    token: str,
    error: str = "",
    language: str = "it",
) -> str:
    profiles = controller.profiles()
    error_box = "" if not error else f'<p class="warn">{html.escape(error)}</p>'
    if not profiles:
        body = f"""<h1>{_tr(language, 'Calibrazione sequenziale', 'Sequential calibration')}</h1>
<div class="card">{error_box}<p class="muted">{_tr(language, 'Non ci sono bobine utilizzabili. Crea prima una bobina dalla schermata iniziale.', 'There are no usable spools. Create a spool from the home screen first.')}</p>
<p><a class="button secondary" href="/">{_tr(language, 'Torna indietro', 'Go back')}</a></p></div>"""
        return _page(
            _tr(language, "Calibrazione sequenziale", "Sequential calibration"),
            body,
            language=language,
        )

    options = "".join(
        f'<option value="{html.escape(item.profile_name, quote=True)}">'
        f'{html.escape(item.profile_name)}</option>'
        for item in profiles
    )
    rows = []
    for index in range(1, 5):
        required = " required" if index == 1 else ""
        empty = "" if index == 1 else (
            f'<option value="">{_tr(language, "— non usare —", "— do not use —")}</option>'
        )
        slot_options = "".join(
            f'<option value="{slot}"'
            + (" selected" if slot == index else "")
            + f'>{slot} → {_tr(language, "interno", "internal")} {slot - 1}</option>'
            for slot in range(1, 5)
        )
        rows.append(f"""
<div class="card inset"><h3>{_tr(language, 'Bobina', 'Spool')} {index}</h3>
<label>{_tr(language, 'Bobina / profilo Spoolman', 'Spoolman spool / profile')}</label>
<select name="profile_name_{index}"{required}>{empty}{options}</select>
<div class="grid"><div><label>{_tr(language, 'Estrusore fisico', 'Physical extruder')}</label>
<select name="physical_slot_{index}">{slot_options}</select></div>
<div><label>{_tr(language, 'Temperatura', 'Temperature')} °C</label>
<input name="temperature_{index}" type="number" min="170" max="300" value="220"></div></div>
</div>""")
    body = f"""
<h1>{_tr(language, 'Calibrazione sequenziale', 'Sequential calibration')}</h1>
<div class="card">{error_box}
<p>{_tr(language, 'Seleziona da 2 a 4 bobine. U1FA le calibrerà rigorosamente una alla volta, completerà il salvataggio del profilo corrente e solo dopo passerà alla successiva.', 'Select 2 to 4 spools. U1FA will calibrate them strictly one at a time, complete the current profile update, and only then move to the next spool.')}</p>
<p class="warn"><strong>{_tr(language, 'Usa uno slot fisico diverso per ogni bobina. Al primo errore la coda si ferma e le bobine successive non vengono avviate.', 'Use a different physical slot for each spool. At the first error the queue stops and later spools are not started.')}</strong></p>
<p class="muted">{_tr(language, 'Per la coda viene usato l’envelope automatico già esistente, calcolato separatamente dal Max volumetric speed di ogni profilo Orca. Il flusso singolo e la modalità manuale avanzata restano disponibili dalla schermata iniziale.', 'The queue uses the existing automatic envelope, calculated separately from each Orca profile Max volumetric speed. Single-spool calibration and advanced manual mode remain available from the home screen.')}</p>
<form method="post" action="/batch-preview">
<input type="hidden" name="token" value="{token}">
{''.join(rows)}
<p><button type="submit">{_tr(language, 'Controlla la coda', 'Check queue')}</button> <a class="button secondary" href="/">{_tr(language, 'Annulla', 'Cancel')}</a></p>
</form></div>"""
    return _page(
        _tr(language, "Calibrazione sequenziale", "Sequential calibration"),
        body,
        language=language,
    )


def _batch_preview(
    selections: tuple[CalibrationSelection, ...],
    token: str,
    language: str = "it",
) -> str:
    items = []
    hidden = [f'<input type="hidden" name="token" value="{token}">']
    total_minutes = len(selections) * 10
    for index, selection in enumerate(selections, start=1):
        envelope = selection.envelope
        items.append(
            "<li><strong>"
            + html.escape(selection.profile_name)
            + "</strong><br>"
            + f"{_tr(language, 'Slot fisico', 'Physical slot')} {selection.physical_slot} → "
            + f"EXTRUDER={selection.internal_extruder}; {selection.temperature} °C<br>"
            + f"LOW/MID/HIGH {envelope.low_speed}/{envelope.mid_speed}/{envelope.high_speed} mm/s"
            + (
                f"<br>K {selection.pa_k_min:g}–{selection.pa_k_max:g}"
                if selection.pa_k_min is not None and selection.pa_k_max is not None
                else ""
            )
            + "</li>"
        )
        hidden.extend([
            f'<input type="hidden" name="profile_name_{index}" value="{html.escape(selection.profile_name, quote=True)}">',
            f'<input type="hidden" name="physical_slot_{index}" value="{selection.physical_slot}">',
            f'<input type="hidden" name="temperature_{index}" value="{selection.temperature}">',
        ])

    body = f"""
<h1>{_tr(language, 'Conferma coda calibrazione', 'Confirm calibration queue')}</h1>
<div class="card">
<p><strong>{_tr(language, 'Bobine in coda', 'Queued spools')}:</strong> {len(selections)} · {_tr(language, 'durata indicativa', 'estimated duration')} ≈ {total_minutes} min</p>
<ol>{''.join(items)}</ol>
<p class="warn"><strong>{_tr(language, 'Le calibrazioni non partono insieme: U1FA esegue una bobina alla volta e si ferma al primo errore.', 'Calibrations do not run together: U1FA runs one spool at a time and stops at the first error.')}</strong></p>
<form method="post" action="/batch-start">
{''.join(hidden)}
<label><input style="width:auto" type="checkbox" name="confirm" value="yes" required> {_tr(language, 'Confermo la coda e che la U1 è inattiva', 'I confirm the queue and that the U1 is idle')}</label>
<p><button class="danger" type="submit">{_tr(language, 'Avvia la coda', 'Start queue')}</button> <a class="button secondary" href="/batch-calibration">{_tr(language, 'Modifica', 'Edit')}</a></p>
</form></div>"""
    return _page(
        _tr(language, "Conferma coda", "Confirm queue"),
        body,
        language=language,
    )


def _standard_orca_page(
    controller: CalibrationController,
    token: str,
    error: str = "",
    language: str = "it",
) -> str:
    target = controller.standard_orca_target()
    error_box = "" if not error else f'<p class="warn">{html.escape(error)}</p>'
    if target is None:
        choices = standard_filament_choices(controller.real_orca_dir)
        title = _tr(language, "Scegli la cartella filamenti di OrcaSlicer", "Choose the OrcaSlicer filament folder")
        hint = _tr(language, "Se manca dall’elenco, incolla il percorso della cartella filament del tuo account OrcaSlicer.", "If missing, paste the path to your OrcaSlicer account’s filament folder.")
        options = "".join(f'<option value="{html.escape(str(path), quote=True)}"></option>' for path in choices)
        shortcuts = "".join(
            f'<form method="post" action="/standard-orca/folder"><input type="hidden" name="token" value="{token}">'
            f'<button name="folder" value="{html.escape(str(path), quote=True)}">{html.escape(str(path))}</button></form>'
            for path in choices
        )
        body = f"""<h1>{title}</h1><div class="card">{error_box}{shortcuts}<p>{hint}</p>
<form method="post" action="/standard-orca/folder">
<input type="hidden" name="token" value="{token}">
<input name="folder" list="folders" required><datalist id="folders">{options}</datalist>
<button>{_tr(language, "Usa questa cartella", "Use this folder")}</button></form></div>"""
        return _page(
            _tr(language, "Orca Slicer standard", "Standard Orca Slicer"),
            body,
            language=language,
        )

    enabled = controller.standard_orca_mirror_is_enabled()
    plans: tuple[StandardOrcaMirrorPlan, ...] = ()
    preview_error = ""
    try:
        plans = controller.standard_orca_preview()
    except GUIError as exc:
        preview_error = str(exc)

    labels = {
        "create": _tr(language, "da creare", "will be created"),
        "adopt": _tr(language, "da registrare nel mirror", "ready to track"),
        "update": _tr(language, "aggiornamento gestito", "managed update"),
        "unchanged": _tr(language, "già sincronizzato", "already synchronized"),
        "blocked": _tr(language, "bloccato", "blocked"),
    }
    rows = []
    synced_rows = []
    for plan in plans:
        label = labels.get(plan.action, plan.action)
        if plan.action == "update" and getattr(plan, "source_merged_json", None) is not None:
            label = (_tr(language, "da unire in entrambi gli slicer", "merge into both slicers")
                     if plan.merged_json is not None else "OrcaSlicer → Snapmaker Orca")
        elif plan.action == "update":
            label = "Snapmaker Orca → OrcaSlicer"
        cls = "warn" if plan.action == "blocked" else ("ok" if plan.action == "unchanged" else "muted")
        reason = "" if not plan.reason else f"<br><span class=\"muted\">{html.escape(plan.reason)}</span>"
        if plan.action == "unchanged":
            try:
                preset = json.loads(plan.target_path.read_text(encoding="utf-8"))
                model = preset.get("adaptive_pressure_advance_model") or []
                enabled_pa = preset.get("adaptive_pressure_advance") in (["1"], [1], [True])
                points = sum(len(str(value).strip().splitlines()) for value in model)
                pa_status = f"Adaptive PA: {points} righe" if enabled_pa and points else "Adaptive PA: disattivato o senza misure"
                reason += f"<br>{pa_status}"
            except (OSError, ValueError):
                pass
        recovery_actions = (
            (plan.can_import_pa, "import-pa", _tr(language, "Importa solo il PA da Snapmaker Orca", "Import only PA from Snapmaker Orca")),
            (plan.can_keep_local, "keep-local", _tr(language, "Mantieni il profilo OrcaSlicer e riprendi il mirror", "Keep the OrcaSlicer profile and resume mirroring")),
        )
        for permitted, endpoint, label in recovery_actions:
            if not enabled or not permitted:
                continue
            reason += (f'<form method="post" action="/standard-orca/{endpoint}">'
                       f'<input type="hidden" name="token" value="{token}">'
                       f'<input type="hidden" name="profile" value="{html.escape(plan.profile_name, quote=True)}">'
                       f'<input type="hidden" name="source_hash" value="{plan.source_sha256}">'
                       f'<input type="hidden" name="target_hash" value="{plan.target_sha256}">'
                       f'<button type="submit">{label}</button></form>')
        if plan.suggested_alias:
            label = _tr(language, "Conferma creazione come", "Confirm creation as")
            disclosure = _tr(language, "Alias alternativo", "Alternative alias")
            reason += (f'<details><summary>{disclosure}</summary>'
                       f'<form method="post" action="/standard-orca/confirm-alias">'
                       f'<input type="hidden" name="token" value="{token}">'
                       f'<input type="hidden" name="profile" value="{html.escape(plan.profile_name, quote=True)}">'
                       f'<input type="hidden" name="source_hash" value="{plan.source_sha256}">'
                       f'<input type="hidden" name="alias" value="{html.escape(plan.suggested_alias, quote=True)}">'
                       f'<button type="submit">{label} {html.escape(plan.suggested_alias)}</button></form></details>')
        (synced_rows if plan.action == "unchanged" else rows).append(
            f'<li><strong>{html.escape(plan.profile_name)}</strong> — '
            f'<span class="{cls}">{html.escape(label)}</span>{reason}</li>'
        )

    details = ""
    if preview_error:
        details = f'<p class="warn">{html.escape(preview_error)}</p>'
    elif rows or synced_rows:
        details = f"<ul>{''.join(rows)}</ul>" if rows else ""
        if synced_rows:
            summary = _tr(language, "Profili già sincronizzati", "Up-to-date profiles")
            details += f"<details><summary>{summary} ({len(synced_rows)})</summary><ul>{''.join(synced_rows)}</ul></details>"
    else:
        details = f'<p class="muted">{_tr(language, "Nessun profilo U1FA da sincronizzare al momento.", "No U1FA profiles to synchronize right now.")}</p>'

    status = _tr(language, "ATTIVO" if enabled else "DISATTIVATO", "ENABLED" if enabled else "DISABLED")
    status_class = "ok" if enabled else "muted"
    if enabled:
        action = f"""<form method="post" action="/standard-orca/sync">
<input type="hidden" name="token" value="{token}">
<button>{_tr(language, 'Sincronizza ora', 'Sync now')}</button></form>
<form method="post" action="/standard-orca/disable">
<input type="hidden" name="token" value="{token}">
<label><input style="width:auto" type="checkbox" name="confirm" value="yes" required> {_tr(language, 'Confermo di voler disattivare gli aggiornamenti automatici in entrambe le direzioni', 'I confirm that I want to disable automatic updates in both directions')}</label>
<p><button class="secondary" type="submit">{_tr(language, 'Disattiva mirror', 'Disable mirror')}</button></p></form>"""
    else:
        blocked = not any(plan.action != "blocked" for plan in plans)
        disabled = " disabled" if blocked or preview_error else ""
        action = f"""<form method="post" action="/standard-orca/enable">
<input type="hidden" name="token" value="{token}">
<label><input style="width:auto" type="checkbox" name="confirm" value="yes" required> {_tr(language, 'Confermo di voler sincronizzare i profili U1FA nelle due direzioni', 'I confirm that I want to sync U1FA profiles in both directions')}</label>
<p><button class="danger" type="submit"{disabled}>{_tr(language, 'Abilita mirror Orca Slicer', 'Enable Orca Slicer mirror')}</button></p></form>"""

    if enabled:
        # Manual read-only audit is useful with or without automatic Spooler links.
        audit_note = _tr(language,
                         "La verifica legge i collegamenti in Spoolman. Ogni correzione richiede conferma.",
                         "This check reads your Spoolman links. Repairs require confirmation.")
        action += f"""<form method="post" action="/standard-orca/check-links">
<input type="hidden" name="token" value="{token}">
<button type="submit">{_tr(language, 'Verifica tutti i collegamenti', 'Check all filament links')}</button>
<p class="muted">{audit_note}</p></form>"""

        linked = spooler_linking_enabled(target, controller.spoolman_url or "")
        label = (_tr(language, "Disattiva collegamento automatico Spooler", "Disable automatic Spooler links")
                 if linked else _tr(language, "Collega automaticamente i filamenti a Spooler", "Automatically link filaments to Spooler"))
        advanced = _tr(language, "Opzioni avanzate", "Advanced options")
        if linked:
            advanced += _tr(language, " · Collegamento automatico attivo", " · Automatic linking enabled")
        hint = _tr(language,
                   "Solo per chi usa il plugin Spooler di OrcaSlicer. U1FA può compilare i collegamenti mancanti in Spoolman. Il plugin si gestisce in OrcaSlicer.",
                   "For users of the OrcaSlicer Spooler plugin. U1FA can fill in missing links in Spoolman. Manage the plugin in OrcaSlicer.")
        action += f"""<details id="spooler-options"><summary>{advanced}</summary>
<p class="muted">{hint}</p>
<form method="post" action="/standard-orca/link-spooler">
<input type="hidden" name="enable" value="{0 if linked else 1}">
<input type="hidden" name="token" value="{token}">
<button type="submit">{label}</button>
</form></details>"""

    body = f"""<h1>{_tr(language, 'Orca Slicer standard', 'Standard Orca Slicer')}</h1>
<div class="card">{error_box}
<p><strong>{_tr(language, 'Stato', 'Status')}:</strong> <span class="{status_class}">{status}</span><br>
<strong>{_tr(language, 'Cartella rilevata', 'Detected folder')}:</strong><br><code>{html.escape(str(target))}</code></p>
<p class="muted">{_tr(language, 'Snapmaker Orca resta il riferimento per creare i profili e per la calibrazione. Il mirror opzionale sincronizza le impostazioni condivise dei profili U1FA verificati in entrambe le direzioni. I conflitti sullo stesso parametro non vengono sovrascritti.', 'Snapmaker Orca remains the reference for profile creation and calibration. Optional mirroring syncs shared settings for verified U1FA profiles in both directions. Conflicting edits to the same setting are not overwritten.')}</p>
<form method="post" action="/standard-orca/heads">
<input type="hidden" name="token" value="{token}">
<button>{_tr(language, *head_ui.TITLE)}</button></form>
{details}
{action}
<p><a class="button secondary" href="/">{_tr(language, 'Torna alla schermata iniziale', 'Return to home')}</a></p></div>"""
    return _page(
        _tr(language, "Orca Slicer standard", "Standard Orca Slicer"),
        body,
        language=language,
    )


def _link_repair_page(ticket, checks, repair_supported, token, language):
    title = _tr(language, "Verifica tutti i collegamenti", "Check all filament links")
    groups = {
        "incorrect": _tr(language, "Collegamenti errati", "Incorrect links"),
        "ambiguous": _tr(language, "Collegamenti ambigui", "Ambiguous links"),
        "unverifiable": _tr(language, "Collegamenti non verificabili", "Unverifiable links"),
        "correct": _tr(language, "Collegamenti corretti", "Correct links"),
    }
    reasons = {
        "missing_link": _tr(language, "Collegamento mancante o non leggibile.",
                            "Link is missing or unreadable."),
        "incomplete_identity": _tr(language, "Nome, produttore o materiale non verificabili.",
                                   "Name, vendor or material could not be verified."),
        "unverified_preset": _tr(language, "Nessun preset U1FA verificato per questo filamento.",
                                 "No verified U1FA preset for this filament."),
        "ambiguous_identity": _tr(language, "Più corrispondenze possibili. Nessuna correzione proposta.",
                                   "Multiple possible matches. No repair proposed."),
    }
    sections = []
    for status, label in groups.items():
        rows = []
        for item in checks:
            if item.status != status:
                continue
            line = f'#{item.filament_id} · <strong>{html.escape(item.name)}</strong>'
            if item.current:
                line += f' · {html.escape(item.current)}'
            if item.proposed and status == "incorrect":
                line += f' → <strong>{html.escape(item.proposed)}</strong>'
            if item.reason:
                line += f' · {reasons[item.reason]}'
            if repair_supported and item.repair is not None:
                line = (f'<label><input type="checkbox" style="width:auto"'
                        f' name="repair_{item.filament_id}" value="yes"> {line}</label>')
            rows.append(f"<li>{line}</li>")
        if rows:
            sections.append(f"<section><h2>{label} ({len(rows)})</h2><ul>{''.join(rows)}</ul></section>")
    body = "".join(sections)
    if not checks:
        body = _tr(language, "Nessun filamento da verificare in Spoolman.",
                   "There are no Spoolman filaments to check.")
    if repair_supported:
        confirm = _tr(language, "Confermo la correzione dei collegamenti selezionati",
                      "I confirm the selected link repairs")
        button = _tr(language, "Correggi selezionati", "Repair selected")
        body = f"""<form method="post" action="/standard-orca/repair-links">
<input type="hidden" name="token" value="{html.escape(token, quote=True)}">
<input type="hidden" name="ticket" value="{html.escape(ticket, quote=True)}">
{body}
<label><input type="checkbox" style="width:auto" name="confirm" value="yes" required> {confirm}</label>
<p><button type="submit">{button}</button></p></form>"""
    elif any(item.status == "incorrect" for item in checks):
        note = _tr(language, "La correzione richiede Spoolman 0.22 o successivo e il campo preset di tipo testo.",
                   "Repair requires Spoolman 0.22 or later and a text preset field.")
        body = f"<p>{note}</p>{body}"
    return _page(title, f'<h1>{title}</h1>{body}<p><a href="/standard-orca">OrcaSlicer</a></p>',
                 language=language)


def _connections_form(
    controller: CalibrationController,
    token: str,
    error: str = "",
    language: str = "it",
) -> str:
    current = controller.connection_config()
    moonraker_url = "" if current is None else current.moonraker_url
    spoolman_url = "" if current is None else current.spoolman_url
    error_box = "" if not error else f'<p class="warn">{html.escape(error)}</p>'
    body = f"""
<h1>{_tr(language, 'Connessioni U1 e Spoolman', 'U1 and Spoolman connections')}</h1>
<div class="card">{error_box}
<p>{_tr(language, "Inserisci l'indirizzo mostrato dalla tua U1. Puoi scrivere soltanto l'IP, per esempio 192.168.1.100: l'app aggiungerà automaticamente http:// e ricaverà l'accesso SSH root@IP.", "Enter the address shown by your U1. You may enter only the IP, for example 192.168.1.100: the app will add http:// automatically and derive root@IP for SSH.")}</p>
<form method="post" action="/connections/save">
<input type="hidden" name="token" value="{token}">
<label>{_tr(language, 'IP o hostname della Snapmaker U1', 'Snapmaker U1 IP or hostname')}</label>
<input name="moonraker_address" value="{html.escape(moonraker_url, quote=True)}" placeholder="192.168.1.100" required>
<label>{_tr(language, 'Indirizzo Spoolman', 'Spoolman address')}</label>
<input name="spoolman_address" value="{html.escape(spoolman_url, quote=True)}" placeholder="{_tr(language, 'Automatico (consigliato)', 'Automatic (recommended)')}">
<p class="muted">{_tr(language, "Lascia vuoto per il rilevamento automatico: l'app prova Spoolman su questo computer (127.0.0.1), l'indirizzo dichiarato da Moonraker/PAXX e infine la U1. Inserisci un indirizzo soltanto per forzarlo manualmente.", "Leave blank for automatic detection: the app tries Spoolman on this computer (127.0.0.1), the address reported by Moonraker/PAXX and finally the U1. Enter an address only to force it manually.")}</p>
<p class="warn">{_tr(language, 'Il controllo usa soltanto richieste di lettura. Non avvia stampe, calibrazioni o riavvii.', 'The check uses read-only requests. It does not start prints, calibrations or restarts.')}</p>
<p><button type="submit">{_tr(language, 'Verifica e salva', 'Verify and save')}</button> <a class="button secondary" href="/">{_tr(language, 'Annulla', 'Cancel')}</a></p>
</form></div>"""
    return _page(_tr(language, "Connessioni", "Connections"), body, language=language)


def _printer_setup_form(
    token: str,
    error: str = "",
    language: str = "it",
) -> str:
    error_box = "" if not error else f'<p class="warn">{html.escape(error)}</p>'
    body = f"""
<h1>{_tr(language, 'Configurazione U1 originale', 'Stock Snapmaker U1 setup')}</h1>
<div class="card"><p class="warn"><strong>{_tr(language, 'Aggiornamenti firmware:', 'Firmware updates:')}</strong> {_tr(language, 'un aggiornamento può rimuovere U1FA AutoPA Mod. Esegui prima questo controllo in sola lettura. Il firmware U1 2.0.0.205 è supportato con controlli protetti: installazione e calibrazione vengono abilitate soltanto quando versione e SHA-256 dei componenti corrispondono esattamente a quelli convalidati.', 'an update may remove U1FA AutoPA Mod. Run this read-only check first. U1 firmware 2.0.0.205 is supported with guarded checks: installation and calibration are enabled only when the firmware version and component SHA-256 values exactly match the validated set.')}</p></div>
<div class="card"><h2>{_tr(language, 'Avviso di sicurezza e responsabilità', 'Safety and liability notice')}</h2>
<p class="warn">{_tr(language, "U1FA modifica file di configurazione e può avviare movimenti e riscaldamento durante la calibrazione. Utilizzala soltanto se comprendi le operazioni mostrate, mantieni backup verificati e sorveglia la stampante. Se hai dubbi, non procedere.", "U1FA modifies configuration files and can start movement and heating during calibration. Use it only if you understand the displayed operations, keep verified backups and supervise the printer. If you are unsure, do not proceed.")}</p>
<p class="muted">{_tr(language, "Il software è fornito senza garanzia ai sensi della GPLv3. Nei limiti consentiti dalla legge, autori e contributori non rispondono di danni alla stampante o ad altri beni, perdita di dati o profili, stampe fallite, materiale consumato, perdita della garanzia, lesioni o danni a terzi derivanti dall'uso o uso improprio.", "The software is provided without warranty under GPLv3. To the extent permitted by law, the authors and contributors are not liable for damage to the printer or other property, loss of data or profiles, failed prints, consumed material, loss of warranty, injury or third-party damage resulting from use or misuse.")}</p></div>
<div class="card"><h2>{_tr(language, 'Prima di continuare: abilita due funzioni dal display U1', 'Before continuing: enable two features on the U1 touchscreen')}</h2>
<ol><li><strong>Fluidd:</strong> {_tr(language, 'Impostazioni → Manutenzione → Modalità avanzata → Accetto → Abilita', 'Settings → Maintenance → Advanced Mode → Agree → Enable')}.</li>
<li><strong>SSH:</strong> {_tr(language, 'Impostazioni → Manutenzione → Accesso Root → Accetto → Apri', 'Settings → Maintenance → Root Access → Agree → Open')}.</li></ol>
<p class="warn">{_tr(language, "Senza Modalità avanzata non puoi accedere a Fluidd. Senza Accesso Root/SSH l'app non può creare il backup né sostituire il file originale", "Without Advanced Mode you cannot access Fluidd. Without Root Access/SSH the app cannot back up or replace the original file")}:<br><code>/home/lava/klipper/klippy/extras/flow_calibrator.py</code></p></div>
<div class="card">{error_box}
<p>{_tr(language, 'Il primo controllo è in sola lettura. La stampante deve essere completamente inattiva.', 'The first check is read-only. The printer must be completely idle.')}</p>
<p class="muted">{_tr(language, 'La password resta in memoria soltanto durante questa richiesta locale e non viene salvata. Lascia il campo vuoto se hai già configurato una chiave SSH.', 'The password stays in memory only for this local request and is never saved. Leave it blank if you already configured an SSH key.')}</p>
<form method="post" action="/printer-setup/preview">
<input type="hidden" name="token" value="{token}">
<label><input style="width:auto" type="checkbox" name="printer_access_enabled" value="yes" required> {_tr(language, 'Confermo di aver abilitato Modalità avanzata e Accesso Root/SSH dal display', 'I confirm that I enabled Advanced Mode and Root Access/SSH on the touchscreen')}</label>
<label>{_tr(language, 'Password SSH U1 (facoltativa con chiave)', 'U1 SSH password (optional with a key)')}</label>
<input name="ssh_password" type="password" maxlength="256" autocomplete="current-password">
<p class="muted">{_tr(language, 'Se non hai modificato la password SSH, usa quella predefinita: ', 'If you have not changed the SSH password, use the default: ')}<code>snapmaker</code>.</p>
<p><button type="submit">{_tr(language, 'Controlla in sola lettura', 'Run read-only check')}</button> <a class="button secondary" href="/">{_tr(language, 'Annulla', 'Cancel')}</a></p>
</form></div>"""
    return _page(_tr(language, "Configurazione U1", "U1 setup"), body, language=language)


def _printer_setup_preview(
    prepared: PreparedPrinterSetup,
    token: str,
    language: str = "it",
) -> str:
    plan = prepared.plan
    has_writes = plan.changes_required
    actions = []
    if plan.install_calibrator:
        actions.append(_tr(
            language,
            "Installare o ripristinare U1FA AutoPA Mod sostituendo il flow_calibrator.py originale compatibile dopo averne creato il backup",
            "Install or restore U1FA AutoPA Mod by replacing the compatible original flow_calibrator.py after creating its backup",
        ))
    if plan.update_macro:
        actions.append(_tr(language, "Aggiornare adaptive_pa_macro.cfg con backup",
                           "Update adaptive_pa_macro.cfg with backup"))
    if plan.create_macro:
        actions.append(_tr(language, "Creare adaptive_pa_macro.cfg con lo SHA-256 validato", "Create adaptive_pa_macro.cfg with the validated SHA-256"))
    if plan.update_printer_cfg:
        actions.append(_tr(language, "Aggiungere l'include a printer.cfg dopo averne creato il backup", "Add the include to printer.cfg after creating its backup"))
    if not actions:
        actions.append(_tr(language, "Nessuna scrittura: U1FA AutoPA Mod risulta già installata e completa", "No write: U1FA AutoPA Mod is already installed and complete"))
    action_list = "".join(f"<li>{html.escape(item)}</li>" for item in actions)
    if has_writes:
        action_block = f"""
<p class="warn">{_tr(language, "Prima della scrittura lo stato macchina e gli SHA-256 vengono verificati di nuovo. L'app non invia RESTART né FIRMWARE_RESTART. Se vengono scritti file, al termine sarà richiesto spegnere completamente la U1 per 10–15 secondi.", "Before writing, the machine state and SHA-256 values are checked again. The app does not send RESTART or FIRMWARE_RESTART. If files are written, you will be asked to fully power off the U1 for 10–15 seconds afterward.")}</p>
<form method="post" action="/printer-setup/apply">
<input type="hidden" name="token" value="{token}"><input type="hidden" name="ticket" value="{prepared.ticket}">
<label>{_tr(language, 'Password SSH U1 (reinserirla; non viene memorizzata)', 'U1 SSH password (enter it again; it is not stored)')}</label>
<input name="ssh_password" type="password" maxlength="256" autocomplete="current-password">
<label><input style="width:auto" type="checkbox" name="confirm" value="yes" required> {_tr(language, 'Confermo di aver letto e compreso le operazioni, che la U1 è inattiva e che procedo sotto la mia responsabilità', 'I confirm that I have read and understood the operations, that the U1 is idle, and that I proceed at my own responsibility')}</label>
<p><button class="danger" type="submit">{_tr(language, 'Applica davvero la configurazione', 'Apply the setup')}</button> <a class="button secondary" href="/printer-setup">{_tr(language, 'Annulla', 'Cancel')}</a></p>
</form>"""
    else:
        action_block = f"""
<p class="ok"><strong>{_tr(language, 'Controllo completato: U1FA AutoPA Mod è pronta. Nessun file è stato modificato.', 'Check completed: U1FA AutoPA Mod is ready. No file was changed.')}</strong></p>
<p><a class="button" href="/">{_tr(language, 'Torna alla schermata iniziale', 'Return to home')}</a> <a class="button secondary" href="/printer-setup">{_tr(language, 'Ripeti controllo', 'Run check again')}</a></p>"""
    calibrator_label = _tr(
        language,
        "File del calibratore controllato" if not has_writes else "File originale da controllare e sostituire",
        "Checked calibrator file" if not has_writes else "Original file to check and replace",
    )
    body = f"""
<h1>{_tr(language, 'Conferma configurazione U1', 'Confirm U1 setup')}</h1><div class="card">
<p><strong>{calibrator_label}:</strong><br><code>{html.escape(plan.calibrator.path)}</code></p>
<p><strong>{_tr(language, 'Calibratore', 'Calibrator')}:</strong> {html.escape(plan.calibrator.state)}<br>
<span class="muted">SHA-256 {html.escape(plan.calibrator.sha256)}</span></p>
<p><strong>Macro Adaptive PA:</strong> {html.escape(plan.macro.state)}<br>
<span class="muted">SHA-256 {html.escape(plan.macro.sha256 or _tr(language, 'assente', 'missing'))}</span></p>
<p><strong>{_tr(language, 'Operazioni previste', 'Planned operations')}:</strong></p><ul>{action_list}</ul>
{action_block}</div>"""
    return _page(_tr(language, "Conferma configurazione U1", "Confirm U1 setup"), body, language=language)


def _printer_setup_result(
    receipt: PrinterSetupReceipt,
    language: str = "it",
) -> str:
    result = receipt.result
    if result.writes:
        items = "".join(
            "<li><strong>" + html.escape(item.action) + ":</strong> "
            + html.escape(item.path)
            + ("<br><span class=\"muted\">Backup: " + html.escape(item.backup_path) + "</span>" if item.backup_path else "")
            + "</li>"
            for item in result.writes
        )
        summary = f"<ul>{items}</ul>"
    else:
        summary = f'<p class="ok">{_tr(language, "Nessun file modificato: configurazione già presente.", "No file changed: the setup was already present.")}</p>'
    power = (
        f'<p class="warn"><strong>{_tr(language, "Ora spegni completamente la U1, attendi 10–15 secondi e riaccendila.", "Now fully power off the U1, wait 10–15 seconds, then turn it back on.")}</strong> {_tr(language, "Non usare un semplice RESTART.", "Do not use a simple RESTART.")}</p>'
        if result.power_cycle_required else ""
    )
    body = f"""
<h1>{_tr(language, 'Configurazione U1 completata', 'U1 setup completed')}</h1><div class="card">
<p class="ok"><strong>{_tr(language, 'Calibratore e macro verificati.', 'Calibrator and macro verified.')}</strong></p>{summary}{power}
<p><a class="button" href="/">{_tr(language, 'Torna alla schermata iniziale', 'Return to home')}</a></p>
</div>"""
    return _page(_tr(language, "Configurazione completata", "Setup completed"), body, language=language)


def _new_spool_form(
    token: str,
    error: str = "",
    language: str = "it",
) -> str:
    error_box = "" if not error else f'<p class="warn">{html.escape(error)}</p>'
    body = f"""
<h1>{_tr(language, 'Nuova bobina Spoolman', 'New Spoolman spool')}</h1><div class="card">{error_box}
<p class="muted">{_tr(language, 'Scegli PLA Silk per filamenti Silk (anche bicolore): verrà usato il profilo Snapmaker PLA Silk e la temperatura predefinita sarà 230 °C. Per PLA+ o PLA veloce inserisci RAPID, HYPER, HS o HF nel nome: verrà usato il profilo SnapSpeed. Per PLA normale verrà usato PLA Basic.', 'Choose PLA Silk for Silk filaments (including bicolor): the Snapmaker PLA Silk profile will be used and the default temperature will be 230 °C. For PLA+ or high-speed PLA include RAPID, HYPER, HS or HF in the name: the SnapSpeed profile will be used. Standard PLA uses PLA Basic.')}</p>
<form method="post" action="/new-spool/preview">
<input type="hidden" name="token" value="{token}">
<div class="grid"><div><label>{_tr(language, 'Marca / vendor', 'Brand / vendor')}</label><input name="vendor" maxlength="64" placeholder="{_tr(language, 'es. Deeplee', 'e.g. Deeplee')}" required></div>
<div><label>{_tr(language, 'Materiale', 'Material')}</label><select name="material" id="material"><option value="PLA">PLA</option><option value="PLA Silk">PLA Silk</option><option value="PETG">PETG</option></select></div></div>
<label>{_tr(language, 'Nome tecnico del filamento', 'Technical filament name')}</label><input name="name" maxlength="64" placeholder="{_tr(language, 'es. PLA PRO RAPID BLUE', 'e.g. PLA PRO RAPID BLUE')}" required>
<div class="grid"><div><label>{_tr(language, 'Colore', 'Color')}</label><div class="color-control"><input id="color-picker" type="color" value="#2563eb" aria-label="{_tr(language, 'Selettore colore', 'Color picker')}">
<input id="color-hex" name="color_hex" value="#2563EB" pattern="#?[0-9A-Fa-f]{{6}}" maxlength="7" aria-label="HEX" required>
<span id="color-sample" class="color-sample" aria-hidden="true"></span></div><p class="muted">{_tr(language, 'Il codice HEX salvato in Spoolman è sempre visibile.', 'The HEX code saved in Spoolman is always visible.')}</p>
<label>{_tr(language, 'Tipo colore', 'Color type')}</label><select name="color_mode" id="color-mode"><option value="single">{_tr(language, 'Colore singolo', 'Single color')}</option><option value="multi">{_tr(language, 'Multicolore', 'Multicolor')}</option></select>
<div id="multi-color-wrap" hidden><label>{_tr(language, 'Colori della bobina', 'Spool colors')}</label><div id="multi-color-list"></div><input id="multi-color-hexes" type="hidden" name="multi_color_hexes"><button id="add-multi-color" type="button" class="secondary">{_tr(language, '＋ Aggiungi colore', '＋ Add color')}</button><p class="muted">{_tr(language, 'Scegli almeno 2 e massimo 8 colori nell’ordine mostrato sulla bobina. Il primo colore è usato come colore principale.', 'Choose 2 to 8 colors in the order shown on the spool. The first color is used as the primary color.')}</p><label>{_tr(language, 'Disposizione del multicolore', 'Multicolor arrangement')}</label><select name="multi_color_direction" id="multi-color-direction"><option value="coaxial">{_tr(language, 'Bicolore affiancati (coassiale)', 'Side-by-side bicolor (coaxial)')}</option><option value="longitudinal">{_tr(language, 'Cambio lungo il filo', 'Longitudinal color change')}</option></select><p class="muted">{_tr(language, 'Per Snapmaker Silk Sunset Ember usa “Bicolore affiancati (coassiale)”.', 'For Snapmaker Silk Sunset Ember use “Side-by-side bicolor (coaxial)”.')}</p></div></div>
<div><label>{_tr(language, 'Temperatura ugello', 'Nozzle temperature')} °C</label><input name="nozzle_temperature" id="nozzle-temp" type="number" min="170" max="300" value="220" required></div></div>
<div class="grid"><div><label>{_tr(language, 'Temperatura piano', 'Bed temperature')} °C</label><input name="bed_temperature" id="bed-temp" type="number" min="0" max="150" value="60" required></div>
<div><label>{_tr(language, 'Densità', 'Density')} g/cm³</label><input name="density" id="density" type="number" min="0.1" max="10" step="0.01" value="1.24" required></div></div>
<div class="grid"><div><label>{_tr(language, 'Diametro', 'Diameter')} mm</label><input name="diameter" type="number" min="1" max="4" step="0.01" value="1.75" required></div>
<div><label>{_tr(language, 'Peso nominale filamento', 'Nominal filament weight')} g</label><input name="filament_weight" type="number" min="1" max="50000" step="0.1" value="1000" required></div></div>
<div class="grid"><div><label>{_tr(language, 'Filamento rimasto', 'Remaining filament')} g</label><input name="remaining_weight" type="number" min="0" max="50000" step="0.1" value="1000" required></div>
<div><label>{_tr(language, 'Tara bobina vuota', 'Empty spool weight')} g</label><input name="empty_spool_weight" type="number" min="0" max="10000" step="0.1" value="0" required></div></div>
<div class="grid"><div><label>{_tr(language, 'Posizione (facoltativa)', 'Location (optional)')}</label><input name="location" maxlength="64"></div>
<div><label>{_tr(language, 'Lotto (facoltativo)', 'Lot number (optional)')}</label><input name="lot_nr" maxlength="64"></div></div>
<label>{_tr(language, 'Commento', 'Comment')}</label><textarea name="comment" maxlength="1024" rows="2">{_tr(language, 'Creato con U1 Filament Automation', 'Created with U1 Filament Automation')}</textarea>
<p><button type="submit">{_tr(language, 'Mostra anteprima completa', 'Show full preview')}</button> <a class="button secondary" href="/">{_tr(language, 'Annulla', 'Cancel')}</a></p>
</form></div>
<script>
var picker=document.getElementById('color-picker'),hexField=document.getElementById('color-hex'),sample=document.getElementById('color-sample'),mode=document.getElementById('color-mode'),multiWrap=document.getElementById('multi-color-wrap'),multiField=document.getElementById('multi-color-hexes'),multiList=document.getElementById('multi-color-list'),addMulti=document.getElementById('add-multi-color'),multiColors=['#D9A62E','#D8494A'];
function showColor(value){{var normalized=value.trim().toUpperCase();if(normalized.charAt(0)!=='#')normalized='#'+normalized;if(/^#[0-9A-F]{{6}}$/.test(normalized)){{picker.value=normalized;hexField.value=normalized;sample.style.backgroundColor=normalized;}}}}
picker.addEventListener('input',function(){{showColor(this.value);}});hexField.addEventListener('input',function(){{showColor(this.value);}});showColor(picker.value);
function validColor(value){{var normalized=value.trim().toUpperCase();if(normalized.charAt(0)!=='#')normalized='#'+normalized;return /^#[0-9A-F]{{6}}$/.test(normalized)?normalized:'#FFFFFF';}}
function syncMulti(){{multiField.value=multiColors.map(validColor).join(',');}}
function renderMulti(){{multiList.innerHTML='';multiColors.forEach(function(color,index){{var row=document.createElement('div');row.className='color-control';var swatch=document.createElement('input');swatch.type='color';swatch.value=validColor(color);swatch.setAttribute('aria-label','{_tr(language, 'Colore multicolore', 'Multicolor swatch')} '+(index+1));var hex=document.createElement('input');hex.type='text';hex.maxLength=7;hex.value=validColor(color);hex.setAttribute('aria-label','HEX '+(index+1));swatch.addEventListener('input',function(){{multiColors[index]=this.value.toUpperCase();hex.value=multiColors[index];syncMulti();}});hex.addEventListener('input',function(){{multiColors[index]=this.value;var normalized=validColor(this.value);if(normalized!=='#FFFFFF'||this.value.trim().length>=7){{swatch.value=normalized;}}syncMulti();}});row.appendChild(swatch);row.appendChild(hex);if(multiColors.length>2){{var remove=document.createElement('button');remove.type='button';remove.className='secondary';remove.textContent='×';remove.setAttribute('aria-label','{_tr(language, 'Rimuovi colore', 'Remove color')}');remove.addEventListener('click',function(){{multiColors.splice(index,1);renderMulti();}});row.appendChild(remove);}}multiList.appendChild(row);}});syncMulti();}}
addMulti.addEventListener('click',function(){{if(multiColors.length<8){{multiColors.push('#FFFFFF');renderMulti();}}}});
function updateColorMode(){{var multi=mode.value==='multi';multiWrap.hidden=!multi;multiField.required=multi;if(multi)renderMulti();}} mode.addEventListener('change',updateColorMode);updateColorMode();
document.getElementById('material').addEventListener('change',function(){{var p=this.value==='PETG'?['1.27','240','75']:this.value==='PLA Silk'?['1.24','230','60']:['1.24','220','60'];document.getElementById('density').value=p[0];document.getElementById('nozzle-temp').value=p[1];document.getElementById('bed-temp').value=p[2];}});
</script>"""
    return _page(_tr(language, "Nuova bobina", "New spool"), body, language=language)


def _new_spool_request(values: dict[str, str]) -> NewSpoolRequest:
    try:
        request = NewSpoolRequest(
            vendor=values.get("vendor", ""),
            material=values.get("material", ""),
            name=values.get("name", ""),
            color_hex=values.get("color_hex", ""),
            multi_color_hexes=(values.get("multi_color_hexes", "") if values.get("color_mode") == "multi" else ""),
            multi_color_direction=(values.get("multi_color_direction", "") if values.get("color_mode") == "multi" else ""),
            density=float(values.get("density", "nan")),
            diameter=float(values.get("diameter", "nan")),
            filament_weight=float(values.get("filament_weight", "nan")),
            empty_spool_weight=float(values.get("empty_spool_weight", "nan")),
            remaining_weight=float(values.get("remaining_weight", "nan")),
            nozzle_temperature=int(values.get("nozzle_temperature", "0")),
            bed_temperature=int(values.get("bed_temperature", "-1")),
            location=values.get("location", ""),
            lot_nr=values.get("lot_nr", ""),
            comment=values.get("comment", ""),
        )
        return request.validated()
    except (TypeError, ValueError, OverflowError) as exc:
        raise GUIError(str(exc)) from exc


def _new_spool_preview(
    prepared: PreparedSpoolCreation,
    token: str,
    language: str = "it",
) -> str:
    plan = prepared.plan
    item = plan.request
    vendor_action = _tr(language, "riutilizza quello esistente", "reuse existing") if plan.vendor_id is not None else _tr(language, "crea nuovo", "create new")
    filament_action = _tr(language, "riutilizza quello esistente", "reuse existing") if plan.filament_id is not None else _tr(language, "crea nuovo", "create new")
    color_values = item.multi_color_hexes or (item.color_hex,)
    color_label = ", ".join(f"#{value}" for value in color_values)
    direction_label = (
        _tr(language, "Bicolore affiancati (coassiale)", "Side-by-side bicolor (coaxial)")
        if item.multi_color_direction == "coaxial"
        else _tr(language, "Cambio lungo il filo", "Longitudinal color change")
    ) if item.multi_color_hexes else ""
    direction_row = (
        f'<p><strong>{_tr(language, "Disposizione multicolore", "Multicolor arrangement")}:</strong> {direction_label}</p>'
        if item.multi_color_hexes else ""
    )
    body = f"""
<h1>{_tr(language, 'Conferma nuova bobina', 'Confirm new spool')}</h1><div class="card">
<p><strong>Vendor:</strong> {html.escape(item.vendor)} — {vendor_action}</p>
<p><strong>{_tr(language, 'Filamento', 'Filament')}:</strong> {html.escape(item.material)} · {html.escape(item.name)} · {html.escape(color_label)} — {filament_action}</p>
{direction_row}
<p><strong>{_tr(language, 'Bobina', 'Spool')}:</strong> {_tr(language, 'crea nuova', 'create new')} · {_tr(language, 'nominale', 'nominal')} {item.filament_weight:g} g · {_tr(language, 'rimasto', 'remaining')} {item.remaining_weight:g} g · {_tr(language, 'usato', 'used')} {item.used_weight:g} g · {_tr(language, 'tara', 'empty spool')} {item.empty_spool_weight:g} g</p>
<p><strong>{_tr(language, 'Profilo Snapmaker Orca', 'Snapmaker Orca profile')}:</strong> {html.escape(plan.profile_name)}</p>
<p><strong>Base Snapmaker:</strong> {html.escape(plan.base_profile)}</p>
<p><strong>{_tr(language, 'Calibrazione proposta', 'Proposed calibration')}:</strong> {item.nozzle_temperature} °C, {_tr(language, 'envelope automatico dal profilo filamento', 'automatic envelope from the filament profile')}</p>
<p class="warn">{_tr(language, 'La conferma scrive in Spoolman e crea un solo nuovo profilo in Snapmaker Orca. Un profilo Orca già esistente non viene mai sovrascritto. Non invia ancora alcun comando alla stampante.', 'Confirmation writes to Spoolman and creates one new profile in Snapmaker Orca. An existing Orca profile is never overwritten. No command is sent to the printer yet.')}</p>
<form method="post" action="/new-spool/create">
<input type="hidden" name="token" value="{token}"><input type="hidden" name="ticket" value="{prepared.ticket}">
<label><input style="width:auto" type="checkbox" name="confirm" value="yes" required> {_tr(language, 'Confermo i dati e voglio creare la bobina in Spoolman', 'I confirm the data and want to create the spool in Spoolman')}</label>
<p><button class="danger" type="submit">{_tr(language, 'Crea bobina e profilo Orca', 'Create spool and Orca profile')}</button> <a class="button secondary" href="/new-spool">{_tr(language, 'Modifica dati', 'Edit data')}</a></p>
</form></div>"""
    return _page(_tr(language, "Conferma nuova bobina", "Confirm new spool"), body, language=language)


def _spool_created(
    receipt: SpoolCreationReceipt,
    token: str,
    language: str = "it",
) -> str:
    result = receipt.result
    item = result.plan.request
    standard_note = ""
    if receipt.standard_profile_path:
        label = _tr(language, "Profilo OrcaSlicer standard", "Standard OrcaSlicer profile")
        standard_note = f"<p><strong>{label}</strong><br>{html.escape(str(receipt.standard_profile_path))}</p>"
    if receipt.spooler_notice:
        standard_note += f"<p>Spooler — {html.escape(receipt.spooler_notice)}</p>"
    vendor_note = _tr(language, "creato", "created") if result.vendor_created else _tr(language, "riutilizzato", "reused")
    filament_note = _tr(language, "creato", "created") if result.filament_created else _tr(language, "riutilizzato", "reused")
    body = f"""
<h1>{_tr(language, 'Bobina e profilo pronti', 'Spool and profile ready')}</h1><div class="card">
<p class="ok"><strong>{_tr(language, 'Catena completata fino a Orca.', 'Workflow completed through Orca.')}</strong></p>
<p>Vendor ID {html.escape(str(result.vendor_id))}: {vendor_note}<br>
{_tr(language, 'Filamento', 'Filament')} ID {html.escape(str(result.filament_id))}: {filament_note}<br>
{_tr(language, 'Bobina Spoolman', 'Spoolman spool')} ID <strong>{html.escape(str(result.spool_id))}</strong>: {_tr(language, 'creata', 'created')}</p>
<p><strong>{_tr(language, 'Profilo Snapmaker Orca', 'Snapmaker Orca profile')}:</strong> {html.escape(result.plan.profile_name)}<br>
<span class="muted">{html.escape(str(receipt.real_profile_path))}</span></p>{standard_note}</div>
<div class="card"><h2>{_tr(language, 'Calibra questa bobina ora', 'Calibrate this spool now')}</h2>
<p class="muted">{_tr(language, 'Se questa è l’unica bobina che vuoi calibrare adesso, scegli slot e temperatura e continua con l’anteprima PA.', 'If this is the only spool you want to calibrate now, choose its slot and temperature and continue to the PA preview.')}</p>
<form method="post" action="/preview"><input type="hidden" name="token" value="{token}">
<input type="hidden" name="profile_name" value="{html.escape(result.plan.profile_name, quote=True)}">
<div class="grid"><div><label>{_tr(language, 'Estrusore fisico', 'Physical extruder')}</label><select name="physical_slot">
<option value="1">1 → {_tr(language, 'interno', 'internal')} 0</option><option value="2">2 → {_tr(language, 'interno', 'internal')} 1</option>
<option value="3">3 → {_tr(language, 'interno', 'internal')} 2</option><option value="4">4 → {_tr(language, 'interno', 'internal')} 3</option></select></div>
<div><label>{_tr(language, 'Temperatura', 'Temperature')} °C</label><input name="temperature" type="number" min="170" max="300" value="{item.nozzle_temperature}" required></div></div>
{_envelope_controls(language)}
<p><button type="submit">{_tr(language, 'Calibra questa bobina ora', 'Calibrate this spool now')}</button></p></form>
<p class="muted">{_tr(language, 'La stampante non è stata ancora avviata. Il comando partirà soltanto dopo la successiva conferma.', 'The printer has not been started yet. The command will run only after the next confirmation.')}</p></div>
<div class="card"><h2>{_tr(language, 'Vuoi preparare più bobine?', 'Want to prepare more spools?')}</h2>
<p>{_tr(language, 'Crea prima tutte le bobine che vuoi usare. Quando hai finito, torna alla schermata iniziale e usa “Calibra 2–4 bobine in sequenza”: U1FA le eseguirà una alla volta e salverà ogni profilo prima di passare al successivo.', 'Create all the spools you want to use first. When you are done, return to the home screen and choose “Calibrate 2–4 spools sequentially”: U1FA will run them one at a time and save each profile before moving to the next.')}</p>
<p><a class="button secondary" href="/new-spool">{_tr(language, 'Crea un’altra bobina / calibra più bobine dopo', 'Create another spool / calibrate multiple spools later')}</a></p></div>"""
    return _page(_tr(language, "Bobina pronta", "Spool ready"), body, language=language)


def _preview(
    selection: CalibrationSelection,
    token: str,
    language: str = "it",
) -> str:
    envelope_command, run_command = selection.commands
    envelope = selection.envelope
    flows = (
        envelope.low_speed * PA_LINE_AREA_MM2,
        envelope.mid_speed * PA_LINE_AREA_MM2,
        envelope.high_speed * PA_LINE_AREA_MM2,
    )
    if selection.envelope_mode == "auto":
        limiting_labels = {
            "machine": _tr(language, "limite U1FA", "U1FA limit"),
            "volumetric_flow": _tr(language, "flusso volumetrico Orca", "Orca volumetric flow"),
            "manufacturer": _tr(language, "velocità massima del produttore", "manufacturer maximum speed"),
        }
        manufacturer = _tr(language, "non specificato", "not specified")
        if selection.manufacturer_min_speed is not None or selection.manufacturer_max_speed is not None:
            low = "–" if selection.manufacturer_min_speed is None else f"{selection.manufacturer_min_speed:g}"
            high = "–" if selection.manufacturer_max_speed is None else f"{selection.manufacturer_max_speed:g}"
            manufacturer = f"{low}–{high} mm/s"
        envelope_details = f"""
<p><strong>{_tr(language, 'Materiale', 'Material')}:</strong> {html.escape(selection.material or _tr(language, 'non indicato', 'not specified'))}<br>
<strong>Max volumetric speed:</strong> {selection.max_volumetric_speed:g} mm³/s <span class="muted">({html.escape(selection.max_volumetric_source)})</span><br>
<strong>{_tr(language, 'Massimo equivalente dal flusso', 'Equivalent maximum from flow')}:</strong> {selection.max_speed_from_flow} mm/s<br>
<strong>{_tr(language, 'Intervallo produttore', 'Manufacturer range')}:</strong> {manufacturer}<br>
<strong>{_tr(language, 'Limite determinante', 'Limiting factor')}:</strong> {html.escape(limiting_labels.get(selection.limiting_source, selection.limiting_source))}</p>"""
    else:
        envelope_details = f"<p><strong>{_tr(language, 'Modalità envelope', 'Envelope mode')}:</strong> {_tr(language, 'manuale avanzata', 'advanced manual')}</p>"
    k_range_details = ""
    if selection.pa_k_min is not None and selection.pa_k_max is not None:
        k_range_details = (
            f"<p><strong>{_tr(language, 'Intervallo K calibrazione', 'Calibration K range')}:</strong> "
            f"{selection.pa_k_min:g}–{selection.pa_k_max:g}"
            + (
                f' <span class="muted">({html.escape(selection.pa_k_source)})</span>'
                if selection.pa_k_source
                else ""
            )
            + "</p>"
        )
    weak_warning = ""
    if selection.weak_signal_warning:
        weak_warning = f"""<p class="warn"><strong>{_tr(language, 'Avviso segnale:', 'Signal warning:')}</strong> {_tr(language, 'il limite scelto mantiene HIGH sotto 100 mm/s. È più prudente per il filamento, ma il segnale di calibrazione può essere debole; l’app non deve salvare risultati incompleti.', 'the selected limit keeps HIGH below 100 mm/s. This is more conservative for the filament, but the calibration signal may be weak; the app must not save incomplete results.')}</p>"""
    hidden_max_flow = "" if selection.max_volumetric_speed is None else f'<input type="hidden" name="max_volumetric_speed" value="{selection.max_volumetric_speed:g}">'
    hidden_manufacturer_min = "" if selection.manufacturer_min_speed is None else f'<input type="hidden" name="manufacturer_min_speed" value="{selection.manufacturer_min_speed:g}">'
    hidden_manufacturer_max = "" if selection.manufacturer_max_speed is None else f'<input type="hidden" name="manufacturer_max_speed" value="{selection.manufacturer_max_speed:g}">'
    body = f"""
<h1>{_tr(language, 'Conferma calibrazione', 'Confirm calibration')}</h1><div class="card">
<p><strong>{_tr(language, 'Profilo', 'Profile')}:</strong> {html.escape(selection.profile_name)}</p>
<p><strong>{_tr(language, 'Estrusore', 'Extruder')}:</strong> {_tr(language, 'slot fisico', 'physical slot')} {selection.physical_slot} → <strong>EXTRUDER={selection.internal_extruder}</strong></p>
<p><strong>{_tr(language, 'Temperatura', 'Temperature')}:</strong> {selection.temperature} °C</p>
{envelope_details}
{k_range_details}
<p><strong>Envelope:</strong> {envelope.low_speed} / {envelope.mid_speed} / {envelope.high_speed} mm/s — {envelope.low_accel} / {envelope.mid_accel} / {envelope.high_accel} mm/s²<br>
<strong>{_tr(language, 'Flussi di prova', 'Test flows')}:</strong> {flows[0]:.2f} / {flows[1]:.2f} / {flows[2]:.2f} mm³/s</p>
<pre>{html.escape(envelope_command)}\n{html.escape(run_command)}</pre>
{weak_warning}
<p class="warn">{_tr(language, "Avviando, la stampante selezionerà l'utensile indicato e scalderà l'ugello. Al termine l'app crea un backup del profilo e aggiorna il profilo Snapmaker Orca selezionato.", 'When started, the printer selects the specified tool and heats the nozzle. When complete, the app backs up the profile and updates the selected Snapmaker Orca profile.')}</p>
<p class="warn"><strong>{_tr(language, 'Durata indicativa: circa 10 minuti.', 'Estimated duration: approximately 10 minutes.')}</strong> {_tr(language, 'Il tempo può variare leggermente. Durante il test non spegnere o riavviare la U1 e non inviare altri comandi da Fluidd o dal display.', 'The time may vary slightly. During the test, do not power off or restart the U1 and do not send other commands from Fluidd or the touchscreen.')}</p>
<p class="warn"><strong>{_tr(language, 'Lascia U1FA aperta e Snapmaker Orca completamente chiuso finché non compare “calibrazione completata”.', 'Keep U1FA open and Snapmaker Orca completely closed until “calibration completed” appears.')}</strong></p>
<form method="post" action="/start">
<input type="hidden" name="token" value="{token}">
<input type="hidden" name="profile_name" value="{html.escape(selection.profile_name, quote=True)}">
<input type="hidden" name="physical_slot" value="{selection.physical_slot}">
<input type="hidden" name="temperature" value="{selection.temperature}">
<input type="hidden" name="envelope_mode" value="{selection.envelope_mode}">
{hidden_max_flow}{hidden_manufacturer_min}{hidden_manufacturer_max}
<input type="hidden" name="manual_low_speed" value="{envelope.low_speed}">
<input type="hidden" name="manual_mid_speed" value="{envelope.mid_speed}">
<input type="hidden" name="manual_high_speed" value="{envelope.high_speed}">
<input type="hidden" name="manual_low_accel" value="{envelope.low_accel}">
<input type="hidden" name="manual_mid_accel" value="{envelope.mid_accel}">
<input type="hidden" name="manual_high_accel" value="{envelope.high_accel}">
<button class="danger" type="submit">{_tr(language, 'Avvia davvero la calibrazione', 'Start calibration')}</button>
</form><p><a class="button" href="/">{_tr(language, 'Indietro', 'Back')}</a></p></div>"""
    return _page(_tr(language, "Conferma calibrazione", "Confirm calibration"), body, language=language)


def _status(
    controller: CalibrationController,
    language: str = "it",
    token: str = "",
) -> str:
    job = controller.snapshot()
    refresh = 3 if job.state in ACTIVE_CALIBRATION_STATES else None
    selection = job.selection
    details = ""
    if selection is not None:
        details = (
            f"<p><strong>{html.escape(selection.profile_name)}</strong><br>"
            f"{_tr(language, 'Slot fisico', 'Physical slot')} {selection.physical_slot} → EXTRUDER={selection.internal_extruder}; "
            f"{selection.temperature} °C</p>"
        )
    report = ""
    if job.report:
        adaptive_model = str(job.report.get("adaptive_model", "") or "")
        adaptive_rows = len(
            [line for line in adaptive_model.splitlines() if line.strip()]
        )
        adaptive_line = ""
        if adaptive_rows:
            adaptive_line = (
                f"<br><strong>{_tr(language, 'Adaptive PA', 'Adaptive PA')}:</strong> "
                f"<span class=\"ok\">{_tr(language, 'ATTIVA nel profilo', 'ACTIVE in profile')}</span> "
                f"({adaptive_rows} {_tr(language, 'punti modello', 'model points')})"
                f"<br><span class=\"muted\">{_tr(language, 'Snapmaker Orca 2.4 nasconde i controlli Adaptive PA dalla GUI, ma mantiene configurazione e logica di slicing. U1FA scrive direttamente i campi del profilo.', 'Snapmaker Orca 2.4 hides the Adaptive PA controls from the GUI, but keeps the configuration and slicing logic. U1FA writes the profile fields directly.')}</span>"
            )
        report = (
            f"<p class=\"ok\">{_tr(language, 'PA statico', 'Static PA')}: {html.escape(str(job.report.get('static_fallback', '')))}"
            f"{adaptive_line}<br>Backup: {html.escape(str(job.report.get('backup_path', '')))}</p>"
        )
    message = job.message
    if language == "en":
        if job.state == "idle":
            message = "Ready"
        elif job.state == "checking":
            message = "Checking printer state and macros…"
        elif job.state == "running" and selection is not None:
            message = (
                f"Calibration started: physical slot {selection.physical_slot} → "
                f"EXTRUDER={selection.internal_extruder}, {selection.temperature} °C."
            )
        elif job.state == "recovering":
            message = "Recovering the completed calibration from Moonraker; no G-code is being sent."
        elif job.state == "completed":
            message = "Calibration completed; the Snapmaker Orca profile was updated after creating a backup."
        elif job.state in {"blocked", "error"}:
            message = f"Calibration blocked or failed. Technical detail: {job.message}"
    if job.state == "waiting_idle" and language == "en":
        message = "Waiting for the printer to become idle before the next spool."
    elif job.state == "mirror_pending":
        message = _tr(language,
                      "PA salvato in Snapmaker Orca; copia in Orca standard non verificata. ",
                      "PA saved in Snapmaker Orca; copy in standard Orca not verified. ") + job.message
    elif job.state == "completed" and job.report and job.report.get("standard_orca_mirror"):
        message = _tr(language, "PA verificato in Snapmaker Orca e Orca standard.",
                      "PA verified in both Snapmaker Orca and standard Orca.")
    elif job.state == "retrying_mirror" and language == "en":
        message = "Copying and verifying PA in standard Orca…"
    recovery = ""
    if (
        job.state == "error"
        and selection is not None
        and job.started_at is not None
        and token
    ):
        recovery = f"""<div class="card">
<h2>{_tr(language, 'Recupera la calibrazione completata', 'Recover completed calibration')}</h2>
<p>{_tr(language, 'Rilegge l’ultima suite completa da Moonraker e aggiorna esclusivamente il profilo indicato, creando prima un backup. Non avvia una nuova calibrazione e non invia alcun G-code.', 'Reads the latest complete suite from Moonraker and updates only the selected profile after creating a backup. It does not start another calibration or send any G-code.')}</p>
<form method="post" action="/recover"><input type="hidden" name="token" value="{token}">
<button type="submit">{_tr(language, 'Recupera ultima calibrazione', 'Recover latest calibration')}</button></form></div>"""
    if job.state == "mirror_pending" and token:
        recovery = f"""<div class="card">
<p>{_tr(language, 'Riprova solo la copia del PA in Orca standard. Non ricalibra e non cambia i colori o altri parametri locali.', 'Retry copying only PA to standard Orca. It does not recalibrate or change colours or other local settings.')}</p>
<form method="post" action="/retry-calibration-mirror"><input type="hidden" name="token" value="{token}">
<button type="submit">{_tr(language, 'Riprova solo il trasferimento del PA', 'Retry PA transfer only')}</button></form></div>"""
    body = f"""<h1>{_tr(language, 'Stato calibrazione', 'Calibration status')}</h1><div class="card">
<p><strong>{_tr(language, 'Stato', 'Status')}:</strong> {html.escape(job.state)}</p>{details}
<p>{html.escape(message)}</p>{report}
<p class="warn"><strong>{_tr(language, 'Fino al completamento lascia U1FA aperta e Snapmaker Orca completamente chiuso.', 'Until completion, keep U1FA open and Snapmaker Orca completely closed.')}</strong></p>
<p class="muted">{_tr(language, "Chiudere questa pagina non ferma una calibrazione già avviata. Per un'emergenza usare i controlli fisici/Fluidd della U1.", 'Closing this page does not stop a calibration that has already started. In an emergency, use the U1 physical controls or Fluidd.')}</p>
<p><a class="button" href="/">{_tr(language, 'Torna alla schermata iniziale', 'Return to home')}</a></p></div>{recovery}"""
    return _page(_tr(language, "Stato calibrazione", "Calibration status"), body, refresh=refresh, language=language)


def _shutdown_page(
    controller: CalibrationController,
    token: str,
    error: str = "",
    language: str = "it",
) -> str:
    job = controller.snapshot()
    error_box = "" if not error else f'<p class="warn">{html.escape(error)}</p>'
    if job.state in ACTIVE_CALIBRATION_STATES:
        content = f"""{error_box}<p class="warn"><strong>{_tr(language, 'Chiusura bloccata: è in corso una calibrazione. Attendi il completamento per non perdere l’applicazione del risultato PA.', 'Closing blocked: a calibration is running. Wait for completion so the PA result can be applied.')}</strong></p>
<p><a class="button" href="/status">{_tr(language, 'Mostra stato calibrazione', 'Show calibration status')}</a></p>"""
    else:
        content = f"""{error_box}<p>{_tr(language, "Verranno arrestati l'interfaccia locale e il monitor Spoolman. Non viene inviato alcun comando alla U1.", 'The local interface and Spoolman monitor will stop. No command is sent to the U1.')}</p>
<form method="post" action="/shutdown"><input type="hidden" name="token" value="{token}">
<p><button class="danger" type="submit">{_tr(language, 'Chiudi davvero U1FA', 'Close U1FA')}</button> <a class="button secondary" href="/">{_tr(language, 'Annulla', 'Cancel')}</a></p></form>"""
    body = f"<h1>{_tr(language, 'Chiudi applicazione', 'Close application')}</h1><div class=\"card\">{content}</div>"
    return _page(_tr(language, "Chiudi applicazione", "Close application"), body, language=language)


def _shutdown_result(language: str = "it") -> str:
    body = f"""<h1>{_tr(language, 'U1FA chiusa', 'U1FA closed')}</h1><div class="card">
<p class="ok"><strong>{_tr(language, "Applicazione e monitor Spoolman arrestati. Puoi chiudere questa scheda; nessun comando è stato inviato alla U1.", 'Application and Spoolman monitor stopped. You can close this tab; no command was sent to the U1.')}</strong></p></div>"""
    return _page(_tr(language, "U1FA chiusa", "U1FA closed"), body, language=language)


def _form(handler: BaseHTTPRequestHandler) -> dict[str, str]:
    try:
        length = int(handler.headers.get("Content-Length", "0"))
    except ValueError as exc:
        raise GUIError("Richiesta non valida") from exc
    if length < 1 or length > 16384:
        raise GUIError("Dimensione richiesta non valida")
    raw = handler.rfile.read(length).decode("utf-8", errors="strict")
    values = parse_qs(raw, keep_blank_values=True)
    return {key: items[-1] for key, items in values.items() if items}


def _handler(controller: CalibrationController, token: str):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, content: str, status: int = 200) -> None:
            data = content.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self' 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(data)

        def _send_logo(self) -> None:
            try:
                data = LOGO_ASSET.read_bytes()
            except OSError:
                language = controller.language()
                message = _tr(language, "Logo non disponibile", "Logo unavailable")
                self._send(_page(message, f"<h1>{message}</h1>", language=language), 404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "public, max-age=3600")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802
            request = urlsplit(self.path)
            path = request.path
            if path == "/language":
                language = (parse_qs(request.query).get("lang") or ["it"])[-1]
                try:
                    controller.set_language(language)
                except GUIError:
                    controller.set_language("it")
                self.send_response(303)
                self.send_header("Location", "/")
                self.end_headers()
                return
            language = controller.language()
            if path == "/":
                self._send(_home(controller, token, language=language))
            elif path == "/connections":
                self._send(_connections_form(controller, token, language=language))
            elif path == "/batch-calibration":
                self._send(_batch_form(controller, token, language=language))
            elif path == "/standard-orca":
                self._send(_standard_orca_page(controller, token, language=language))
            elif path == "/new-spool":
                self._send(_new_spool_form(token, language=language))
            elif path == "/printer-setup":
                self._send(_printer_setup_form(token, language=language))
            elif path == "/updates":
                self._send(_updates_page(controller, token, language=language))
            elif path == "/printer-setup/result":
                receipt = controller.last_setup()
                if receipt is None:
                    message = _tr(language, "Nessuna configurazione appena eseguita", "No setup was just completed")
                    self._send(_printer_setup_form(token, message, language), 404)
                else:
                    self._send(_printer_setup_result(receipt, language))
            elif path == "/spool-created":
                receipt = controller.last_creation()
                if receipt is None:
                    title = _tr(language, "Nessuna creazione", "No creation")
                    message = _tr(language, "Nessuna bobina appena creata", "No spool was just created")
                    back = _tr(language, "Torna indietro", "Go back")
                    self._send(
                        _page(
                            title,
                            f'<h1>{message}</h1><p><a class="button" href="/">{back}</a></p>',
                            language=language,
                        ),
                        404,
                    )
                else:
                    self._send(_spool_created(receipt, token, language))
            elif path == "/status":
                self._send(_status(controller, language, token))
            elif path == "/shutdown":
                self._send(_shutdown_page(controller, token, language=language))
            elif path == "/assets/u1fa-logo.png":
                self._send_logo()
            else:
                title = _tr(language, "Non trovato", "Not found")
                message = _tr(language, "Pagina non trovata", "Page not found")
                self._send(_page(title, f"<h1>{message}</h1>", language=language), 404)

        def do_POST(self) -> None:  # noqa: N802
            path = urlsplit(self.path).path
            language = controller.language()
            try:
                values = _form(self)
                if not secrets.compare_digest(values.get("token", ""), token):
                    raise GUIError(_tr(language, "Sessione non valida: operazione bloccata", "Invalid session: operation blocked"))
                if path == "/connections/save":
                    controller.configure_connections(
                        values.get("moonraker_address", ""),
                        values.get("spoolman_address", ""),
                    )
                    self.send_response(303)
                    self.send_header("Location", "/")
                    self.end_headers()
                    return
                if path == "/shutdown":
                    if controller.snapshot().state in ACTIVE_CALIBRATION_STATES:
                        raise GUIError(_tr(
                            language,
                            "Chiusura bloccata durante la calibrazione",
                            "Closing is blocked during calibration",
                        ))
                    self._send(_shutdown_result(language))
                    threading.Thread(
                        target=self.server.shutdown,
                        name="u1fa-safe-shutdown",
                        daemon=True,
                    ).start()
                    return
                if path == "/updates/check":
                    controller.start_update_check()
                    self.send_response(303)
                    self.send_header("Location", "/updates")
                    self.end_headers()
                    return
                if path == "/updates/download":
                    if values.get("confirm") != "yes":
                        raise GUIError(_tr(
                            language,
                            "Conferma download mancante",
                            "Download confirmation is missing",
                        ))
                    controller.download_available_update()
                    self.send_response(303)
                    self.send_header("Location", "/updates")
                    self.end_headers()
                    return
                if path == "/updates/open":
                    if values.get("confirm") != "yes":
                        raise GUIError(_tr(
                            language,
                            "Conferma installazione mancante",
                            "Installation confirmation is missing",
                        ))
                    controller.open_downloaded_update()
                    self.send_response(303)
                    self.send_header("Location", "/updates")
                    self.end_headers()
                    return
                if path == "/standard-orca/heads":
                    try:
                        body = head_ui.render(controller, token, values, language)
                    except (OSError, ValueError, TypeError, IndexError) as exc:
                        raise GUIError(_tr(language,
                            "Verifica non completata. Controlla selezione, conferma, modifiche esterne e backup prima di riprovare.",
                            "Check incomplete. Review selection, confirmation, external changes and backups before retrying.")) from exc
                    self._send(_page(_tr(language, *head_ui.TITLE), body, language=language))
                    return
                if path == "/standard-orca/enable":
                    if values.get("confirm") != "yes":
                        raise GUIError(_tr(
                            language,
                            "Conferma esplicita mancante: mirror non abilitato",
                            "Explicit confirmation missing: mirror not enabled",
                        ))
                    controller.enable_standard_orca_mirror()
                    self.send_response(303)
                    self.send_header("Location", "/standard-orca")
                    self.end_headers()
                    return
                if path == "/standard-orca/confirm-alias":
                    controller.confirm_mirror_alias(values.get("profile", ""), values.get("alias", ""),
                                                    values.get("source_hash", ""))
                    self.send_response(303)
                    self.send_header("Location", "/standard-orca")
                    self.end_headers()
                    return
                if path in {"/standard-orca/sync", "/standard-orca/import-pa", "/standard-orca/keep-local"}:
                    if not controller.standard_orca_mirror_is_enabled():
                        raise GUIError("Abilitare il mirror Orca Slicer")
                    if path.endswith("/sync"):
                        controller.enable_standard_orca_mirror()
                    else:
                        controller.resolve_mirror_conflict(values.get("profile", ""), values.get("source_hash", ""),
                                                           values.get("target_hash", ""), keep_local=path.endswith("/keep-local"))
                    self.send_response(303)
                    self.send_header("Location", "/standard-orca")
                    self.end_headers()
                    return
                if path == "/standard-orca/folder":
                    folder = Path(values.get("folder", "")).expanduser()
                    if (not folder.is_absolute() or folder.name != "filament"
                            or folder.parent.parent.name != "user"
                            or folder.is_symlink() or not folder.parent.is_dir()
                            or folder.resolve().parent.parent == controller.real_orca_dir.resolve().parent.parent):
                        raise GUIError("Seleziona user/<account>/filament di OrcaSlicer standard")
                    if not folder.is_dir() and folder not in standard_filament_choices(controller.real_orca_dir):
                        raise GUIError("Cartella filamenti non trovata")
                    try:
                        folder.mkdir(exist_ok=True)
                        controller.sandbox_dir.mkdir(parents=True, exist_ok=True)
                        (controller.sandbox_dir / "standard-orca-folder.txt").write_text(str(folder.resolve()), encoding="utf-8")
                    except OSError as exc:
                        raise GUIError(str(exc)) from exc
                    controller.standard_orca_dir = folder.resolve()
                    controller._standard_orca_mirror_enabled = standard_orca_mirror_enabled(folder)
                    self.send_response(303)
                    self.send_header("Location", "/standard-orca")
                    self.end_headers()
                    return
                if path in {"/standard-orca/check-links", "/standard-orca/repair-links"}:
                    try:
                        if path.endswith("/check-links"):
                            ticket, checks, supported = controller.preview_link_repairs()
                            self._send(_link_repair_page(ticket, checks, supported, token, language))
                        else:
                            selected = {int(key[7:]) for key, value in values.items()
                                        if key.startswith("repair_") and value == "yes"}
                            backup, results = controller.apply_link_repairs(
                                values.get("ticket", ""), selected, values.get("confirm") == "yes")
                            labels = {
                                "verified": _tr(language, "aggiornato e verificato", "updated and verified"),
                                "changed": _tr(language, "valore cambiato, saltato", "value changed, skipped"),
                                "unverified": _tr(language, "esito non verificato, ripeti il controllo",
                                                 "result unverified, check links again"),
                            }
                            rows = "".join(f"<li>#{key} · {labels[value]}</li>"
                                           for key, value in results.items())
                            title = _tr(language, "Risultato della correzione", "Repair result")
                            self._send(_page(title, f'<h1>{title}</h1><ul>{rows}</ul>'
                                             f'<p>Backup · <code>{html.escape(str(backup))}</code></p>'
                                             '<p><a href="/standard-orca">OrcaSlicer</a></p>',
                                             language=language))
                    except (ServiceError, OSError, StandardOrcaMirrorError) as exc:
                        raise GUIError(_tr(language, "Verifica o scrittura Spoolman non riuscita.",
                                           "Spoolman check or write failed.")) from exc
                    return
                if path == "/standard-orca/link-spooler":
                    if not controller.standard_orca_mirror_is_enabled():
                        raise GUIError("Abilitare il mirror Orca Slicer")
                    client = controller._spoolman_client()
                    try:
                        with controller._spooler_link_lock:
                            enabled = values.get("enable") == "1"
                            inventory = client.inventory() if enabled else None
                            set_spooler_linking(controller.standard_orca_dir, client.base_url, enabled)
                            results = controller.link_spooler_profiles(client, inventory) if inventory else []
                    except (ServiceError, OSError, StandardOrcaMirrorError) as exc:
                        raise GUIError(str(exc)) from exc
                    rows = "".join(f"<li>{html.escape(row)}</li>" for row in results)
                    title = _tr(language, "Collegamenti Spooler", "Spooler links")
                    detail = f"<ul>{rows}</ul>" if rows else _tr(language, "Nessun nuovo collegamento.", "No new links.")
                    self._send(_page(title, f'<h1>{title}</h1>{detail}<p><a href="/standard-orca">Orca Slicer</a></p>', language=language))
                    return
                if path == "/standard-orca/disable":
                    if values.get("confirm") != "yes":
                        raise GUIError(_tr(
                            language,
                            "Conferma esplicita mancante: mirror non disabilitato",
                            "Explicit confirmation missing: mirror not disabled",
                        ))
                    controller.disable_standard_orca_mirror()
                    self.send_response(303)
                    self.send_header("Location", "/standard-orca")
                    self.end_headers()
                    return
                if path == "/new-spool/preview":
                    request = _new_spool_request(values)
                    prepared = controller.prepare_spool_creation(request)
                    self._send(_new_spool_preview(prepared, token, language))
                    return
                if path == "/printer-setup/preview":
                    if values.get("printer_access_enabled") != "yes":
                        raise GUIError(_tr(
                            language,
                            "Prima abilita Modalità avanzata e Accesso Root/SSH dal display U1",
                            "First enable Advanced Mode and Root Access/SSH on the U1 touchscreen",
                        ))
                    prepared = controller.prepare_printer_setup(
                        values.get("ssh_password", "")
                    )
                    self._send(_printer_setup_preview(prepared, token, language))
                    return
                if path == "/printer-setup/apply":
                    if values.get("confirm") != "yes":
                        raise GUIError(_tr(language, "Conferma esplicita mancante: nessun file modificato", "Explicit confirmation missing: no file changed"))
                    controller.apply_printer_setup(
                        values.get("ticket", ""),
                        values.get("ssh_password", ""),
                    )
                    self.send_response(303)
                    self.send_header("Location", "/printer-setup/result")
                    self.end_headers()
                    return
                if path == "/new-spool/create":
                    if values.get("confirm") != "yes":
                        raise GUIError(_tr(language, "Conferma esplicita mancante: nessuna bobina creata", "Explicit confirmation missing: no spool created"))
                    controller.create_prepared_spool(values.get("ticket", ""))
                    self.send_response(303)
                    self.send_header("Location", "/spool-created")
                    self.end_headers()
                    return
                if path == "/retry-calibration-mirror":
                    controller.retry_calibration_mirror()
                    self.send_response(303)
                    self.send_header("Location", "/status")
                    self.end_headers()
                    return
                if path == "/recover":
                    controller.start_recovery()
                    self.send_response(303)
                    self.send_header("Location", "/status")
                    self.end_headers()
                    return
                if path == "/batch-preview":
                    selections = _batch_selections_from_values(controller, values)
                    if len(selections) < 2:
                        raise GUIError(_tr(
                            language,
                            "Seleziona almeno 2 bobine per la coda",
                            "Select at least 2 spools for the queue",
                        ))
                    self._send(_batch_preview(selections, token, language))
                    return
                if path == "/batch-start":
                    if values.get("confirm") != "yes":
                        raise GUIError(_tr(
                            language,
                            "Conferma esplicita mancante: coda non avviata",
                            "Explicit confirmation missing: queue not started",
                        ))
                    selections = _batch_selections_from_values(controller, values)
                    if len(selections) < 2:
                        raise GUIError(_tr(
                            language,
                            "Seleziona almeno 2 bobine per la coda",
                            "Select at least 2 spools for the queue",
                        ))
                    controller.start_batch(selections)
                    self.send_response(303)
                    self.send_header("Location", "/status")
                    self.end_headers()
                    return

                selection = _selection_from_values(controller, values)
                if path == "/preview":
                    self._send(_preview(selection, token, language))
                elif path == "/start":
                    controller.start(selection)
                    self.send_response(303)
                    self.send_header("Location", "/status")
                    self.end_headers()
                else:
                    title = _tr(language, "Non trovato", "Not found")
                    message = _tr(language, "Pagina non trovata", "Page not found")
                    self._send(_page(title, f"<h1>{message}</h1>", language=language), 404)
            except (ValueError, UnicodeError, GUIError, PAProfileError) as exc:
                if path.startswith("/connections"):
                    self._send(_connections_form(controller, token, str(exc), language), 400)
                elif path.startswith("/shutdown"):
                    self._send(_shutdown_page(controller, token, str(exc), language), 400)
                elif path.startswith("/batch"):
                    self._send(_batch_form(controller, token, str(exc), language), 400)
                elif path.startswith("/standard-orca"):
                    self._send(_standard_orca_page(controller, token, str(exc), language), 400)
                elif path.startswith("/new-spool"):
                    self._send(_new_spool_form(token, str(exc), language), 400)
                elif path.startswith("/printer-setup"):
                    self._send(_printer_setup_form(token, str(exc), language), 400)
                elif path.startswith("/updates"):
                    self._send(_updates_page(controller, token, str(exc), language), 400)
                elif path in {"/recover", "/retry-calibration-mirror"}:
                    self._send(_status(controller, language, token), 400)
                else:
                    self._send(_home(controller, token, str(exc), language), 400)

        def log_message(self, format: str, *args: Any) -> None:
            return

    return Handler


def run_gui(
    moonraker_url: str,
    spoolman_url: str,
    sandbox_dir: Path,
    orca_dir: str | None = None,
    bind: str = "127.0.0.1",
    port: int = 8765,
    timeout: float = 5.0,
    open_browser: bool = True,
    ssh_target: str | None = None,
    ssh_port: int = 22,
    identity_file: str | None = None,
    monitor_interval: float = 10.0,
    connection_config_path: Path | None = None,
    ready_callback: Callable[
        [ThreadingHTTPServer, CalibrationController, str], None
    ] | None = None,
) -> int:
    if bind not in {"127.0.0.1", "localhost"}:
        raise GUIError("Per sicurezza l'interfaccia può ascoltare solo su localhost")
    if port < 1024 or port > 65535:
        raise GUIError("La porta deve essere compresa tra 1024 e 65535")
    installations = discover_orca(explicit_dir=orca_dir)
    if not installations:
        raise GUIError("Cartella filamenti Snapmaker Orca non trovata")
    if len(installations) > 1 and not orca_dir:
        raise GUIError("Trovate più cartelle Orca: indicare --orca-dir")
    real_user_dir = installations[0].path.resolve()

    choices = standard_filament_choices(real_user_dir)
    saved = sandbox_dir.expanduser() / "standard-orca-folder.txt"
    previous = Path(saved.read_text(encoding="utf-8")) if saved.is_file() else None
    standard_user_dir = choose_standard_filament_dir(choices)
    if (previous and previous.is_absolute() and previous.is_dir()
            and previous.name == "filament" and previous.parent.parent.name == "user"
            and previous.resolve().parent.parent != real_user_dir.parent.parent):
        standard_user_dir = previous

    sandbox_dir = sandbox_dir.expanduser().resolve()
    if (
        sandbox_dir == real_user_dir
        or sandbox_dir in real_user_dir.parents
        or real_user_dir in sandbox_dir.parents
    ):
        raise GUIError("La sandbox coincide o si sovrappone ai profili Orca reali")

    controller = CalibrationController(
        moonraker_url=moonraker_url,
        spoolman_url=spoolman_url,
        sandbox_dir=sandbox_dir,
        system_dir=default_system_dir(real_user_dir),
        timeout=timeout,
        real_orca_dir=real_user_dir,
        standard_orca_dir=standard_user_dir,
        ssh_target=ssh_target,
        ssh_port=ssh_port,
        identity_file=identity_file,
        monitor_interval=monitor_interval,
        connection_config_path=connection_config_path,
    )
    controller.start_update_check()
    if moonraker_url and spoolman_url:
        try:
            controller.configure_connections(moonraker_url, spoolman_url)
        except GUIError as exc:
            controller._set_monitor(ProfileMonitorSnapshot(
                "error",
                f"Connessioni da verificare: {exc}",
                f"Connections need verification: {exc}",
            ))
            controller.start_profile_monitor()
    elif spoolman_url:
        try:
            controller.refresh_profiles()
            controller.start_profile_monitor()
        except (ServiceError, ValueError, PAProfileError, GUIError) as exc:
            controller._set_monitor(ProfileMonitorSnapshot(
                "error",
                f"Spoolman da configurare: {exc}",
                f"Spoolman needs setup: {exc}",
            ))

    token = secrets.token_urlsafe(32)
    server = ThreadingHTTPServer((bind, port), _handler(controller, token))
    url = f"http://127.0.0.1:{port}/"
    print("U1 Filament Automation — interfaccia locale")
    print(f"Aprire: {url}")
    print(f"Nuovi profili Orca: {real_user_dir} (nessuna sovrascrittura)")
    print("Per chiudere l'interfaccia: Ctrl-C")
    try:
        if ready_callback is not None:
            ready_callback(server, controller, url)
        if open_browser:
            threading.Timer(0.4, lambda: webbrowser.open(url)).start()
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\nInterfaccia chiusa. Nessun riavvio inviato alla stampante.")
    finally:
        controller.stop_profile_monitor()
        server.server_close()
    return 0
