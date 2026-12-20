"""Plan explicit repairs of existing Spoolman preset links without writing presets."""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from .pa_profile import profile_candidates
from .spoolman import PRESET_LINK_FIELD
from .standard_orca import StandardOrcaMirrorError, verified_spooler_preset
from .sync import _filament_for_spool


@dataclass(frozen=True)
class LinkRepair:
    filament_id: int
    current_raw: str
    current: str
    proposed: str
    preset_sha256: str


def plan_repairs(inventory, source_dir: Path, target_dir: Path) -> dict[int, LinkRepair]:
    spools = {spool["id"]: spool for spool in inventory.spools if "id" in spool}
    filaments = {item["id"]: item for item in inventory.filaments if "id" in item}
    proposed = {}
    seen = set()
    ambiguous = set()
    for candidate in profile_candidates(inventory):
        ids = {_filament_for_spool(spools[sid], inventory).get("id") for sid in candidate.spool_ids}
        if len(ids) != 1:
            ambiguous.update(ids)
            continue
        filament_id = next(iter(ids))
        if type(filament_id) is not int or filament_id <= 0 or filament_id not in filaments:
            continue
        if filament_id in seen:
            ambiguous.add(filament_id)
        seen.add(filament_id)
        raw = (filaments[filament_id].get("extra") or {}).get(PRESET_LINK_FIELD)
        if not isinstance(raw, str) or not raw.strip():
            continue
        try:
            current = json.loads(raw)
        except ValueError:
            current = raw
        if not isinstance(current, str) or not current.strip():
            continue
        try:
            name, digest = verified_spooler_preset(source_dir, target_dir, candidate.profile_name)
        except (StandardOrcaMirrorError, ValueError, OSError):
            continue
        if current != name:
            proposed[filament_id] = LinkRepair(filament_id, raw, current, name, digest)
    return {key: value for key, value in proposed.items() if key not in ambiguous}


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
