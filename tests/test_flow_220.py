"""Run the packaged Klipper handler with simulated printer objects only."""
import ast
import logging
import os
import pathlib
import random
import time
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, call, patch

from u1_filament_automation import printer as p
import test_macro_contract as contracts
from test_macro_contract import PAIRS, asset, stock220


def load_flow():
    # Keep the actual command, cleanup and native reset code. Klipper-specific
    # imports and the math/sensor backend are unavailable on desktop runners.
    tree = ast.parse(asset("flow_calibrator_220_candidate.py"))
    tree.body = [node for node in tree.body if not isinstance(node, ast.ImportFrom)
                 and not (isinstance(node, ast.Import) and
                          any(alias.name in ("queuefile", "numpy") for alias in node.names))]
    namespace = dict(logging=logging, os=os, pathlib=pathlib, random=random, time=time)
    exec(compile(tree, "flow_calibrator_220_candidate.py", "exec"), namespace)
    return namespace


class CandidateTest(unittest.TestCase):
    def test_apa_thermal_sequence(self):
        f = self.flow
        del f._measure_k  # exercise real sampling and cleanup, simulate sensors
        tool = self.objects["extruder2"]
        f._toolhead.get_extruder.return_value = tool
        f._printer.is_shutdown.return_value = False
        f.start_measure_acceleration_time = Mock()
        coil = self.objects["inductance_coil extruder2"].sensor
        coil.start_internal_client.return_value.get_samples.return_value = ([], [])
        f._prepare_phase = Mock()
        f._extrude_loop = Mock()
        f._flow_calc_client = Mock()

        def factor(*args, **kwargs):
            area = .02 - f._prepare_phase.call_args.args[1]
            return (area, area) if kwargs.get("calc_mode") else area

        def heat(heater, target, *args):
            self.assertIs(heater, tool.get_heater())
            heater.target_temp = target
            trace.append(target)

        def script(commands):
            for line in commands.splitlines():
                trace.append(line)
                if line == "INNER_FLOW_MEASURE_END_BASE_DISCARD":
                    trace.append(170)
                if line == "INNER_FLOW_CALIB_END_BASE_DISCARD":
                    trace.extend([170, 0])

        f._flow_calc_client.calc_flow_factor.side_effect = factor
        self.heaters.set_temperature.side_effect = heat
        f._gcode.run_script_from_command.side_effect = script
        for temp, variant in [(220, "standard"), (235, "high_flow")]:
            tool.nozzle_volume_type = variant
            trace = []
            f._extrude_loop.reset_mock()
            for cell in range(5):
                self.command(TEMP=temp, CHAIN_LAST=int(cell == 4), APA_STABILIZE=1.5)
                if cell < 4:
                    self.assertNotIn(170, trace)
                    self.assertNotIn(0, trace)
            end = trace.index("INNER_FLOW_CALIB_END_BASE_DISCARD")
            self.assertEqual(trace.count("INNER_FLOW_CALIB_END_BASE_DISCARD"), 1)
            self.assertEqual(trace[end+1:end+3], [170, 0])
            self.assertEqual({v for v in trace[:end] if isinstance(v, (int, float))}, {temp})
            self.assertFalse(any(str(v).startswith(("M104", "M109", "SET_HEATER"))
                                 for v in trace[:end]))
            self.assertGreater(f._extrude_loop.call_count, 5)
            self.assertEqual(trace[:end].count("INNER_DISCARD_FILAMENT_BASE_DISCARD"),
                             f._extrude_loop.call_count)

    @classmethod
    def setUpClass(cls):
        cls.module = load_flow()

    def setUp(self):
        flow = self.module["FlowCalibrator"]
        f = self.flow = object.__new__(flow)
        f._apa_busy = f._apa_chain_active = f._debug_mode = False
        f._manual_tool = None
        f._apa_owner = f._apa_heating = f._apa_snapshot = None
        f._env = self.module["DEFAULT_ENV"].copy()
        f._current_k = self.module["DEFAULT_K"].copy()
        f._save_config = Mock()
        f._printer = Mock(config_error=LookupError)
        f._toolhead = Mock()
        f._gcode = Mock()
        f._task_config = Mock()
        f._task_config.get_status.return_value = dict(
            filament_vendor=["Vendor"]*4, filament_type=["PLA"]*4,
            filament_sub_type=["Basic"]*4, filament_soft=[False]*4)
        f._filament_parameters = Mock()
        f._filament_parameters.get_filament_parameters.return_value = dict(
            print_temp=220, accel=500, slow_v=1, fast_v=5, flow_k_min=.005,
            flow_k_max=.04, flow_k=.02, max_flow_k=.1, is_soft=False)
        f._filament_parameters.get_flow_k.return_value = .035
        self.heaters = Mock()
        self.objects = dict(heaters=self.heaters, print_task_config=f._task_config,
                            filament_parameters=f._filament_parameters)
        f._printer.lookup_object.side_effect = self.objects.get
        for index, name in enumerate(("extruder", "extruder1", "extruder2", "extruder3")):
            tool = Mock(extruder_index=index, nozzle_volume_type="standard", nozzle_diameter=.4)
            tool.get_name.return_value = name
            tool.get_extruder_activate_status.return_value = [(0, 0)]
            tool.extruder_stepper.pressure_advance = .027
            tool.extruder_stepper.pressure_advance_smooth_time = .041
            self.objects[name] = tool
            self.objects["inductance_coil " + name] = Mock()
        self.tool = self.objects["extruder"]
        f._toolhead.get_extruder.return_value = self.tool
        f._measure_k = Mock(side_effect=lambda tool, coil, k, params, directory: .02-k)
        f._calculate_linear_fitting_zero_crossing = Mock(return_value=.021)
        f._calculate_os_linear_fitting_zero_crossing = Mock(return_value=(.022, .023))

    def command(self, **params):
        args = dict(FORCE=1, CHAIN=1, CHAIN_LAST=1, APA_MEASURE_ONLY=1)
        args.update(params)
        g = Mock()
        g.error.side_effect = lambda message, **kw: RuntimeError(message)
        for getter in (g.get, g.get_int, g.get_float):
            getter.side_effect = lambda key, default=None, **kw: args.get(key, default)
        self.flow.cmd_FLOW_CALIBRATE(g)
        return g

    def test_auto_algorithms_and_chain(self):
        f = self.flow
        for name in ("extruder", "extruder1", "extruder2", "extruder3"):
            tool = self.objects[name]
            f._toolhead.get_extruder.return_value = tool
            for high in (False, True):
                tool.nozzle_volume_type = "high_flow" if high else "standard"
                f._printer.send_event.reset_mock()
                for point in range(5):
                    self.command(CHAIN_LAST=int(point == 4), APA_STABILIZE=1.5)
                    params = f._measure_k.call_args.args[3]
                    self.assertEqual(params["calc_mode"], int(high))
                    self.assertEqual(params["apa_stabilize_time"], 1.5)
                    self.assertEqual(f._apa_chain_active, point < 4)
                    tool.extruder_stepper._set_pressure_advance.assert_called_with(.027, .041)
                self.assertEqual(f._printer.send_event.call_args_list,
                                 [call("flow_calibration:begin"), call("flow_calibration:end")])
        f._save_config.assert_not_called()
        self.assertEqual(f._current_k, self.module["DEFAULT_K"])

    @unittest.skipUnless(contracts.jinja2, "Requires Jinja2 for Klipper rendering")
    def test_rendered_ultra_to_candidate_handler(self):
        renderer = contracts.RenderMacro()
        for index in range(4):
            tool = self.objects["extruder" + (str(index) if index else "")]
            self.flow._toolhead.get_extruder.return_value = tool
            for cell in renderer.simulate(contracts.CANDIDATE, index):
                arguments = {key: float(value) if "." in value else int(value)
                             for key, value in cell.items()}
                self.command(**arguments)
                self.assertEqual(self.flow._measure_k.call_args.args[3]["loop"], 6)
            self.assertFalse(self.flow._apa_chain_active)
        self.flow._save_config.assert_not_called()

    def test_manual_sensor_error_and_reset(self):
        f = self.flow
        with tempfile.TemporaryDirectory() as root:
            self.objects["virtual_sdcard"] = Mock(sdcard_dirname=root)
            g = Mock()
            g.get.side_effect = g.get_int.side_effect = g.get_float.side_effect = (
                lambda key, default=None, **kw: default)
            g.error.side_effect = lambda message: RuntimeError(message)
            f._measure_k.side_effect = ValueError("sensor")
            with self.assertRaisesRegex(ValueError, "sensor"):
                f.cmd_FLOW_MEASURE_K(g)
            self.tool.extruder_stepper._set_pressure_advance.assert_called_with(.027, .041)
            self.heaters.set_temperature.assert_called_with(self.tool.get_heater(), 0)

            def reset(*args):
                f.reset_calibrate_k(0)
                raise self.module["AbortCalibration"]("reset")

            f._measure_k.side_effect = reset
            with self.assertRaisesRegex(RuntimeError, "invalidated"):
                f.cmd_FLOW_MEASURE_K(g)
            self.tool.extruder_stepper._set_pressure_advance.assert_called_with(
                .035, self.tool.extruder_stepper.config_smooth_time)
            self.heaters.set_temperature.assert_called_with(self.tool.get_heater(), 0)

    def test_native_persistence(self):
        self.command(CHAIN=0, APA_MEASURE_ONLY=0)
        self.assertEqual(self.flow._current_k["extruder"], .021)
        self.flow._save_config.assert_called_once()

    def test_reset_during_measurement(self):
        f = self.flow
        def reset(*args):
            f.reset_calibrate_k(0)
            raise self.module["AbortCalibration"]("reset")
        f._measure_k.side_effect = reset
        with self.assertRaises(RuntimeError):
            self.command(CHAIN_LAST=0)
        self.tool.extruder_stepper._set_pressure_advance.assert_called_once_with(
            .035, self.tool.extruder_stepper.config_smooth_time)
        self.assertEqual(f._current_k["extruder"], .035)
        self.assertFalse(f._apa_chain_active)
        self.heaters.set_temperature.assert_called_with(self.tool.get_heater(), 0)

    def test_other_nozzle_reset_does_not_invalidate_snapshot(self):
        f = self.flow
        def reset(tool, coil, k, params, directory):
            f.reset_calibrate_k(3)
            return .02-k
        f._measure_k.side_effect = reset
        self.command()
        self.tool.extruder_stepper._set_pressure_advance.assert_called_with(.027, .041)
        self.assertEqual(f._current_k["extruder3"], .035)

    def test_error_closes_chain_and_restores_pa(self):
        f = self.flow
        self.command(CHAIN_LAST=0)
        f._measure_k.side_effect = ValueError("sensor unavailable")
        with self.assertRaisesRegex(RuntimeError, "sensor unavailable"):
            self.command(CHAIN_LAST=0)
        self.assertFalse(f._apa_chain_active)
        self.assertFalse(f._apa_busy)
        self.heaters.set_temperature.assert_called_with(self.tool.get_heater(), 0)
        self.tool.extruder_stepper._set_pressure_advance.assert_called_with(.027, .041)
        f._save_config.assert_not_called()

    def test_change_tool_between_cells_never_moves_wrong_tool(self):
        f = self.flow
        self.command(CHAIN_LAST=0)
        f._toolhead.get_extruder.return_value = self.objects["extruder2"]
        f._gcode.reset_mock()
        with self.assertRaisesRegex(RuntimeError, "tool changed"):
            self.command()
        f._gcode.run_script_from_command.assert_not_called()
        self.heaters.set_temperature.assert_called_with(self.tool.get_heater(), 0)
        self.assertFalse(f._apa_chain_active)

    def test_cancel_between_cells_turns_off_owner_without_parking(self):
        self.command(CHAIN_LAST=0)
        self.flow._gcode.reset_mock()
        self.flow._handle_cancel_print()
        self.flow._gcode.run_script_from_command.assert_not_called()
        self.assertFalse(self.flow._apa_chain_active)
        self.heaters.set_temperature.assert_called_with(self.tool.get_heater(), 0)

    def test_reset_between_cells_ends_chain(self):
        self.command(CHAIN_LAST=0)
        self.flow.reset_calibrate_k(0)
        self.assertFalse(self.flow._apa_chain_active)
        self.assertEqual(self.flow._current_k["extruder"], .035)
        self.heaters.set_temperature.assert_called_with(self.tool.get_heater(), 0)

    def test_failed_activation_prevents_heating(self):
        self.tool.get_extruder_activate_status.return_value = [(0, 1)]
        with self.assertRaisesRegex(RuntimeError, "not available"):
            self.command()
        self.heaters.set_temperature.assert_not_called()
        self.flow._measure_k.assert_not_called()

    def test_manual_close_is_idempotent(self):
        self.command(CHAIN_LAST=0)
        for _ in range(2):
            self.flow.cmd_FLOW_CHAIN_CLOSE(Mock())
        self.flow._printer.send_event.assert_called_with("flow_calibration:end")
        self.assertEqual(self.flow._printer.send_event.call_count, 2)
        self.assertFalse(self.flow._apa_chain_active)


class InstallerTest(unittest.TestCase):
    def target(self, cls=p.LocalPrinterTarget):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        target = cls(Path(directory.name))
        target.seed_stock_if_missing()
        target.seed_config_if_missing()
        return target

    def test_220_only_in_explicit_sandbox(self):
        self.assertEqual(asset("flow_calibrator_stock_220.py"), stock220())
        target = self.target()
        target.path.write_bytes(stock220())
        with self.assertRaises(p.PrinterInstallError):
            p.install_printer_setup(target)
        sandbox = p.Candidate220Sandbox(target.root)
        p.install_printer_setup(sandbox)
        self.assertEqual(sandbox.read_bytes(), asset("flow_calibrator_220_candidate.py"))
        self.assertEqual(sandbox.read_path_bytes(p.ADAPTIVE_PA_MACRO_PATH),
                         asset("adaptive_pa_macro_220.cfg"))
        self.assertFalse(p.plan_printer_setup(sandbox).changes_required)
        with self.assertRaises(p.PrinterInstallError):
            p.install_printer_setup(target)

    def test_upgrade_exact_old_macro_only(self):
        for _, module, macro in PAIRS:
            target = self.target()
            target.path.write_bytes(asset(module))
            path = target.path_for(p.ADAPTIVE_PA_MACRO_PATH)
            old = asset(macro).replace(b"loop_count", b"loop")
            path.write_bytes(old + b"# user settings")
            with self.assertRaises(p.PrinterInstallError):
                p.install_printer_setup(target)
            self.assertEqual(path.read_bytes(), old + b"# user settings")
            path.write_bytes(old)
            self.assertTrue(p.plan_printer_setup(target).update_macro)
            result = p.install_printer_setup(target)
            self.assertEqual(len(result.writes), 1)
            self.assertEqual(Path(result.writes[0].backup_path).read_bytes(), old)
            self.assertEqual(path.read_bytes(), asset(macro))
            self.assertEqual(target.read_bytes(), asset(module))
            self.assertFalse(p.plan_printer_setup(target).changes_required)

    def test_restore_previous_macro_if_install_fails(self):
        for stock, _, macro in PAIRS:
            target = self.target()
            target.path.write_bytes(asset(stock))
            path = target.path_for(p.ADAPTIVE_PA_MACRO_PATH)
            old = asset(macro).replace(b"loop_count", b"loop")
            path.write_bytes(old)
            with patch.object(target, "install_atomic", side_effect=OSError("interrupted")):
                with self.assertRaisesRegex(p.PrinterInstallError, "interrupted"):
                    p.install_printer_setup(target)
            self.assertEqual(path.read_bytes(), old)

    def test_bespok_transition_and_rollback(self):
        for fail in (True, False):
            target = self.target(p.Candidate220Sandbox)
            target.path.write_bytes(stock220())
            macro = target.path_for(p.ADAPTIVE_PA_MACRO_PATH)
            old = asset(PAIRS[1][2]).replace(b"loop_count", b"loop")
            macro.write_bytes(old)
            task = target.path_for(p.EXTRAS / "print_task_config.py")
            task.write_bytes(b"fixture")
            cfg = target.path_for(p.PRINTER_CFG_PATH)
            cfg.write_bytes(cfg.read_bytes() + b"[include bespok3d/klipper/*.cfg]\n")
            protected = [cfg, task, task.with_name("purifier.py"),
                         cfg.parent / "bespok3d/klipper/custom.cfg"]
            for path in protected[2:]:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"protected")
            before = [path.read_bytes() for path in protected]
            with self.assertRaisesRegex(p.PrinterInstallError, "Unverified"):
                p.install_printer_setup(target)
            with patch.object(p, "BESPOK_TASK_220", p.sha256_bytes(task.read_bytes())):
                if fail:
                    initial = p.inspect_calibrator(target)
                    with patch.object(p, "inspect_calibrator", return_value=initial):
                        with self.assertRaisesRegex(p.PrinterInstallError, "Verifica finale") as error:
                            p.install_printer_setup(target)
                    self.assertNotIn("rollback incompleto", str(error.exception))
                    self.assertEqual(target.read_bytes(), stock220())
                    self.assertEqual(macro.read_bytes(), old)
                else:
                    result = p.install_printer_setup(target)
                    self.assertEqual([Path(w.backup_path).read_bytes() for w in result.writes],
                                     [old, stock220()])
                    self.assertEqual(macro.read_bytes(), asset("adaptive_pa_macro_220.cfg"))
                    self.assertEqual(p.sha256_bytes(target.read_bytes()), p.CANDIDATE_220)
            self.assertEqual(before, [path.read_bytes() for path in protected])

    def test_220_never_adds_include(self):
        target = self.target(p.Candidate220Sandbox)
        target.path.write_bytes(stock220())
        cfg = target.path_for(p.PRINTER_CFG_PATH)
        cfg.write_bytes(b"[include bespok3d/klipper/*.cfg]\n")
        with self.assertRaisesRegex(p.PrinterInstallError, "include"):
            p.install_printer_setup(target, loaded_by_klipper=True)
        self.assertEqual(cfg.read_bytes(), b"[include bespok3d/klipper/*.cfg]\n")


class CoolingIsolationTest(unittest.TestCase):
    def test_no_cooling_commands_or_module_hooks(self):
        for name in ("adaptive_pa_macro_220.cfg", "flow_calibrator_220_candidate.py"):
            code = asset(name).decode().upper()
            self.assertNotRegex(code, r"PURIFIER|WAIT_CHAMBER_TEMP|SET_FAN_SPEED|\bM10[67]\b")
            self.assertNotIn("BESPOK3D", code)

    def test_apa_events_do_not_simulate_print_start_stop(self):
        tree = ast.parse(asset("flow_calibrator_220_candidate.py"))
        events = {node.args[0].value for node in ast.walk(tree)
                  if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "send_event"}
        self.assertTrue({"flow_calibration:begin", "flow_calibration:end"} <= events)
        self.assertFalse(events & {"print_stats:start", "print_stats:stop",
                                   "pause_resume:pause", "pause_resume:cancel"})
