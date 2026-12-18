"""Approval-mode Edge launching. Run: .venv/Scripts/python -m unittest tests.test_edge_devtools"""
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock

from common import edge_devtools


def write_local_state(root, data):
	path = os.path.join(root, "Local State")
	with open(path, "w", encoding="utf-8") as f:
		json.dump(data, f)
	return path


def read_local_state(root):
	with open(os.path.join(root, "Local State"), encoding="utf-8") as f:
		return json.load(f)


def port_file(root):
	return os.path.join(root, "DevToolsActivePort")


class ActivePortTests(unittest.TestCase):
	def test_valid_port_file_is_read(self):
		with tempfile.TemporaryDirectory() as root:
			with open(port_file(root), "w", encoding="utf-8") as f:
				f.write("9222\n/devtools/browser/abc\n")
			self.assertEqual(edge_devtools.read_active_port(root), (9222, "/devtools/browser/abc"))

	def test_incomplete_or_invalid_port_files_are_ignored(self):
		with tempfile.TemporaryDirectory() as root:
			self.assertIsNone(edge_devtools.read_active_port(root))
			for content in ("9222\n", "not-a-port\n/devtools/browser/abc\n", "70000\n/devtools/browser/abc\n",
					"9222\n/json/version\n"):
				with open(port_file(root), "w", encoding="utf-8") as f:
					f.write(content)
				self.assertIsNone(edge_devtools.read_active_port(root))

	def test_remove_active_port_ignores_a_missing_file(self):
		with tempfile.TemporaryDirectory() as root:
			edge_devtools.remove_active_port(root)
			with open(port_file(root), "w", encoding="utf-8") as f:
				f.write("9222\n/devtools/browser/abc\n")
			edge_devtools.remove_active_port(root)
			self.assertFalse(os.path.exists(port_file(root)))


class ApprovalModeTests(unittest.TestCase):
	def test_pref_is_enabled_for_the_run_and_removed_afterward(self):
		with tempfile.TemporaryDirectory() as root:
			local_state = write_local_state(root, {"profile": {"last_used": "Profile 2"}})
			with edge_devtools.approval_mode(root):
				data = read_local_state(root)
				self.assertTrue(data["devtools"]["remote_debugging"]["user-enabled"])
				data["edge_change"] = True
				with open(local_state, "w", encoding="utf-8") as f:
					json.dump(data, f)
			self.assertEqual(read_local_state(root), {"profile": {"last_used": "Profile 2"}, "edge_change": True})

	def test_original_pref_value_is_restored(self):
		with tempfile.TemporaryDirectory() as root:
			write_local_state(root, {"devtools": {"remote_debugging": {"user-enabled": False, "allowed": True}}})
			with edge_devtools.approval_mode(root):
				self.assertTrue(read_local_state(root)["devtools"]["remote_debugging"]["user-enabled"])
			self.assertEqual(
				read_local_state(root),
				{"devtools": {"remote_debugging": {"user-enabled": False, "allowed": True}}},
			)

	def test_missing_local_state_is_created_and_cleaned_up(self):
		with tempfile.TemporaryDirectory() as root:
			with edge_devtools.approval_mode(root):
				self.assertTrue(read_local_state(root)["devtools"]["remote_debugging"]["user-enabled"])
			self.assertEqual(read_local_state(root), {})

	def test_stale_port_file_is_removed_before_and_after_the_run(self):
		with tempfile.TemporaryDirectory() as root:
			write_local_state(root, {})
			with open(port_file(root), "w", encoding="utf-8") as f:
				f.write("9222\n/devtools/browser/stale\n")
			with edge_devtools.approval_mode(root):
				self.assertFalse(os.path.exists(port_file(root)))
				with open(port_file(root), "w", encoding="utf-8") as f:
					f.write("9222\n/devtools/browser/new\n")
			self.assertFalse(os.path.exists(port_file(root)))

	def test_broken_local_state_stops_before_any_change(self):
		with tempfile.TemporaryDirectory() as root:
			path = os.path.join(root, "Local State")
			with open(path, "w", encoding="utf-8") as f:
				f.write("{broken")
			with self.assertRaisesRegex(edge_devtools.SetupError, "Could not read"):
				with edge_devtools.approval_mode(root):
					pass
			with open(path, encoding="utf-8") as f:
				self.assertEqual(f.read(), "{broken")

	def test_unreadable_local_state_after_the_run_falls_back_to_the_original(self):
		with tempfile.TemporaryDirectory() as root:
			path = write_local_state(root, {"profile": {"last_used": "Profile 2"}})
			with edge_devtools.approval_mode(root):
				with open(path, "w", encoding="utf-8") as f:
					f.write("{broken")
			self.assertEqual(read_local_state(root), {"profile": {"last_used": "Profile 2"}})


class ProfileCheckTests(unittest.TestCase):
	def test_a_profile_in_use_is_reported(self):
		with mock.patch.object(edge_devtools.edge_process, "user_data_processes", return_value=[10]):
			with self.assertRaises(edge_devtools.EdgeAlreadyRunning):
				edge_devtools.ensure_profile_closed("user-data")

	def test_a_free_profile_is_accepted(self):
		with mock.patch.object(edge_devtools.edge_process, "user_data_processes", return_value=[]):
			edge_devtools.ensure_profile_closed("user-data")

	def test_process_listing_failure_is_a_setup_error(self):
		with mock.patch.object(edge_devtools.edge_process, "user_data_processes", side_effect=OSError("no powershell")):
			with self.assertRaisesRegex(edge_devtools.SetupError, "no powershell"):
				edge_devtools.ensure_profile_closed("user-data")


class LaunchArgsTests(unittest.TestCase):
	def args(self, user_data_dir, profile_directory=None, headed=True):
		with mock.patch.object(edge_devtools.edge_profile, "is_default_user_data_dir", return_value=True):
			return edge_devtools.launch_args("msedge.exe", user_data_dir, profile_directory, headed)

	def test_default_user_data_dir_is_omitted_from_the_command_line(self):
		self.assertEqual(
			self.args("user-data", "Profile 2"),
			["msedge.exe", "--no-first-run", "--no-default-browser-check",
			 "--profile-directory=Profile 2", "about:blank"],
		)

	def test_custom_user_data_dir_is_passed_explicitly(self):
		with tempfile.TemporaryDirectory() as root:
			with mock.patch.object(edge_devtools.edge_profile, "is_default_user_data_dir", return_value=False):
				args = edge_devtools.launch_args("msedge.exe", root)
			self.assertIn(f"--user-data-dir={os.path.abspath(root)}", args)
			self.assertNotIn("--profile-directory=Profile 2", args)

	def test_background_runs_keep_the_window_offscreen(self):
		args = self.args("user-data", headed=False)
		self.assertIn("--window-position=-32000,-32000", args)
		self.assertIn("--window-size=800,600", args)
		self.assertNotIn("--headless=new", args)

	def test_visible_runs_have_no_offscreen_arguments(self):
		args = self.args("user-data", headed=True)
		self.assertNotIn("--window-position=-32000,-32000", args)


class ApprovedEdgeTests(unittest.TestCase):
	def make_edge(self, root):
		with mock.patch.object(edge_devtools.edge_profile, "is_default_user_data_dir", return_value=True):
			return edge_devtools.ApprovedEdge("msedge.exe", root, "Profile 2")

	def test_launch_returns_the_approved_websocket_and_starts_the_watcher(self):
		with tempfile.TemporaryDirectory() as root:
			edge = self.make_edge(root)
			proc = mock.MagicMock(pid=123, returncode=None)
			proc.poll.return_value = None
			with mock.patch.object(edge_devtools, "ensure_profile_closed"), \
					mock.patch.object(edge_devtools, "remove_active_port"), \
					mock.patch.object(edge_devtools.subprocess, "Popen", return_value=proc), \
					mock.patch.object(edge_devtools, "read_active_port", side_effect=[None, (9222, "/devtools/browser/abc")]), \
					mock.patch.object(edge_devtools.time, "sleep"), \
					mock.patch.object(edge_devtools, "ApprovalWatcher") as watcher:
				ws = edge.launch(headed=False)
			self.assertEqual(ws, "ws://127.0.0.1:9222/devtools/browser/abc")
			watcher.assert_called_once_with(123)
			watcher.return_value.start.assert_called_once()

	def test_a_profile_in_use_never_launches_edge(self):
		with tempfile.TemporaryDirectory() as root:
			edge = self.make_edge(root)
			with mock.patch.object(edge_devtools, "ensure_profile_closed",
					side_effect=edge_devtools.EdgeAlreadyRunning("in use")), \
					mock.patch.object(edge_devtools.subprocess, "Popen") as popen:
				with self.assertRaises(edge_devtools.EdgeAlreadyRunning):
					edge.launch()
			popen.assert_not_called()

	def test_an_edge_that_exits_during_startup_is_an_error(self):
		with tempfile.TemporaryDirectory() as root:
			edge = self.make_edge(root)
			proc = mock.MagicMock(pid=123, returncode=1)
			proc.poll.return_value = 1
			with mock.patch.object(edge_devtools, "ensure_profile_closed"), \
					mock.patch.object(edge_devtools, "remove_active_port"), \
					mock.patch.object(edge_devtools.subprocess, "Popen", return_value=proc), \
					mock.patch.object(edge_devtools, "read_active_port", return_value=None), \
					mock.patch.object(edge_devtools.time, "sleep"):
				with self.assertRaisesRegex(edge_devtools.SetupError, "exited during startup"):
					edge.launch()
			self.assertIsNone(edge._watcher)

	def test_a_startup_timeout_closes_the_launched_edge(self):
		with tempfile.TemporaryDirectory() as root:
			edge = self.make_edge(root)
			edge.start_timeout = 0
			proc = mock.MagicMock(pid=123, returncode=None)
			proc.poll.return_value = None
			with mock.patch.object(edge_devtools, "ensure_profile_closed"), \
					mock.patch.object(edge_devtools, "remove_active_port"), \
					mock.patch.object(edge_devtools.subprocess, "Popen", return_value=proc), \
					mock.patch.object(edge_devtools.edge_process, "close_user_data") as close:
				with self.assertRaisesRegex(edge_devtools.SetupError, "did not enable"):
					edge.launch()
			close.assert_called_once_with(os.path.abspath(root), None)

	def test_close_uses_a_graceful_profile_close_and_stops_the_watcher(self):
		with tempfile.TemporaryDirectory() as root:
			edge = self.make_edge(root)
			proc = mock.MagicMock(pid=123, returncode=None)
			proc.poll.side_effect = [None, 0]
			edge._proc = proc
			watcher = mock.MagicMock()
			edge._watcher = watcher
			with mock.patch.object(edge_devtools.edge_process, "close_user_data", return_value=1) as close:
				self.assertTrue(edge.close())
			watcher.stop.assert_called_once()
			close.assert_called_once_with(os.path.abspath(root), None)
			self.assertIsNone(edge._proc)

	def test_close_asks_edge_to_shut_down_through_cdp_first(self):
		with tempfile.TemporaryDirectory() as root:
			edge = self.make_edge(root)
			edge.ws_url = "ws://127.0.0.1:9222/devtools/browser/abc"
			proc = mock.MagicMock(pid=123, returncode=None)
			proc.poll.return_value = None
			edge._proc = proc
			watcher = mock.MagicMock()
			edge._watcher = watcher
			ws = mock.MagicMock()
			ws.recv.return_value = '{"id": 1, "result": {}}'
			with mock.patch.object(edge_devtools, "websocket") as websocket, \
					mock.patch.object(edge_devtools.edge_process, "close_user_data") as close:
				websocket.create_connection.return_value = ws
				self.assertTrue(edge.close())
			websocket.create_connection.assert_called_once_with(edge.ws_url, timeout=10.0)
			self.assertEqual(json.loads(ws.send.call_args[0][0]), {"id": 1, "method": "Browser.close"})
			proc.wait.assert_called_once_with(timeout=10.0)
			close.assert_not_called()
			watcher.stop.assert_called_once()
			self.assertIsNone(edge._proc)

	def test_close_falls_back_when_cdp_shutdown_fails(self):
		with tempfile.TemporaryDirectory() as root:
			edge = self.make_edge(root)
			edge.ws_url = "ws://127.0.0.1:9222/devtools/browser/abc"
			proc = mock.MagicMock(pid=123, returncode=None)
			proc.poll.side_effect = [None, 0]
			edge._proc = proc
			with mock.patch.object(edge_devtools, "websocket") as websocket, \
					mock.patch.object(edge_devtools.edge_process, "close_user_data", return_value=1) as close:
				websocket.create_connection.side_effect = OSError("no connection")
				self.assertTrue(edge.close())
			close.assert_called_once_with(os.path.abspath(root), None)
			self.assertIsNone(edge._proc)

	def test_close_reports_failure_while_edge_is_still_running(self):
		with tempfile.TemporaryDirectory() as root:
			edge = self.make_edge(root)
			proc = mock.MagicMock(pid=123, returncode=None)
			proc.poll.return_value = None
			edge._proc = proc
			with mock.patch.object(edge_devtools.edge_process, "close_user_data", return_value=0):
				self.assertFalse(edge.close())
			self.assertIs(edge._proc, proc)

	def test_close_does_nothing_when_edge_already_exited(self):
		with tempfile.TemporaryDirectory() as root:
			edge = self.make_edge(root)
			proc = mock.MagicMock(pid=123, returncode=0)
			proc.poll.return_value = 0
			edge._proc = proc
			with mock.patch.object(edge_devtools.edge_process, "close_user_data") as close:
				self.assertTrue(edge.close())
			close.assert_not_called()
			self.assertIsNone(edge._proc)


class WatcherTests(unittest.TestCase):
	def test_approval_dialogs_are_accepted(self):
		watcher = edge_devtools.ApprovalWatcher(123)
		stop = mock.Mock()
		stop.wait.side_effect = [False, True]
		watcher._stop_event = stop
		with mock.patch.object(edge_devtools, "find_approval_dialogs", return_value=[55]) as find, \
				mock.patch.object(edge_devtools, "_approve_dialog", return_value=True) as approve, \
				mock.patch.object(edge_devtools.time, "monotonic", return_value=10):
			watcher._run()
		find.assert_called_once_with(123)
		approve.assert_called_once_with(55)

	def test_dialog_click_reads_the_powershell_result(self):
		success = mock.Mock(returncode=0, stdout="clicked", stderr="")
		with mock.patch.object(edge_devtools.ctypes.windll.user32, "ShowWindow"), \
				mock.patch.object(edge_devtools.subprocess, "run", return_value=success) as run:
			self.assertTrue(edge_devtools._approve_dialog(55))
		self.assertEqual(run.call_args[0][0][0], "powershell")
		self.assertIn("55", run.call_args[0][0][-1])

	def test_dialog_click_failure_is_reported(self):
		failure = mock.Mock(returncode=0, stdout="missing", stderr="")
		with mock.patch.object(edge_devtools.ctypes.windll.user32, "ShowWindow"), \
				mock.patch.object(edge_devtools.subprocess, "run", return_value=failure):
			self.assertFalse(edge_devtools._approve_dialog(55))


if __name__ == "__main__":
	unittest.main()
