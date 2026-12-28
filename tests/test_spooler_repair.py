import copy
import json
import tempfile
import threading
import urllib.parse
import urllib.request
import unittest
from pathlib import Path
from unittest.mock import patch

from u1_filament_automation import gui
from u1_filament_automation.spoolman import PRESET_LINK_FIELD, SpoolmanClient
from u1_filament_automation.spooler_repair import audit_links, plan_repairs
from u1_filament_automation.standard_orca import (
    apply_standard_orca_mirror,
    plan_standard_orca_mirror,
    set_spooler_linking,
    set_standard_orca_mirror_enabled,
    spooler_linking_enabled,
)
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
        for index, color in enumerate(("White", "Purple", "Teal"), 101):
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

    def preview_repairs(self):
        ticket, rows, supported = self.controller.preview_link_repairs()
        self.assertTrue(supported)
        return ticket, {entry.filament_id: entry.repair
                        for entry in rows if entry.repair is not None}

    def test_select_individual_and_batch_preserves_files_and_inventory(self):
        target = self.paths[101]
        data = json.loads(target.read_bytes())
        data["filament_id"] = None
        target.write_text(json.dumps(data), encoding="utf-8")
        files = {path: path.read_bytes() for path in self.dest.rglob("*") if path.is_file()}
        spools = copy.deepcopy(self.spools)
        ticket, rows = self.preview_repairs()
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
        ticket, rows = self.preview_repairs()
        self.assertEqual(set(rows), {102, 103})
        _, result = self.controller.apply_link_repairs(ticket, set(rows), True)
        self.assertEqual(result, {102: "verified", 103: "verified"})
        self.assertEqual(self.writes, ["filament/101", "filament/102", "filament/103"])
        self.assertEqual({path: path.read_bytes() for path in files}, files)
        self.assertEqual(self.spools, spools)
        self.assertTrue(all(record["extra"]["other"] == '"keep"' for record in self.records.values()))

    def test_reject_stale_preview_and_unverified_target(self):
        ticket, _ = self.preview_repairs()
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
        ticket, checks, supported = self.controller.preview_link_repairs()
        self.assertFalse(supported)
        self.assertEqual(ticket, "")
        self.assertTrue(all(entry.status == "incorrect" for entry in checks))
        page = gui._link_repair_page(ticket, checks, supported, "csrf", "en")
        self.assertIn("Repair requires Spoolman 0.22", page)
        self.assertNotIn('name="repair_101"', page)
        with self.assertRaises(gui.GUIError):
            self.controller.apply_link_repairs(ticket, {101}, True)
        self.assertEqual(self.client.replace_preset_link(101, '"different"', "New"), "changed")
        self.assertEqual(self.writes, [])

    def test_preview_escapes_values_and_requires_explicit_checkbox(self):
        self.records[101]["extra"][PRESET_LINK_FIELD] = json.dumps("<Old preset>")
        ticket, checks, supported = self.controller.preview_link_repairs()
        html = gui._link_repair_page(ticket, checks, supported, "csrf", "en")
        self.assertIn("&lt;Old preset&gt;", html)
        self.assertNotIn("<Old preset>", html)
        self.assertIn('name="repair_101"', html)
        self.assertIn('name="confirm" value="yes" required', html)

    def test_backup_failure_prevents_all_writes(self):
        ticket, rows = self.preview_repairs()
        with patch.object(gui, "backup_repairs", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.controller.apply_link_repairs(ticket, set(rows), True)
        self.assertEqual(self.writes, [])

    def test_post_write_verification_failure_is_reported_per_filament(self):
        ticket, rows = self.preview_repairs()

        def request(method, endpoint, payload=None):
            if method == "PATCH" and endpoint == "filament/101":
                return {}  # Server acknowledges the request without saving it.
            return self.request(method, endpoint, payload)

        with patch.object(self.client, "_request", side_effect=request):
            _, results = self.controller.apply_link_repairs(ticket, set(rows), True)
        self.assertEqual(results, {101: "unverified", 102: "verified", 103: "verified"})


    def audit_by_id(self):
        return {entry.filament_id: entry
                for entry in audit_links(self.client.inventory(), self.source, self.dest)}

    def test_white_blank_optional_id_malformed_absent_and_null(self):
        # The standard Orca copy is a tracked preset in filament/base.
        # Spoolman ID does not depend on the optional Orca-specific filament ID.
        path = self.paths[101]
        self.assertEqual(path.parent.name, "base")
        original = json.loads(path.read_bytes())
        self.records[101]["extra"][PRESET_LINK_FIELD] = json.dumps("Generic PLA")
        for missing in ("absent", None, ""):
            with self.subTest(filament_id=missing):
                target = dict(original)
                if missing == "absent":
                    target.pop("filament_id")
                else:
                    target["filament_id"] = missing
                path.write_text(json.dumps(target), encoding="utf-8")
                row = self.audit_by_id()[101]
                self.assertEqual(row.status, "incorrect")
                self.assertEqual(row.repair.current, "Generic PLA")
                self.assertEqual(row.repair.proposed, original["name"])
        for bad in ("foreign", [], 1):
            with self.subTest(filament_id=bad):
                path.write_text(json.dumps(dict(original, filament_id=bad)), encoding="utf-8")
                self.assertEqual(self.audit_by_id()[101].status, "unverifiable")
        path.write_text(json.dumps(dict(original, filament_id="")), encoding="utf-8")
        ticket, repairs = self.preview_repairs()
        self.assertIn(101, repairs)
        _, result = self.controller.apply_link_repairs(ticket, {101}, True)
        self.assertEqual(result, {101: "verified"})
        self.assertEqual(self.writes, ["filament/101"])
        self.assertEqual(json.loads(path.read_bytes())["filament_id"], "")

    def test_all_inventory_records_and_four_statuses_through_browser_entry_point(self):
        self.spools.pop(0)  # No spool is assigned to the White filament.
        self.records[102]["extra"][PRESET_LINK_FIELD] = json.dumps(
            json.loads(self.paths[102].read_bytes())["name"])
        self.paths[103].unlink()
        for key in (104, 105):
            self.records[key] = {"id": key, "name": "Duplicate", "material": "PLA",
                                 "vendor": {"name": "Test Vendor"}}
        cases = {101: "incorrect", 102: "correct", 103: "unverifiable",
                 104: "ambiguous", 105: "ambiguous"}
        self.assertEqual({key: row.status for key, row in self.audit_by_id().items()}, cases)
        server = gui.ThreadingHTTPServer(("127.0.0.1", 0), gui._handler(self.controller, "csrf"))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        body = urllib.parse.urlencode({"token": "csrf"}).encode("ascii")
        with urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/standard-orca/check-links",
                                    data=body, timeout=5) as response:
            html = response.read().decode()
        for label in ("Collegamenti errati (1)", "Collegamenti corretti (1)",
                      "Collegamenti non verificabili (1)", "Collegamenti ambigui (2)"):
            self.assertIn(label, html)
        self.assertIn('name="repair_101"', html)
        for key in (102, 103, 104, 105):
            self.assertNotIn(f'name="repair_{key}"', html)
        self.assertEqual(self.writes, [])

    def test_advanced_spooler_options_are_collapsed_and_manual_check_stays_visible(self):
        set_standard_orca_mirror_enabled(self.dest, True)
        for enabled in (False, True):
            set_spooler_linking(self.dest, self.client.base_url, enabled)
            for lang, title, active in (("it", "Opzioni avanzate", "Collegamento automatico attivo"),
                                        ("en", "Advanced options", "Automatic linking enabled")):
                page = gui._standard_orca_page(self.controller, "csrf", language=lang)
                visible, rest = page.split('<details id="spooler-options">')
                advanced, footer = rest.split("</details>", 1)
                self.assertIn('action="/standard-orca/check-links"', visible)
                self.assertIn("<summary>" + title, advanced)
                self.assertEqual(active in advanced, enabled)
                self.assertNotIn("/standard-orca/link-spooler", visible + footer)
                self.assertIn('action="/standard-orca/link-spooler"', advanced)
                self.assertIn(f'name="enable" value="{int(not enabled)}"', advanced)
                self.assertIn('name="token" value="csrf"', advanced)
                self.assertEqual(spooler_linking_enabled(self.dest, self.client.base_url), enabled)
                self.assertFalse(self.writes)

    def test_manual_audit_is_visible_and_read_only_with_automatic_linking_off_and_on(self):
        set_standard_orca_mirror_enabled(self.dest, True)
        server = gui.ThreadingHTTPServer(("127.0.0.1", 0), gui._handler(self.controller, "csrf"))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/standard-orca"
        payload = urllib.parse.urlencode({"token": "csrf"}).encode("ascii")
        for automatic, label in ((False, "Collega automaticamente i filamenti a Spooler"),
                                 (True, "Disattiva collegamento automatico Spooler")):
            with self.subTest(automatic=automatic):
                set_spooler_linking(self.dest, self.client.base_url, automatic)
                files_before = {path: path.read_bytes() for path in self.dest.rglob("*")
                                if path.is_file()}
                with urllib.request.urlopen(url, timeout=5) as response:
                    page = response.read().decode()
                self.assertIn('action="/standard-orca/check-links"', page)
                self.assertIn("Verifica tutti i collegamenti", page)
                self.assertIn(label, page)
                with urllib.request.urlopen(url + "/check-links", data=payload, timeout=5) as response:
                    audit = response.read().decode()
                self.assertIn("Collegamenti errati (3)", audit)
                self.assertIn('name="repair_101"', audit)
                self.assertEqual(self.writes, [])
                self.assertEqual(spooler_linking_enabled(self.dest, self.client.base_url), automatic)
                self.assertEqual({path: path.read_bytes() for path in self.dest.rglob("*")
                                  if path.is_file()}, files_before)

    def test_ambiguous_mirror_target_or_source_is_read_only(self):
        target = self.paths[101]
        (self.dest / target.name).write_bytes(target.read_bytes())
        self.assertEqual(self.audit_by_id()[101].status, "ambiguous")
        (self.dest / target.name).unlink()
        source_path = self.source / target.name
        (self.source / "another-source.json").write_bytes(source_path.read_bytes())
        self.assertEqual(self.audit_by_id()[101].status, "ambiguous")
        self.assertEqual(self.writes, [])

    def test_mismatched_nested_spool_identity_never_repairs(self):
        self.spools[0]["filament"] = dict(self.records[101], name="Another White")
        self.assertEqual(self.audit_by_id()[101].status, "ambiguous")
        self.assertEqual(self.writes, [])

    def test_source_folder_switch_invalidates_repair_ticket(self):
        ticket, _ = self.preview_repairs()
        self.controller.real_orca_dir = self.root / "other-source"
        with self.assertRaises(gui.GUIError):
            self.controller.apply_link_repairs(ticket, {101}, True)
        self.assertEqual(self.writes, [])
