import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from u1_filament_automation import head_compatibility as h, head_ui, gui
from u1_filament_automation import standard_orca as mirror


class HeadTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.folder = self.root / "OrcaSlicer/user/test/filament"
        self.snap = self.root / "Snapmaker_Orca/user/test/filament"
        self.backups = self.root / "backups"
        self.folder.mkdir(parents=True)
        self.snap.mkdir(parents=True)

    def put(self, name, mask="3", folder=None, **kw):
        file = (folder or self.folder) / (name + ".json")
        file.parent.mkdir(parents=True, exist_ok=True)
        obj = {"name": name, "from": "User", "filament_id": None, "filament_settings_id": [name],
               "compatible_printers": [h.U1], "filament_type": ["PLA"],
               "filament_extruder_variant": [h.STANDARD], "filament_colour": ["#ABCDEF"],
               "nozzle_temperature": ["220"], "filament_max_volumetric_speed": ["30"],
               "filament_flow_ratio": ["0.97"], "pressure_advance": ["0.01"],
               "adaptive_pressure_advance_model": ["a\nb"], **kw}
        if mask is not None:
            obj[h.KEY] = [mask] if not isinstance(mask, list) else mask
        file.write_bytes(json.dumps(obj).encode())
        return file

    def scan(self):
        return h.audit(self.folder)

    def test_all_masks_and_display(self):
        for i in range(16):
            self.put(str(i), str(i))
        for row in self.scan():
            i = int(row.name)
            self.assertEqual(h.masks(row.effective), (i,))
            self.assertEqual(row.eligible, i in (3, 7, 11, 13, 14))
            for j in range(4):
                dot = "●" if i & (1 << j) else "○"
                self.assertIn(f"{dot} T{j}", head_ui._line(row, True))

    def test_invalid_is_not_missing(self):
        for i, mask in enumerate(("", True, 3.2, "-1", 16, [], ["3", "7"], [None])):
            self.put(str(i), mask)
        self.assertTrue(all(r.status == "invalid" for r in self.scan()))
        self.put("missing", None)
        self.assertEqual(self.scan()[-1].status, "missing")

    def test_unsupported_and_restricted(self):
        for i, changes in enumerate((
            dict(filament_extruder_compatibility=["1"]), dict(filament_self_index=["2"]),
            dict(compatible_printers_condition="condition"), dict(filament_is_support=["1"]),
            dict(compatible_printers=["Kobra X"]), dict(compatible_printers=[h.U1, "Kobra S1"]),
            dict(filament_type=["TPU"]), dict(filament_extruder_variant=["Direct Drive High Flow"]),
        )):
            self.put(str(i), **changes)
        self.assertFalse(any(r.eligible for r in self.scan()))

    def test_inheritance_and_restriction(self):
        base = self.folder / "base"
        parent = self.put("base", "15", folder=base)
        child = self.put("child", inherits="base")
        self.assertEqual(next(r for r in self.scan() if r.path == child).status, "legacy")
        selected = [r for r in self.scan() if r.eligible]
        self.put("base", "3", folder=base)
        self.assertTrue(parent.exists())
        self.assertFalse(any(r.eligible for r in self.scan()))
        with self.assertRaises(ValueError):
            h.repair(self.folder, selected, self.backups, confirmed=True)
        self.put("child", None, inherits="base")
        child_row = next(r for r in self.scan() if r.path == child)
        self.assertEqual(h.masks(child_row.effective), (3,))
        self.assertFalse(child_row.eligible)

    def test_missing_cyclic_ambiguous_and_dual(self):
        self.put("one", inherits="two")
        self.put("two", inherits="one")
        self.put("three", inherits="missing")
        self.put("double")
        self.put("double", folder=self.folder / "base")
        self.put("mixed", ["3", "11"], filament_extruder_variant=[h.STANDARD, "Direct Drive High Flow"])
        rows = self.scan()
        self.assertEqual([r.name for r in rows if r.eligible], ["mixed"])
        mixed = next(r for r in rows if r.name == "mixed")
        self.assertEqual(h.masks(mixed.effective), (3, 11))
        self.assertIn("High Flow", head_ui._line(mixed, False))

    def test_batch_restore_and_preservation(self):
        paths = [self.put("first", None), self.put("second", "7", self.folder / "base"),
                 self.put("third", "11")]
        sidecar = paths[0].with_suffix(".info")
        sidecar.write_bytes(b"untouched")
        before = {p: p.read_bytes() for p in paths}
        rows = self.scan()
        with self.assertRaises(ValueError):
            h.repair(self.folder, rows, self.backups)
        directory = h.repair(self.folder, rows, self.backups, confirmed=True)
        for p in paths:
            self.assertEqual(json.loads(p.read_bytes()), dict(json.loads(before[p]), filament_printable=["15"]))
        self.assertEqual(sidecar.read_bytes(), b"untouched")
        with self.assertRaises(ValueError):
            h.restore(self.folder, directory)
        h.restore(self.folder, directory, confirmed=True)
        self.assertEqual(before, {p: p.read_bytes() for p in paths})

    def test_conflict_and_stale_restore(self):
        p = self.put("one")
        rows = self.scan()
        self.put("one", nozzle_temperature=["230"])
        with self.assertRaises(ValueError):
            h.repair(self.folder, rows, self.backups, confirmed=True)
        saved = h.repair(self.folder, self.scan(), self.backups, confirmed=True)
        new = self.put("one", "15", nozzle_temperature=["240"]).read_bytes()
        with self.assertRaises(ValueError):
            h.restore(self.folder, saved, confirmed=True)
        self.assertEqual(p.read_bytes(), new)

    def test_rollback_after_second_write_fails(self):
        a, b = self.put("a"), self.put("b")
        original = a.read_bytes(), b.read_bytes()
        def fail(path, data, **kw):
            if path == b:
                raise OSError()
            mirror._atomic_write(path, data, **kw)
        with patch.object(h, "_atomic_write", fail), self.assertRaises(OSError):
            h.repair(self.folder, self.scan(), self.backups, confirmed=True)
        self.assertEqual(original, (a.read_bytes(), b.read_bytes()))

    def test_multiple_bidirectional_cycles_and_new_restriction(self):
        source = self.put("test", "3", self.snap, filament_id="Pfixture")
        def plan():
            return mirror.plan_standard_orca_mirror(self.snap, self.folder, "test")
        target = mirror.apply_standard_orca_mirror(plan()).target_path
        h.repair(self.folder, self.scan(), self.backups, confirmed=True)
        for i in range(3):
            temp, speed = [str(221 + i)], [str(25 + i)]
            self.put("test", "3", self.snap, filament_id="Pfixture", nozzle_temperature=temp,
                     filament_max_volumetric_speed=[str(24 + i)] if i else ["30"])
            mirror.apply_standard_orca_mirror(plan())
            data = json.loads(target.read_bytes())
            self.assertEqual(data["nozzle_temperature"], temp)
            self.assertEqual(data[h.KEY], ["15"])
            data["filament_max_volumetric_speed"] = speed
            target.write_bytes(json.dumps(data).encode())
            mirror.apply_standard_orca_mirror(plan())
            self.assertEqual(json.loads(source.read_bytes())["filament_max_volumetric_speed"], speed)
            self.assertEqual(json.loads(source.read_bytes())[h.KEY], ["3"])
            self.assertEqual(plan().action, "unchanged")
        self.put("test", "11", self.snap, filament_id="Pfixture")
        self.assertEqual(plan().action, "blocked")
        self.assertEqual(json.loads(target.read_bytes())[h.KEY], ["15"])

    def test_ui_without_mirror_and_ticket(self):
        self.put("A&One")
        self.put("B")
        c = SimpleNamespace(standard_orca_target=lambda: self.folder, sandbox_dir=self.root,
                            real_orca_dir=self.snap, _lock=threading.Lock(),
                            standard_orca_mirror_is_enabled=lambda: False, standard_orca_preview=lambda: ())
        for i, lang in enumerate(("it", "en")):
            self.assertIn(head_ui.TITLE[i], gui._standard_orca_page(c, "token", language=lang))
            page = head_ui.render(c, "token", {}, lang)
            self.assertIn("A&amp;One", page)
            self.assertNotIn(" checked", page)
        values = dict(ticket=c._head_preview[0], pick0="yes", confirm="yes")
        head_ui.render(c, "token", values, "en")
        self.assertEqual([r.status for r in self.scan()], ["complete", "legacy"])
        with self.assertRaises(ValueError):
            head_ui.render(c, "token", values, "en")
        head_ui.render(c, "token", dict(ticket=c._head_preview[0], restore="0", confirm="yes"), "it")
        self.assertEqual([r.status for r in self.scan()], ["legacy", "legacy"])

    def test_explicit_intent_is_protected_even_with_parent_override(self):
        self.put("parent", "15", compatible_printers_condition="T0")
        self.put("child", "3", inherits="parent", compatible_printers_condition="")
        self.assertFalse(any(r.eligible for r in self.scan()))

    def test_new_dual_variant_preserves_each_mask(self):
        self.put("pair", ["3", "7"], self.snap,
                 filament_extruder_variant=[h.STANDARD, "Direct Drive High Flow"])
        plan = mirror.plan_standard_orca_mirror(self.snap, self.folder, "pair")
        mirror.apply_standard_orca_mirror(plan)
        row, = self.scan()
        self.assertTrue(row.eligible)
        self.assertEqual(h.masks(row.effective), (3, 7))

    def test_sibling_account_is_not_selectable(self):
        p = self.put("second", folder=self.folder.parent.parent / "another/filament")
        c = SimpleNamespace(standard_orca_target=lambda: self.folder, sandbox_dir=self.root,
                            real_orca_dir=self.snap, _lock=threading.Lock())
        page = head_ui.render(c, "token", {}, "en")
        self.assertIn("second", page)
        self.assertNotIn("pick0", page)
        self.assertEqual(json.loads(p.read_bytes())[h.KEY], ["3"])

    def test_only_standard_changes_in_both_orders_and_restore(self):
        for i, layout in enumerate(([h.STANDARD, h.HIGH_FLOW], [h.HIGH_FLOW, h.STANDARD])):
            mask = ["3", 7] if i == 0 else [7, "11"]
            path = self.put("dual" + str(i), mask, filament_extruder_variant=layout)
            before = path.read_bytes()
            row = next(r for r in self.scan() if r.path == path)
            self.assertTrue(row.eligible)
            lines = head_ui._line(row, True).split("<br>")
            self.assertIn("→ 15", lines[1 + layout.index(h.STANDARD)])
            self.assertNotIn("→", lines[1 + layout.index(h.HIGH_FLOW)])
            saved = h.repair(self.folder, [row], self.backups, confirmed=True)
            expected = json.loads(before)
            expected[h.KEY][layout.index(h.STANDARD)] = "15"
            self.assertEqual(json.loads(path.read_bytes()), expected)
            h.restore(self.folder, saved, confirmed=True)
            self.assertEqual(path.read_bytes(), before)

    def test_undeclared_dual_is_neutral(self):
        self.put("base", None, filament_extruder_variant=[h.STANDARD, h.HIGH_FLOW])
        self.put("white", None, inherits="base", filament_extruder_variant=[h.STANDARD, h.HIGH_FLOW])
        row = next(r for r in self.scan() if r.name == "white")
        self.assertEqual(row.status, "default")
        self.assertFalse(row.eligible)
        self.assertNotIn("? T0", head_ui._line(row, False))
        with self.assertRaises(ValueError):
            h.repair(self.folder, [row], self.backups, confirmed=True)

    def test_variant_restriction_conflict_and_invalid_layout(self):
        layout = [h.STANDARD, h.HIGH_FLOW]
        self.put("parent", ["3", "15"], filament_extruder_variant=layout)
        self.put("child", ["7", "15"], inherits="parent", filament_extruder_variant=layout)
        self.put("one", ["3"], filament_extruder_variant=layout)
        self.put("bad", ["3", "x"], filament_extruder_variant=layout)
        self.put("blocked", ["3", "7"], filament_extruder_variant=layout,
                 filament_extruder_compatibility=["1", "0"])
        self.assertFalse(any(r.eligible for r in self.scan()))

    def test_inherited_cache_nan_and_mirror_adoption(self):
        layout = [h.STANDARD, h.HIGH_FLOW]
        p = self.put("dual", ["3", "7"], inherits="stock", filament_extruder_variant=layout)
        history = self.folder / ".u1fa/standard-orca-mirror.json"
        history.parent.mkdir()
        history.write_text(json.dumps({"profiles": {p.name: {"profile_name": "dual"}}}))
        def parent(*args):
            return {"stock": [dict(type="filament", filament_extruder_variant=layout,
                                   filament_retraction_speed=[float("nan")])]}
        with patch.object(h, "_system", side_effect=parent):
            self.assertEqual(self.scan()[0].status, "pending")
            history.unlink()
            h.repair(self.folder, self.scan(), self.backups, confirmed=True)
            self.assertEqual(json.loads(p.read_bytes())[h.KEY], ["15", "7"])
