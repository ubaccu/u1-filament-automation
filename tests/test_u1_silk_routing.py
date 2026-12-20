import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from u1_filament_automation import gui
from u1_filament_automation.models import SpoolmanInventory
from u1_filament_automation.orca_profile import ProfileMaterializationError
from u1_filament_automation.orca_profile_discovery import PLA_SILK_U1_04, recommend_installed_profile
from u1_filament_automation.spoolman import NewSpoolRequest
from u1_filament_automation.sync import base_profile_path, choose_base, sync_profiles


class U1SilkRoutingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.system = self.root / "system"
        self.user = self.root / "user"
        self.system.mkdir()
        self.user.mkdir()
        self.generic = self.preset("Snapmaker PLA Silk", {
            "filament_type": ["PLA"],
            "compatible_printers": ["Snapmaker A250", "Snapmaker A350"],
            "nozzle_temperature": ["211"],
            "filament_max_volumetric_speed": ["3"],
            "filament_printable": ["7"],
        })

    def preset(self, name, data):
        path = self.system / f"{name}.json"
        path.write_text(json.dumps({"name": name, **data}), encoding="utf-8")
        return path

    def official(self):
        return self.preset(PLA_SILK_U1_04, {
            "inherits": "Snapmaker PLA Silk",
            "compatible_printers": ["Snapmaker U1 (0.4 nozzle)"],
            "nozzle_temperature": ["230"],
            "filament_max_volumetric_speed": ["8"],
            "filament_printable": ["3"],
        })

    def inventory(self):
        return SpoolmanInventory(
            url="http://localhost:7912",
            spools=[
                {"id": 1, "filament": {
                    "vendor": {"name": "Test"}, "name": "Silk Silver",
                    "material": "PLA", "color_hex": "AEAEAE",
                }},
                {"id": 2, "filament": {
                    "vendor": {"name": "Test"}, "name": "Bicolor Example",
                    "material": "PLA", "multi_color_hexes": "112233,EEDD55",
                }},
            ],
        )

    def test_prefers_verified_official_in_preview_and_sync(self):
        official = self.official()
        self.preset("Snapmaker PLA Silk @U1", {
            "inherits": "Snapmaker PLA Silk",
            "compatible_printers": ["Snapmaker U1 (0.4 nozzle)"],
            "nozzle_temperature": ["229"],
        })
        inventory = self.inventory()
        for name in ("Snapmaker PLA Silk", "Snapmaker PLA Silk @U1", PLA_SILK_U1_04):
            self.assertEqual(base_profile_path(self.system, name), official)
            self.assertEqual(recommend_installed_profile(self.system, name).suggested_profile, PLA_SILK_U1_04)
        preview = sync_profiles(inventory, self.user, self.system)
        self.assertEqual(preview.counts(), {"planned": 2})
        self.assertEqual([action.base for action in preview.actions], [PLA_SILK_U1_04] * 2)
        self.assertFalse(tuple(self.user.iterdir()))
        self.assertEqual(sync_profiles(inventory, self.user, self.system, apply=True).counts(), {"created": 2})
        for action, colors in zip(preview.actions, (["#AEAEAE"], ["#112233", "#EEDD55"])):
            payload = json.loads((self.user / f"{action.profile_name}.json").read_bytes())
            self.assertEqual(payload["filament_type"], ["PLA"])
            self.assertEqual(payload["compatible_printers"], ["Snapmaker U1 (0.4 nozzle)"])
            self.assertEqual(payload["filament_colour"], colors)
            self.assertEqual(payload["nozzle_temperature"], ["230"])
            self.assertEqual(payload["filament_max_volumetric_speed"], ["8"])
            self.assertEqual(payload["filament_printable"], ["3"])
            self.assertNotIn("inherits", payload)

    def test_verified_legacy_and_older_unsuffixed_are_content_checked(self):
        legacy = self.preset("Snapmaker PLA Silk @U1", {
            "inherits": "Snapmaker PLA Silk",
            "compatible_printers": ["Snapmaker U1 (0.4 nozzle)"],
        })
        self.assertEqual(base_profile_path(self.system, PLA_SILK_U1_04), legacy)
        self.assertEqual(recommend_installed_profile(self.system, PLA_SILK_U1_04).suggested_profile, legacy.stem)
        legacy.unlink()
        compatible_unsuffixed = self.preset("Snapmaker PLA Silk", {
            "filament_type": ["PLA"], "compatible_printers": ["Snapmaker U1 (0.4 nozzle)"],
        })
        self.assertEqual(base_profile_path(self.system, PLA_SILK_U1_04), compatible_unsuffixed)

    def test_generic_for_other_machines_does_not_create_any_files(self):
        inventory = self.inventory()
        self.assertEqual(recommend_installed_profile(self.system, PLA_SILK_U1_04).confidence, "unavailable")
        with self.assertRaises(ProfileMaterializationError):
            base_profile_path(self.system, PLA_SILK_U1_04)
        for apply in (False, True):
            with self.subTest(apply=apply):
                report = sync_profiles(inventory, self.user, self.system, apply=apply)
                self.assertEqual(report.counts(), {"skipped": 2})
                self.assertTrue(all("Nessuna base PLA Silk verificata" in item.message for item in report.actions))
                self.assertFalse(tuple(self.user.iterdir()))

    def test_other_nozzles_unknown_conditions_wrong_material_and_symlink_are_not_fallbacks(self):
        self.preset("Snapmaker PLA Silk @U1 0.6 nozzle", {
            "filament_type": ["PLA"], "compatible_printers": ["Snapmaker U1 (0.6 nozzle)"],
        })
        for values in (
            {"filament_type": ["PETG"], "compatible_printers": ["Snapmaker U1 (0.4 nozzle)"]},
            {"filament_type": ["PLA"], "compatible_printers": ["Snapmaker U1 (0.4 nozzle)"],
             "compatible_printers_condition": "unknown_operation()"},
            {"filament_type": ["PLA"], "compatible_printers": []},
        ):
            with self.subTest(values=values):
                legacy = self.preset("Snapmaker PLA Silk @U1", values)
                with self.assertRaises(ProfileMaterializationError):
                    base_profile_path(self.system, PLA_SILK_U1_04)
        legacy.unlink()
        official = self.official()
        renamed = official.rename(self.root / "outside.json")
        try:
            official.symlink_to(renamed)
        except (OSError, NotImplementedError):
            self.skipTest("Symbolic links unavailable on this platform")
        with self.assertRaises(ProfileMaterializationError):
            base_profile_path(self.system, PLA_SILK_U1_04)

    def test_gui_preview_and_confirm_fail_before_writing_spoolman(self):
        client = Mock()
        client.inventory.return_value = SpoolmanInventory(url="http://localhost:7912")
        controller = gui.CalibrationController(
            "http://localhost", "http://localhost:7912", self.root / "u1fa", self.system,
            real_orca_dir=self.user, spoolman_client_factory=lambda: client,
        )
        request = NewSpoolRequest(
            "Test", "PLA Silk", "Silver", "AEAEAE", 1.24, 1.75, 1000, 200, 1000, 230, 60,
        )
        with patch.object(gui, "create_spool_from_plan") as create:
            with self.assertRaisesRegex(gui.GUIError, "Nessuna base PLA Silk verificata"):
                controller.prepare_spool_creation(request)
            official = self.official()
            preview = controller.prepare_spool_creation(request)
            self.assertEqual(preview.plan.base_profile, PLA_SILK_U1_04)
            official.unlink()
            with self.assertRaisesRegex(gui.GUIError, "Nessuna base PLA Silk verificata"):
                controller.create_prepared_spool(preview.ticket)
            create.assert_not_called()
        self.assertFalse(tuple(self.user.iterdir()))

    def test_unrelated_family_precedence_is_unchanged(self):
        for material, name, multicolor, expected in (
            ("PLA", "Matte White", False, "Snapmaker PLA Basic @U1"),
            ("PLA", "Rapid Bicolor", True, "Snapmaker PLA SnapSpeed @U1"),
            ("PLA", "Rainbow", True, "Snapmaker PLA Rainbow @U1 0.4 nozzle"),
            ("TPU", "Two Colors", True, "Snapmaker TPU @U1 0.4 nozzle"),
            ("PETG", "Two Colors", True, "Snapmaker PETG @U1"),
        ):
            with self.subTest(name=name, material=material):
                self.assertEqual(choose_base("Test", material, name, multicolor), expected)
