from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import time
import threading
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Literal

from .pa_profile import PAProfileError, find_profile_path
from .sync import safe_filename, default_system_dir
from .orca_profile import ProfileMaterializationError, flatten_filament_profile, complete_u1_variant, complete_standard_u1_printable
from .profile_equivalence import profile_names_equivalent


class StandardOrcaMirrorError(RuntimeError):
    pass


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

    def to_dict(self) -> dict:

        payload = asdict(self)
        payload.pop("merged_json")
        payload.pop("account_dir")
        payload.pop("confirmed_alias")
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
    if not state_path.exists():
        return {}
    if state_path.is_symlink():
        raise StandardOrcaMirrorError(
            "La cartella stato Orca contiene un link simbolico: operazione bloccata"
        )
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
        "schema": 1,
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


def _portable_profile_bytes(path: Path, profile_name: str) -> bytes:
    if path.is_symlink():
        raise StandardOrcaMirrorError(
            f"Il profilo sorgente {path.name} è un link simbolico"
        )
    try:
        data = path.read_bytes()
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


def _merge_profile(baseline, source, target, kept_pa=None):
    merged = dict(target)
    # Treat a calibration as a unit: mixing two different models and fallback
    # values would produce a calibration neither slicer actually contained.
    keys = set(baseline) | set(source) | set(target)
    groups = [(key,) for key in sorted(keys.difference(_PA_FIELDS))] + [_PA_FIELDS]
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
    except PAProfileError as exc:
        raise StandardOrcaMirrorError(str(exc)) from exc
    # Spoolman vendor capitalization may differ from the name stored by Orca.
    try:
        payload = json.loads(source_path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise StandardOrcaMirrorError(f"{source_path.name}: {exc}") from exc
    internal = payload.get("name") if isinstance(payload, dict) else None
    if isinstance(internal, str) and profile_names_equivalent(profile_name, internal):
        profile_name = internal
    original = profile_name
    source_bytes = _portable_profile_bytes(source_path, original)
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
                     import_pa=import_pa, keep_local=keep_local, compare_json=scoped),
        original_name=original, account_dir=target_dir if scoped else None,
        original_sha256=original_sha256 if confirmed_alias else "",
        confirmed_alias=confirmed_alias)


def _plan_target(source_path, target_path, profile_name, source_bytes, state, *, import_pa, keep_local, compare_json):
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
        tracked = record and record.get("baseline") and record["source_sha256"] == source_hash and record["target_sha256"] == target_hash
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

    def result(action, reason="", merged_json=None, can_import_pa=False, can_keep_local=False, keep=False):
        return StandardOrcaMirrorPlan(profile_name, source_path, target_path, source_hash,
                                      target_hash, action, reason, merged_json, can_import_pa, can_keep_local, keep)

    if record.get("profile_name") != profile_name:
        return result("blocked", "Identità del profilo mirror cambiata")
    source = json.loads(source_bytes)
    try:
        target = json.loads(target_bytes)
    except (UnicodeError, ValueError):
        return result("blocked", "Il profilo OrcaSlicer contiene JSON non valido")
    if (not isinstance(target, dict) or target.get("name") != profile_name
            or target.get("from") not in (None, "User")
            or target.get("filament_settings_id") not in (None, [profile_name])
            or target.get("filament_id", source.get("filament_id")) != source.get("filament_id")):
        return result("blocked", "Identità del profilo OrcaSlicer cambiata")
    if (not import_pa and record["target_sha256"] == target_hash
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
        merged, conflict = _merge_profile(baseline, source, target, record.get("kept_pa"))
        if merged is None:
            return result("blocked", f"Impostazione modificata in entrambi gli slicer: {conflict}",
                          can_import_pa=_has_calibrated_pa(source))
    if merged == target:
        action = "unchanged" if (record["source_sha256"] == source_hash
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
    if (plan.account_dir is None or path.is_symlink() or not path.is_file()
            or not _is_user_file(plan.account_dir, path)):
        raise StandardOrcaMirrorError("No verified user preset")
    record = _load_state(plan.account_dir).get(path.name.casefold(), {})
    if record.get("profile_name") != plan.profile_name:
        raise StandardOrcaMirrorError("Preset is not tracked by the mirror")
    data = path.read_bytes()
    target = json.loads(data)
    original = json.loads(_portable_profile_bytes(plan.source_path, plan.original_name))
    if (not isinstance(target, dict) or target.get("name") != plan.profile_name
            or target.get("from") != "User"
            or target.get("filament_settings_id") not in (None, [plan.profile_name])
            or target.get("filament_type") != original.get("filament_type")
            or target.get("compatible_printers") != original.get("compatible_printers")
            or target.get("filament_id") not in (None, original.get("filament_id"))
            or _competing_presets(plan.account_dir,
                                  _preset_matches(_preset_catalog(plan.account_dir), plan.profile_name), path)):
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


def _atomic_write(target_path: Path, data: bytes) -> None:
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{target_path.name}.u1fa-",
        suffix=".tmp",
        dir=target_path.parent,
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target_path)
    except Exception:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise


def _ensure_info_file(target_path: Path) -> None:
    info_path = target_path.with_suffix(".info")
    if info_path.exists():
        return
    payload = (
        "sync_info = update\n"
        "user_id =\n"
        "setting_id =\n"
        "base_id =\n"
        f"updated_time = {int(time.time())}\n"
    )
    try:
        with info_path.open("x", encoding="utf-8") as handle:
            handle.write(payload)
    except FileExistsError:
        pass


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
    source_bytes = _target_profile_bytes(_portable_profile_bytes(plan.source_path, original),
                                        original, plan.profile_name)
    current_source_hash = _sha256(source_bytes)
    if current_source_hash != plan.source_sha256:
        raise StandardOrcaMirrorError(
            "Il profilo Snapmaker Orca è cambiato dopo l'anteprima"
        )

    target_dir = plan.target_path.parent
    state = _load_state(account)
    key = plan.target_path.name.casefold()

    if plan.action == "create":
        info_path = plan.target_path.with_suffix(".info")
        if plan.account_dir is not None and (info_path.is_symlink() or info_path.exists()):
            raise StandardOrcaMirrorError("Metadati .info preesistenti. Creazione bloccata.")
        target_dir.mkdir(exist_ok=True)
        try:
            with plan.target_path.open("xb") as handle:
                handle.write(source_bytes)
                handle.flush()
                os.fsync(handle.fileno())
        except FileExistsError as exc:
            raise StandardOrcaMirrorError(
                "Il profilo destinazione è comparso dopo l'anteprima"
            ) from exc
        _ensure_info_file(plan.target_path)
    elif plan.action == "update":
        if not plan.target_path.is_file() or plan.target_path.is_symlink():
            raise StandardOrcaMirrorError(
                "Il profilo destinazione è cambiato dopo l'anteprima"
            )
        current_target_hash = _sha256(plan.target_path.read_bytes())
        if current_target_hash != plan.target_sha256:
            raise StandardOrcaMirrorError(
                "Il profilo Orca Slicer è cambiato dopo l'anteprima"
            )
        _backup_target(plan.target_path)
        _atomic_write(plan.target_path, plan.merged_json.encode() if plan.merged_json is not None else source_bytes)
    elif plan.action in {"adopt", "unchanged"}:
        if not plan.target_path.is_file() or plan.target_path.is_symlink():
            raise StandardOrcaMirrorError(
                "Il profilo destinazione è cambiato dopo l'anteprima"
            )
        current_target_hash = _sha256(plan.target_path.read_bytes())
        if current_target_hash != plan.target_sha256:
            raise StandardOrcaMirrorError(
                "Il profilo Orca Slicer è cambiato dopo l'anteprima"
            )

    final_hash = _sha256(plan.target_path.read_bytes())
    kept_pa = (state.get(key) or {}).get("kept_pa")
    if plan.keep_local:
        kept_pa = _pa_settings(json.loads(plan.target_path.read_bytes()))
    if kept_pa is not None and (kept_pa == _pa_settings(json.loads(source_bytes))
                                or kept_pa != _pa_settings(json.loads(plan.target_path.read_bytes()))):
        kept_pa = None
    state[key] = {
        "kept_pa": kept_pa,
        "original_name": plan.original_name or plan.profile_name,
        "profile_name": plan.profile_name,
        "source_sha256": current_source_hash,
        "target_sha256": final_hash,
        "baseline": source_bytes.decode("utf-8"),
    }
    _write_state(account, state)

    return replace(plan, source_sha256=current_source_hash, target_sha256=final_hash,
                   action="unchanged", reason="Mirror Orca Slicer verificato")
