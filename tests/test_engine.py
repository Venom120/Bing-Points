"""Engine switch. Run: .venv/Scripts/python -m unittest tests.test_engine"""
import json
import os
import tempfile
import unittest
from tkinter import ttk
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

	def app(self, saved, found=None):
		"""found: what the startup check for agent-browser sees (None = not installed)."""
		with open(self.path, "w") as f:
			json.dump(saved, f)
		with mock.patch("agent_browser_backend.cli.find_cli", return_value=found) as find:
			app = main.BingPointsApp()
		self.find = find
		app.withdraw()
		app.update()  # process the ttk theme event before the app is torn down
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

	def installed_in_file(self):
		with open(self.path) as f:
			return json.load(f).get("agent_browser_installed")

	def test_startup_skips_check_when_already_installed(self):
		self.app({"agent_browser_installed": True})
		self.find.assert_not_called()

	def test_startup_check_saves_installed(self):
		app = self.app({}, found="ab.exe")
		self.assertTrue(app.vars["agent_browser_installed"].get())
		self.assertTrue(self.installed_in_file())

	def test_startup_check_saves_missing_and_checks_again_next_time(self):
		app = self.app({})
		self.assertFalse(app.vars["agent_browser_installed"].get())
		self.assertFalse(self.installed_in_file())
		self.app({"agent_browser_installed": False})
		self.find.assert_called_once()

	def test_saving_the_check_keeps_other_unsaved_settings_out(self):
		app = self.app({"num_searches": 5})
		app.vars["num_searches"].set(20)
		app._set_installed(True)
		with open(self.path) as f:
			self.assertEqual(json.load(f)["num_searches"], 5)

	def test_search_count_is_clamped_to_the_daily_maximum(self):
		app = self.app({"num_searches": 99})
		self.assertEqual(app.vars["num_searches"].get(), main.MAX_SEARCHES)

	def test_spinbox_stops_at_the_daily_maximum(self):
		app = self.app({})
		self.assertEqual(int(float(app.search_count_spinbox.cget("to"))), main.MAX_SEARCHES)

	def test_page_wait_is_saved_and_reloaded(self):
		app = self.app({})
		self.assertEqual(app.vars["page_wait"].get(), main.DEFAULT_PAGE_WAIT)
		app.vars["page_wait"].set(7)
		app.save_config()
		self.assertEqual(app.load_config()["page_wait"], 7)

	def test_page_wait_is_clamped(self):
		app = self.app({"page_wait": 999})
		self.assertEqual(app.vars["page_wait"].get(), 60)
		app = self.app({"page_wait": "bad"})
		self.assertEqual(app.vars["page_wait"].get(), main.DEFAULT_PAGE_WAIT)

	def test_install_button_and_red_switch_only_when_missing_and_toggled(self):
		app = self.app({})
		self.assertEqual(app.install_button.winfo_manager(), "")  # selenium side: hidden
		app.engine_switch.select("agent_browser")
		self.assertEqual(app.install_button.winfo_manager(), "pack")
		self.assertEqual(app.engine_switch.color, "#d93025")
		app.engine_switch.select("selenium")
		self.assertEqual(app.install_button.winfo_manager(), "")

	def test_installed_agent_browser_shows_green_and_no_button(self):
		app = self.app({}, found="ab.exe")
		app.engine_switch.select("agent_browser")
		self.assertEqual(app.install_button.winfo_manager(), "")
		self.assertEqual(app.engine_switch.color, "#2e9e4f")

	def test_install_done_saves_status_and_hides_button(self):
		app = self.app({"engine": "agent_browser"})
		self.assertEqual(app.install_button.winfo_manager(), "pack")
		app._install_done("ab.exe", "")
		self.assertTrue(self.installed_in_file())
		self.assertEqual(app.install_button.winfo_manager(), "")

	def test_failed_install_keeps_button(self):
		app = self.app({"engine": "agent_browser"})
		with mock.patch.object(app, "show_error") as error:
			app._install_done(None, "boom")
		error.assert_called_once()
		self.assertFalse(self.installed_in_file())
		self.assertEqual(app.install_button.winfo_manager(), "pack")

	def test_clicking_either_side_selects_it(self):
		app = self.app({})
		switch = app.engine_switch
		app.deiconify()  # events are only delivered to mapped widgets
		app.update()
		switch.canvas.event_generate("<Button-1>", x=5, y=5)
		self.assertEqual(app.vars["engine"].get(), "agent_browser")
		switch.left_label.event_generate("<Button-1>", x=2, y=2)
		self.assertEqual(app.vars["engine"].get(), "selenium")

	def test_one_headless_setting_covers_leetcode_with_agent_browser(self):
		app = self.app({"do_searches": False, "do_offers": False, "do_leetcode": True})
		self.assertEqual(str(app.headless_checkbutton.cget("state")), "disabled")  # Selenium's Leetcode needs a window
		app.engine_switch.select("agent_browser")
		self.assertEqual(str(app.headless_checkbutton.cget("state")), "normal")

	def test_run_uses_selected_engine(self):
		app = self.app({})
		app.thread_config = {"engine": "agent_browser"}
		with mock.patch.object(main.importlib, "import_module") as load, mock.patch.object(app, "after"):
			app.run_bot_logic()
		load.assert_called_once_with("agent_browser_backend")

	def test_force_close_is_saved_and_reloaded(self):
		app = self.app({})
		self.assertFalse(app.vars["force_close_edge"].get())
		app.vars["force_close_edge"].set(True)
		app.save_config()
		self.assertTrue(app.load_config()["force_close_edge"])

	def test_force_close_checkbox_is_red(self):
		app = self.app({})
		self.assertEqual(str(app.force_close_checkbutton.cget("style")), "Danger.TCheckbutton")
		self.assertEqual(ttk.Style(app).lookup("Danger.TCheckbutton", "foreground"), "#d93025")

	def test_force_close_hint_appears_when_ticked(self):
		with mock.patch("main.edge_settings.summary", return_value=""):
			app = self.app({})
			self.assertEqual(app.edge_warning_label.winfo_manager(), "")
			app.vars["force_close_edge"].set(True)
			app.update_widget_states()
		self.assertEqual(app.edge_warning_label.winfo_manager(), "pack")
		self.assertIn("unsaved tabs", app.edge_warning_label.cget("text"))

	def test_edge_setting_warning_is_shown_in_red(self):
		with mock.patch("main.edge_settings.summary", return_value="Edge may keep running."):
			app = self.app({})
		self.assertEqual(app.edge_warning_label.winfo_manager(), "pack")
		self.assertEqual(str(app.edge_warning_label.cget("foreground")), "#d93025")
		self.assertEqual(app.edge_warning_label.cget("text"), "Edge may keep running.")

	def test_force_close_runs_before_and_after_the_engine(self):
		app = self.app({})
		app.thread_config = {"engine": "agent_browser", "force_close_edge": True, "profile_path": "profile"}
		with mock.patch.object(main.edge_process, "close_profile") as close, \
				mock.patch.object(main.edge_settings, "warnings", return_value=[]), \
				mock.patch.object(main.importlib, "import_module"), \
				mock.patch.object(app, "after"):
			app.run_bot_logic()
		self.assertEqual(close.call_count, 2)
		self.assertEqual(close.call_args[0][0], "profile")
		self.assertTrue(callable(close.call_args[0][1]))

	def test_without_force_close_edge_is_left_alone(self):
		app = self.app({})
		app.thread_config = {"engine": "agent_browser", "profile_path": "profile"}
		with mock.patch.object(main.edge_process, "close_profile") as close, \
				mock.patch.object(main.edge_settings, "warnings", return_value=[]), \
				mock.patch.object(main.importlib, "import_module"), \
				mock.patch.object(app, "after"):
			app.run_bot_logic()
		close.assert_not_called()

	def test_edge_setting_warnings_are_logged(self):
		app = self.app({})
		app.thread_config = {"engine": "agent_browser", "profile_path": "profile"}
		with mock.patch.object(main.edge_settings, "warnings", return_value=["Startup boost is ON."]), \
				mock.patch.object(main.edge_process, "close_profile"), \
				mock.patch.object(main.importlib, "import_module"), \
				mock.patch.object(app, "log_status") as log, \
				mock.patch.object(app, "after"):
			app.run_bot_logic()
		log.assert_any_call("Startup boost is ON.", "warn")

	def test_config_paths_expand_environment_variables(self):
		variable = "USERPROFILE" if os.name == "nt" else "HOME"
		syntax = f"%{variable}%/AppData" if os.name == "nt" else f"${variable}/AppData"
		app = self.app({"profile_path": syntax})
		expected = os.path.join(os.path.expanduser("~"), "AppData")
		self.assertEqual(os.path.normpath(app.vars["profile_path"].get()), os.path.normpath(expected))

	def test_saving_a_home_path_keeps_it_shareable(self):
		app = self.app({})
		app.vars["profile_path"].set(os.path.join(os.path.expanduser("~"), "AppData", "Edge"))
		app.save_config()
		with open(self.path) as f:
			saved = json.load(f)["profile_path"]
		variable = "%USERPROFILE%" if os.name == "nt" else "$HOME"
		self.assertEqual(saved, variable + os.sep + "AppData" + os.sep + "Edge")

	def test_unsaved_variable_path_is_expanded_for_the_run(self):
		variable = "USERPROFILE" if os.name == "nt" else "HOME"
		syntax = f"%{variable}%/AppData" if os.name == "nt" else f"${variable}/AppData"
		app = self.app({})
		app.vars["profile_path"].set(syntax)
		with mock.patch.object(main.threading, "Thread"):
			app.start_bot_thread()
		expected = os.path.normpath(os.path.join(os.path.expanduser("~"), "AppData"))
		self.assertEqual(os.path.normpath(app.thread_config["profile_path"]), expected)

	def test_closing_the_app_during_a_run_force_closes_edge(self):
		app = self.app({"force_close_edge": True})
		app.thread_config = {"force_close_edge": True, "profile_path": "profile"}
		app.run_active = True
		with mock.patch.object(app, "_close_browser"), \
				mock.patch.object(main.edge_process, "close_profile") as close, \
				mock.patch.object(app, "destroy"):
			app.on_closing()
		close.assert_called_once()
		self.assertEqual(close.call_args[0][0], "profile")

	def test_cancel_with_force_close_frees_the_profile(self):
		app = self.app({"force_close_edge": True})
		app.thread_config = {"force_close_edge": True, "profile_path": "profile"}
		with mock.patch.object(app, "_close_browser"), \
				mock.patch.object(main.threading, "Thread") as thread:
			app.cancel_bot()
		thread.assert_called_once()
		self.assertEqual(thread.call_args.kwargs["args"], ("profile", app.log_status))


if __name__ == "__main__":
	unittest.main()
