import json
import tempfile
import unittest
from pathlib import Path

from u1_filament_automation.standard_orca import (
    StandardOrcaMirrorError, apply_standard_orca_mirror, plan_standard_orca_mirror,
)


class OrcaAliasTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.source = root / "Snapmaker"
        self.dest = root / "OrcaSlicer/user/account/filament"
        self.bundle = self.dest.parent / "_local/spooler"
        self.name = "eSUN PLA BASE LIGHT GREY"
        self.profile = {
            "name": self.name, "from": "User", "inherits": "", "version": "2.5.3",
            "filament_id": "P44644b3", "filament_settings_id": [self.name],
            "compatible_printers": ["Snapmaker U1 (0.4 nozzle)"], "filament_type": ["PLA"],
            "filament_extruder_variant": ["Direct Drive Standard"],
            "filament_max_volumetric_speed": ["15"], "filament_flow_ratio": ["0.98"],
            "nozzle_temperature": ["220"], "pressure_advance": ["0.03"],
            "adaptive_pressure_advance_model": ["a\nb"],
        }
        self.write(self.source / f"{self.name}.json", self.profile)
        self.dest.mkdir(parents=True)

    def write(self, path, config):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(config), encoding="utf-8")
        return path

    def plan(self, **kw):
        return plan_standard_orca_mirror(self.source, self.dest, self.name, **kw)

    def spooler(self):
        self.write(self.bundle / "bundle_metadata.json", {"id": "spooler"})
        name = self.name + " @Snapmaker U1"
        return self.write(self.bundle / "filament" / f"{name}.json",
                          dict(self.profile, name=name, filament_printable=["3"]))

    def test_create_root_and_keep_orca_saved_values(self):
        result = apply_standard_orca_mirror(self.plan())
        target = result.target_path
        self.assertEqual(target.parent, self.dest / "base")
        self.assertEqual(result.profile_name, self.name)
        saved = json.loads(target.read_bytes())
        self.assertEqual(saved["filament_printable"], ["15"])
        self.assertNotIn("setting_id", saved)
        info = target.with_suffix(".info")
        self.assertIn("setting_id =\n", info.read_text(encoding="utf-8"))
        info.write_text("setting_id = orca-owned\n", encoding="utf-8")
        saved.update(filament_max_volumetric_speed=["30"], filament_flow_ratio=["0.99"],
                     nozzle_temperature=["225"])
        self.write(target, saved)
        result = apply_standard_orca_mirror(self.plan())
        self.assertEqual(json.loads(result.target_path.read_bytes()), saved)
        self.assertEqual(info.read_text(encoding="utf-8"), "setting_id = orca-owned\n")
        self.assertEqual(self.plan().action, "unchanged")
        self.assertEqual(len(list(self.dest.rglob("*.json"))) - 1, 1)  # exclude mirror state

    def test_bundle_alias_requires_confirmation_and_stays_untouched(self):
        spool = self.spooler()
        before = spool.read_bytes()
        plan = self.plan()
        self.assertEqual(plan.action, "blocked")
        self.assertEqual(plan.suggested_alias, self.name + " (U1FA)")
        with self.assertRaises(StandardOrcaMirrorError):
            apply_standard_orca_mirror(plan)
        result = apply_standard_orca_mirror(self.plan(confirmed_alias=plan.suggested_alias))
        saved = json.loads(result.target_path.read_bytes())
        self.assertEqual(saved["name"], plan.suggested_alias)
        self.assertEqual(saved["filament_id"], self.profile["filament_id"])
        self.assertEqual(saved["adaptive_pressure_advance_model"], ["a\nb"])
        self.assertEqual(self.plan().target_path, result.target_path)
        self.assertEqual(self.plan().action, "unchanged")
        self.assertEqual(spool.read_bytes(), before)

    def test_user_collision_in_each_directory(self):
        for folder in (self.dest, self.dest / "base"):
            with self.subTest(folder=folder):
                target = self.write(folder / f"{self.name}.json",
                                    dict(self.profile, nozzle_temperature=["225"]))
                before = target.read_bytes()
                plan = self.plan()
                self.assertEqual(plan.action, "blocked")
                self.assertTrue(plan.suggested_alias)
                self.assertEqual(target.read_bytes(), before)
                target.unlink()

    def test_collision_appearing_after_preview(self):
        plan = self.plan()
        self.spooler()
        with self.assertRaises(StandardOrcaMirrorError):
            apply_standard_orca_mirror(plan)
        self.assertFalse(plan.target_path.exists())

    def test_kobra_paths_and_data_are_retained(self):
        for printer in ("Anycubic Kobra S1", "Anycubic Kobra X"):
            with self.subTest(printer=printer):
                payload = dict(self.profile, compatible_printers=[printer], filament_printable=["3"])
                self.write(self.source / f"{self.name}.json", payload)
                plan = self.plan()
                self.assertEqual(plan.target_path.parent, self.dest)
                self.assertEqual(plan.action, "create")
                result = apply_standard_orca_mirror(plan)
                self.assertEqual(json.loads(result.target_path.read_bytes()), payload)
                result.target_path.unlink()

    def test_existing_library_with_spooler_and_local_calibrations(self):
        import shutil

        bundle_files = {}
        existing = {}
        for num in range(32):
            name = f"PLA existing {num:02d}"
            preset = dict(self.profile, name=name, filament_settings_id=[name],
                          filament_id=f"P{num:07x}", filament_printable=["3" if num % 3 == 0 else "15"])
            self.write(self.source / f"{name}.json", preset)
            result = apply_standard_orca_mirror(plan_standard_orca_mirror(self.source, self.dest, name))
            path = result.target_path
            if num % 2:
                # A pre-RC1 mirror in filament/ uses the same account-wide state.
                legacy = self.dest / path.name
                shutil.move(path, legacy)
                shutil.move(path.with_suffix(".info"), legacy.with_suffix(".info"))
                path = legacy
            path.with_suffix(".info").write_text(f"setting_id = remote-{num}\n", encoding="utf-8")
            self.write(path, dict(preset, filament_flow_ratio=["0.99"], nozzle_temperature=["225"],
                                  filament_max_volumetric_speed=["30"], pressure_advance=["0.026"]))
            existing[name] = (path, path.read_bytes(), path.with_suffix(".info").read_bytes())
        self.write(self.bundle / "bundle_metadata.json", {"id": "spooler"})
        for num, name in enumerate(existing):
            bundle_name = name + " @U1" if num % 2 else name
            spooler = self.write(self.bundle / "filament" / f"{bundle_name}.json",
                                 dict(self.profile, name=bundle_name, filament_id=f"P{num:07x}"))
            bundle_files[spooler] = spooler.read_bytes()

        for name, (path, content, info) in existing.items():
            plan = plan_standard_orca_mirror(self.source, self.dest, name)
            self.assertEqual(plan.action, "update")
            self.assertEqual(plan.target_path, path)
            self.assertFalse(plan.suggested_alias)
            apply_standard_orca_mirror(plan)
            snap = json.loads((self.source / path.name).read_bytes())
            self.assertEqual(snap["nozzle_temperature"], ["225"])
            self.assertEqual(snap["pressure_advance"], self.profile["pressure_advance"])
            self.assertEqual(path.read_bytes(), content)
            self.assertEqual(path.with_suffix(".info").read_bytes(), info)
        self.assertEqual(len(list(self.dest.glob("*.json")) + list((self.dest / "base").glob("*.json"))), 32)
        self.assertEqual({path: path.read_bytes() for path in bundle_files}, bundle_files)

    def test_registered_name_cannot_be_taken_over_by_a_foreign_user_file(self):
        result = apply_standard_orca_mirror(self.plan())
        foreign = dict(self.profile, filament_id="unrelated")
        self.write(result.target_path, foreign)
        before = result.target_path.read_bytes()
        plan = self.plan()
        self.assertEqual(plan.action, "blocked")
        self.assertFalse(plan.suggested_alias)
        self.assertEqual(result.target_path.read_bytes(), before)

    def test_duplicate_user_locations_require_review_without_new_alias(self):
        result = apply_standard_orca_mirror(self.plan())
        self.write(self.dest / result.target_path.name, self.profile)
        plan = self.plan()
        self.assertEqual(plan.action, "blocked")
        self.assertFalse(plan.suggested_alias)

    def test_owned_mirror_updates_after_bundle_arrives(self):
        result = apply_standard_orca_mirror(self.plan())
        source = self.source / f"{self.name}.json"
        self.write(source, dict(self.profile, nozzle_temperature=["222"]))
        plan = self.plan()
        self.assertEqual(plan.action, "update")
        self.spooler()
        apply_standard_orca_mirror(plan)
        self.assertEqual(json.loads(result.target_path.read_bytes())["nozzle_temperature"], ["222"])
