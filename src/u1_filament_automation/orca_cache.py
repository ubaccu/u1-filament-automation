import json
import struct
from hashlib import sha256
import zlib
from pathlib import Path


_CACHE_LIMIT = 12 * 1024 * 1024


class _Reader:
    """Strict reader for OrcaSlicer v2.5.4's documented ORCZ V2 cache."""
    def __init__(self, data):
        self.data = memoryview(data)
        self.pos = 0

    def take(self, n):
        if n < 0 or self.pos + n > len(self.data):
            raise ValueError(f"truncated ORCZ at {self.pos}")
        data = self.data[self.pos:self.pos + n]
        self.pos += n
        return data

    def num(self, fmt):
        return struct.unpack("<" + fmt, self.take(struct.calcsize("<" + fmt)))[0]

    def count(self, fmt="Q", maximum=65536):
        n = self.num(fmt)
        if n > maximum:
            raise ValueError(f"ORCZ size limit at {self.pos}")
        return n

    def string(self):
        return bytes(self.take(self.count(maximum=1024 * 1024))).decode("utf-8")

    def strings(self):
        return [self.string() for _ in range(self.count())]

    def option(self, typ, enum_names):
        if typ == 9 or typ == 0x4009:
            count = self.count("I")
            if typ == 9 and count != 1:
                raise ValueError("invalid scalar enum")
            values = []
            for _ in range(count):
                i = self.num("H")
                if i >= len(enum_names):
                    raise ValueError("invalid ORCZ enum index")
                values.append(enum_names[i] if i else self.num("i"))
            return values if typ == 0x4009 else values[0]
        if typ & 0x4000:
            scalar = typ ^ 0x4000
            return [self.option(scalar, enum_names) for _ in range(self.count())]
        if typ == 3:
            return self.string()
        if typ in (1, 4):
            return self.num("d")
        if typ == 2:
            return self.num("i")
        if typ == 8:
            return self.num("B")
        if typ == 5:
            return (self.num("d"), self.num("B"))
        if typ == 6:
            return (self.num("d"), self.num("d"))
        if typ == 7:
            return (self.num("d"), self.num("d"), self.num("d"))
        if typ in (10, 11):
            return [self.option(6 if typ == 10 else 2, enum_names) for _ in range(self.count())]
        raise ValueError(f"unknown ORCZ option type {typ}")


def _orc_cache_profiles(path, vendor, wanted, *, file_digests=None, selected=None):
    if path.is_symlink() or path.parent.is_symlink() or not path.is_file():
        raise ValueError("ORCZ cache not a regular file")
    with path.open("rb") as f:
        data = f.read(_CACHE_LIMIT + 1)
    if len(data) < 20 or len(data) > _CACHE_LIMIT:
        raise ValueError("ORCZ cache size")
    magic, version, size, crc = struct.unpack_from("<4sIQI", data)
    body = memoryview(data)[20:]
    if magic != b"ZCRO" or version != 2 or size != len(body) or zlib.crc32(body) != crc:
        raise ValueError("ORCZ header/CRC")
    r = _Reader(body)
    if r.num("I") != 2 or r.string() != vendor or not r.string():
        raise ValueError("ORCZ identity")
    keys = r.strings()
    types = [r.num("H") for _ in range(r.count())]
    enum_names = r.strings()
    if len(keys) != len(types) or len(keys) != len(set(keys)) or not enum_names or enum_names[0]:
        raise ValueError("ORCZ dictionary")
    vendors = set()
    for _ in range(r.count(maximum=1024)):
        name = r.string()
        if name in vendors:
            raise ValueError("duplicate ORCZ vendor")
        vendors.add(name)
        for _ in range(5):  # VendorProfile: name, id, Semver, update URL, changelog URL
            r.string()
        for _ in range(r.count(maximum=4096)):
            for _ in range(3):  # PrinterModel id/name/model_id
                r.string()
            r.num("B")  # PrinterTechnology
            r.string()  # family
            for _ in range(3):
                r.strings()  # variants, default_materials, unsupported beds
            for _ in range(9):  # printable model/textures and hotend metadata
                r.string()
        r.strings()  # default filaments
        r.strings()  # default SLA materials
    if vendor not in vendors:
        raise ValueError("ORCZ vendor missing")
    out = {}
    seen = set()
    for collection in ("process", "filament", "machine"):
        for _ in range(r.count("I")):
            name, subpath = r.string(), r.string()
            select = collection == "filament" and name in wanted
            info = {}
            option_types = {}
            indexes = set()
            for _ in range(r.count("I")):
                index = r.num("H")
                if index >= len(keys) or index in indexes:
                    raise ValueError("ORCZ duplicate or unknown option")
                indexes.add(index)
                value = r.option(types[index], enum_names)
                if select:
                    info[keys[index]] = value
                    option_types[keys[index]] = types[index]
            parent = r.string()
            extras = r.strings()  # includes
            r.string()  # description
            instantiation, setting_id, filament_id = r.string(), r.string(), r.string()
            aliases = r.strings()
            if collection == "filament":
                if name in seen:
                    raise ValueError("duplicate ORCZ filament")
                seen.add(name)
            if collection == "filament" and any(alias in wanted and alias != name for alias in aliases):
                raise ValueError("ambiguous ORCZ filament alias")
            if select:
                if not subpath.startswith("filament/") or not subpath.endswith(".json") or extras:
                    raise ValueError("unexpected ORCZ filament location or includes")
                if selected is not None:
                    # Use decoded options, not dictionary positions or cache offsets.
                    selected[name] = (subpath, parent, instantiation, setting_id,
                                      filament_id, sorted(aliases), option_types, info)
                # Descriptors are separate from print settings in the binary.
                out[name] = dict(info, name=name, inherits=parent, type="filament", from_system=True)
    if r.strings() or r.pos != len(body):
        raise ValueError("ORCZ rejects trailing data or parse errors")
    if file_digests is not None:
        file_digests[vendor + ".opc"] = sha256(data).hexdigest()
    return out



def standard_u1_pla_parent(account, *, layers=None):
    return parent_proofs(account, layers=layers)[0]


def parent_proofs(account, *, layers=None):
    """Prove the exact stock two-variant parent; no arbitrary inherited presets."""

    if account.name != "filament" or account.parent.parent.name != "user":
        raise ValueError("invalid Orca account scope")
    system = account.parents[2] / "system"
    if not system.is_dir() or system.is_symlink():
        raise ValueError("missing Orca system directory")
    chain = (
        ("Snapmaker", "Generic PLA @U1 0.4 nozzle"),
        ("OrcaFilamentLibrary", "Generic PLA @System"),
        ("OrcaFilamentLibrary", "fdm_filament_pla"),
        ("OrcaFilamentLibrary", "fdm_filament_common"),
    )
    names = {name.casefold() for _, name in chain}
    bundles = account.parent / "_local"
    if bundles.is_symlink():
        raise ValueError("symbolic Orca user bundles")
    extra = [folder / "filament" for folder in bundles.glob("*")
             if (folder / "bundle_metadata.json").is_file()]
    for folder in (account, account / "base", *extra, *(p / "base" for p in extra)):
        if folder.is_symlink() or folder.parent.is_symlink():
            raise ValueError("symbolic Orca profile directory")
        for path in folder.glob("*.json"):
            if path.stem.casefold() in names:
                raise ValueError("system preset shadowed by user preset")
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024 * 1024:
                continue  # never follow links or unbounded files for alias detection
            try:
                raw = json.loads(path.read_bytes())
            except (OSError, ValueError):
                continue
            if isinstance(raw, dict):
                aliases = [raw.get(k) for k in ("name", "alias", "renamed_from")]
                settings = raw.get("filament_settings_id")
                if isinstance(settings, list):
                    aliases.extend(settings)
                if any(isinstance(a, str) and a.casefold() in names for a in aliases):
                    raise ValueError("system preset shadowed by user alias")
    entries, digests, selected = {}, {}, {}
    for vendor in dict.fromkeys(vendor for vendor, _ in chain):
        wanted = {name for owner, name in chain if owner == vendor}
        cache = system / (vendor + ".opc")
        folder = system / vendor
        if cache.exists() or cache.is_symlink():
            if folder.exists() or folder.is_symlink():
                raise ValueError("competing Orca vendor cache and directory")
            entries.update(_orc_cache_profiles(cache, vendor, wanted, file_digests=digests, selected=selected))
        else:
            if folder.is_symlink() or (folder / "filament").is_symlink():
                raise ValueError("symbolic Orca system folder")
            for p in (folder / "filament").rglob("*.json"):
                if p.stem not in wanted:
                    continue
                if p.is_symlink() or any(parent.is_symlink() for parent in p.parents if parent != folder):
                    raise ValueError("symbolic Orca system preset")
                if p.stem in entries:
                    raise ValueError("ambiguous Orca system preset")
                if p.stat().st_size > 1024 * 1024:
                    raise ValueError("Orca system preset too large")
                data = p.read_bytes()
                info = json.loads(data)
                if (not isinstance(info, dict) or info.get("name") != p.stem
                        or info.get("type") != "filament" or info.get("from") != "system"
                        or info.get("includes")):
                    raise ValueError("unverified Orca system preset")
                entries[p.stem] = info
                selected[p.stem] = (p.relative_to(folder).as_posix(), info)
                digests[f"{vendor}/{p.relative_to(folder).as_posix()}"] = sha256(data).hexdigest()
    result = {}
    for i in reversed(range(len(chain))):
        _, name = chain[i]
        expected = chain[i + 1][1] if i + 1 < len(chain) else ""
        p = entries.get(name)
        if p is None or (p.get("inherits") or "") != expected:
            raise ValueError("stock Orca inheritance chain changed")
        result.update(p)
    if (result.get("compatible_printers") != ["Snapmaker U1 (0.4 nozzle)"]
            or result.get("filament_type") != ["PLA"]
            or result.get("compatible_printers_condition")
            or result.get("filament_is_support") not in (None, [0], ["0"])
            or result.get("filament_extruder_variant") != ["Direct Drive Standard", "Direct Drive High Flow"]):
        raise ValueError("stock Orca parent compatibility changed")
    if layers is not None:
        layers.extend(entries[name] for _, name in chain)
    legacy = sha256(json.dumps(digests, sort_keys=True).encode()).hexdigest()
    # Include every layer, even values currently overridden by a child. ORCZ
    # uses NaN for unset values, which json.dumps serializes deterministically.
    payload = [(vendor, name, selected[name]) for vendor, name in chain]
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return legacy, sha256(b"U1FA/parent-chain/v1\0" + canonical).hexdigest()
