"""Engine switch. Run: .venv/Scripts/python -m unittest test_engine"""
import json
import os
import tempfile
import unittest
from unittest import mock

import main


class EngineSwitchTests(unittest.TestCase):
	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.path = os.path.join(folder.name, "config.json")
		patcher = mock.patch.object(main, "CONFIG_FILE", self.path)
		patcher.start()
		self.addCleanup(patcher.stop)

	def app(self, saved):
		with open(self.path, "w") as f:
			json.dump(saved, f)
		app = main.BingPointsApp()
		app.withdraw()
		self.addCleanup(app.destroy)
		return app

	def driver_states(self, app):
		return [str(w.cget("state")) for w in app.driver_path_widgets]

	def test_old_config_defaults_to_selenium(self):
		app = self.app({"headless": True})
		self.assertEqual(app.vars["engine"].get(), "selenium")
		self.assertEqual(self.driver_states(app), ["normal", "normal"])

	def test_unknown_engine_falls_back(self):
		self.assertEqual(self.app({"engine": "nope"}).vars["engine"].get(), "selenium")

	def test_switch_is_saved_and_reloaded(self):
		app = self.app({})
		app.vars["engine"].set("agent_browser")
		app.update_widget_states()
		self.assertEqual(self.driver_states(app), ["disabled", "disabled"])
		app.save_config()
		self.assertEqual(app.load_config()["engine"], "agent_browser")

	def test_run_uses_selected_engine(self):
		app = self.app({})
		app.thread_config = {"engine": "agent_browser"}
		with mock.patch.object(main.importlib, "import_module") as load, mock.patch.object(app, "after"):
			app.run_bot_logic()
		load.assert_called_once_with("agent_browser_backend")


if __name__ == "__main__":
	unittest.main()
