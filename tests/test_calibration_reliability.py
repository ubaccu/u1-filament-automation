import json
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import urlencode

from u1_filament_automation import gui
from u1_filament_automation.pa import PAResult, PASuite, POINT_ORDER
from u1_filament_automation.pa_profile import (
    CalibrationIdentity, PAProfileError, adaptive_pa_values, update_pa_profile,
)
from u1_filament_automation.printer import PrinterInstallError, PrinterSafetyStatus
from u1_filament_automation.standard_orca import (
    apply_standard_orca_mirror, plan_standard_orca_mirror,
    set_standard_orca_mirror_enabled,
)

READY = PrinterSafetyStatus("ready", "standby", False, "Idle", "0")
COOLDOWN = PrinterSafetyStatus("ready", "standby", False, "Printing", "4")
PRINTING = PrinterSafetyStatus("ready", "printing", True, "Printing", "4")
SUITE = PASuite(tuple(PAResult(p, .0115 + i * .0001, 4+i, 2000+i*1000)
                      for i, p in enumerate(POINT_ORDER)))


class CalibrationReliability(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.src, self.dst = (root / n / "user/default/filament"
                              for n in ("Snapmaker_Orca", "OrcaSlicer"))
        self.src.mkdir(parents=True)
        self.dst.mkdir(parents=True)
        set_standard_orca_mirror_enabled(self.dst, True)
        self.c = gui.CalibrationController(
            "http://127.0.0.1:1", "", root/"sandbox", root/"system",
            real_orca_dir=self.src, standard_orca_dir=self.dst,
        )
        self.names = ("ELEGOO PLA CMYK Rilievo Magenta @Snapmaker U1 (0.4 nozzle)",
                      "ELEGOO PLA CMYK Rilievo Cyano @Snapmaker U1 (0.4 nozzle)")
        self.selections = tuple(gui.CalibrationSelection(
            name, i+1, i, 215, gui.VALIDATED_U1_ENVELOPE)
            for i, name in enumerate(self.names))
        self.selection = self.selections[0]
        self.name = self.names[0]
        self.source = self.src / (self.name + ".json")
        self.target = self.dst / self.source.name
        self.original = dict(name=self.name, filament_settings_id=[self.name],
                             filament_colour=["#EC008C"], filament_flow_ratio=["0.98"])
        self.source.write_text(json.dumps(self.original))
        apply_standard_orca_mirror(plan_standard_orca_mirror(self.src,self.dst,self.name))

    def test_single_success_verified_in_both_with_local_flow(self):
        self.target.write_text(json.dumps(dict(self.original, filament_flow_ratio=["0.96"])))
        self.assertTrue(self.c._complete_calibration(self.selection, SUITE, 123))
        self.assertEqual(self.c.snapshot().state, "completed")
        self.assertIn("PA verified in both", gui._status(self.c, "en", "test-token"))
        self.assertEqual(json.loads(self.target.read_bytes()),
                         dict(self.original, filament_flow_ratio=["0.96"], **adaptive_pa_values(SUITE)))

    def test_http_retry_copies_only_pa_and_does_not_send_gcode(self):
        self.source.write_text(json.dumps(dict(self.original, filament_colour=["#111111"])))
        target = dict(self.original, filament_colour=["#222222"], filament_flow_ratio=["0.96"])
        self.target.write_text(json.dumps(target))
        self.assertFalse(self.c._complete_calibration(self.selection, SUITE, 123))
        self.assertEqual(self.c.snapshot().state, "mirror_pending")
        self.assertEqual(json.loads(self.target.read_bytes()), target)
        source = self.source.read_bytes()
        server = ThreadingHTTPServer(("127.0.0.1",0), gui._handler(self.c,"test-token"))
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)
        conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        self.addCleanup(conn.close)
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        with patch.object(gui, "MoonrakerClient") as moonraker:
            conn.request("GET", "/status")
            response = conn.getresponse()
            self.assertIn(b"retry-calibration-mirror",response.read())
            conn.request("POST","/retry-calibration-mirror",urlencode({"token":"wrong"}),headers)
            response = conn.getresponse()
            self.assertEqual(response.status,400)
            response.read()
            self.assertEqual(json.loads(self.target.read_bytes()), target)
            conn.request("POST","/retry-calibration-mirror",urlencode({"token":"test-token"}),headers)
            response = conn.getresponse()
            self.assertEqual((response.status,response.getheader("Location")),(303,"/status"))
            response.read()
            moonraker.assert_not_called()
        self.assertEqual(self.c.snapshot().state,"completed")
        self.assertEqual(source,self.source.read_bytes())
        self.assertEqual(json.loads(self.target.read_bytes()),dict(target,**adaptive_pa_values(SUITE)))

    def test_mirror_disabled_only_confirms_snapmaker(self):
        self.c.disable_standard_orca_mirror()
        before = self.target.read_bytes()
        self.assertTrue(self.c._complete_calibration(self.selection, SUITE, 123))
        self.assertEqual(self.target.read_bytes(), before)
        self.assertIn("Snapmaker Orca profile was updated", gui._status(self.c, "en"))
        self.assertNotIn("PA verified in both", gui._status(self.c, "en"))

    def test_unchanged_target_fast_path_on_explicit_pa_import_leaves_colour(self):
        self.source.write_text(json.dumps(dict(self.original, filament_colour=["#111111"],
                                               **adaptive_pa_values(SUITE))))
        plan = plan_standard_orca_mirror(self.src,self.dst,self.name,import_pa=True)
        apply_standard_orca_mirror(plan)
        self.assertEqual(json.loads(self.target.read_bytes()),
                         dict(self.original, **adaptive_pa_values(SUITE)))

    def test_retry_rejects_replaced_source_and_leaves_target_untouched(self):
        self.source.write_text(json.dumps(dict(self.original, filament_colour=["#111111"])))
        self.target.write_text(json.dumps(dict(self.original, filament_colour=["#222222"])))
        self.assertFalse(self.c._complete_calibration(self.selection,SUITE,123))
        target = self.target.read_bytes()
        self.source.write_text(json.dumps(dict(self.original, **adaptive_pa_values(SUITE))))
        data = json.loads(self.source.read_bytes())
        data["pressure_advance"] = ["0.9"]
        self.source.write_text(json.dumps(data))
        self.c.retry_calibration_mirror()
        self.assertEqual(self.c.snapshot().state,"mirror_pending")
        self.assertEqual(self.target.read_bytes(),target)

    def test_duplicate_names_report_both_files_before_any_printer_access(self):
        bad = self.src / (self.names[1]+".json")
        bad.write_bytes(self.source.read_bytes())
        with patch.object(gui,"MoonrakerClient") as moonraker:
            with self.assertRaises(PAProfileError) as caught:
                self.c.start_batch(self.selections)
            moonraker.assert_not_called()
        self.assertIn(self.source.name,str(caught.exception))
        self.assertIn(bad.name,str(caught.exception))

    def test_mismatched_cyano_name_never_gets_magenta_pa(self):
        self.source.write_text(json.dumps(dict(self.original,name=self.names[1])))
        before = self.source.read_bytes()
        with self.assertRaises(PAProfileError):
            self.c._complete_calibration(self.selection,SUITE,123)
        self.assertEqual(before,self.source.read_bytes())
        self.assertFalse((self.src/".u1fa").exists())

    def test_waits_only_between_spools_then_checks_safety_again(self):
        second = self.src / (self.names[1]+".json")
        second.write_text(json.dumps(dict(self.original,name=self.names[1],
                                          filament_settings_id=[self.names[1]])))
        with patch.object(gui,"MoonrakerClient") as moonraker, patch.object(gui.time,"sleep") as sleep, patch.object(self.c,"_run_job",return_value=True) as run:
            client = moonraker.return_value
            client.safety_status.side_effect = [READY,COOLDOWN,READY,READY]
            client.gcode_store.return_value = []
            self.c._run_batch(self.selections)
            self.assertEqual(run.call_count,2)
            self.assertEqual(client.safety_status.call_count,4)
            sleep.assert_called_once()

    def test_real_print_never_waits_or_starts_next_spool(self):
        client = Mock()
        client.safety_status.side_effect = [COOLDOWN,PRINTING]
        with patch.object(gui.time,"sleep") as sleep:
            with self.assertRaises(PrinterInstallError):
                self.c._wait_between_spools(client)
            sleep.assert_called_once()
        client.run_gcode.assert_not_called()

    def test_wait_is_bounded(self):
        client = Mock()
        client.safety_status.return_value = COOLDOWN
        with patch.object(gui.time,"monotonic",side_effect=[0,90]), patch.object(gui.time,"sleep") as sleep:
            with self.assertRaisesRegex(PrinterInstallError,"90 secondi"):
                self.c._wait_between_spools(client)
            sleep.assert_not_called()

    def test_concurrent_rewrite_is_not_rolled_back_over_new_bytes(self):
        real_chmod = gui.os.chmod
        replacement = dict(self.original, filament_flow_ratio=["0.99"])
        def concurrent(path, mode, **kwargs):
            real_chmod(path, mode, **kwargs)
            if str(path).endswith(".tmp"):
                self.source.write_text(json.dumps(replacement))
        with patch.object(gui.os,"chmod",side_effect=concurrent):
            with self.assertRaisesRegex(PAProfileError,"profilo è cambiato"):
                update_pa_profile(self.src,self.name,CalibrationIdentity(),SUITE,
                                  apply=True,verify_identity=True)
        self.assertEqual(json.loads(self.source.read_bytes()),replacement)

    def test_legacy_warning_checks_only_known_macos_agent(self):
        self.c.legacy_mac_sync_loaded = True
        self.assertIn("legacy Spoolman",gui._home(self.c,"test-token",language="en"))
        with (
            patch.object(gui.sys, "platform", "darwin"),
            patch.object(gui.os, "getuid", return_value=501, create=True),
            patch.object(gui.subprocess, "run") as run,
        ):
            run.return_value.returncode = 0
            self.assertTrue(gui._legacy_mac_sync_loaded())
            self.assertEqual(run.call_args.args[0][:2],["/bin/launchctl","print"])
            self.assertEqual(run.call_args.args[0][-1], "gui/501/com.ivan.spoolman-orca-sync")


if __name__ == "__main__":
    unittest.main()
