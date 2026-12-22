"""Read-only Orca inventory and explicitly confirmed Standard-head repairs."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from hashlib import sha256
import json
from pathlib import Path
import uuid
import struct

from .orca_cache import _orc_cache_profiles, standard_u1_pla_parent
from .orca_profile import complete_standard_u1_printable
from .standard_orca import _APPLY_LOCK, _atomic_write

KEY = "filament_printable"
STANDARD = "Direct Drive Standard"
HIGH_FLOW = "Direct Drive High Flow"
U1 = "Snapmaker U1 (0.4 nozzle)"


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("duplicate key")
    return result


def _parse(data):
    obj = json.loads(data, object_pairs_hook=_unique)
    if not isinstance(obj, dict):
        raise ValueError("invalid preset")
    return obj


def _read(path):
    if (path.is_symlink() or not path.is_file() or path.stat().st_size > 2**20
            or path.resolve() != path.absolute()):
        raise ValueError("unsafe path")
    return path.read_bytes()


def masks(profile):
    variants = profile.get("filament_extruder_variant")
    count = len(variants) if isinstance(variants, list) and variants else 1
    if KEY not in profile:
        return (None,) * count
    values = profile[KEY]
    if not isinstance(values, list) or len(values) != count:
        return (-1,) * count
    return tuple(int(x) if type(x) in (str, int) and str(x) in
                 {str(i) for i in range(16)} else -1 for x in values)


@dataclass(frozen=True)
class Entry:
    path: Path
    raw: bytes
    # Cache NaNs compare unequal across reads. The proof covers all layers.
    effective: dict = field(compare=False)
    status: str
    proof: str

    @property
    def eligible(self):
        return self.status in ("legacy", "review", "missing")

    @property
    def name(self):
        return str(self.effective.get("name") or self.path.stem)


def _identity(p):
    return p.get("name") if isinstance(p.get("name"), str) else ""


def _system(root, wanted):
    # Load only the requested inheritance chains, including the Orca 2.5 cache.
    found = defaultdict(list)
    if not wanted or root.is_symlink():
        return found
    caches = []
    for vendor in ("Snapmaker", "OrcaFilamentLibrary"):
        cache = root / (vendor + ".opc")
        folder = root / vendor / "filament"
        if cache.exists() or cache.is_symlink():
            if folder.parent.exists():
                return {}
            caches.append((cache, vendor))
            continue
        for path in folder.rglob("*.json"):
            try:
                obj = _parse(_read(path))
            except (OSError, ValueError):
                continue
            if (obj.get("from") == "system" and obj.get("type") == "filament"
                    and _identity(obj) == path.stem):
                found[path.stem].append(obj)
    seen = set()
    for _ in range(32):
        pending = wanted - seen
        if not pending:
            break
        seen.update(pending)
        for cache, vendor in caches:
            try:
                for key, obj in _orc_cache_profiles(cache, vendor, pending).items():
                    found[key].append(obj)
            except (OSError, ValueError, OverflowError, struct.error):
                return {}
        wanted = {p["inherits"] for key in pending for p in found.get(key, [])
                  if isinstance(p.get("inherits"), str) and p["inherits"]}
    return found


def _classify(profile, chain):
    printers = profile.get("compatible_printers")
    if not isinstance(printers, list) or not any(
            isinstance(p, str) and p.split(" - ", 1)[0] == U1 for p in printers):
        return "other"
    values = masks(profile)
    if -1 in values:
        return "invalid"
    layout = profile.get("filament_extruder_variant")
    if layout in ([STANDARD, HIGH_FLOW], [HIGH_FLOW, STANDARD]):
        if KEY not in profile:
            return "default"
        if chain[0].get("filament_extruder_variant") != layout or KEY not in chain[0]:
            return "inherited"
        index = layout.index(STANDARD)
        # Keep the original paired vector. Only project Standard for validation.
        projected = []
        for layer in chain:
            part = dict(layer)
            if KEY in layer:
                if layer.get("filament_extruder_variant") != layout:
                    return "restricted"
                vector = masks(dict(layer, filament_extruder_variant=layout))
                if -1 in vector or (layer is not chain[0] and vector[index] != 15):
                    return "restricted"
                part[KEY] = [str(vector[index])]
            if "filament_extruder_variant" in part:
                variants = part["filament_extruder_variant"]
                if not isinstance(variants, list) or variants.count(STANDARD) != 1:
                    return "restricted"
                for key in ("filament_extruder_compatibility", "filament_self_index"):
                    val = part.get(key)
                    if isinstance(val, list) and len(val) == len(variants):
                        part[key] = [val[variants.index(STANDARD)]]
                part["filament_extruder_variant"] = [STANDARD]
            projected.append(part)
        single = {}
        for layer in reversed(projected):
            single.update(layer)
        return _classify(single, projected)
    if layout != [STANDARD]:
        return "variant"
    # A child must never bypass a restriction established by a parent.
    for p in chain:
        if (p.get("compatible_printers_condition") not in (None, "") or p.get("includes")
                or p.get("type") not in (None, "filament")
                or p.get("from") not in (None, "User", "system")
                or p.get("filament_is_support") not in (None, ["0"], [0])
                or p.get("filament_self_index") not in (None, ["1"], [1])
                or p.get("filament_extruder_compatibility") not in (None, ["0"], [0])
                or p.get("filament_extruder_variant", [STANDARD]) != [STANDARD]
                or p.get("filament_type", profile.get("filament_type")) != profile.get("filament_type")
                or (p.get("compatible_printers") and p["compatible_printers"] != printers)):
            return "restricted"
    if any(KEY in p and masks(p) != (15,) for p in chain[1:]):
        return "restricted"
    if values[0] == 15:
        return "complete"
    probe = dict(profile, inherits="")
    probe.pop(KEY, None)
    if not complete_standard_u1_printable(probe) or values[0] == 0:
        return "restricted"
    if values[0] not in (None, 3, 7, 11, 13, 14):
        return "restricted"
    if values[0] is None:
        return "missing"
    return "legacy" if values[0] == 3 else "review"


def audit(folder: Path) -> list[Entry]:
    if (folder.name != "filament" or folder.parent.parent.name != "user"
            or folder.resolve() != folder.absolute() or not folder.is_dir()):
        raise ValueError("invalid account")
    records, index = [], defaultdict(list)
    parents = set()
    for path in sorted(folder.rglob("*.json")):
        if any(s.startswith(".") or s == "_local" for s in path.relative_to(folder).parts):
            continue
        try:
            raw = _read(path)
            obj = _parse(raw)
        except (OSError, ValueError, RecursionError):
            records.append((path, b"", {}))
            continue
        records.append((path, raw, obj))
        if _identity(obj):
            index[obj["name"]].append(obj)
        if isinstance(obj.get("inherits"), str) and obj["inherits"]:
            parents.add(obj["inherits"])
    stock = "Generic PLA @U1 0.4 nozzle"
    layers = []
    if stock in parents:
        try:
            standard_u1_pla_parent(folder, layers=layers)
        except (ValueError, OSError, OverflowError, struct.error):
            pass
    # An inherited mirror needs its original target bytes until first adoption.
    pending = set()
    history = folder / ".u1fa/standard-orca-mirror.json"
    if history.exists() or history.is_symlink():
        try:
            from .standard_orca import _load_state, StandardOrcaMirrorError
            pending = {key for key, record in _load_state(folder).items()
                       if not record.get("inherited_parent_sha256")}
        except (OSError, ValueError, StandardOrcaMirrorError):
            pending = {path.name.casefold() for path, _, _ in records}
    system = _system(folder.parents[2] / "system", parents - {stock})
    for name, entries in system.items():
        index[name].extend(entries)
    rows = []
    for path, raw, obj in records:
        name = _identity(obj)
        chain, seen = [obj], {name}
        status = ""
        if (not name.strip() or obj.get("from") != "User" or len(index[name]) != 1
                or obj.get("filament_settings_id") not in (None, [name])):
            status = "identity"
        while not status:
            base = chain[-1].get("inherits", "")
            if base == "":
                break
            if base == stock and layers:
                chain.extend(layers)
                break
            if (base == stock or not isinstance(base, str) or base in seen or len(chain) >= 32
                    or len(index[base]) != 1 or index[base][0].get("includes")):
                status = "unknown"
                break
            seen.add(base)
            chain.append(index[base][0])
        effective = {}
        for layer in reversed(chain):
            effective.update(layer)
        if not status:
            status = _classify(effective, chain)
            if obj.get("inherits") and path.name.casefold() in pending and status in ("legacy", "review", "missing"):
                status = "pending"
            if name in parents and status in ("legacy", "review", "missing"):
                status = "parent"
        proof = sha256(json.dumps(chain, sort_keys=True).encode()).hexdigest()
        rows.append(Entry(path, raw, effective, status, proof))
    return rows


def _fixed(data):
    obj = _parse(data)
    layout = obj.get("filament_extruder_variant")
    if layout in ([STANDARD, HIGH_FLOW], [HIGH_FLOW, STANDARD]):
        if KEY not in obj or -1 in masks(obj):
            raise ValueError("ambiguous variant mask")
        obj[KEY][layout.index(STANDARD)] = "15"
    else:
        obj[KEY] = ["15"]
    return (json.dumps(obj, ensure_ascii=False, indent=4, allow_nan=False) + "\n").encode()


def _commit(changes):
    written = []
    try:
        for path, before, after in changes:
            if _read(path) != before:
                raise ValueError("changed")
            _atomic_write(path, after)
            written.append((path, before, after))
            if _read(path) != after:
                raise ValueError("verify")
    except Exception:
        failed = []
        for path, before, after in reversed(written):
            try:
                if _read(path) != after:
                    raise ValueError("external change")
                _atomic_write(path, before)
                if _read(path) != before:
                    raise ValueError("rollback")
            except (ValueError, OSError):
                failed.append(path.name)
        if failed:
            raise ValueError("rollback incomplete", failed)
        raise


def repair(folder, selected, backups, *, confirmed=False):
    with _APPLY_LOCK:
        current = {row.path: row for row in audit(folder)}
        if (not confirmed or not selected or len({r.path for r in selected}) != len(selected)
                or any(not r.eligible or current.get(r.path) != r for r in selected)):
            raise ValueError("stale or unauthorized")
        changes = [(r.path, r.raw, _fixed(r.raw)) for r in selected]
        directory = backups / uuid.uuid4().hex
        directory.mkdir(mode=0o700, parents=True)
        manifest = []
        for i, (path, old, new) in enumerate(changes):
            copy = directory / str(i)
            _atomic_write(copy, old, create=True)
            if _read(copy) != old:
                raise ValueError("backup")
            manifest.append([str(path.relative_to(folder)), sha256(old).hexdigest(),
                             sha256(new).hexdigest()])
        data = json.dumps([str(folder), manifest]).encode()
        _atomic_write(directory / "index", data, create=True)
        if _read(directory / "index") != data:
            raise ValueError("backup")
        _commit(changes)
        return directory


def restore(folder, directory, *, confirmed=False):
    with _APPLY_LOCK:
        root, items = json.loads(_read(directory / "index"))
        if not confirmed or str(folder) != root or not items:
            raise ValueError("wrong account")
        changes = []
        for i, (relative, old_hash, new_hash) in enumerate(items):
            path = folder / relative
            if (not path.is_relative_to(folder) or Path(relative).anchor or path.suffix != ".json"
                    or any(s.startswith(".") or s == "_local" for s in Path(relative).parts)):
                raise ValueError("scope")
            before, after = _read(path), _read(directory / str(i))
            if (sha256(before).hexdigest() != new_hash or sha256(after).hexdigest() != old_hash
                    or _fixed(after) != before):
                raise ValueError("changed")
            changes.append((path, before, after))
        _commit(changes)
