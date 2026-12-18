"""Force-closing Edge and reading its background settings. Run: .venv/Scripts/python -m unittest tests.test_edge_close"""
import json
import os
import tempfile
import unittest
from unittest import mock

from common import edge_process, edge_profile, edge_settings


def make_profile(root, name="Profile 2", local_state=None):
	"""Creates the files edge_profile.resolve needs to see a profile folder."""
	profile = os.path.join(root, name)
	os.makedirs(profile)
	open(os.path.join(profile, "Preferences"), "w").close()
	with open(os.path.join(root, "Local State"), "w", encoding="utf-8") as f:
		json.dump(local_state or {}, f)
	return profile


class EdgeProcessTests(unittest.TestCase):
	def test_missing_profile_never_looks_for_processes(self):
		with mock.patch.object(edge_process, "_list_processes") as listing:
			self.assertEqual(edge_process.profile_processes(""), [])
		listing.assert_not_called()

	def test_only_processes_on_the_selected_user_data_dir_match(self):
		with tempfile.TemporaryDirectory() as root:
			profile = make_profile(root)
			with mock.patch.object(edge_process, "_list_processes", return_value=[
				{"pid": 10, "user_data_dir": root},
				{"pid": 11, "user_data_dir": os.path.join(root, "Other")},
			]):
				self.assertEqual(edge_process.profile_processes(profile), [10])

	def test_processes_on_the_profile_folder_match_its_user_data_dir(self):
		with tempfile.TemporaryDirectory() as root:
			profile = make_profile(root)
			other = os.path.join(root, "Other")
			os.makedirs(other)
			with mock.patch.object(edge_process, "_list_processes", return_value=[
				{"pid": 10, "user_data_dir": root},
				{"pid": 11, "user_data_dir": other},
			]):
				self.assertEqual(edge_process.profile_processes(profile), [10])
				self.assertEqual(edge_process.user_data_processes(root), [10])

	def test_switch_value_handles_quoted_and_unquoted_paths(self):
		quoted = r'msedge.exe --user-data-dir="C:\A B\User Data" --profile-directory=Profile 2'
		unquoted = r"msedge.exe --user-data-dir=C:\A\User"
		self.assertEqual(edge_process._switch_value(quoted, "user-data-dir"), r"C:\A B\User Data")
		self.assertEqual(edge_process._switch_value(unquoted, "user-data-dir"), r"C:\A\User")
		self.assertIsNone(edge_process._switch_value("msedge.exe", "user-data-dir"))

	def test_default_user_data_dir_is_used_without_a_switch(self):
		with mock.patch.object(edge_process, "_default_user_data", return_value=r"C:\Default"):
			processes = edge_process._parse_process_list('[{"pid": 5, "command_line": "msedge.exe"}]')
		self.assertEqual(processes, [{"pid": 5, "user_data_dir": r"C:\Default"}])

	def test_parse_process_list_accepts_one_or_many_entries(self):
		one = edge_process._parse_process_list('{"pid": 1, "command_line": "msedge.exe --user-data-dir=C:\\\\A"}')
		many = edge_process._parse_process_list(
			'[{"pid": 1, "command_line": "msedge.exe --user-data-dir=C:\\\\A"},'
			' {"pid": 2, "command_line": "msedge.exe --user-data-dir=C:\\\\B"}]'
		)
		self.assertEqual([p["pid"] for p in one], [1])
		self.assertEqual([p["pid"] for p in many], [1, 2])

	def test_posix_listing_skips_child_processes_and_other_programs(self):
		output = (
			"100 /usr/bin/msedge --user-data-dir=/home/u/.config/microsoft-edge\n"
			"101 /usr/bin/msedge --type=renderer --user-data-dir=/home/u/.config/microsoft-edge\n"
			"102 /usr/bin/bash bash\n"
		)
		with mock.patch.object(edge_process.subprocess, "run", return_value=mock.Mock(returncode=0, stdout=output, stderr="")):
			processes = edge_process._posix_processes()
		self.assertEqual([p["pid"] for p in processes], [100])

	def test_close_profile_kills_matching_processes_and_waits(self):
		with tempfile.TemporaryDirectory() as root:
			profile = make_profile(root)
			log = mock.Mock()
			with mock.patch.object(edge_process, "profile_processes", return_value=[10, 11]), \
					mock.patch.object(edge_process, "_kill", return_value=True) as kill, \
					mock.patch.object(edge_process.time, "sleep") as sleep:
				self.assertEqual(edge_process.close_profile(profile, log), 2)
			self.assertEqual(kill.call_count, 2)
			sleep.assert_called_once()
			log.assert_any_call("Closing 2 Edge process(es) using this profile...", "info")
			log.assert_any_call("Closed 2 Edge process(es).", "info")

	def test_close_profile_does_nothing_when_no_process_uses_the_profile(self):
		with tempfile.TemporaryDirectory() as root:
			profile = make_profile(root)
			log = mock.Mock()
			with mock.patch.object(edge_process, "profile_processes", return_value=[]):
				self.assertEqual(edge_process.close_profile(profile, log), 0)
			log.assert_not_called()

	def test_process_list_failure_is_a_warning_not_a_crash(self):
		with tempfile.TemporaryDirectory() as root:
			profile = make_profile(root)
			log = mock.Mock()
			with mock.patch.object(edge_process, "profile_processes", side_effect=OSError("no powershell")):
				self.assertEqual(edge_process.close_profile(profile, log), 0)
			self.assertIn("no powershell", log.call_args[0][0])
			self.assertEqual(log.call_args[0][1], "warn")


class GracefulCloseTests(unittest.TestCase):
	"""Force-close must ask Edge to exit first so it can flush its profile."""

	def test_kill_asks_edge_to_close_before_force_killing(self):
		with mock.patch.object(edge_process, "_request_close") as request, \
				mock.patch.object(edge_process, "_wait_for_exit", return_value=True) as wait, \
				mock.patch.object(edge_process, "_force_kill") as force:
			self.assertTrue(edge_process._kill(10))
		request.assert_called_once_with(10)
		wait.assert_called_once_with(10)
		force.assert_not_called()

	def test_kill_force_kills_only_after_the_graceful_close_times_out(self):
		log = mock.Mock()
		with mock.patch.object(edge_process, "_request_close") as request, \
				mock.patch.object(edge_process, "_wait_for_exit", side_effect=[False, True]) as wait, \
				mock.patch.object(edge_process, "_force_kill", return_value=True) as force:
			self.assertTrue(edge_process._kill(10, log))
		request.assert_called_once_with(10)
		self.assertEqual(wait.call_args_list, [mock.call(10), mock.call(10, timeout=2.0)])
		force.assert_called_once_with(10)
		log.assert_any_call("Edge process 10 did not close in time; force-closing it.", "warn")

	def test_kill_reports_failure_when_even_the_force_kill_fails(self):
		with mock.patch.object(edge_process, "_request_close"), \
				mock.patch.object(edge_process, "_wait_for_exit", side_effect=[False, False]), \
				mock.patch.object(edge_process, "_force_kill", return_value=False):
			self.assertFalse(edge_process._kill(10, mock.Mock()))

	def test_graceful_close_does_not_use_the_force_switch(self):
		run = mock.Mock(return_value=mock.Mock(returncode=0))
		with mock.patch.object(edge_process.os, "name", "nt"), \
				mock.patch.object(edge_process.subprocess, "run", run):
			self.assertTrue(edge_process._request_close(10))
		self.assertEqual(run.call_args[0][0], ["taskkill", "/T", "/PID", "10"])

	def test_force_kill_uses_the_force_switch(self):
		run = mock.Mock(return_value=mock.Mock(returncode=0))
		with mock.patch.object(edge_process.os, "name", "nt"), \
				mock.patch.object(edge_process.subprocess, "run", run):
			self.assertTrue(edge_process._force_kill(10))
		self.assertEqual(run.call_args[0][0], ["taskkill", "/F", "/T", "/PID", "10"])

	def test_is_running_reads_the_tasklist_output(self):
		found = mock.Mock(returncode=0, stdout="msedge.exe                    10 Console                    1    100,000 K\n")
		missing = mock.Mock(returncode=0, stdout="INFO: No tasks are running which match the specified criteria.\n")
		with mock.patch.object(edge_process.os, "name", "nt"), \
				mock.patch.object(edge_process.subprocess, "run", return_value=found):
			self.assertTrue(edge_process._is_running(10))
		with mock.patch.object(edge_process.os, "name", "nt"), \
				mock.patch.object(edge_process.subprocess, "run", return_value=missing):
			self.assertFalse(edge_process._is_running(10))

	def test_wait_for_exit_polls_until_the_process_is_gone(self):
		with mock.patch.object(edge_process, "_is_running", side_effect=[True, True, False]) as running, \
				mock.patch.object(edge_process.time, "sleep") as sleep, \
				mock.patch.object(edge_process.time, "monotonic", side_effect=[0, 1, 2, 3]):
			self.assertTrue(edge_process._wait_for_exit(10, timeout=10))
		self.assertEqual(running.call_count, 3)
		self.assertEqual(sleep.call_count, 2)

	def test_wait_for_exit_times_out(self):
		with mock.patch.object(edge_process, "_is_running", return_value=True), \
				mock.patch.object(edge_process.time, "sleep"), \
				mock.patch.object(edge_process.time, "monotonic", side_effect=[0, 0.5, 1.5]):
			self.assertFalse(edge_process._wait_for_exit(10, timeout=1))


class EdgeSettingsTests(unittest.TestCase):
	def settings(self, state, profile_name="Profile 2", fast_startup=False):
		with tempfile.TemporaryDirectory() as root:
			profile = make_profile(root, profile_name, state)
			with mock.patch.object(edge_settings, "_fast_startup", return_value=fast_startup):
				return edge_settings.read(profile), edge_settings.summary(profile), edge_settings.warnings(profile)

	def test_startup_boost_and_background_apps_are_detected(self):
		state = {
			"startup_boost": {"enabled": True},
			"background_mode": {"enabled": False},
			"profile": {
				"last_used": "Profile 2",
				"info_cache": {"Profile 2": {"background_apps": True}},
			},
		}
		settings, summary, warnings = self.settings(state)
		self.assertTrue(settings["checked"])
		self.assertEqual(settings["profile"], "Profile 2")
		self.assertTrue(settings["startup_boost"])
		self.assertTrue(settings["background_apps"])
		self.assertIn("Startup boost", summary)
		self.assertIn("background apps", summary)
		self.assertIn("edge://settings/system", summary)
		self.assertEqual(len(warnings), 2)

	def test_global_background_mode_is_detected_for_a_user_data_folder(self):
		with tempfile.TemporaryDirectory() as root:
			with open(os.path.join(root, "Local State"), "w", encoding="utf-8") as f:
				json.dump({"background_mode": {"enabled": True}}, f)
			with mock.patch.object(edge_settings, "_fast_startup", return_value=False):
				summary = edge_settings.summary(root)
		self.assertIn("background apps", summary)

	def test_settings_that_are_off_produce_no_warning(self):
		state = {
			"startup_boost": {"enabled": False},
			"background_mode": {"enabled": False},
			"profile": {"last_used": "Profile 2", "info_cache": {"Profile 2": {"background_apps": False}}},
		}
		settings, summary, warnings = self.settings(state)
		self.assertTrue(settings["checked"])
		self.assertEqual(summary, "")
		self.assertEqual(warnings, [])

	def test_windows_fast_startup_alone_is_reported(self):
		state = {"profile": {"info_cache": {"Profile 2": {"background_apps": False}}}}
		_, summary, warnings = self.settings(state, fast_startup=True)
		self.assertIn("Windows Fast Startup", summary)
		self.assertIn("Power Options", summary)
		self.assertEqual(len(warnings), 1)
		self.assertIn("Fast Startup", warnings[0])

	def test_missing_or_broken_local_state_is_ignored(self):
		with tempfile.TemporaryDirectory() as root:
			self.assertEqual(edge_settings.summary(os.path.join(root, "missing")), "")
			profile = make_profile(root)
			with open(os.path.join(root, "Local State"), "w", encoding="utf-8") as f:
				f.write("{broken")
			with mock.patch.object(edge_settings, "_fast_startup", return_value=False):
				self.assertEqual(edge_settings.summary(profile), "")


if __name__ == "__main__":
	unittest.main()
