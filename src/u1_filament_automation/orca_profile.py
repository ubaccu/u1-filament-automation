from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


from .orca_profile_discovery import PLA_SILK_BASE_NAMES, U1_PRESET_ALIASES


class ProfileMaterializationError(RuntimeError):
    """Raised when an Orca system preset cannot be flattened safely."""


def _read_profile(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ProfileMaterializationError(
            f"profilo Orca non leggibile: {path.name}"
        ) from exc
    if not isinstance(payload, dict):
        raise ProfileMaterializationError(
            f"profilo Orca non valido: {path.name}"
        )
    return payload


def flatten_filament_profile(
    base_file: Path,
    *,
    _seen: set[Path] | None = None,
    parent_dirs: tuple[Path, ...] = (),
) -> dict[str, Any]:
    """Resolve an Orca filament preset inheritance chain into one payload.

    Snapmaker's current U1 sender only considers manufacturer-specific presets
    whose preset base is the preset itself.  U1FA therefore has to materialize
    the effective Snapmaker settings before removing ``inherits``; simply
    deleting ``inherits`` from the lightweight child would lose base settings.
    """
    resolved = base_file.resolve()
    seen = set() if _seen is None else set(_seen)
    if resolved in seen:
        raise ProfileMaterializationError(
            f"ciclo di ereditarietà Orca: {base_file.name}"
        )
    seen.add(resolved)

    payload = _read_profile(base_file)
    parent_name = payload.get("inherits")
    if isinstance(parent_name, str) and parent_name.strip():
        if "/" in parent_name or chr(92) in parent_name or parent_name in {".", ".."}:
            raise ProfileMaterializationError(f"nome base Orca non valido: {parent_name}")
        parent_file = None
        for folder in dict.fromkeys((base_file.parent, *parent_dirs)):
            candidate = folder / f"{parent_name}.json"
            if candidate.is_file() and not candidate.is_symlink():
                parent_file = candidate
                break
        if parent_file is None and parent_name in U1_PRESET_ALIASES:
            for folder in dict.fromkeys((*parent_dirs, base_file.parent)):
                candidate = folder / f"{U1_PRESET_ALIASES[parent_name]}.json"
                if candidate.is_file() and not candidate.is_symlink():
                    parent_file = candidate
                    break
        if parent_file is None:
            raise ProfileMaterializationError(f"profilo padre Orca non trovato: {parent_name}")
        merged = flatten_filament_profile(parent_file, _seen=seen, parent_dirs=parent_dirs)
        merged.update(payload)
    else:
        merged = dict(payload)

    # A materialized profile must be its own preset base for Snapmaker's
    # vendor/type/colour matcher to consider it.
    merged.pop("inherits", None)
    return merged


def is_u1_silk_payload(payload: dict[str, Any]) -> bool:
    """Verify effective compatibility without rewriting a system preset's scope."""
    printers = payload.get("compatible_printers")
    return (
        payload.get("filament_type") == ["PLA"]
        and not payload.get("compatible_printers_condition")
        and isinstance(printers, list)
        and bool(printers)
        and all(isinstance(name, str) and name.split(" - ", 1)[0] ==
                "Snapmaker U1 (0.4 nozzle)" for name in printers)
    )


def resolve_u1_silk_profile(system_dir: Path) -> Path:
    """Prefer nozzle-specific Silk, then verified aliases from older bundles."""
    for name in PLA_SILK_BASE_NAMES:
        path = system_dir / f"{name}.json"
        if path.is_symlink() or not path.is_file():
            continue
        try:
            payload = flatten_filament_profile(path)
        except ProfileMaterializationError:
            continue
        if is_u1_silk_payload(payload):
            return path
    raise ProfileMaterializationError(
        "Nessuna base PLA Silk verificata per Snapmaker U1 (ugello 0,4 mm); "
        "non uso un profilo per altre stampanti. / "
        "No verified PLA Silk base for Snapmaker U1 (0.4 mm nozzle); "
        "a profile for other printers will not be used."
    )


def filament_identity_name(profile_name: str) -> str:
    """Return the user filament name in the same form Orca hashes for IDs."""
    if "@" not in profile_name:
        return profile_name.strip()
    return profile_name.split("@", 1)[0].rstrip()


def user_filament_id(profile_name: str) -> str:
    """Mirror Orca's deterministic user-filament ID convention.

    Orca generates user filament IDs as ``P`` + the first seven hex chars of
    the MD5 of the filament identity string.  Matching this convention keeps
    U1FA-created presets stable across re-creation and compatible with Orca's
    filament grouping/matching logic.
    """
    identity = filament_identity_name(profile_name)
    digest = hashlib.md5(identity.encode("utf-8")).hexdigest()
    return "P" + digest[:7]



def complete_u1_variant(payload):
    """Orca loads detached presets by their explicit extruder variant layout."""
    printers = payload.get("compatible_printers")
    if (payload.get("inherits") or "filament_extruder_variant" in payload
            or not isinstance(printers, list) or not printers
            or not all(isinstance(name, str) and name.split(" - ", 1)[0] ==
                       "Snapmaker U1 (0.4 nozzle)" for name in printers)
            or payload.get("compatible_printers_condition")
            or payload.get("filament_type") not in (["PLA"], ["PETG"], ["ASA"], ["ABS"], ["TPU"])
            or any(len(payload[key]) != 1 for key in ("filament_printable",
                   "filament_extruder_compatibility", "filament_self_index")
                   if isinstance(payload.get(key), list))):
        return False
    payload["filament_extruder_variant"] = ["Direct Drive Standard"]
    return True


def complete_standard_u1_printable(payload: dict[str, Any]) -> bool:
    """Declare four stock U1 Standard heads on a detached, unrestricted preset."""
    printers = payload.get("compatible_printers")
    if (
        "filament_printable" in payload
        or payload.get("inherits")
        or payload.get("type") not in (None, "filament")
        or not isinstance(printers, list)
        or not printers
        or any(not isinstance(name, str) or name.split(" - ", 1)[0] !=
               "Snapmaker U1 (0.4 nozzle)" for name in printers)
        or payload.get("compatible_printers_condition") not in (None, "")
        or payload.get("filament_type") not in (["PLA"], ["PETG"], ["ASA"], ["ABS"])
        or payload.get("filament_is_support") not in (None, ["0"], [0], [False])
        or payload.get("filament_extruder_compatibility") not in (None, ["0"], [0])
        or payload.get("filament_extruder_variant") != ["Direct Drive Standard"]
        or payload.get("filament_self_index") not in (None, ["1"], [1])
    ):
        return False
    payload["filament_printable"] = ["15"]
    return True


def build_detached_profile_payload(
    base_file: Path,
    profile_name: str,
    vendor: str,
    colors: tuple[str, ...] | str,
    version: str,
) -> dict[str, Any]:
    if isinstance(colors, str):
        normalized_colors = (colors,) if colors else ()
    else:
        normalized_colors = tuple(colors)
    profile_colors = [
        f"#{color}" if color else "#FFFFFF"
        for color in (normalized_colors or ("",))
    ]

    # Keep the exact filament_type from the official Snapmaker Orca base profile.
    # Fast/special families select a different base profile in sync.choose_base(),
    # but they must not invent a sender-facing type such as PLA RAPID or
    # PETG HIGH SPEED.  The official U1 profiles use PLA/PETG for those families
    # (while CF profiles already carry PLA-CF/PETG-CF themselves).
    payload = flatten_filament_profile(base_file)

    # Never copy system/cloud identity into a user preset.  The actual
    # material settings and compatibility constraints remain in the flattened
    # payload; identity is then replaced with U1FA/Spoolman data.
    payload.pop("setting_id", None)
    payload.pop("instantiation", None)

    payload.update(
        {
            "type": "filament",
            "name": profile_name,
            "from": "User",
            "filament_id": user_filament_id(profile_name),
            "filament_settings_id": [profile_name],
            "filament_vendor": [vendor],
            "default_filament_colour": profile_colors,
            "filament_colour": profile_colors,
            "is_custom_defined": "0",
            "version": version,
        }
    )
    payload.pop("inherits", None)
    complete_u1_variant(payload)
    return payload
