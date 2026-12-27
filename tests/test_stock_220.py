"""GUI preflight and transaction against an isolated filesystem. No SSH."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from u1_filament_automation import firmware_compatibility as fw, printer as p
from test_macro_contract import asset, PAIRS

CFG = p.PRINTER_CFG_PATH
MACRO = p.ADAPTIVE_PA_MACRO_PATH
TASK = p.EXTRAS / "print_task_config.py"
FLOW = p.FLOW_CALIBRATOR_PATH
INCLUDE = p.PRINTER_CFG_INCLUDE.encode()
CONFIG = (b"[include fluidd.cfg]\n[print_task_config]\n[include xyz_offset_calibration.cfg]\n"
          b"#*# <---------------------- SAVE_CONFIG ---------------------->\n"
          b"#*# [bed_mesh default]\n#*# points = 1, 2, 3\n")


class StockSetup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.fs = p.Candidate220Sandbox(Path(tmp.name))
        self.target = p.GuiPrinterTarget("root@localhost")
        for method in ("read_path_bytes", "read_bytes", "install_atomic", "write_path_atomic",
                       "restore_atomic", "restore_path_atomic", "delete_path_if_sha"):
            setattr(self.target, method, getattr(self.fs, method))
        self.write(fw.VERSION_PATH, b"2.2.0")
        self.write(fw.FULLVERSION_PATH, b"2.2.0.262_20261207151246")
        self.write(CFG, CONFIG)
        self.write(FLOW, asset("flow_calibrator_stock_220.py"))
        self.write(TASK, b"stock task")
        # No redistribution of the other Snapmaker modules or private user files.
        self.paths = []
        deps = {}
        for name in p.FW220_DEPENDENCIES:
            folder = p.EXTRAS.parent / "kinematics" if name == "extruder.py" else p.EXTRAS
            self.paths.append(folder / name)
            self.write(folder / name, name.encode())
            deps[name] = p.sha256_bytes(name.encode())
        mock = patch.multiple(p, FW220_DEPENDENCIES=deps,
                              STOCK_TASK_220=p.sha256_bytes(b"stock task"),
                              BESPOK_TASK_220=p.sha256_bytes(b"custom task"))
        mock.start()
        self.addCleanup(mock.stop)

    def write(self, name, data):
        path = self.fs.path_for(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def plan(self, loaded=False):
        return p.plan_printer_setup(self.target, loaded_by_klipper=loaded)

    def apply(self, plan):
        return p.install_printer_setup(self.target, loaded_by_klipper=False, confirmed_plan=plan)

    def assert_original(self):
        self.assertEqual(self.fs.read_path_bytes(CFG), CONFIG)
        self.assertEqual(p.sha256_bytes(self.fs.read_bytes()), p.STOCK_220)
        self.assertFalse(self.fs.path_for(MACRO).exists())

    def test_first_install_and_recheck(self):
        plan = self.plan()
        self.assert_original()
        self.assertTrue(plan.install_calibrator and plan.create_macro and plan.update_printer_cfg)
        result = self.apply(plan)
        self.assertTrue(result.power_cycle_required)
        self.assertEqual(len(result.writes), 3)
        self.assertEqual([Path(w.backup_path).read_bytes() for w in result.writes if w.backup_path],
                         [CONFIG, asset("flow_calibrator_stock_220.py")])
        self.assertEqual(self.fs.read_path_bytes(CFG),
                         CONFIG.replace(b"#*# <", INCLUDE + b"\n#*# <"))
        self.assertEqual(self.fs.read_path_bytes(MACRO), asset("adaptive_pa_macro_220.cfg"))
        self.assertEqual(p.sha256_bytes(self.fs.read_bytes()), p.CANDIDATE_220)
        self.assertFalse(self.plan(True).changes_required)

    def test_packaged_candidate_version_is_authorized_but_other_versions_are_not(self):
        for version in ("2.0.21-rc6", "2.0.21", "2.0.22-rc1", "2.0.22", "2.0.23"):
            with self.subTest(version=version), patch("u1_filament_automation.__version__", version):
                with self.assertRaises(p.PrinterInstallError):
                    self.plan()
        with patch("u1_filament_automation.__version__", "2.0.23-rc1"):
            self.assertTrue(self.plan().install_calibrator)
        self.assert_original()

    def test_existing_glob_no_duplicate(self):
        self.write(CFG, b"[include *.cfg]\n" + CONFIG)
        self.assertFalse(self.plan().update_printer_cfg)

    def test_confirmed_files_only(self):
        plan = self.plan()
        with self.assertRaises(p.PrinterInstallError):
            self.apply(None)
        self.write(CFG, b"# changed\n" + CONFIG)
        with self.assertRaises(p.PrinterInstallError):
            self.apply(plan)
        self.assertFalse(self.fs.path_for(MACRO).exists())

    def test_changed_firmware_or_unknown_macro(self):
        for path in self.paths + [TASK, FLOW, fw.FULLVERSION_PATH, fw.VERSION_PATH]:
            before = self.fs.read_path_bytes(path)
            self.write(path, before + b"!")
            with self.subTest(path=path), self.assertRaises(p.PrinterInstallError):
                self.plan()
            self.write(path, before)
        self.write(MACRO, b"# local")
        with self.assertRaises(p.PrinterInstallError):
            self.plan()

    def test_build_file_even_empty_is_blocked(self):
        self.write(fw.BUILD_VERSION_PATH, b"")
        with self.assertRaises(p.PrinterInstallError):
            self.plan()

    def test_loaded_macro_without_file_is_blocked(self):
        with self.assertRaises(p.PrinterInstallError):
            self.plan(True)

    def test_custom_path_still_requires_macro_and_include(self):
        self.write(TASK, b"custom task")
        with self.assertRaises(p.PrinterInstallError):
            self.plan()
        self.write(MACRO, asset(PAIRS[1][2]).replace(b"loop_count", b"loop"))
        with self.assertRaises(p.PrinterInstallError):
            self.plan()
        self.write(CFG, INCLUDE + b"\n" + CONFIG)
        self.assertTrue(self.plan().update_macro)

    def test_stock_205_migration(self):
        self.write(MACRO, asset(PAIRS[1][2]).replace(b"loop_count", b"loop"))
        self.write(CFG, INCLUDE + b"\n" + CONFIG)
        result = self.apply(self.plan())
        self.assertEqual(len(result.writes), 2)
        self.assertEqual(self.fs.read_path_bytes(CFG), INCLUDE + b"\n" + CONFIG)
        self.assertFalse(self.plan(True).changes_required)

    def test_config_error_removes_new_macro(self):
        write = self.target.write_path_atomic
        def fail(path, *args):
            if path == CFG:
                raise OSError("cfg failure")
            return write(path, *args)
        with patch.object(self.target, "write_path_atomic", fail):
            with self.assertRaisesRegex(p.PrinterInstallError, "cfg failure"):
                self.apply(self.plan())
        self.assert_original()

    def test_flow_error_restores_config_and_removes_new_macro(self):
        with patch.object(self.target, "install_atomic", side_effect=OSError("flow failure")):
            with self.assertRaisesRegex(p.PrinterInstallError, "flow failure"):
                self.apply(self.plan())
        self.assert_original()

    def test_failed_final_verification_restores_all_three(self):
        plan = self.plan()
        with patch.object(p, "inspect_calibrator", return_value=plan.calibrator):
            with self.assertRaisesRegex(p.PrinterInstallError, "Verifica finale") as err:
                self.apply(plan)
        self.assertNotIn("rollback incompleto", str(err.exception))
        self.assert_original()

    def test_concurrent_edit_not_deleted_by_rollback(self):
        def fail(*args):
            self.write(MACRO, b"# user edit")
            raise OSError("flow failure")
        with patch.object(self.target, "install_atomic", fail):
            with self.assertRaisesRegex(p.PrinterInstallError, "rollback incompleto"):
                self.apply(self.plan())
        self.assertEqual(self.fs.read_path_bytes(MACRO), b"# user edit")
        self.assertEqual(self.fs.read_path_bytes(CFG), CONFIG)
