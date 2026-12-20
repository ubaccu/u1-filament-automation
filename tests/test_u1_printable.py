import json
import tempfile
import unittest
from pathlib import Path

from u1_filament_automation.orca_profile import complete_standard_u1_printable
from u1_filament_automation.standard_orca import apply_standard_orca_mirror, plan_standard_orca_mirror
from u1_filament_automation.sync import _write_new_profile


class U1PrintableTests(unittest.TestCase):
    def profile(self, name="Test U1", **overrides):
        return dict({"name": name, "from": "User", "filament_settings_id": [name],
                     "filament_type": ["PLA"], "compatible_printers": ["Snapmaker U1 (0.4 nozzle)"],
                     "filament_extruder_variant": ["Direct Drive Standard"],
                     "pressure_advance": ["0.031"], "adaptive_pressure_advance_model": ["a\nb"]}, **overrides)

    def test_strict_scope(self):
        for material in ("PLA", "PETG", "ASA", "ABS"):
            p = self.profile(filament_type=[material])
            self.assertTrue(complete_standard_u1_printable(p))
            self.assertEqual(p["filament_printable"], ["15"])
        for checks in (
            {"filament_printable": ["3"]}, {"filament_extruder_compatibility": ["1"]},
            {"compatible_printers_condition": "anything"}, {"compatible_printers": ["Bambu Lab P1S"]},
            {"compatible_printers": ["Snapmaker U1 (0.6 nozzle)"]}, {"filament_type": ["PVA"]},
            {"filament_is_support": ["1"]}, {"filament_extruder_variant": ["Direct Drive High Flow"]},
        ):
            p = self.profile(**checks)
            self.assertFalse(complete_standard_u1_printable(p))
            self.assertEqual(p, self.profile(**checks))

    def test_new_standard_preset_and_no_snapmaker_mutation(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            system = root / "system"
            system.mkdir()
            base = "Snapmaker PLA Basic @U1"
            (system / (base + ".json")).write_text(json.dumps(self.profile()))
            for distro in ("OrcaSlicer", "Snapmaker_Orca"):
                dest = root / distro / "user/default/filament"
                dest.mkdir(parents=True)
                _write_new_profile(dest, system, "Test U1", base, "Test", "FFFFFF")
                p = json.loads((dest / "Test U1.json").read_bytes())
                self.assertEqual(p.get("filament_printable"), ["15"] if distro == "OrcaSlicer" else None)
                self.assertEqual(p["pressure_advance"], ["0.031"])

    def test_mirror_creation_and_preservation_of_destination_mask(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            src, dst = root / "Snapmaker_Orca/user/default/filament", root / "OrcaSlicer/user/default/filament"
            src.mkdir(parents=True); dst.mkdir(parents=True)
            a, z = src / "Test U1.json", dst / "base/Test U1.json"
            a.write_text(json.dumps(self.profile()))
            apply_standard_orca_mirror(plan_standard_orca_mirror(src, dst, "Test U1"))
            self.assertNotIn("filament_printable", json.loads(a.read_bytes()))
            self.assertEqual(json.loads(z.read_bytes())["filament_printable"], ["15"])
            before = z.read_bytes()
            a.write_text(json.dumps(self.profile(filament_printable=["3"])))
            blocked = plan_standard_orca_mirror(src, dst, "Test U1")
            self.assertEqual(blocked.action, "blocked")
            self.assertIn("filament_printable", blocked.reason)
            self.assertEqual(z.read_bytes(), before)
            p = json.loads(z.read_bytes()); p["filament_printable"] = ["3"]; z.write_text(json.dumps(p))
            a.write_text(json.dumps(self.profile(pressure_advance=["0.025"])))
            apply_standard_orca_mirror(plan_standard_orca_mirror(src, dst, "Test U1"))
            self.assertEqual(json.loads(z.read_bytes())["filament_printable"], ["3"])
            self.assertEqual(json.loads(z.read_bytes())["pressure_advance"], ["0.025"])

    def test_four_standard_heads_and_explicit_limit_in_both_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            system = root / "system"
            source = root / "Snapmaker_Orca" / "user/default/filament"
            direct = root / "direct/OrcaSlicer/user/default/filament"
            mirror = root / "mirror/OrcaSlicer/user/default/filament"
            for folder in (system, source, direct, mirror):
                folder.mkdir(parents=True)
            base = "Snapmaker PLA Basic @U1"
            base_path = system / (base + ".json")
            for name, explicit, expected in (("Four Heads", {}, 15),
                                             ("Two Heads", {"filament_printable": ["3"]}, 3)):
                preset = self.profile(name, **explicit)
                original = json.dumps(preset).encode()
                base_path.write_bytes(original)
                (source / (name + ".json")).write_bytes(original)
                _write_new_profile(direct, system, name, base, "Test", "FFFFFF")
                apply_standard_orca_mirror(plan_standard_orca_mirror(source, mirror, name))
                for folder in (direct, mirror / "base"):
                    result = json.loads((folder / (name + ".json")).read_bytes())
                    mask = int(result["filament_printable"][0])
                    self.assertEqual(mask, expected)
                    self.assertEqual([bool(mask & (1 << head)) for head in range(4)],
                                     [True, True, expected == 15, expected == 15])
                    for field in ("pressure_advance", "adaptive_pressure_advance_model"):
                        self.assertEqual(result[field], preset[field])
                self.assertEqual((source / (name + ".json")).read_bytes(), original)
                self.assertEqual(base_path.read_bytes(), original)
