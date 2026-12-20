import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from u1_filament_automation import gui


class OrcaMonitorIsolation(unittest.TestCase):
    def test_conflict_does_not_skip_other_mirrors_or_spooler_links(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            inventory = SimpleNamespace(url="http://localhost:7912")
            controller = gui.CalibrationController(
                "http://localhost", inventory.url, path, path,
                real_orca_dir=path, standard_orca_dir=path,
                spoolman_client_factory=lambda: Mock(inventory=lambda: inventory))
            controller._standard_orca_mirror_enabled = True
            report = SimpleNamespace(actions=[
                SimpleNamespace(profile_name="Collision", status="created"),
                SimpleNamespace(profile_name="Healthy", status="created"),
            ])
            with patch.object(gui, "sync_profiles", return_value=report), \
                 patch.object(gui, "managed_profiles_from_report", return_value=set()), \
                 patch.object(gui, "spooler_linking_enabled", return_value=True), \
                 patch.object(controller, "_accept_inventory"), \
                 patch.object(controller, "_mirror_standard_orca_profile",
                              side_effect=[gui.GUIError("nome già occupato"), None]) as mirror, \
                 patch.object(controller, "link_spooler_profiles") as link:
                self.assertIs(controller.sync_external_profiles(), report)
            self.assertEqual([call.args[0] for call in mirror.call_args_list], ["Collision", "Healthy"])
            link.assert_called_once()
            snapshot = controller.monitor_snapshot()
            self.assertEqual(snapshot.state, "partial")
            self.assertIn("Collision", snapshot.message_it)
