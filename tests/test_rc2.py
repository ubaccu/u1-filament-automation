import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import test_flow_220 as flow_tests
from test_macro_contract import asset
from u1_filament_automation import gui, printer, standard_orca
from u1_filament_automation.orca_profile import complete_u1_variant


class ThermalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = flow_tests.load_flow()
        cls.flow = cls.module["FlowCalibrator"]

    def setUp(self):
        self.f = f = object.__new__(self.flow)
        self.tool = f._apa_owner = Mock()
        self.heater = self.tool.get_heater.return_value
        self.heater.target_temp = 220
        f._apa_chain_active = True
        f._apa_snapshot = (self.tool, .01, .04)
        f._abort_calibration = False
        f._printer = Mock()
        f._printer.is_shutdown.return_value = False
        f._toolhead = Mock()
        f._toolhead.get_extruder.return_value = self.tool
        f._gcode = Mock()
        self.set_temp = f._printer.lookup_object.return_value.set_temperature

    def finish(self, hold=True):
        self.f._finish_apa_sample(self.tool, dict(apa_chain_hold=hold, temp=220))

    def test_hold_during_every_discard(self):
        for _ in range(5):
            self.finish()
        self.set_temp.assert_not_called()
        scripts = self.f._gcode.run_script_from_command.call_args_list
        self.assertEqual(len(scripts), 5)
        for script in scripts:
            self.assertEqual(script.args[0].splitlines(), [
                "G4", "M106 S255", "G4 P3000", "M107",
                "INNER_CUTOFF_BASE_DISCARD",
                "INNER_ROUGHLY_CLEAN_NOZZLE_BASE_DISCARD ACTION=1",
                "INNER_DISCARD_FILAMENT_BASE_DISCARD"])

    def interrupted(self):
        with self.assertRaises(self.module["AbortCalibration"]):
            self.finish()
        self.set_temp.assert_not_called()

    def test_native_abort_shutdown_and_off(self):
        self.finish(False)
        for temp in (0, 160, 170, 230):
            self.heater.target_temp = temp
            self.interrupted()
        self.heater.target_temp = 220
        self.f._abort_calibration = True
        self.interrupted()
        self.f._abort_calibration = False
        self.f._printer.is_shutdown.return_value = True
        self.interrupted()
        self.f._gcode.run_script_from_command.assert_called_once_with(
            "INNER_FLOW_MEASURE_END_BASE_DISCARD")

    def test_wrong_tool_or_invalidated_reset(self):
        self.f._toolhead.get_extruder.return_value = Mock()
        self.interrupted()
        self.f._toolhead.get_extruder.return_value = self.tool
        self.f._apa_snapshot = None
        self.interrupted()
        self.f._gcode.run_script_from_command.assert_not_called()


class MirrorTests(unittest.TestCase):
    def setUp(self):
        self.data = dict(filament_type=["PLA"], pressure_advance=["0.010232"],
                         compatible_printers=["Snapmaker U1 (0.4 nozzle) - CUSTOM"])

    def test_detached_variant_and_local_values(self):
        data = dict(self.data, filament_printable=["1"], filament_extruder_compatibility=["2"])
        self.assertTrue(complete_u1_variant(data))
        self.assertEqual(data["filament_extruder_variant"], ["Direct Drive Standard"])
        self.assertEqual(data["filament_printable"], ["1"])
        self.assertEqual(data["filament_extruder_compatibility"], ["2"])
        self.assertFalse(complete_u1_variant(data))

    def test_unrelated_or_explicit_layout(self):
        for override in (dict(inherits="Custom"), dict(filament_extruder_variant=["High Flow"]),
                         dict(compatible_printers=["Other"]), dict(filament_type=["PA-CF"]),
                         dict(filament_self_index=["0", "1"])):
            self.assertFalse(complete_u1_variant(dict(self.data, **override)))

    def test_repair_managed_mirror_preserves_local_pa(self):
        with tempfile.TemporaryDirectory() as root:
            src, dst = Path(root)/"src", Path(root)/"dst"
            src.mkdir()
            dst.mkdir()
            path = src/"Pink.json"
            path.write_text(json.dumps(dict(self.data, name="Pink", filament_settings_id=["Pink"])))
            def sync():
                standard_orca.apply_standard_orca_mirror(
                    standard_orca.plan_standard_orca_mirror(src, dst, "Pink"))
            with patch.object(standard_orca, "complete_u1_variant", return_value=False):
                sync()
            target = dst/path.name
            local = dict(json.loads(target.read_text()), filament_flow_ratio=["0.97"],
                         adaptive_pressure_advance_model=["five calibrated points"])
            target.write_text(json.dumps(local))
            sync()
            self.assertEqual(json.loads(target.read_text()),
                             dict(local, filament_extruder_variant=["Direct Drive Standard"]))


class RcUpdateTests(unittest.TestCase):
    def test_rc1_upgrade_and_failed_verification(self):
        for version in ("RC1_220", "RC2_220"):
            self.check_update(version)

    def check_update(self, version):
        for fail in (True, False):
            with tempfile.TemporaryDirectory() as root:
                t = printer.Candidate220Sandbox(Path(root))
                t.seed_stock_if_missing()
                t.seed_config_if_missing()
                old = b"# synthetic previous calibrator\n"
                t.path.write_bytes(old)
                macro = asset("adaptive_pa_macro_220.cfg")
                t.path_for(printer.ADAPTIVE_PA_MACRO_PATH).write_bytes(macro)
                with patch.object(printer, version, printer.sha256_bytes(old)):
                    before = printer.inspect_calibrator(t)
                    if fail:
                        with patch.object(printer, "inspect_calibrator", return_value=before):
                            with self.assertRaisesRegex(printer.PrinterInstallError, "Verifica finale"):
                                printer.install_printer_setup(t)
                        self.assertEqual(t.read_bytes(), old)
                    else:
                        result = printer.install_printer_setup(t)
                        self.assertEqual(len(result.writes), 1)
                        self.assertEqual(Path(result.writes[0].backup_path).read_bytes(), old)
                        self.assertFalse(printer.plan_printer_setup(t).changes_required)
                self.assertEqual(t.read_path_bytes(printer.ADAPTIVE_PA_MACRO_PATH), macro)


class SpoolTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.client = Mock()
        self.c = gui.CalibrationController("http://localhost", "http://localhost", root, root,
            real_orca_dir=root, spoolman_client_factory=lambda: self.client)

    def test_offline_preview(self):
        self.client.inventory.side_effect = gui.ServiceError("offline")
        for lang in ("it", "en"):
            self.c.language = Mock(return_value=lang)
            with self.assertRaisesRegex(gui.GUIError, "Docker"):
                self.c.prepare_spool_creation(Mock())
        self.client.create_spool.assert_not_called()

    def test_duplicate_preview_and_confirmation(self):
        plan = Mock(profile_name="Pink", base_profile="Base")
        path = self.c.system_dir/"Base.json"
        path.write_text("{}")
        with patch.object(gui, "base_profile_path", return_value=path), \
             patch.object(gui, "plan_spool_creation", return_value=plan), \
             patch.object(gui, "create_spool_from_plan") as create, \
             patch.object(gui, "sync_profiles"), patch.object(gui, "find_profile_path", return_value=path), \
             patch.object(self.c, "_mirror_standard_orca_profile", return_value=None), \
             patch.object(self.c, "_accept_inventory"):
            ticket = self.c.prepare_spool_creation(plan.request).ticket
            self.assertEqual(self.c.prepare_spool_creation(plan.request).ticket, ticket)
            self.client.inventory.side_effect = TimeoutError()
            with self.assertRaisesRegex(gui.GUIError, "Docker"):
                self.c.create_prepared_spool(ticket)
            self.client.inventory.side_effect = None
            receipt = self.c.create_prepared_spool(ticket)
            self.assertIs(receipt, self.c.create_prepared_spool(ticket))
            create.assert_called_once()
