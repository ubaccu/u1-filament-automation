import json
from pathlib import Path
import struct
import tempfile
import unittest
import zlib

from u1_filament_automation import standard_orca as mirror
from u1_filament_automation.orca_cache import _orc_cache_profiles


def put(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(obj).encode()
    path.write_bytes(data)
    return data


def js(path):
    return json.loads(path.read_bytes())


class InheritedStandardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        src = root / "Snapmaker_Orca/user/default/filament"
        dst = root / "OrcaSlicer/user/account/filament"
        self.src, self.dst = src, dst
        self.name = "Fixture White PLA @Snapmaker U1 (0.4 nozzle)"
        self.source, self.target = src / (self.name + ".json"), dst / (self.name + ".json")
        self.info = self.target.with_suffix(".info")
        self.info.parent.mkdir(parents=True)
        self.info.write_bytes(b"keep metadata")
        self.state = dst / ".u1fa/standard-orca-mirror.json"
        detached = dict(
            name=self.name, filament_settings_id=[self.name], filament_id="PfixtureA",
            compatible_printers=["Snapmaker U1 (0.4 nozzle)"], filament_type=["PLA"],
            filament_is_support=["0"], nozzle_temperature=["220"], filament_max_volumetric_speed=["15"],
            pressure_advance=["0.02"],
        )
        self.layout = ["Direct Drive Standard", "Direct Drive High Flow"]
        inherited = dict(
            name=self.name, filament_settings_id=[self.name], filament_id="PfixtureB",
            inherits="Generic PLA @U1 0.4 nozzle", **{"from": "User"},
            filament_extruder_variant=self.layout, nozzle_temperature=["215", "215"],
            filament_max_volumetric_speed=["15", "15"], filament_printable=["3", "7"],
            pressure_advance=["0.05", "0.07"],
        )
        put(self.source, detached)
        target_raw = put(self.target, inherited)
        s = mirror._portable_profile_bytes(self.source, self.name)
        put(self.state, dict(schema=1, profiles={self.target.name.casefold(): dict(
            original_name=self.name, profile_name=self.name, baseline=s.decode(),
            source_sha256=mirror._sha256(s), target_sha256=mirror._sha256(target_raw),
        )}))
        system = root / "OrcaSlicer/system"
        (system / "Snapmaker").mkdir(parents=True)
        (system / "OrcaFilamentLibrary").mkdir()
        self.vendor = system / "Snapmaker/filament"
        self.parent = self.vendor / "Generic PLA @U1 0.4 nozzle.json"
        self.stock = dict(name=self.parent.stem, type="filament", **{"from": "system"},
                          inherits="Generic PLA @System", compatible_printers=detached["compatible_printers"],
                          filament_extruder_variant=self.layout)
        put(self.parent, self.stock)
        lib = system / "OrcaFilamentLibrary/filament"
        for name, parent in (("Generic PLA @System", "fdm_filament_pla"),
                             ("fdm_filament_pla", "fdm_filament_common"), ("fdm_filament_common", "")):
            put(lib / (name + ".json"), dict(name=name, type="filament", inherits=parent,
                **{"from": "system"}, **({"filament_type": ["PLA"]} if not parent else {})))

    def plan(self):
        return mirror.plan_standard_orca_mirror(self.src, self.dst, self.name)

    def sync(self):
        return mirror.apply_standard_orca_mirror(self.plan())

    def edit(self, path, **changes):
        put(path, dict(js(path), **changes))

    def test_exact_legacy_hash_allows_separate_baselines_not_overwrite(self):
        before = [p.read_bytes() for p in (self.source, self.target, self.info)]
        self.assertEqual(self.plan().action, "adopt")
        self.assertEqual(mirror.verified_spooler_preset(self.src, self.dst, self.name)[0], self.name)
        self.sync()
        self.assertEqual(self.plan().action, "unchanged")
        self.assertEqual([p.read_bytes() for p in (self.source, self.target, self.info)], before)

    def test_absent_standard_id_permitted_only_with_exact_history_and_preserved(self):
        target = js(self.target)
        target.pop("filament_id")
        target_raw = put(self.target, target)
        self.assertEqual(self.plan().action, "blocked")  # RC3 never tracked these bytes
        st = js(self.state)
        st["profiles"][self.target.name.casefold()]["target_sha256"] = mirror._sha256(target_raw)
        put(self.state, st)
        self.assertEqual(self.plan().action, "adopt")
        self.sync()
        self.edit(self.target, nozzle_temperature=["225","215"])
        self.sync()
        self.assertNotIn("filament_id", js(self.target))
        self.assertEqual(js(self.source)["nozzle_temperature"], ["225"])
        self.edit(self.target, filament_id="foreign")
        self.assertEqual(self.plan().action, "blocked")

    def test_only_standard_bidirectional_and_no_pa_mask_metadata_writes(self):
        self.sync()
        self.edit(self.target, nozzle_temperature=["225","225"], pressure_advance=["0.06","0.07"])
        self.edit(self.source, filament_max_volumetric_speed=["30"])
        self.sync()
        source, target = js(self.source), js(self.target)
        self.assertEqual(source["nozzle_temperature"], ["225"])
        self.assertEqual(target["filament_max_volumetric_speed"], ["30", "15"])
        self.assertEqual(target["pressure_advance"], ["0.06","0.07"])
        self.assertEqual(source["pressure_advance"], ["0.02"])
        self.assertEqual(target["filament_printable"], ["3", "7"])
        self.assertEqual(target["inherits"], "Generic PLA @U1 0.4 nozzle")
        self.assertNotEqual(source["filament_id"], target["filament_id"])
        self.assertEqual(self.info.read_bytes(), b"keep metadata")
        self.assertEqual(self.plan().action, "unchanged")

    def test_high_flow_only_is_not_a_standard_edit(self):
        self.sync()
        self.edit(self.target, nozzle_temperature=["215","235"])
        self.sync()
        self.assertEqual(js(self.source)["nozzle_temperature"], ["220"])
        self.assertEqual(js(self.target)["nozzle_temperature"], ["215","235"])
        self.assertEqual(self.plan().action, "unchanged")

    def test_true_conflict_no_write_and_no_spooler_identity_regression(self):
        self.sync()
        self.edit(self.source, nozzle_temperature=["230"])
        self.edit(self.target, nozzle_temperature=["225", "215"])
        before = self.source.read_bytes(), self.target.read_bytes()
        plan = self.plan()
        self.assertEqual(plan.action, "blocked")
        self.assertIn("entrambi", plan.reason)
        self.assertEqual((self.source.read_bytes(), self.target.read_bytes()), before)
        self.assertEqual(mirror.verified_spooler_preset(self.src, self.dst, self.name)[0], self.name)

    def test_foreign_preset_legacy_or_after_migration_never_sent(self):
        for migrated in (False, True):
            with self.subTest(migrated=migrated):
                original = self.target.read_bytes()
                if migrated:
                    self.sync()
                self.edit(self.target, filament_id="foreign")
                self.assertEqual(self.plan().action, "blocked")
                with self.assertRaises(mirror.StandardOrcaMirrorError):
                    mirror.verified_spooler_preset(self.src, self.dst, self.name)
                self.target.write_bytes(original)

    def test_parent_change_after_preview_rejected_and_shadowing_rejected(self):
        plan = self.plan()
        self.edit(self.parent, compatible_printers=["not U1"])
        with self.assertRaises(mirror.StandardOrcaMirrorError):
            mirror.apply_standard_orca_mirror(plan)
        put(self.parent, self.stock)
        put(self.dst / "alternate.json", {"name": self.parent.stem})
        self.assertEqual(self.plan().action, "blocked")

    def test_missing_fields_never_materialized(self):
        self.sync()
        self.edit(self.source, filament_flow_ratio=["0.95"])
        self.sync()
        self.assertNotIn("filament_flow_ratio", js(self.target))


    def legacy_history(self):
        self.sync()
        data = js(self.state)
        record = data["profiles"][self.target.name.casefold()]
        record.pop("parent_chain_v1")
        put(self.state, data)
        return data, record

    def test_exact_legacy_migration_only_rewrites_state(self):
        state, old = self.legacy_history()
        paths = self.source, self.target, self.info
        before = [p.read_bytes() for p in paths]
        self.assertEqual(self.plan().action, "adopt")
        mirror.verified_spooler_preset(self.src, self.dst, self.name)
        self.assertEqual(js(self.state), state)
        self.sync()
        record = js(self.state)["profiles"][self.target.name.casefold()]
        self.assertEqual(len(record.pop("parent_chain_v1")), 64)
        self.assertEqual(record, old)
        self.assertEqual([p.read_bytes() for p in paths], before)
        self.assertEqual(self.plan().action, "unchanged")

    def test_migration_with_different_cache_requires_matching_chain(self):
        from unittest.mock import patch
        state, old = self.legacy_history()
        chain = mirror.parent_proofs(self.dst)[1]
        old["inherited_parent_sha256"] = "a" * 64
        put(self.state, state)
        self.assertEqual(self.plan().action, "blocked")
        with self.assertRaises(mirror.StandardOrcaMirrorError):
            mirror.verified_spooler_preset(self.src, self.dst, self.name)
        with patch.dict(mirror._STOCK_PARENT_CHAINS, {"a"*64: chain}):
            self.assertEqual(self.plan().action, "adopt")
            self.edit(self.parent, pressure_advance=["0.1"])
            self.assertEqual(self.plan().action, "blocked")

    def test_chain_wins_over_full_cache_match(self):
        self.sync()
        data = js(self.state)
        data["profiles"][self.target.name.casefold()]["parent_chain_v1"] = "0"*64
        put(self.state, data)
        self.assertEqual(self.plan().action, "blocked")

    def test_reformat_and_unrelated_edits_do_not_change_chain(self):
        self.sync()
        previous = mirror.parent_proofs(self.dst)
        self.parent.write_text(json.dumps(self.stock, sort_keys=True, indent=4))
        put(self.vendor / "Other.json", {"name":"Other"})
        now = mirror.parent_proofs(self.dst)
        self.assertNotEqual(now[0], previous[0])
        self.assertEqual(now[1], previous[1])
        self.assertEqual(self.plan().action, "unchanged")
        mirror.verified_spooler_preset(self.src, self.dst, self.name)

    def test_overridden_grandparent_change_blocks_pending_write(self):
        self.sync()
        self.edit(self.source, nozzle_temperature=["230"])
        plan = self.plan()
        self.assertEqual(plan.action, "update")
        original = self.target.read_bytes()
        base = self.dst.parents[2] / "system/OrcaFilamentLibrary/filament/fdm_filament_common.json"
        self.edit(base, nozzle_temperature=["230"])
        with self.assertRaises(mirror.StandardOrcaMirrorError):
            mirror.apply_standard_orca_mirror(plan)
        self.assertEqual(self.target.read_bytes(), original)
        self.assertEqual(self.plan().action, "blocked")

    def test_orcz_only_selected_entries_affect_chain(self):
        import shutil
        shutil.rmtree(self.vendor.parent)
        opc = self.vendor.parents[1] / "Snapmaker.opc"
        key = self.parent.stem
        def preset(name, temp):
            return (string(name) + string(f"filament/{name}.json") + u32(3)
                    + struct.pack("<H", 0) + strings("Snapmaker U1 (0.4 nozzle)")
                    + struct.pack("<H", 1) + strings(*self.layout)
                    + struct.pack("<H", 2) + strings(temp)
                    + string("Generic PLA @System") + strings()
                    + b"".join(string("") for _ in range(4)) + strings())
        def install(temperature, other):
            opc.write_bytes(cache([preset(key, temperature), preset("Other", other)],
                                  keys=("compatible_printers","filament_extruder_variant","nozzle_temperature")))
        install("215", "220")
        self.sync()
        install("215", "230")
        self.assertEqual(self.plan().action, "unchanged")
        self.assertEqual(mirror.verified_spooler_preset(self.src, self.dst, self.name)[0], self.name)
        install("216", "230")
        self.assertEqual(self.plan().action, "blocked")
        with self.assertRaises(mirror.StandardOrcaMirrorError):
            mirror.verified_spooler_preset(self.src, self.dst, self.name)


def u64(n):
    return struct.pack("<Q", n)


def u32(n):
    return struct.pack("<I", n)


def string(s):
    v = s.encode()
    return u64(len(v)) + v


def strings(*args):
    return u64(len(args)) + b"".join(map(string, args))


def entry(name):
    config = u32(1) + struct.pack("<H", 0) + strings("Snapmaker U1 (0.4 nozzle)")
    return (string(name) + string(f"filament/{name}.json") + config
            + string("Generic PLA @System") + strings() + b"".join(string("") for _ in range(4)) + strings())


def cache(entries, keys=("compatible_printers",)):
    # Orca v2.5.4 PresetCacheFormat.cpp: stamps, option dictionary,
    # VendorMap, process/filament/machine lists, parse errors.
    headerless = (u32(2) + string("Snapmaker") + string("1.2.3") + strings(*keys)
                  + u64(len(keys)) + struct.pack("<H", 0x4003) * len(keys) + strings("")
                  + u64(1) + strings("Snapmaker", "Snapmaker", "Snapmaker", "1.2.3", "", "")[8:]
                  + u64(0) + strings() + strings()
                  + u32(0) + u32(len(entries)) + b"".join(entries) + u32(0) + strings())
    return struct.pack("<4sIQI", b"ZCRO", 2, len(headerless), zlib.crc32(headerless)) + headerless


class OrcaCacheFormatTests(unittest.TestCase):
    def test_documented_wire_crc_bounds_and_duplicates(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "Snapmaker.opc"
            name = "Generic PLA @U1 0.4 nozzle"
            data = cache([entry(name)])
            p.write_bytes(data)
            self.assertEqual(_orc_cache_profiles(p, "Snapmaker", {name})[name]["compatible_printers"],
                             ["Snapmaker U1 (0.4 nozzle)"])
            for invalid in (data[:-1], data[:-1] + b"1", cache([entry(name),entry(name)])):
                p.write_bytes(invalid)
                with self.assertRaises(ValueError):
                    _orc_cache_profiles(p, "Snapmaker", {name})
