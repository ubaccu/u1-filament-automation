"""Plan explicit repairs of existing Spoolman preset links without writing presets."""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from .pa_profile import profile_candidates
from .spoolman import PRESET_LINK_FIELD
from .standard_orca import AmbiguousSpoolerPreset, StandardOrcaMirrorError, verified_spooler_preset
from .sync import _filament_for_spool, _vendor_for_filament, clean, make_profile_name


@dataclass(frozen=True)
class LinkRepair:
    filament_id: int
    current_raw: str
    current: str
    proposed: str
    preset_sha256: str


LinkStatus = Literal["correct", "incorrect", "unverifiable", "ambiguous"]


@dataclass(frozen=True)
class LinkCheck:
    filament_id: int
    name: str
    status: LinkStatus
    current: str = ""
    proposed: str = ""
    reason: str = ""
    repair: LinkRepair | None = None


def _profile_name(filament, inventory) -> str:
    vendor = _vendor_for_filament(filament, inventory)
    material = clean(filament.get("material"))
    name = clean(filament.get("name"))
    return make_profile_name(vendor, material, name) if vendor and material and name else ""


def _preset_link(filament) -> tuple[str, str]:
    extra = filament.get("extra")
    raw = extra.get(PRESET_LINK_FIELD) if isinstance(extra, dict) else None
    if isinstance(raw, str) and raw.strip():
        try:
            current = json.loads(raw)
        except ValueError:
            current = raw
        if isinstance(current, str) and current.strip():
            return raw, current
    return "", ""


def audit_links(inventory, source_dir: Path, target_dir: Path) -> tuple[LinkCheck, ...]:
    """Check all valid Spoolman IDs, including filaments without an active spool."""
    filaments = {}
    ambiguous = set()
    for item in inventory.filaments:
        key = item.get("id")
        if type(key) is int and key > 0:
            if key in filaments:
                ambiguous.add(key)
            filaments[key] = item

    # Compare canonical inventory metadata with any nested spool observations.
    # An old name in a spool must not authorize a repair to a different preset.
    names = {key: {} for key in filaments}
    for key, item in filaments.items():
        name = _profile_name(item, inventory)
        if name:
            names[key][name.casefold()] = name

    spool_ids = {}
    for spool in inventory.spools:
        key = _filament_for_spool(spool, inventory).get("id")
        direct = spool.get("filament_id")
        if type(key) is int and type(direct) is int and key != direct:
            ambiguous.update((key, direct))
        sid = spool.get("id")
        if sid is not None:
            spool_ids.setdefault(sid, set()).add(key)
    for ids in spool_ids.values():
        if len(ids) > 1:
            ambiguous.update(ids)

    for candidate in profile_candidates(inventory):
        name = candidate.profile_name
        for sid in candidate.spool_ids:
            for key in spool_ids.get(sid, ()):
                if key in names:
                    names[key].setdefault(name.casefold(), name)

    owners = {}
    for key, candidates in names.items():
        for name in candidates:
            owners.setdefault(name, set()).add(key)
    for ids in owners.values():
        if len(ids) > 1:
            ambiguous.update(ids)

    resolved = {}
    preset_owners = {}
    for key, candidates in names.items():
        if len(candidates) > 1:
            ambiguous.add(key)
        if key in ambiguous or not candidates:
            continue
        name = next(iter(candidates.values()))
        try:
            preset, digest = verified_spooler_preset(source_dir, target_dir, name)
        except AmbiguousSpoolerPreset:
            ambiguous.add(key)
        except (StandardOrcaMirrorError, ValueError, OSError):
            continue
        else:
            resolved[key] = (preset, digest)
            preset_owners.setdefault(preset.casefold(), set()).add(key)
    for ids in preset_owners.values():
        if len(ids) > 1:
            ambiguous.update(ids)

    checks = []
    for key, item in sorted(filaments.items()):
        name = next(iter(names[key].values()), clean(item.get("name")))
        raw, current = _preset_link(item)
        if key in ambiguous:
            check = LinkCheck(key, name, "ambiguous", current, reason="ambiguous_identity")
        elif key not in resolved:
            reason = "unverified_preset" if names[key] else "incomplete_identity"
            check = LinkCheck(key, name, "unverifiable", current, reason=reason)
        else:
            proposed, digest = resolved[key]
            if not current:
                check = LinkCheck(key, name, "unverifiable", proposed=proposed, reason="missing_link")
            elif current == proposed:
                check = LinkCheck(key, name, "correct", current, proposed)
            else:
                repair = LinkRepair(key, raw, current, proposed, digest)
                check = LinkCheck(key, name, "incorrect", current, proposed, repair=repair)
        checks.append(check)
    return tuple(checks)


def plan_repairs(inventory, source_dir: Path, target_dir: Path) -> dict[int, LinkRepair]:
    return {entry.filament_id: entry.repair
            for entry in audit_links(inventory, source_dir, target_dir) if entry.repair is not None}


def backup_repairs(directory: Path, server: str, repairs: list[LinkRepair]) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory,
                                     prefix="spooler-links-", suffix=".json", delete=False) as handle:
        json.dump({"server": server, "field": PRESET_LINK_FIELD,
                   "repairs": [asdict(item) for item in repairs]}, handle,
                  ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
        return Path(handle.name)
