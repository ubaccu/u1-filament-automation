import json
import tempfile
import unittest
from pathlib import Path

from u1_filament_automation.standard_orca import (
    StandardOrcaMirrorError, apply_standard_orca_mirror, plan_standard_orca_mirror,
)


class MirrorCalibrationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "Snapmaker_Orca/user/default/filament"
        self.dst = self.root / "OrcaSlicer/user/account/filament"
        self.src.mkdir(parents=True)
        self.dst.mkdir(parents=True)
        self.name = "eSUN PLA PINK @Snapmaker U1 (0.4 nozzle)"
        self.source = self.src / (self.name + ".json")
        self.target = self.dst / self.source.name
        self.original = {"name": self.name, "from": "User", "filament_settings_id": [self.name],
                         "filament_max_volumetric_speed": ["15"], "pressure_advance": ["0.02"]}
        self.pa = {"enable_pressure_advance": ["1"], "adaptive_pressure_advance": ["1"],
                   "pressure_advance": ["0.03"], "adaptive_pressure_advance_bridges": ["0.015"],
                   "adaptive_pressure_advance_overhangs": ["0"],
                   "adaptive_pressure_advance_model": ["0.01,2,2000\n0.03,8,6000"]}
        self.source.write_text(json.dumps(self.original))
        self.apply()

    def plan(self, **kw):
        return plan_standard_orca_mirror(self.src, self.dst, self.name, **kw)

    def apply(self, **kw):
        apply_standard_orca_mirror(self.plan(**kw))

    def edit_target_and_calibrate(self):
        self.target.write_text(json.dumps(dict(self.original, filament_max_volumetric_speed=["20"])))
        self.source.write_text(json.dumps(dict(self.original, **self.pa)))

    def legacy_state(self):
        f = self.dst / ".u1fa/standard-orca-mirror.json"
        state = json.loads(f.read_text())
        for record in state["profiles"].values():
            record.pop("baseline")
        f.write_text(json.dumps(state))

    def test_local_flow_and_later_calibrations(self):
        self.edit_target_and_calibrate()
        initial = self.target.read_bytes()
        self.apply()
        self.assertEqual(self.plan().action, "unchanged")
        result = json.loads(self.target.read_bytes())
        self.assertEqual(result["filament_max_volumetric_speed"], ["20"])
        self.assertEqual(result["adaptive_pressure_advance_model"], self.pa["adaptive_pressure_advance_model"])
        self.assertEqual(next((self.dst/".u1fa/backups").iterdir()).read_bytes(), initial)
        self.pa["adaptive_pressure_advance_model"] = ["0.04,2,2000\n0.05,8,6000"]
        self.source.write_text(json.dumps(dict(self.original, **self.pa)))
        self.apply()
        self.assertEqual(json.loads(self.target.read_bytes()), dict(result, **self.pa))

    def test_legacy_with_previous_source_backup(self):
        self.legacy_state()
        backups = self.src / ".u1fa/backups"
        backups.mkdir(parents=True)
        (backups / (self.source.name + ".u1fa-backup-test")).write_bytes(self.source.read_bytes())
        self.test_local_flow_and_later_calibrations()

    def test_legacy_missing_backup_explicit_pa_import(self):
        self.legacy_state()
        self.edit_target_and_calibrate()
        self.assertEqual(self.plan().action, "blocked")
        self.assertTrue(self.plan().can_import_pa)
        self.apply(import_pa=True)
        self.assertEqual(self.plan().action, "unchanged")
        self.assertEqual(json.loads(self.target.read_bytes()),
                         dict(self.original, **self.pa, filament_max_volumetric_speed=["20"]))

    def test_changed_pa_on_both_sides_is_a_conflict(self):
        self.edit_target_and_calibrate()
        target = json.loads(self.target.read_bytes())
        target["pressure_advance"] = ["0.05"]
        self.target.write_text(json.dumps(target))
        self.assertEqual(self.plan().action, "blocked")
        self.assertTrue(self.plan().can_import_pa)

    def test_unmanaged_and_stale_target(self):
        self.edit_target_and_calibrate()
        plan = self.plan()
        self.target.write_bytes(self.target.read_bytes() + b"\n")
        with self.assertRaises(StandardOrcaMirrorError):
            apply_standard_orca_mirror(plan)
        (self.dst / ".u1fa/standard-orca-mirror.json").unlink()
        self.assertEqual(self.plan(import_pa=True).action, "blocked")

    def test_inherited_basic_and_snapspeed_with_old_names(self):
        system = self.root / "Snapmaker_Orca/system/Snapmaker/filament"
        system.mkdir(parents=True)
        for family in ("Basic", "SnapSpeed"):
            parent = "Snapmaker PLA " + family + " @U1"
            actual = system / (parent + " 0.4 nozzle.json")
            actual.write_text(json.dumps({"name": actual.stem, "filament_max_volumetric_speed": ["21"]}))
            (system / (parent + ".json")).symlink_to(actual.name)
            source = dict(self.original, inherits=parent)
            del source["filament_max_volumetric_speed"]
            self.source.write_text(json.dumps(source))
            self.apply()
            profile = json.loads(self.target.read_bytes())
            self.assertNotIn("inherits", profile)
            self.assertEqual(profile["filament_max_volumetric_speed"], ["21"])
