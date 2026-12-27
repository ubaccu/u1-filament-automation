from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import time
import stat
import threading
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Literal

from .pa_profile import AmbiguousProfileError, PAProfileError, find_profile_path
from .sync import safe_filename, default_system_dir
from .orca_profile import ProfileMaterializationError, flatten_filament_profile, complete_u1_variant, complete_standard_u1_printable
from .profile_equivalence import profile_names_equivalent
from .orca_cache import parent_proofs


class StandardOrcaMirrorError(RuntimeError):
    pass


class AmbiguousSpoolerPreset(StandardOrcaMirrorError):
    """More than one preset could occupy the Spoolman link."""


MirrorAction = Literal["create", "adopt", "update", "unchanged", "blocked"]


@dataclass(frozen=True)
class StandardOrcaMirrorPlan:
    profile_name: str
    source_path: Path
    target_path: Path
    source_sha256: str
    target_sha256: str
    action: MirrorAction
    reason: str = ""

    merged_json: str | None = None
    can_import_pa: bool = False
    can_keep_local: bool = False
    keep_local: bool = False
    suggested_alias: str = ""
    original_sha256: str = ""
    original_name: str = ""
    account_dir: Path | None = None
    confirmed_alias: str = ""
    source_merged_json: str | None = None
    raw_source_sha256: str = ""
    history_sha256: str = ""
    inherited_parent_sha256: str = ""

    def to_dict(self) -> dict:

        payload = asdict(self)
        payload.pop("merged_json")
        payload.pop("account_dir")
        payload.pop("confirmed_alias")
        payload.pop("source_merged_json")
        payload.pop("raw_source_sha256")
        payload.pop("history_sha256")
        payload.pop("inherited_parent_sha256")
        payload["source_path"] = str(self.source_path)
        payload["target_path"] = str(self.target_path)
        return payload


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _state_path(target_dir: Path) -> Path:
    return target_dir / ".u1fa" / "standard-orca-mirror.json"


def _enabled_path(target_dir: Path) -> Path:
    return target_dir / ".u1fa" / "standard-orca-enabled"


def standard_orca_mirror_enabled(target_dir: Path) -> bool:
    target_dir = target_dir.expanduser().resolve()
    metadata = target_dir / ".u1fa"
    if metadata.is_symlink():
        return False
    marker = _enabled_path(target_dir)
    return marker.is_file() and not marker.is_symlink()


def set_standard_orca_mirror_enabled(target_dir: Path, enabled: bool) -> None:
    target_dir = target_dir.expanduser().resolve()
    if not target_dir.is_dir():
        raise StandardOrcaMirrorError(
            f"Cartella profili Orca Slicer standard non trovata: {target_dir}"
        )
    metadata = target_dir / ".u1fa"
    if metadata.exists() and metadata.is_symlink():
        raise StandardOrcaMirrorError(
            "La cartella stato Orca contiene un link simbolico: operazione bloccata"
        )
    metadata.mkdir(parents=True, exist_ok=True)
    marker = _enabled_path(target_dir)
    if enabled:
        try:
            marker.write_text("enabled\n", encoding="utf-8")
        except OSError as exc:
            raise StandardOrcaMirrorError(
                f"Impossibile abilitare il mirror Orca Slicer: {exc}"
            ) from exc
    else:
        try:
            marker.unlink(missing_ok=True)
        except OSError as exc:
            raise StandardOrcaMirrorError(
                f"Impossibile disabilitare il mirror Orca Slicer: {exc}"
            ) from exc


def spooler_linking_enabled(target_dir: Path, url: str) -> bool:
    marker = target_dir / ".u1fa" / "spooler-link-server"
    return (bool(url) and not marker.parent.is_symlink() and not marker.is_symlink()
            and marker.is_file() and marker.read_text(encoding="utf-8") == url.rstrip("/"))


def set_spooler_linking(target_dir: Path, url: str, enabled: bool) -> None:
    marker = target_dir / ".u1fa" / "spooler-link-server"
    if not standard_orca_mirror_enabled(target_dir) or marker.is_symlink():
        raise StandardOrcaMirrorError("Abilitare il mirror protetto")
    if enabled:
        _atomic_write(marker, url.rstrip("/").encode("utf-8"))
    else:
        marker.unlink(missing_ok=True)


def _load_state(target_dir: Path) -> dict[str, dict[str, str]]:
    metadata = target_dir / ".u1fa"
    if metadata.is_symlink():
        raise StandardOrcaMirrorError(
            "La cartella stato Orca contiene un link simbolico: operazione bloccata"
        )
    state_path = _state_path(target_dir)
    if state_path.is_symlink():
        raise StandardOrcaMirrorError(
            "La cartella stato Orca contiene un link simbolico: operazione bloccata"
        )
    if not state_path.exists():
        return {}
    try:
        payload = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise StandardOrcaMirrorError(
            f"Stato mirror Orca non valido: {exc}"
        ) from exc
    if not isinstance(payload, dict):
        raise StandardOrcaMirrorError("Stato mirror Orca non valido")
    records = payload.get("profiles", {})
    if not isinstance(records, dict):
        raise StandardOrcaMirrorError("Stato mirror Orca non valido")
    result: dict[str, dict[str, str]] = {}
    for key, value in records.items():
        if isinstance(key, str) and isinstance(value, dict):
            result[key] = {
                "profile_name": str(value.get("profile_name", "")),
                "source_sha256": str(value.get("source_sha256", "")),
                "target_sha256": str(value.get("target_sha256", "")),
                "baseline": value.get("baseline", ""),
                "kept_pa": value.get("kept_pa"),
                "original_name": value.get("original_name", ""),
                "target_baseline": value.get("target_baseline", ""),
                "inherited_parent_sha256": value.get("inherited_parent_sha256", ""),
                "parent_chain_v1": value.get("parent_chain_v1", ""),
            }
    return result


def _write_state(
    target_dir: Path,
    records: dict[str, dict[str, str]],
) -> None:
    metadata = target_dir / ".u1fa"
    if metadata.exists() and metadata.is_symlink():
        raise StandardOrcaMirrorError(
            "La cartella stato Orca contiene un link simbolico: operazione bloccata"
        )
    metadata.mkdir(parents=True, exist_ok=True)
    state_path = _state_path(target_dir)
    payload = {
        "schema": 2,
        "profiles": records,
    }
    serialized = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=".standard-orca-mirror-",
        suffix=".tmp",
        dir=metadata,
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, state_path)
    except Exception:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise


def _portable_profile_bytes(path: Path, profile_name: str, *, raw: bytes | None = None) -> bytes:
    if path.is_symlink():
        raise StandardOrcaMirrorError(
            f"Il profilo sorgente {path.name} è un link simbolico"
        )
    try:
        data = path.read_bytes() if raw is None else raw
        payload = json.loads(data.decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise StandardOrcaMirrorError(
            f"Profilo Snapmaker Orca non valido: {exc}"
        ) from exc
    if not isinstance(payload, dict):
        raise StandardOrcaMirrorError("Profilo Snapmaker Orca non valido")
    internal = payload.get("name")
    setting_id = payload.get("filament_settings_id")
    # A renamed legacy file can still carry its previous display name. Accept
    # the requested name only when the filename and stored settings ID agree.
    rename = (internal != profile_name and setting_id == [profile_name]
              and path.stem.casefold() == safe_filename(profile_name).casefold())
    vendor, family, variant = profile_name.casefold().partition(" pla rapid ")
    legacy_name = f"pla rapid {vendor} {variant}"
    moved_vendor = (
        bool(vendor and family and variant)
        and isinstance(internal, str)
        and internal.casefold() == legacy_name
        and path.stem.casefold() == safe_filename(profile_name).casefold()
        and setting_id == [internal]
    )
    if internal != profile_name and not (rename or moved_vendor):
        raise StandardOrcaMirrorError(
            f"Nome interno {payload.get('name')!r} diverso dal profilo selezionato {profile_name!r}"
        )
    if setting_id != [profile_name] and not moved_vendor:
        raise StandardOrcaMirrorError(
            "Profilo non riconosciuto come profilo U1FA portabile"
        )
    if payload.get("from") not in (None, "User"):
        raise StandardOrcaMirrorError(
            "Profilo non riconosciuto come profilo utente U1FA"
        )
    if payload.get("inherits"):
        try:
            system = default_system_dir(path.parent)
            effective = flatten_filament_profile(path, parent_dirs=(system,))
        except (ProfileMaterializationError, ValueError) as exc:
            raise StandardOrcaMirrorError(str(exc)) from exc
        for key in ("setting_id", "instantiation"):
            effective.pop(key, None)
        effective["from"] = "User"
        effective["filament_settings_id"] = [profile_name]
        effective["name"] = profile_name
        complete_u1_variant(effective)
        complete_standard_u1_printable(effective)
        return (json.dumps(effective, ensure_ascii=False, indent=2) + "\n").encode()
    variant_added = complete_u1_variant(payload)
    printable_added = complete_standard_u1_printable(payload)
    if variant_added or printable_added or rename or moved_vendor:
        payload["filament_settings_id"] = [profile_name]
        payload["name"] = profile_name
        return (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode()
    return data


_PA_FIELDS = (
    "enable_pressure_advance", "pressure_advance", "adaptive_pressure_advance",
    "adaptive_pressure_advance_model", "adaptive_pressure_advance_overhangs",
    "adaptive_pressure_advance_bridges",
)
_MISSING = object()
_APPLY_LOCK = threading.RLock()


def _has_calibrated_pa(profile: dict) -> bool:
    if not all(isinstance(profile.get(k), list) and len(profile[k]) == 1 for k in _PA_FIELDS):
        return False
    if profile["adaptive_pressure_advance"] != ["1"] or profile["enable_pressure_advance"] != ["1"]:
        return False
    try:
        rows = [list(map(float, row.split(",")))
                for row in profile["adaptive_pressure_advance_model"][0].splitlines()]
        return len(rows) >= 2 and all(
            len(row) == 3 and all(map(math.isfinite, row))
            and row[0] >= 0 and row[1] > 0 and row[2] > 0 for row in rows
        )
    except (AttributeError, TypeError, ValueError):
        return False


def _last_source(record, source_path, source_bytes, target_bytes):
    baseline = record.get("baseline")
    if baseline:
        return json.loads(baseline)
    # 2.0.14 saved only hashes. Its pre-calibration backups can prove which
    # values were present when the destination was last synchronized.
    wanted = record["source_sha256"]
    for data in (source_bytes, target_bytes):
        if _sha256(data) == wanted:
            return json.loads(data)
    folder = source_path.parent / ".u1fa" / "backups"
    if folder.is_dir() and not folder.is_symlink() and not folder.parent.is_symlink():
        for path in sorted(folder.iterdir(), reverse=True):
            if (path.name.startswith(source_path.name + ".u1fa-backup-")
                    and not path.is_symlink() and path.is_file()):
                data = path.read_bytes()
                if _sha256(data) == wanted:
                    return json.loads(data)
    return None


def _pa_settings(profile):
    return {key: profile[key] for key in _PA_FIELDS if key in profile}


def _merge_profile(baseline, source, target, kept_pa=None, *, protected=False):
    merged = dict(target)
    # Treat a calibration as a unit: mixing two different models and fallback
    # values would produce a calibration neither slicer actually contained.
    keys = set(baseline) | set(source) | set(target)
    ordinary = ({"filament_printable", "filament_extruder_variant"} & keys
                if protected else keys.difference(_PA_FIELDS))
    groups = [(key,) for key in sorted(ordinary)] + [_PA_FIELDS]
    for group in groups:
        old, new, local = (tuple(profile.get(k, _MISSING) for k in group)
                           for profile in (baseline, source, target))
        if group == ("filament_printable",):
            if "filament_printable" in target:
                # A changed source may newly restrict the destination. Do not
                # silently retain a broader permission or rewrite a local mask.
                if new != old and local != new and new[0] is not _MISSING:
                    try:
                        a, b = new[0], local[0]
                        if (not isinstance(a, list) or not isinstance(b, list)
                                or len(a) != 1 or len(b) != 1
                                or not all(0 <= int(v[0]) <= 15 for v in (a, b))
                                or int(b[0]) & ~int(a[0])):
                            return None, "filament_printable"
                    except (TypeError, ValueError):
                        return None, "filament_printable"
                continue
            if source.get("filament_printable") == ["15"] and not complete_standard_u1_printable(dict(target)):
                continue
        if group == ("filament_extruder_variant",) and (
            target.get("inherits") or target.get("compatible_printers") != source.get("compatible_printers")
            or target.get("filament_type") != source.get("filament_type")
            or (local != old and local != new)
        ):
            continue
        if new == old or local == new:
            continue
        if local != old and not (group == _PA_FIELDS and _pa_settings(target) == kept_pa):
            return None, group[0] if len(group) == 1 else "Adaptive PA"
        for key in group:
            if key in source:
                merged[key] = source[key]
            else:
                merged.pop(key, None)
    return merged, ""


# These keys mean the same thing in the supported single Direct Drive Standard
# variants. Do not copy identity, G-code, printer/material compatibility, PA,
# bed presets (the sheet sets differ), or slicer-specific fields in reverse.
_SHARED_NUMERIC = frozenset({
    "nozzle_temperature", "nozzle_temperature_initial_layer",
    "nozzle_temperature_range_low", "nozzle_temperature_range_high",
    "filament_max_volumetric_speed", "filament_flow_ratio",
    "fan_min_speed", "fan_max_speed", "fan_cooling_layer_time",
    "slow_down_layer_time", "slow_down_min_speed", "close_fan_the_first_x_layers",
    "full_fan_speed_layer", "overhang_fan_speed",
    "filament_density", "filament_cost",
})
_SHARED_TYPES = {("PLA",), ("PETG",), ("ASA",), ("ABS",)}


def _shared_compatible(source, target):
    return (
        not source.get("inherits") and not target.get("inherits")
        and source.get("compatible_printers") == target.get("compatible_printers")
        == ["Snapmaker U1 (0.4 nozzle)"]
        and isinstance(source.get("filament_type"), list)
        and source.get("filament_type") == target.get("filament_type")
        and all(isinstance(value, str) for value in source["filament_type"])
        and tuple(source["filament_type"]) in _SHARED_TYPES
        and all(p.get("filament_is_support") in (None, ["0"])
                and not p.get("compatible_printers_condition")
                and p.get("filament_extruder_variant") in (None, ["Direct Drive Standard"])
                for p in (source, target))
    )


def _numeric_scalar(value):
    if not isinstance(value, list) or len(value) != 1 or isinstance(value[0], bool):
        return None
    try:
        n = float(value[0])
        return n if math.isfinite(n) else None
    except (ValueError, TypeError, OverflowError):
        return None


def _merge_shared(baseline, source, target, into_target):
    """Three-way merge from the common portable values, including RC3 history.

    RC3 recorded the *source* even when the target had a pending local edit.
    Never use a last-seen target hash as evidence that the two values agreed.
    """
    into_source = dict(source)
    for key in sorted(_SHARED_NUMERIC):
        old, snap, orca = (_numeric_scalar(p.get(key)) for p in (baseline, source, target))
        if snap == orca or snap is None or orca is None:  # no guessing about inheritance
            continue
        if snap == old:
            into_source[key] = target[key]
        elif orca == old:
            into_target[key] = source[key]
        else:
            return None, key
    return into_source, ""


def _history_hash(record) -> str:
    return _sha256(json.dumps(record, sort_keys=True, ensure_ascii=False).encode())


def _render_json(profile) -> str:
    return json.dumps(profile, ensure_ascii=False, indent=4) + "\n"


# Independently verified from the official universal macOS DMGs. A historical
# whole-cache digest alone cannot establish equivalence for unknown builds.
_STOCK_PARENT_CHAINS = dict.fromkeys((
    "ff74696284e911f2786b239aff394b6fbc0459a57624dc5ecf9c742c4b44e98f",  # 2.5.4
    "dd33bf0768daffc30a2d951c66668d5a8196f122c80f43d55ed34b38dfcff371",  # 2.5.5
), "73ae64728d52d2b85a05ae498a8f672d3e1c5cadc1fa79c4dd846151a6204704")


def _verified_inherited_pair(account, record, source, raw_source, target, target_hash, name):
    """Only proven previous pairs using the installed, exact stock PLA base."""
    if (account is None or target.get("from") != "User"
            or target.get("name") != name or target.get("filament_settings_id") != [name]
            or record.get("profile_name") != name or not record.get("original_name")
            or target.get("inherits") != "Generic PLA @U1 0.4 nozzle"
            or target.get("filament_type") not in (None, ["PLA"])
            or target.get("compatible_printers") not in (None, ["Snapmaker U1 (0.4 nozzle)"])
            or target.get("filament_is_support") not in (None, ["0"], [0], [False])
            or target.get("compatible_printers_condition")
            or target.get("filament_extruder_variant") != ["Direct Drive Standard", "Direct Drive High Flow"]
            or raw_source.get("inherits") or source.get("filament_type") != ["PLA"]
            or source.get("compatible_printers") != ["Snapmaker U1 (0.4 nozzle)"]
            or source.get("compatible_printers_condition")
            or source.get("filament_is_support") not in (None, ["0"], [0], [False])
            or source.get("filament_extruder_variant") != ["Direct Drive Standard"]):
        raise ValueError("compatibilità o variante Standard non verificabile")
    left_raw = record.get("baseline") or ""
    if not left_raw or _sha256(left_raw.encode()) != record.get("source_sha256"):
        raise ValueError("provenienza Snapmaker non verificabile nello storico")
    left = json.loads(left_raw)
    if (not isinstance(left, dict) or left.get("name") != name
            or not source.get("filament_id") or left.get("filament_id") != source.get("filament_id")):
        raise ValueError("identità dei preset non verificabile nello storico")
    right_raw = record.get("target_baseline") or ""
    if not record.get("inherited_parent_sha256"):
        if target_hash != record.get("target_sha256"):
            raise ValueError("preset OrcaSlicer cambiato prima della verifica della provenienza")
        right = None
    else:
        if not right_raw or _sha256(right_raw.encode()) != record.get("target_sha256"):
            raise ValueError("provenienza OrcaSlicer non verificabile nello storico")
        right = json.loads(right_raw)
        if (not isinstance(right, dict) or right.get("name") != target.get("name")
                or right.get("filament_id") != target.get("filament_id")
                or right.get("inherits") != target.get("inherits")
                or right.get("filament_extruder_variant") != target.get("filament_extruder_variant")):
            raise ValueError("identità o base del preset OrcaSlicer cambiata")
    legacy, proof = parent_proofs(account)
    previous = record.get("inherited_parent_sha256")
    saved = record.get("parent_chain_v1", "")
    if saved != "":
        if not previous or saved != proof:
            raise ValueError("base OrcaSlicer modificata; occorre rivalidare la coppia")
    elif previous not in (None, "", legacy) and (
            not isinstance(previous, str) or _STOCK_PARENT_CHAINS.get(previous) != proof):
        raise ValueError("base OrcaSlicer aggiornata; occorre rivalidare la coppia")
    return proof, left, right


def _merge_inherited_standard(previous_source, previous_target, source, target):
    """Compare two independently established baselines; preserve High Flow bytes semantically."""
    into_source, into_target = dict(source), dict(target)
    for key in sorted(_SHARED_NUMERIC):
        orca_old, orca_now = previous_target.get(key), target.get(key)
        if not all(isinstance(vec, list) and len(vec) == 2 for vec in (orca_old, orca_now)):
            continue  # never materialize an inherited omission or other layout
        old_snap, snap, old_orca, orca = map(
            _numeric_scalar, (previous_source.get(key), source.get(key), orca_old[:1], orca_now[:1])
        )
        if None in (old_snap, snap, old_orca, orca) or snap == orca:
            continue
        left_changed, right_changed = snap != old_snap, orca != old_orca
        if left_changed and right_changed:
            raise ValueError(f"impostazione Standard modificata in entrambi gli slicer: {key}")
        if left_changed:
            into_target[key] = [source[key][0], orca_now[1]]
        elif right_changed:
            into_source[key] = orca_now[:1]
    return into_source, into_target


def _preset_catalog(target_dir: Path) -> dict[Path, set[str]]:
    """Index the user namespace and loaded spooler bundle, following no links."""
    base = target_dir / "base"
    local = target_dir.parent / "_local"
    bundle = local / "spooler"
    folders = [target_dir, base]
    if local.is_symlink() or bundle.is_symlink() or base.is_symlink():
        raise StandardOrcaMirrorError("Cartella preset simbolica")
    metadata = bundle / "bundle_metadata.json"
    if metadata.is_symlink():
        raise StandardOrcaMirrorError("Metadati bundle simbolici")
    if metadata.is_file():
        try:
            manifest = json.loads(metadata.read_bytes())
        except (ValueError, OSError):
            manifest = None
        if isinstance(manifest, dict):
            folders.extend((bundle / "filament", bundle / "filament/base"))
    catalog = {}
    for folder in folders:
        if folder.is_symlink() or folder.parent.is_symlink():
            raise StandardOrcaMirrorError("Cartella preset simbolica")
        for path in folder.glob("*.json"):
            names = {path.stem}
            if not path.is_symlink():
                try:
                    data = json.loads(path.read_bytes())
                    if isinstance(data, dict):
                        if isinstance(data.get("name"), str):
                            names.add(data["name"])
                        if data.get("inherits", "") == "":
                            names.update(name.partition("@")[0].rstrip() for name in tuple(names))
                except (ValueError, OSError):
                    pass
            # A matching filename still reserves the name if the JSON is unreadable.
            catalog[path] = {name.casefold() for name in names}
    return catalog


def _preset_matches(catalog: dict[Path, set[str]], name: str) -> set[Path]:
    # Native detached filament aliases omit the @printer suffix.
    alias = name.partition("@")[0].rstrip().casefold()
    return {path for path, names in catalog.items()
            if alias in names or name.casefold() in names
            or path.stem.casefold() == safe_filename(name).casefold()}


def _is_user_file(directory: Path, path: Path) -> bool:
    return path.parent in (directory, directory / "base")


def _competing_presets(directory: Path, candidates: set[Path], owned: Path | None) -> set[Path]:
    if owned is None:
        return candidates
    # Keep an identified user file in place. Only another user file with the
    # same canonical filename can shadow it across the two user directories.
    return {path for path in candidates if path != owned and _is_user_file(directory, path)
            and path.name.casefold() == owned.name.casefold()}


def _same_preset(left: bytes, right: bytes) -> bool:
    try:
        return json.loads(left) == json.loads(right)
    except (UnicodeError, ValueError):
        return False


def _free_alias(catalog, state, original):
    for number in range(1, 1000):
        suffix = " (U1FA)" if number == 1 else f" (U1FA {number})"
        name = original.partition("@")[0].rstrip() + suffix
        if not _preset_matches(catalog, name) and f"{safe_filename(name)}.json".casefold() not in state:
            return name
    return ""


def _target_profile_bytes(data: bytes, original: str, target: str) -> bytes:
    if original == target:
        return data
    payload = json.loads(data)
    payload["name"] = target
    payload["filament_settings_id"] = [target]
    return (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode()


def plan_standard_orca_mirror(
    source_dir: Path,
    target_dir: Path,
    profile_name: str,
    *, import_pa: bool = False, keep_local: bool = False, confirmed_alias: str = "",
) -> StandardOrcaMirrorPlan:
    source_dir = source_dir.expanduser().resolve()
    target_dir = target_dir.expanduser().resolve()
    if source_dir == target_dir:
        raise StandardOrcaMirrorError(
            "Snapmaker Orca e Orca Slicer standard puntano alla stessa cartella"
        )
    if not target_dir.is_dir():
        raise StandardOrcaMirrorError(
            f"Cartella profili Orca Slicer standard non trovata: {target_dir}"
        )

    try:
        source_path = find_profile_path(source_dir, profile_name)
    except AmbiguousProfileError as exc:
        raise AmbiguousSpoolerPreset(str(exc)) from exc
    except PAProfileError as exc:
        raise StandardOrcaMirrorError(str(exc)) from exc
    # Spoolman vendor capitalization may differ from the name stored by Orca.
    try:
        raw_source = source_path.read_bytes()
        payload = json.loads(raw_source)
    except (ValueError, OSError) as exc:
        raise StandardOrcaMirrorError(f"{source_path.name}: {exc}") from exc
    internal = payload.get("name") if isinstance(payload, dict) else None
    if isinstance(internal, str) and profile_names_equivalent(profile_name, internal):
        profile_name = internal
    original = profile_name
    source_bytes = _portable_profile_bytes(source_path, original, raw=raw_source)
    original_sha256 = _sha256(source_bytes)
    state = _load_state(target_dir)
    target_path = target_dir / f"{safe_filename(original)}.json"
    compatible = json.loads(source_bytes).get("compatible_printers")
    scoped = (target_dir.name == "filament" and target_dir.parent.parent.name == "user"
              and isinstance(compatible, list) and bool(compatible)
              and all(isinstance(name, str) and name.startswith("Snapmaker U1 ") for name in compatible))
    if scoped:
        catalog = _preset_catalog(target_dir)
        aliases = {entry["profile_name"] for entry in state.values()
                   if entry.get("original_name") == original and entry["profile_name"] != original}
        if len(aliases) > 1:
            raise StandardOrcaMirrorError("Più alias registrati per lo stesso profilo")
        mapped = next(iter(aliases), original)
        candidates = _preset_matches(catalog, mapped)
        # Orca loads bundles in a separate namespace. A shared display alias
        # can affect the save dialog, but cannot take ownership of our user file.
        user_files = {path for path in candidates if _is_user_file(target_dir, path)}
        expected_filename = f"{safe_filename(mapped)}.json".casefold()
        registered = state.get(expected_filename, {}).get("profile_name") == mapped
        expected_bytes = _target_profile_bytes(source_bytes, original, mapped)
        own = {path for path in user_files if path.name.casefold() == expected_filename
               and not path.is_symlink() and path.is_file()
               and (registered or _same_preset(path.read_bytes(), expected_bytes))}
        if len(own) > 1:
            return StandardOrcaMirrorPlan(
                original, source_path, target_path, original_sha256, "", "blocked",
                "Lo stesso preset utente è presente in filament e filament/base")
        conflicts = _competing_presets(target_dir, candidates, next(iter(own), None))
        if conflicts:
            if own or registered:
                return StandardOrcaMirrorPlan(
                    original, source_path, next(iter(own), target_path), original_sha256, "", "blocked",
                    "Identità o percorso del preset utente ambiguo. Verificare i file esistenti.")
            alternative = _free_alias(catalog, state, original)
            if not confirmed_alias or not alternative or confirmed_alias != alternative or mapped != original:
                return StandardOrcaMirrorPlan(
                    original, source_path, target_path, _sha256(source_bytes), "", "blocked",
                    "Nome o alias già occupato in OrcaSlicer",
                    suggested_alias=alternative if mapped == original else "")
            mapped = alternative
            own = set()
        elif confirmed_alias:
            raise StandardOrcaMirrorError("La collisione è cambiata. Riapri l’anteprima.")
        profile_name = mapped
        target_path = next(iter(own), target_dir / "base" / f"{safe_filename(mapped)}.json")
    elif confirmed_alias:
        raise StandardOrcaMirrorError("Conferma alias non applicabile")
    source_bytes = _target_profile_bytes(source_bytes, original, profile_name)
    return replace(
        _plan_target(source_path, target_path, profile_name, source_bytes, state,
                     import_pa=import_pa, keep_local=keep_local, compare_json=scoped,
                     raw_source=payload, account_dir=target_dir if scoped else None),
        original_name=original, account_dir=target_dir if scoped else None,
        raw_source_sha256=_sha256(raw_source),
        history_sha256=_history_hash(state.get(target_path.name.casefold())),
        original_sha256=original_sha256 if confirmed_alias else "",
        confirmed_alias=confirmed_alias)


def _plan_target(source_path, target_path, profile_name, source_bytes, state, *,
                 import_pa, keep_local, compare_json, raw_source, account_dir):
    source_hash = _sha256(source_bytes)
    if target_path.is_symlink():
        return StandardOrcaMirrorPlan(
            profile_name,
            source_path,
            target_path,
            source_hash,
            "",
            "blocked",
            "Il profilo destinazione è un link simbolico",
        )

    key = target_path.name.casefold()
    record = state.get(key)

    if not target_path.exists():
        if compare_json and record is not None:
            return StandardOrcaMirrorPlan(
                profile_name, source_path, target_path, source_hash, "", "blocked",
                "Preset OrcaSlicer gestito non trovato: nessuna nuova copia automatica")
        return StandardOrcaMirrorPlan(
            profile_name,
            source_path,
            target_path,
            source_hash,
            "",
            "create",
        )
    if not target_path.is_file():
        return StandardOrcaMirrorPlan(
            profile_name,
            source_path,
            target_path,
            source_hash,
            "",
            "blocked",
            "La destinazione esiste ma non è un file regolare",
        )

    try:
        target_bytes = target_path.read_bytes()
    except OSError as exc:
        raise StandardOrcaMirrorError(
            f"Impossibile leggere il profilo Orca Slicer standard: {exc}"
        ) from exc
    target_hash = _sha256(target_bytes)

    if target_hash == source_hash or (compare_json and record is None and _same_preset(target_bytes, source_bytes)):
        tracked = record and record.get("baseline") and record.get("target_baseline") and record["source_sha256"] == source_hash and record["target_sha256"] == target_hash
        action: MirrorAction = "unchanged" if tracked else "adopt"
        return StandardOrcaMirrorPlan(
            profile_name,
            source_path,
            target_path,
            source_hash,
            target_hash,
            action,
        )

    if record is None:
        return StandardOrcaMirrorPlan(
            profile_name,
            source_path,
            target_path,
            source_hash,
            target_hash,
            "blocked",
            "Esiste già un profilo Orca Slicer con lo stesso nome e non è gestito da U1FA",
        )

    def result(action, reason="", merged_json=None, can_import_pa=False, can_keep_local=False,
               keep=False, source_merged_json=None, inherited_parent_sha256=""):
        return StandardOrcaMirrorPlan(profile_name, source_path, target_path, source_hash,
                                      target_hash, action, reason, merged_json, can_import_pa, can_keep_local, keep,
                                      source_merged_json=source_merged_json,
                                      inherited_parent_sha256=inherited_parent_sha256)

    if record.get("profile_name") != profile_name:
        return result("blocked", "Identità del profilo mirror cambiata")
    source = json.loads(source_bytes)
    try:
        target = json.loads(target_bytes)
    except (UnicodeError, ValueError):
        return result("blocked", "Il profilo OrcaSlicer contiene JSON non valido")
    if (not isinstance(target, dict) or target.get("name") != profile_name
            or target.get("from") not in (None, "User")
            or target.get("filament_settings_id") not in (None, [profile_name])):
        return result("blocked", "Identità del profilo OrcaSlicer cambiata")
    if compare_json and (target.get("inherits") or record.get("inherited_parent_sha256")
                         or record.get("parent_chain_v1")):
        try:
            proof, prior_source, prior_target = _verified_inherited_pair(
                account_dir, record, source, raw_source, target, target_hash, profile_name
            )
            if import_pa or keep_local:
                return result("blocked", "PA e metadati restano locali per questo preset ereditato",
                              inherited_parent_sha256=proof)
            if prior_target is None:
                return result("adopt", "Profilo ereditato verificato: basi separate, nessun valore riscritto",
                              inherited_parent_sha256=proof)
            incoming, outgoing = _merge_inherited_standard(prior_source, prior_target, raw_source, target)
            if incoming == raw_source and outgoing == target:
                action = ("unchanged" if (record.get("parent_chain_v1") == proof and
                                          record["source_sha256"] == source_hash and
                                          record["target_sha256"] == target_hash) else "adopt")
                return result(action, "Verificata la variante Standard; High Flow e PA restano locali",
                              inherited_parent_sha256=proof)
            return result("update", "Aggiornamento della sola variante Standard",
                          _render_json(outgoing) if outgoing != target else None,
                          source_merged_json=_render_json(incoming) if incoming != raw_source else None,
                          inherited_parent_sha256=proof)
        except (ValueError, OSError) as exc:
            return result("blocked", f"Preset ereditato non sincronizzato: {exc}")
    if target.get("filament_id", source.get("filament_id")) != source.get("filament_id"):
        return result("blocked", "Identità del profilo OrcaSlicer cambiata")
    if compare_json and (target.get("compatible_printers") != source.get("compatible_printers")
                         or target.get("filament_type") != source.get("filament_type")):
        return result("blocked", "Compatibilità o materiale del profilo OrcaSlicer cambiati")
    if (not compare_json and not import_pa and record["target_sha256"] == target_hash
            and record["source_sha256"] == record["target_sha256"]
            and ("filament_printable" not in target or
                 target.get("filament_printable") == source.get("filament_printable"))
            and (source.get("filament_printable") != ["15"] or
                 "filament_printable" in target or complete_standard_u1_printable(dict(target)))):
        return result("update")

    if import_pa:
        if not _has_calibrated_pa(source):
            return result("blocked", "Nessun PA calibrato valido da importare")
        merged = dict(target)
        merged.update({key: source[key] for key in _PA_FIELDS})
    else:
        baseline = _last_source(record, source_path, source_bytes, target_bytes)
        if baseline is None:
            if source == target:
                return result("adopt", "I valori dei due profili coincidono")
            if keep_local:
                return result("adopt", "Impostazioni locali di OrcaSlicer conservate", keep=True)
            return result("blocked", "Storico del profilo 2.0.14 insufficiente per unire le modifiche",
                          can_import_pa=_has_calibrated_pa(source), can_keep_local=True)
        merged, conflict = _merge_profile(
            baseline, source, target, record.get("kept_pa"), protected=compare_json
        )
        if merged is None:
            return result("blocked", f"Impostazione modificata in entrambi gli slicer: {conflict}",
                          can_import_pa=_has_calibrated_pa(source))
    if not import_pa and compare_json and _shared_compatible(raw_source, target):
        source_merged, conflict = _merge_shared(baseline, raw_source, target, merged)
        if source_merged is None:
            return result("blocked", f"Impostazione modificata in entrambi gli slicer: {conflict}")
        if source_merged != raw_source:
            return result(
                "update",
                ("Aggiornamento in entrambi gli slicer" if merged != target else "OrcaSlicer → Snapmaker Orca"),
                _render_json(merged) if merged != target else None,
                source_merged_json=_render_json(source_merged),
            )
    if merged == target:
        action = "unchanged" if (record.get("target_baseline") and record["source_sha256"] == source_hash
                                 and record["target_sha256"] == target_hash) else "adopt"
        return result(action, "Impostazioni locali di OrcaSlicer conservate")
    if merged == source:
        return result("update")
    return result("update", "Mantiene le impostazioni locali di OrcaSlicer",
                  json.dumps(merged, ensure_ascii=False, indent=4) + "\n")


def verified_spooler_preset(source_dir: Path, target_dir: Path, name: str) -> tuple[str, str]:
    """Resolve the current managed user preset without writing or adopting it."""
    plan = plan_standard_orca_mirror(source_dir, target_dir, name)
    path = plan.target_path
    if plan.account_dir is None and plan.action == "blocked":
        folder = target_dir.expanduser().resolve()
        matches = _preset_matches(_preset_catalog(folder), plan.profile_name)
        users = {candidate for candidate in matches if _is_user_file(folder, candidate)}
        if plan.suggested_alias or len(users) > 1:
            raise AmbiguousSpoolerPreset("Ambiguous user preset")
    if (plan.account_dir is None or path.is_symlink() or not path.is_file()
            or not _is_user_file(plan.account_dir, path)):
        raise StandardOrcaMirrorError("No verified user preset")
    record = _load_state(plan.account_dir).get(path.name.casefold(), {})
    if record.get("profile_name") != plan.profile_name:
        raise StandardOrcaMirrorError("Preset is not tracked by the mirror")
    data = path.read_bytes()
    target = json.loads(data)
    original = json.loads(_portable_profile_bytes(plan.source_path, plan.original_name))
    matches = _preset_matches(_preset_catalog(plan.account_dir), plan.profile_name)
    if _competing_presets(plan.account_dir, matches, path):
        raise AmbiguousSpoolerPreset("Ambiguous user preset")
    if isinstance(target, dict) and target.get("inherits"):
        try:
            _verified_inherited_pair(plan.account_dir, record, original,
                                     json.loads(plan.source_path.read_bytes()), target,
                                     _sha256(data), plan.profile_name)
        except (ValueError, OSError) as exc:
            raise StandardOrcaMirrorError("Inherited preset identity not verified") from exc
        return plan.profile_name, _sha256(data)
    if (not isinstance(target, dict) or target.get("name") != plan.profile_name
            or target.get("from") != "User"
            or target.get("filament_settings_id") not in (None, [plan.profile_name])
            or target.get("filament_type") != original.get("filament_type")
            or target.get("compatible_printers") != original.get("compatible_printers")
            # A missing optional Orca ID does not break an otherwise verified
            # association. A conflicting explicit identifier still blocks it.
            or target.get("filament_id") not in (None, "", original.get("filament_id"))):
        raise StandardOrcaMirrorError("User preset identity changed")
    return plan.profile_name, _sha256(data)


def _backup_target(target_path: Path) -> Path:
    metadata = target_path.parent / ".u1fa"
    backups = metadata / "backups"
    if metadata.exists() and metadata.is_symlink():
        raise StandardOrcaMirrorError(
            "La cartella stato Orca contiene un link simbolico: operazione bloccata"
        )
    if backups.exists() and backups.is_symlink():
        raise StandardOrcaMirrorError(
            "La cartella backup Orca contiene un link simbolico: operazione bloccata"
        )
    backups.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    backup = backups / f"{target_path.name}.pre-u1fa-mirror-{stamp}.bak"
    counter = 0
    while backup.exists():
        counter += 1
        backup = backups / (
            f"{target_path.name}.pre-u1fa-mirror-{stamp}-{counter}.bak"
        )
    with backup.open("xb") as handle:
        handle.write(target_path.read_bytes())
        handle.flush()
        os.fsync(handle.fileno())
    return backup


def _atomic_write(target_path: Path, data: bytes, *, create: bool = False) -> None:
    mode = None if create or not target_path.exists() else stat.S_IMODE(target_path.stat().st_mode)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{target_path.name}.u1fa-",
        suffix=".tmp",
        dir=target_path.parent,
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            if mode is not None:
                os.chmod(temporary, mode)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if create:
            # Linking the fully written temp into place is atomic and exclusive.
            os.link(temporary, target_path)
        else:
            os.replace(temporary, target_path)
    finally:
        try:
            temporary.unlink()
        except OSError:
            pass


def _info_bytes() -> bytes:
    payload = (
        "sync_info = update\n"
        "user_id =\n"
        "setting_id =\n"
        "base_id =\n"
        f"updated_time = {int(time.time())}\n"
    )
    return payload.encode()


def apply_standard_orca_mirror(
    plan: StandardOrcaMirrorPlan,
) -> StandardOrcaMirrorPlan:
    with _APPLY_LOCK:
        return _apply_mirror(plan)


def _apply_mirror(plan: StandardOrcaMirrorPlan) -> StandardOrcaMirrorPlan:
    if plan.action == "blocked":
        raise StandardOrcaMirrorError(plan.reason or "Mirror Orca bloccato")

    account = plan.account_dir or plan.target_path.parent
    if plan.account_dir is not None:
        catalog = _preset_catalog(account)
        candidates = _preset_matches(catalog, plan.profile_name)
        owned = plan.target_path if plan.action != "create" else None
        if _competing_presets(account, candidates, owned):
            raise StandardOrcaMirrorError("Il catalogo dei preset è cambiato dopo l’anteprima")
        if plan.confirmed_alias:
            current = plan_standard_orca_mirror(plan.source_path.parent, account,
                                                plan.original_name, confirmed_alias=plan.confirmed_alias)
            if (current.action != "create" or current.target_path != plan.target_path
                    or current.original_sha256 != plan.original_sha256):
                raise StandardOrcaMirrorError("Il catalogo dei preset è cambiato dopo l’anteprima")
    original = plan.original_name or plan.profile_name
    source_path, target_path = plan.source_path, plan.target_path
    raw_source = _profile_snapshot(source_path)
    if raw_source is None or (plan.raw_source_sha256 and _sha256(raw_source) != plan.raw_source_sha256):
        raise StandardOrcaMirrorError("Il profilo Snapmaker Orca è cambiato dopo l’anteprima")
    source_bytes = _target_profile_bytes(_portable_profile_bytes(source_path, original, raw=raw_source),
                                        original, plan.profile_name)
    if _sha256(source_bytes) != plan.source_sha256:
        raise StandardOrcaMirrorError("Il profilo Snapmaker Orca è cambiato dopo l’anteprima")

    raw_target = _profile_snapshot(target_path)
    if (plan.action == "create" and raw_target is not None
            or plan.action != "create" and
            (raw_target is None or _sha256(raw_target) != plan.target_sha256)):
        raise StandardOrcaMirrorError("Il profilo Orca Slicer è cambiato dopo l’anteprima")

    mpath = _state_path(account)
    raw_state = _profile_snapshot(mpath)
    state = _load_state(account)
    key = target_path.name.casefold()
    previous = state.get(key)
    if plan.history_sha256 and _history_hash(previous) != plan.history_sha256:
        raise StandardOrcaMirrorError("Lo storico del profilo è cambiato dopo l’anteprima")
    if _profile_snapshot(mpath) != raw_state:
        raise StandardOrcaMirrorError("Lo storico mirror è cambiato durante la lettura")
    def require_inherited_parent():
        if plan.inherited_parent_sha256:
            try:
                legacy, chain = parent_proofs(account)
                if chain != plan.inherited_parent_sha256:
                    raise ValueError("la compatibilità effettiva è cambiata")
                return legacy
            except (ValueError, OSError) as exc:
                raise StandardOrcaMirrorError(f"Base sistema cambiata dopo l’anteprima: {exc}") from exc

    require_inherited_parent()
    if plan.action == "unchanged":
        return replace(plan, reason=plan.reason or "Mirror Orca Slicer verificato")

    final_source = plan.source_merged_json.encode() if plan.source_merged_json is not None else raw_source
    final_target = raw_target
    if plan.action == "create":
        final_target = source_bytes
    elif plan.action == "update":
        if plan.merged_json is not None:
            final_target = plan.merged_json.encode()
        elif plan.source_merged_json is None:
            final_target = source_bytes

    info_path = target_path.with_suffix(".info")
    raw_info = _profile_snapshot(info_path) if plan.action == "create" else None
    if plan.action == "create" and plan.account_dir is not None and raw_info is not None:
        raise StandardOrcaMirrorError("Metadati .info preesistenti. Creazione bloccata.")
    if plan.action == "create":
        target_path.parent.mkdir(exist_ok=True)

    mutations = [(path, before, after) for path, before, after in (
        (source_path, raw_source, final_source), (target_path, raw_target, final_target)
    ) if before != after]
    written = []
    try:
        # Keep independent originals on both sides. Recheck all involved files
        # after backups and immediately before each replacement.
        for path, before, _ in mutations:
            if before is not None:
                if _profile_snapshot(path) != before:
                    raise StandardOrcaMirrorError(f"Preset cambiato dopo l’anteprima: {path.name}")
                _backup_target(path)
        require_inherited_parent()
        expected = {source_path: raw_source, target_path: raw_target, mpath: raw_state}
        for path, before, after in mutations:
            _require_current(expected)
            if before is None:
                _atomic_write(path, after, create=True)
            else:
                _atomic_write(path, after)
            written.append((path, before, after))
            expected[path] = after
        if plan.action == "create" and raw_info is None:
            info_data = _info_bytes()
            _atomic_write(info_path, info_data, create=True)
            written.append((info_path, None, info_data))
            expected[info_path] = info_data

        _require_current(expected)
        normalized = _target_profile_bytes(_portable_profile_bytes(source_path, original, raw=final_source),
                                           original, plan.profile_name)
        kept_pa = (previous or {}).get("kept_pa")
        target_data = json.loads(final_target)
        if plan.keep_local:
            kept_pa = _pa_settings(target_data)
        if kept_pa is not None and (kept_pa == _pa_settings(json.loads(normalized))
                                    or kept_pa != _pa_settings(target_data)):
            kept_pa = None
        current_source_hash, final_hash = _sha256(normalized), _sha256(final_target)
        state[key] = {
            "kept_pa": kept_pa,
            "original_name": original,
            "profile_name": plan.profile_name,
            "source_sha256": current_source_hash,
            "target_sha256": final_hash,
            "baseline": normalized.decode("utf-8"),
            "target_baseline": final_target.decode("utf-8"),
            "inherited_parent_sha256": require_inherited_parent() or "",
            "parent_chain_v1": plan.inherited_parent_sha256,
        }
        _require_current(expected)
        _write_state(account, state)
    except Exception as exc:
        failed = []
        for path, before, after in reversed(written):
            try:
                if _profile_snapshot(path) != after:
                    failed.append(path.name)
                elif before is None:
                    path.unlink()
                else:
                    _atomic_write(path, before)
            except (OSError, StandardOrcaMirrorError):
                failed.append(path.name)
        if failed:
            raise StandardOrcaMirrorError(
                "Mirror interrotto. Ripristino incompleto; verificare i backup: " + ", ".join(failed)
            ) from exc
        if isinstance(exc, StandardOrcaMirrorError):
            raise
        raise StandardOrcaMirrorError(f"Scrittura mirror annullata: {exc}") from exc

    return replace(plan, source_sha256=current_source_hash, target_sha256=final_hash,
                   action="unchanged", reason="Mirror Orca Slicer verificato",
                   source_merged_json=None, merged_json=None)


def _profile_snapshot(path: Path) -> bytes | None:
    if path.is_symlink() or path.parent.is_symlink():
        raise StandardOrcaMirrorError(f"File o cartella simbolica: {path.name}")
    if not path.exists():
        return None
    if not path.is_file():
        raise StandardOrcaMirrorError(f"File non regolare: {path.name}")
    try:
        return path.read_bytes()
    except OSError as exc:
        raise StandardOrcaMirrorError(f"File non leggibile: {path.name}: {exc}") from exc


def _require_current(expected: dict[Path, bytes | None]) -> None:
    for path, before in expected.items():
        if _profile_snapshot(path) != before:
            raise StandardOrcaMirrorError(f"File modificato durante la sincronizzazione: {path.name}")
