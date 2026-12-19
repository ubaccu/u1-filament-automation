"""Offline U1FA macro checks. Never connect to Klipper."""
import ast
import configparser
import hashlib
import os
from pathlib import Path
import re
import shlex
import tempfile
import unittest
from unittest.mock import Mock, patch

from u1_filament_automation import firmware_compatibility as fw

from u1_filament_automation import printer as p

try:
    import jinja2
except ImportError:
    if os.environ.get("U1FA_REQUIRE_JINJA") == "1":
        raise
    jinja2 = None


PAIRS = (
    ("flow_calibrator_stock.py", "flow_calibrator_v6.py", "adaptive_pa_macro.cfg"),
    ("flow_calibrator_stock_205.py", "flow_calibrator_205_candidate.py", "adaptive_pa_macro_205.cfg"),
)


CANDIDATE = "adaptive_pa_macro_220.cfg"
MACROS = [pair[2] for pair in PAIRS] + [CANDIDATE]


def asset(name):
    return p.bundled_asset(name).read_bytes().replace(b"\r\n", b"\n")


def stock220():
    # Snapmaker/u1-klipper ec74215de, only delta from stock 205.
    marker = b"    def cmd_FLOW_RESET_K(self, gcmd):"
    source = asset(PAIRS[1][0]).replace(
        marker, b"    def reset_calibrate_k(self, extruder_index):\n"
        b"        self._reset_pressure_advance(extruder_index)\n\n" + marker)
    if hashlib.sha256(source).hexdigest() != "efcd80b72e14e18a86e3fe6f1691bd013d66298b59f80ea3f6addecbf2a25e83":
        raise AssertionError("Unexpected upstream fixture")
    return source


def commands(source):
    tree = ast.parse(source)
    handlers = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    result = {}
    for call in ast.walk(tree):
        if isinstance(call, ast.Call) and getattr(call.func, "attr", "") == "register_command":
            name, method = call.args[:2]
            if name.value.startswith("FLOW_"):
                handler = handlers[method.attr]
                if method.attr == "cmd_FLOW_CALIBRATE" and "_run_flow_calibration" in handlers:
                    handler = handlers["_run_flow_calibration"]
                if method.attr == "cmd_FLOW_MEASURE_K" and "_run_manual_measurement" in handlers:
                    handler = handlers["_run_manual_measurement"]
                result[name.value] = {
                    n.args[0].value for n in ast.walk(handler)
                    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                    and n.func.attr in ("get", "get_int", "get_float")
                    and getattr(n.func.value, "id", "") == "gcmd"
                }
    return result


def macros(name):
    cfg = configparser.RawConfigParser()
    cfg.read_string(asset(name).decode())
    return {s.split()[1]: cfg[s] for s in cfg.sections()}


class MacroContract(unittest.TestCase):
    def test_candidate_multi_tool_loop_is_not_jinja_loop(self):
        body = macros(CANDIDATE)["APA_COIL_RUN_ALL_TOOLS"]["gcode"]
        before, inside = body.split("{% for t in")
        self.assertIn("set loop_count = params.LOOP|default(c.loop)|int", before)
        self.assertIn("LOOP={loop_count}", inside)
        self.assertNotIn("{loop}", inside)

    def test_registered_commands_and_arguments(self):
        for _, module, macro in (*PAIRS, (None, "flow_calibrator_220_candidate.py", CANDIDATE)):
            handlers = commands(asset(module))
            sections = macros(macro)
            for name, section in sections.items():
                for line in section["gcode"].splitlines():
                    cmd = line.split(" ")[0]
                    if cmd.startswith("APA_"):
                        self.assertIn(cmd, sections)
                        accepted = set(re.findall(r"params\.(\w+)", sections[cmd]["gcode"]))
                    elif cmd.startswith("FLOW_"):
                        self.assertIn(cmd, handlers)
                        self.assertNotIn(cmd, ("FLOW_RESET_K", "FLOW_APPLY_CALIBRATE_K"))
                        accepted = handlers[cmd]
                    else:
                        continue
                    self.assertFalse(set(re.findall(r" (\w+)=", line)) - accepted, (name, line))

    def test_stock_220_lacks_required_extensions(self):
        native = commands(stock220())
        self.assertNotIn("FLOW_CHAIN_CLOSE", native)
        self.assertEqual(commands(asset(PAIRS[1][1]))["FLOW_CALIBRATE"]
                         - native["FLOW_CALIBRATE"],
                         {"CHAIN", "CHAIN_LAST", "APA_MEASURE_ONLY", "APA_STABILIZE"})
        for select in (p.calibrator_install_spec, p.macro_install_spec):
            with self.assertRaises(p.PrinterInstallError):
                select(hashlib.sha256(stock220()).hexdigest())

    def test_native_reset_and_measure_only_are_distinct(self):
        def methods(source):
            return {n.name: n for n in ast.walk(ast.parse(source))
                    if isinstance(n, ast.FunctionDef)}

        native = methods(stock220())
        candidate = methods(asset(PAIRS[1][1]))
        self.assertEqual(ast.dump(native["_reset_pressure_advance"]),
                         ast.dump(candidate["_reset_pressure_advance"]))
        self.assertIn("self._reset_pressure_advance(extruder_index)",
                      ast.unparse(native["reset_calibrate_k"]))
        self.assertNotIn("reset_calibrate_k", candidate)
        body = ast.unparse(candidate["cmd_FLOW_CALIBRATE"])
        self.assertIn("if apa_measure_only and backup_pa is not None:", body)
        self.assertIn("self._set_pressure_advance(extruder, backup_pa, backup_st)", body)

    def test_ssh_recognition_before_asset_selection(self):
        cases = [
            ("1.5.2", "1.5.2", "", fw.DEPENDENCIES_152, 0),
            ("1.5.2", "1.5.2", fw.PAXX_152_V21_BUILD,
             dict(fw.DEPENDENCIES_152, **{"print_task_config.py": fw.PAXX_152_V21_PRINT_TASK_CONFIG}), 0),
            ("1.6.0", fw.PAXX_160_V22_FULLVERSION, fw.PAXX_160_V22_BUILD,
             fw.PAXX_160_V22_DEPENDENCIES, 1),
            ("2.0.0", fw.FULLVERSION_205, "", fw.DEPENDENCIES_205, 1),
            ("2.0.0", fw.PAXX_200_V24_FULLVERSION, "", fw.PAXX_200_V24_DEPENDENCIES, 1),
        ]
        for version, full, build, deps, index in cases:
            stock, module, macro = PAIRS[index]
            files = {fw.VERSION_PATH: version.encode(), fw.FULLVERSION_PATH: full.encode(),
                     fw.BUILD_VERSION_PATH: build.encode()}
            # Simulate reviewed dependency digests, hash actual packaged assets normally.
            files.update({fw.EXTRAS / k: k.encode() for k in deps})
            flow = fw.EXTRAS / "flow_calibrator.py"
            files[flow] = asset(stock)

            def read(path):
                if path not in files:
                    raise FileNotFoundError
                return files[path]

            def digest(data):
                if data in {k.encode() for k in deps}:
                    return Mock(hexdigest=lambda: deps[data.decode()])
                return hashlib.sha256(data)

            target = Mock(spec=p.SSHPrinterTarget, display_path="test")
            target.read_path_bytes.side_effect = read
            target.read_bytes.side_effect = lambda: read(flow)
            with self.subTest(full=full, build=build), patch.object(fw, "hashlib", sha256=digest):
                plan = p.plan_printer_setup(target, loaded_by_klipper=True)
                self.assertEqual(p.calibrator_install_spec(plan.calibrator.sha256)[0], module)
                self.assertEqual(p.macro_install_spec(plan.calibrator.sha256)[0], macro)
                files[flow] = asset(module)
                files[fw.MACRO_PATH] = asset(macro)
                self.assertTrue(fw.inspect_firmware(target).live_calibration_allowed)
                files[fw.VERSION_PATH] = b"2.2.0"
                files[fw.FULLVERSION_PATH] = b"2.2.0.262_20261207151246"
                for source in (asset(module), stock220()):
                    files[flow] = source
                    self.assertFalse(fw.inspect_firmware(target).live_calibration_allowed)
                    with self.assertRaises(p.PrinterInstallError):
                        p.install_printer_setup(target)
                target.install_atomic.assert_not_called()
                target.write_path_atomic.assert_not_called()

    def test_installer_pairs_and_refuses_mixed_assets(self):
        for i, (stock, module, macro) in enumerate(PAIRS):
            with tempfile.TemporaryDirectory() as root:
                target = p.LocalPrinterTarget(Path(root))
                target.seed_stock_if_missing()
                target.seed_config_if_missing()
                target.path.write_bytes(asset(stock))
                path = target.path_for(p.ADAPTIVE_PA_MACRO_PATH)
                other = asset(PAIRS[1-i][2])
                path.write_bytes(other)
                with self.assertRaises(p.PrinterInstallError):
                    p.install_printer_setup(target)
                self.assertEqual(path.read_bytes(), other)
                self.assertEqual(target.read_bytes(), asset(stock))
                path.unlink()
                p.install_printer_setup(target)
                self.assertEqual(target.read_bytes(), asset(module))
                self.assertEqual(path.read_bytes(), asset(macro))
                self.assertFalse(p.plan_printer_setup(target).create_macro)


@unittest.skipUnless(jinja2, "Optional offline Klipper template simulation requires Jinja2")
class RenderMacro(unittest.TestCase):
    def simulate(self, macro, tool, wrong=False, multi=False, **options):
        sections = macros(macro)
        env = jinja2.Environment(variable_start_string="{", variable_end_string="}",
                                 undefined=jinja2.StrictUndefined)
        templates = {k: env.from_string(v["gcode"]) for k, v in sections.items()}
        state = {k[9:]: ast.literal_eval(v) for k, v in sections["_APA_COIL_CFG"].items()
                 if k.startswith("variable_")}
        printer = {"gcode_macro _APA_COIL_CFG": state, "toolhead": {}}
        trace = []
        selected = []

        def error(message):
            raise ValueError(message)

        def run(name, params):
            output = templates[name].render(printer=printer, params=params,
                                           action_raise_error=error, action_respond_info=lambda _: "")
            for line in output.splitlines():
                words = shlex.split(line, comments=True)
                if not words:
                    continue
                cmd = words[0]
                if re.fullmatch("T[0-3]", cmd):
                    selected.append(int(cmd[1]))
                    self.assertEqual(words[1:], ["A0"])
                    index = (selected[-1] + int(wrong)) % 4
                    active = "extruder" + (str(index) if index else "")
                    printer["toolhead"]["extruder"] = active
                    printer[active] = {"extruder_index": index}
                elif cmd != "M400":
                    self.assertTrue(all("=" in w for w in words[1:]), words)
                    args = dict(w.split("=", 1) for w in words[1:])
                    if cmd in templates:
                        run(cmd, args)
                    elif cmd == "SET_GCODE_VARIABLE":
                        state[args["VARIABLE"]] = ast.literal_eval(args["VALUE"])
                    else:
                        manual = options.get("MODE") == "MEASURE"
                        self.assertEqual(cmd, "FLOW_MEASURE_K" if manual else "FLOW_CALIBRATE")
                        trace.append(args)

        run("APA_COIL_SET_ENVELOPE", dict(LOW_SPEED="100", MID_SPEED="200", HIGH_SPEED="250",
                                         LOW_ACCEL="2000", MID_ACCEL="6000", HIGH_ACCEL="10000"))
        if multi:
            run("APA_COIL_RUN_ALL_TOOLS", options)
            self.assertEqual(selected, [0, 1, 2, 3])
        else:
            run("APA_COIL_RUN_ULTRA", dict(EXTRUDER=str(tool), TEMP="220", **options))
            self.assertEqual(selected, [tool])
        return trace

    def test_four_tools_and_failed_selection(self):
        for macro in MACROS:
            for tool in range(4):
                cells = self.simulate(macro, tool)
                self.assertEqual([c["CHAIN_LAST"] for c in cells], list("00001"))
                for c in cells:
                    self.assertEqual(c["CHAIN"], "1")
                    self.assertEqual(c["FORCE"], "1")
                    if macro != PAIRS[0][2]:
                        self.assertEqual(c["APA_MEASURE_ONLY"], "1")
                        self.assertFalse({"ALGORITHM", "STARTD", "SLOWD", "FASTD"} & c.keys())
                with self.assertRaisesRegex(ValueError, "Expected active extruder"):
                    self.simulate(macro, tool, wrong=True)
            for tool in (-1, 4):
                with self.assertRaises(ValueError):
                    self.simulate(macro, tool)

    def test_algorithm_overrides_and_limits(self):
        macro = CANDIDATE
        for algorithm in ("LINEAR_FITTING", "OS_ACCEL", "OS_DECEL", "OS_ACCEL_DECEL"):
            linear = algorithm == "LINEAR_FITTING"
            for cell in self.simulate(macro, 2, ALGORITHM=algorithm,
                                      DIST_SCALE="0.8" if linear else "1", OS_COUNT="31"):
                self.assertEqual(cell["ALGORITHM"], algorithm)
                self.assertEqual(cell["OS_COUNT"], "31")
                self.assertEqual("FASTD" in cell, linear)
        for option in (dict(LOOP="2"), dict(DIST_SCALE="0.8"), dict(ALGORITHM="INVALID"),
                       dict(OS_COUNT="101"), dict(MIN="0.04", MAX="0.01")):
            with self.subTest(option=option), self.assertRaises(ValueError):
                self.simulate(macro, 0, **option)

    def test_multi_tool_chain_and_manual_measurement(self):
        cells = self.simulate(CANDIDATE, None, multi=True, CHAIN="1", LOOP="7")
        self.assertEqual([c["CHAIN_LAST"] for c in cells], list("00001" * 4))
        for cell in cells:
            self.assertEqual(cell["LOOP"], "7")
            self.assertEqual(cell["CHAIN"], "1")
            self.assertEqual(cell["APA_MEASURE_ONLY"], "1")
        manual = self.simulate(CANDIDATE, None, multi=True, MODE="MEASURE", SKIP_STRESS="1")
        self.assertEqual(len(manual), 16)
        for cell in manual:
            self.assertIn("STEP", cell)
            self.assertNotIn("CHAIN", cell)
            self.assertEqual(cell["LOOP"], "6")

    def test_legacy_loop_collision_fixed(self):
        for macro in MACROS[:2]:
            cells = self.simulate(macro, None, multi=True, LOOP="8")
            self.assertEqual([cell["LOOP"] for cell in cells], ["8"] * 20)
