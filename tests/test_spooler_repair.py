import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from u1_filament_automation import gui
from u1_filament_automation.models import SpoolmanInventory
from u1_filament_automation.spoolman import PRESET_LINK_FIELD, SpoolmanClient
from u1_filament_automation.spooler_repair import plan_repairs
from u1_filament_automation.standard_orca import apply_standard_orca_mirror, plan_standard_orca_mirror
from u1_filament_automation.sync import make_profile_name


class SpoolerRepairTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source = self.root / "snap"
        self.dest = self.root / "OrcaSlicer/user/account/filament"
        self.source.mkdir()
        self.dest.mkdir(parents=True)
        self.client = SpoolmanClient("http://localhost:7912")
        self.records = {}
        self.spools = []
        self.paths = {}
        self.writes = []
        self.version = "0.22.1"
        for index, color in enumerate(("Orange", "Purple", "Teal"), 101):
            name = make_profile_name("Test Vendor", "PLA", color)
            self.records[index] = {
                "id": index, "name": color, "material": "PLA", "vendor": {"name": "Test Vendor"},
                "extra": {PRESET_LINK_FIELD: json.dumps("Old preset"), "other": '"keep"'},
            }
            self.spools.append({"id": index * 10, "filament_id": index, "used_weight": 43})
            config = {"name": name, "from": "User", "inherits": "", "filament_settings_id": [name],
                      "filament_id": f"P{index:07d}", "filament_type": ["PLA"],
                      "filament_extruder_variant": ["Direct Drive Standard"],
                      "compatible_printers": ["Snapmaker U1 (0.4 nozzle)"],
                      "filament_printable": ["3"], "filament_flow_ratio": ["0.98"],
                      "nozzle_temperature": ["215"], "filament_max_volumetric_speed": ["18"],
                      "pressure_advance": ["0.04"], "adaptive_pressure_advance_model": ["a\nb"]}
            (self.source / f"{name}.json").write_text(json.dumps(config), encoding="utf-8")
            self.paths[index] = apply_standard_orca_mirror(
                plan_standard_orca_mirror(self.source, self.dest, name)).target_path

        request = patch.object(self.client, "_request", side_effect=self.request)
        request.start()
        self.addCleanup(request.stop)
        self.controller = gui.CalibrationController(
            "http://localhost", self.client.base_url, self.root, self.root, real_orca_dir=self.source,
            standard_orca_dir=self.dest, spoolman_client_factory=lambda: self.client)
        self.controller._standard_orca_mirror_enabled = True

    def request(self, method, endpoint, payload=None):
        if method == "PATCH":
            self.assertTrue(endpoint.startswith("filament/"))
            self.assertEqual(list(payload), ["extra"])
            self.assertEqual(list(payload["extra"]), [PRESET_LINK_FIELD])
            self.writes.append(endpoint)
            self.records[int(endpoint.split("/")[1])]["extra"].update(payload["extra"])
            return {}
        self.assertEqual(method, "GET")
        if endpoint == "info":
            return {"version": self.version}
        if endpoint == "field/filament":
            return [{"key": PRESET_LINK_FIELD, "field_type": "text"}]
        if endpoint == "vendor":
            return []
        if endpoint == "spool":
            return copy.deepcopy(self.spools)
        if endpoint == "filament":
            return copy.deepcopy(list(self.records.values()))
        return copy.deepcopy(self.records[int(endpoint.split("/")[1])])

    def test_select_individual_and_batch_preserves_files_and_inventory(self):
        target = self.paths[101]
        data = json.loads(target.read_bytes())
        data["filament_id"] = None
        target.write_text(json.dumps(data), encoding="utf-8")
        files = {path: path.read_bytes() for path in self.dest.rglob("*") if path.is_file()}
        spools = copy.deepcopy(self.spools)
        ticket, rows = self.controller.preview_link_repairs()
        self.assertEqual(set(rows), {101, 102, 103})
        self.assertEqual(rows[101].current, "Old preset")
        self.assertEqual(rows[101].proposed, data["name"])
        self.assertEqual(self.writes, [])
        with self.assertRaises(gui.GUIError):
            self.controller.apply_link_repairs(ticket, {101}, False)
        backup, result = self.controller.apply_link_repairs(ticket, {101}, True)
        self.assertEqual(result, {101: "verified"})
        self.assertEqual(json.loads(backup.read_bytes())["repairs"][0]["current_raw"],
                         json.dumps("Old preset"))
        self.assertEqual(self.records[102]["extra"][PRESET_LINK_FIELD], json.dumps("Old preset"))
        with self.assertRaises(gui.GUIError):
            self.controller.apply_link_repairs(ticket, {101}, True)
        ticket, rows = self.controller.preview_link_repairs()
        self.assertEqual(set(rows), {102, 103})
        _, result = self.controller.apply_link_repairs(ticket, set(rows), True)
        self.assertEqual(result, {102: "verified", 103: "verified"})
        self.assertEqual(self.writes, ["filament/101", "filament/102", "filament/103"])
        self.assertEqual({path: path.read_bytes() for path in files}, files)
        self.assertEqual(self.spools, spools)
        self.assertTrue(all(record["extra"]["other"] == '"keep"' for record in self.records.values()))

    def test_reject_stale_preview_and_unverified_target(self):
        ticket, _ = self.controller.preview_link_repairs()
        self.records[101]["extra"][PRESET_LINK_FIELD] = '"changed externally"'
        with self.assertRaises(gui.GUIError):
            self.controller.apply_link_repairs(ticket, {101}, True)
        self.paths[102].unlink()
        payload = json.loads(self.paths[103].read_bytes())
        payload["filament_id"] = "foreign"
        self.paths[103].write_text(json.dumps(payload), encoding="utf-8")
        self.assertEqual(set(plan_repairs(self.client.inventory(), self.source, self.dest)), {101})
        self.assertEqual(self.writes, [])

    def test_older_server_and_last_moment_mismatch_are_read_only(self):
        self.version = "0.21.0"
        with self.assertRaises(gui.GUIError):
            self.controller.preview_link_repairs()
        self.assertEqual(self.client.replace_preset_link(101, '"different"', "New"), "changed")
        self.assertEqual(self.writes, [])

    def test_preview_escapes_values_and_requires_explicit_checkbox(self):
        ticket, repairs = self.controller.preview_link_repairs()
        html = gui._link_repair_page(ticket, repairs, "csrf", "en")
        self.assertIn("Old preset", html)
        self.assertIn('name="repair_101"', html)
        self.assertIn('name="confirm" value="yes" required', html)

    def test_backup_failure_prevents_all_writes(self):
        ticket, rows = self.controller.preview_link_repairs()
        with patch.object(gui, "backup_repairs", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.controller.apply_link_repairs(ticket, set(rows), True)
        self.assertEqual(self.writes, [])

    def test_post_write_verification_failure_is_reported_per_filament(self):
        ticket, rows = self.controller.preview_link_repairs()

        def request(method, endpoint, payload=None):
            if method == "PATCH" and endpoint == "filament/101":
                return {}  # Server acknowledges the request without saving it.
            return self.request(method, endpoint, payload)

        with patch.object(self.client, "_request", side_effect=request):
            _, results = self.controller.apply_link_repairs(ticket, set(rows), True)
        self.assertEqual(results, {101: "unverified", 102: "verified", 103: "verified"})
