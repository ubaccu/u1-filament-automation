"""Public plan/apply tests with isolated Snapmaker and standard Orca trees."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from u1_filament_automation import standard_orca as mirror


class MirrorBidirectionalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.snap = root / "Snapmaker_Orca/user/default/filament"
        self.orca = root / "OrcaSlicer/user/account/filament"
        self.snap.mkdir(parents=True)
        self.orca.mkdir(parents=True)
        self.name = "eSUN PLA BASE LIGHT GREY @Snapmaker U1 (0.4 nozzle)"
        self.source = self.snap / (self.name + ".json")
        self.target = self.orca / "base" / self.source.name
        self.state = self.orca / ".u1fa/standard-orca-mirror.json"
        initial = {
            "name": self.name, "from": "User", "inherits": "", "filament_id": "P44644b3",
            "filament_settings_id": [self.name], "compatible_printers": ["Snapmaker U1 (0.4 nozzle)"],
            "filament_type": ["PLA"], "filament_is_support": ["0"],
            "filament_extruder_variant": ["Direct Drive Standard"], "nozzle_temperature": ["220"],
            "filament_flow_ratio": ["0.98"], "filament_max_volumetric_speed": ["15"],
            "pressure_advance": ["0.02"], "adaptive_pressure_advance_model": ["a\nb"],
        }
        self.source.write_text(json.dumps(initial), encoding="utf-8")
        self.apply()

    def plan(self, **kw):
        return mirror.plan_standard_orca_mirror(self.snap, self.orca, self.name, **kw)

    def apply(self, **kw):
        return mirror.apply_standard_orca_mirror(self.plan(**kw))

    def edit(self, path, **changes):
        path.write_text(json.dumps(dict(self.read(path), **changes)), encoding="utf-8")

    @staticmethod
    def read(path):
        return json.loads(path.read_bytes())

    def reverse(self):
        self.edit(self.target, nozzle_temperature=["225"], filament_max_volumetric_speed=["30"])

    def legacy_rc3(self, *, update_last_seen=False):
        state = self.read(self.state)
        state["schema"] = 1
        for record in state["profiles"].values():
            if update_last_seen:
                record["target_sha256"] = mirror._sha256(self.target.read_bytes())
            record.pop("target_baseline", None)
        self.state.write_text(json.dumps(state), encoding="utf-8")

    def test_reverse_light_grey_and_no_write_loop(self):
        old = self.source.read_bytes()
        self.reverse()
        target_before = self.target.read_bytes()
        info_before = self.target.with_suffix(".info").read_bytes()
        plan = self.plan()
        self.assertEqual(plan.target_path, self.target)
        self.assertEqual(plan.action, "update")
        self.assertIsNotNone(plan.source_merged_json)
        self.assertEqual(self.source.read_bytes(), old)
        mirror.apply_standard_orca_mirror(plan)
        for key in ("filament_max_volumetric_speed", "nozzle_temperature", "filament_flow_ratio"):
            self.assertEqual(self.read(self.source)[key], self.read(self.target)[key])
        self.assertEqual(self.read(self.source)["filament_max_volumetric_speed"], ["30"])
        self.assertEqual(self.target.read_bytes(), target_before)
        self.assertEqual(self.target.with_suffix(".info").read_bytes(), info_before)
        self.assertEqual(next((self.snap / ".u1fa/backups").iterdir()).read_bytes(), old)
        self.assertFalse((self.orca / self.source.name).exists())
        with patch.object(mirror, "_write_state", side_effect=AssertionError("loop")):
            self.assertEqual(self.apply().action, "unchanged")

    def test_rc3_already_saw_local_edits_still_synchronizes(self):
        self.reverse()
        self.legacy_rc3(update_last_seen=True)
        self.assertEqual(self.plan().action, "update")
        self.apply()
        self.assertEqual(self.read(self.state)["schema"], 2)
        self.assertEqual(self.read(self.source)["nozzle_temperature"], ["225"])

    def test_merges_different_keys_both_ways_without_touching_metadata(self):
        self.reverse()
        self.edit(self.source, filament_flow_ratio=["0.99"], filament_specific="snap",
                  filament_printable=["15"])
        self.edit(self.target, pressure_advance=["0.05"], adaptive_pressure_advance_model=["other"],
                  filament_printable=["7"], filament_specific="orca")
        self.apply()
        a, b = self.read(self.source), self.read(self.target)
        self.assertEqual(a["filament_max_volumetric_speed"], ["30"])
        self.assertEqual(b["filament_flow_ratio"], ["0.99"])
        self.assertEqual((a["filament_printable"], b["filament_printable"]), (["15"], ["7"]))
        self.assertEqual((a["pressure_advance"], b["pressure_advance"]), (["0.02"], ["0.05"]))
        self.assertEqual((a["adaptive_pressure_advance_model"], b["adaptive_pressure_advance_model"]),
                         (["a\nb"], ["other"]))
        self.assertEqual((a["filament_specific"], b["filament_specific"]), ("snap", "orca"))

    def test_conflict_detected_without_any_file_changes(self):
        self.reverse()
        self.edit(self.source, nozzle_temperature=["230"])
        before = [f.read_bytes() for f in (self.source, self.target, self.state)]
        plan = self.plan()
        self.assertEqual(plan.action, "blocked")
        self.assertIn("nozzle_temperature", plan.reason)
        with self.assertRaises(mirror.StandardOrcaMirrorError):
            mirror.apply_standard_orca_mirror(plan)
        self.assertEqual([f.read_bytes() for f in (self.source, self.target, self.state)], before)

    def test_raw_snapmaker_mutation_after_preview_rejected(self):
        self.reverse()
        plan = self.plan()
        self.source.write_bytes(self.source.read_bytes() + b"\n")
        with self.assertRaises(mirror.StandardOrcaMirrorError):
            mirror.apply_standard_orca_mirror(plan)
        self.assertEqual(self.read(self.source)["nozzle_temperature"], ["220"])

    def test_partial_write_rolled_back(self):
        self.reverse()
        self.edit(self.source, filament_flow_ratio=["0.99"])
        paths = (self.source, self.target, self.state, self.target.with_suffix(".info"))
        before = [f.read_bytes() for f in paths]
        write = mirror._atomic_write

        def fail_target(path, data, **kw):
            if path == self.target:
                raise OSError("injected target failure")
            return write(path, data, **kw)

        with patch.object(mirror, "_atomic_write", side_effect=fail_target):
            with self.assertRaisesRegex(mirror.StandardOrcaMirrorError, "target failure"):
                self.apply()
        self.assertEqual([f.read_bytes() for f in paths], before)
        self.apply()
        self.assertEqual(self.read(self.source)["filament_max_volumetric_speed"], ["30"])

    def test_state_failure_rolls_both_profiles_back(self):
        self.reverse()
        self.edit(self.source, filament_flow_ratio=["0.99"])
        paths = (self.source, self.target, self.state)
        before = [f.read_bytes() for f in paths]
        with patch.object(mirror, "_write_state", side_effect=OSError("injected state failure")):
            with self.assertRaisesRegex(mirror.StandardOrcaMirrorError, "state failure"):
                self.apply()
        self.assertEqual([f.read_bytes() for f in paths], before)

    def test_no_reverse_for_special_profile(self):
        self.reverse()
        self.edit(self.source, filament_extruder_variant=["Direct Drive High Flow"])
        self.edit(self.target, filament_extruder_variant=["Direct Drive High Flow"])
        self.apply()
        self.assertEqual(self.read(self.source)["nozzle_temperature"], ["220"])
        self.assertEqual(self.read(self.target)["nozzle_temperature"], ["225"])

    def test_untracked_different_target_is_not_overwritten(self):
        self.reverse()
        self.state.unlink()
        self.assertEqual(self.plan().action, "blocked")
        self.assertEqual(self.read(self.source)["nozzle_temperature"], ["220"])
        self.assertEqual(self.read(self.target)["nozzle_temperature"], ["225"])

    def test_removed_tracked_target_is_not_recreated(self):
        self.target.unlink()
        self.assertEqual(self.plan().action, "blocked")
        self.assertFalse(self.target.exists())
        self.assertFalse((self.orca / self.source.name).exists())
