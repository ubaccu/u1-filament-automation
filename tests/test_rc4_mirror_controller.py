"""Public GUI entry points with temporary slicer profiles and no printer."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from u1_filament_automation import gui

class RC4MirrorControllerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        source = root / "Snapmaker_Orca/user/default/filament"
        target = root / "OrcaSlicer/user/default/filament"
        source.mkdir(parents=True)
        target.mkdir(parents=True)
        self.name = "Example PLA Light Grey @Snapmaker U1 (0.4 nozzle)"
        self.source = source / f"{self.name}.json"
        self.original = {
            "name": self.name, "from": "User", "inherits": "", "version": "2.5.3",
            "filament_id": "P0000001", "filament_settings_id": [self.name],
            "compatible_printers": ["Snapmaker U1 (0.4 nozzle)"], "filament_type": ["PLA"],
            "filament_extruder_variant": ["Direct Drive Standard"],
            "filament_max_volumetric_speed": ["15"], "filament_flow_ratio": ["0.98"],
            "nozzle_temperature": ["220"], "pressure_advance": ["0.03"],
            "adaptive_pressure_advance": ["1"], "adaptive_pressure_advance_model": ["a\nb"],
        }
        self.source.write_text(json.dumps(self.original), encoding="utf-8")
        self.controller = gui.CalibrationController(
            "http://localhost", "http://localhost", root, root,
            real_orca_dir=source, standard_orca_dir=target)
        self.controller._profiles = (SimpleNamespace(profile_name=self.name, material="PLA"),)
        self.target = self.controller.enable_standard_orca_mirror()[0].target_path

    def test_manual_sync_updates_snap_orca_used_by_calibration_preview(self):
        self.assertEqual(self.controller.selection(self.name, 1, 220).max_volumetric_speed, 15)
        local = json.loads(self.target.read_bytes())
        local.update(nozzle_temperature=["225"], filament_max_volumetric_speed=["30"])
        self.target.write_text(json.dumps(local), encoding="utf-8")
        self.assertEqual(self.controller.standard_orca_preview()[0].action, "update")
        html = gui._standard_orca_page(self.controller, "token")
        self.assertIn("OrcaSlicer → Snapmaker Orca", html)
        self.assertNotIn("Profili già sincronizzati (1)", html)

        self.controller.enable_standard_orca_mirror()  # POST /standard-orca/sync
        self.assertEqual(self.controller.standard_orca_preview()[0].action, "unchanged")
        selection = self.controller.selection(self.name, 1, 225)
        self.assertEqual(selection.max_volumetric_speed, 30)
        self.assertIn("30 mm³/s", gui._preview(selection, "token"))
        saved = json.loads(self.source.read_bytes())
        self.assertEqual(saved, dict(self.original, nozzle_temperature=["225"],
                                     filament_max_volumetric_speed=["30"]))
