"""agent-browser engine with the CLI mocked. Run: .venv/Scripts/python -m unittest tests.test_agent_browser"""
import contextlib
import json
import os
import subprocess
import tempfile
import threading
import unittest
from unittest import mock

import agent_browser_backend as engine
from agent_browser_backend import bing, cli, leetcode
from common import MAX_SEARCHES, edge_devtools, edge_profile

CONFIG = {"binary_path": "", "profile_path": ".", "do_searches": True, "do_offers": False, "do_leetcode": False,
	"headless": True, "timeout": 1, "num_searches": 1}


def browser(cancel=None):
	return cli.AgentBrowser("ab.exe", "edge.exe", "profile", cancel or threading.Event())


class CliTests(unittest.TestCase):
	def test_missing_cli_and_npm_only_shows_instructions(self):
		ui = mock.MagicMock()
		with mock.patch.object(cli.shutil, "which", return_value=None):
			self.assertIsNone(cli.ensure_cli(ui, mock.Mock()))
		ui.show_error.assert_called_once()
		ui.confirm.assert_not_called()

	def test_declined_install_runs_nothing(self):
		ui = mock.MagicMock()
		ui.confirm.return_value = False
		with mock.patch.object(cli, "find_cli", return_value=None), \
				mock.patch.object(cli.shutil, "which", return_value="npm"), \
				mock.patch.object(cli.subprocess, "run") as run:
			self.assertIsNone(cli.ensure_cli(ui, mock.Mock()))
		run.assert_not_called()

	def test_failed_install_is_reported(self):
		ui = mock.MagicMock()
		ui.confirm.return_value = True
		with mock.patch.object(cli, "find_cli", return_value=None), \
				mock.patch.object(cli.shutil, "which", return_value="npm"), \
				mock.patch.object(cli.subprocess, "run", return_value=mock.Mock(returncode=1, stderr="boom")):
			self.assertIsNone(cli.ensure_cli(ui, mock.Mock()))
		self.assertIn("boom", ui.show_error.call_args[0][1])

	def test_timeout_becomes_browser_error(self):
		with mock.patch.object(cli.subprocess, "run", side_effect=subprocess.TimeoutExpired("ab", 1)):
			with self.assertRaises(cli.BrowserError):
				browser().run("get", "url")

	def test_arguments_are_never_a_shell_string(self):
		def fake(command, stdout, **kwargs):
			self.assertIsInstance(command, list)
			self.assertNotIn("shell", kwargs)
			self.assertEqual(command[-1], 'a" & calc')
			stdout.write(b'{"success":true,"data":{}}')
		with mock.patch.object(cli.subprocess, "run", side_effect=fake):
			browser().run("fill", "#sb_form_q", "--", 'a" & calc')

	def test_cancel_blocks_everything_but_close(self):
		cancel = threading.Event()
		cancel.set()
		b = browser(cancel)
		b.headed = True
		with mock.patch.object(cli.subprocess, "run") as run:
			with self.assertRaises(cli.Cancelled):
				b.run("open", "https://example.com")
			run.assert_not_called()
			b.close()
		self.assertIn("close", run.call_args[0][0])

	def test_cancel_mid_run_closes_browser(self):
		b = mock.MagicMock()
		log = mock.Mock()
		with mock.patch.object(engine, "ensure_cli", return_value="ab"), \
				mock.patch.object(engine, "find_edge", return_value="edge"), \
				mock.patch.object(engine, "AgentBrowser", return_value=b), \
				mock.patch.object(engine.edge_devtools, "ensure_profile_closed"), \
				mock.patch.object(engine.edge_devtools, "approval_mode", lambda _: contextlib.nullcontext()), \
				mock.patch.object(engine, "run_bing", side_effect=cli.Cancelled()):
			engine.run(CONFIG, log, threading.Event(), mock.MagicMock())
		b.close.assert_called_once()
		log.assert_called_with("Run cancelled.")

	def test_failed_browser_close_frees_edge_before_the_run_setting_is_restored(self):
		b = mock.MagicMock()
		b.close.return_value = False
		with mock.patch.object(engine, "ensure_cli", return_value="ab"), \
				mock.patch.object(engine, "find_edge", return_value="edge"), \
				mock.patch.object(engine, "AgentBrowser", return_value=b), \
				mock.patch.object(engine.edge_devtools, "ensure_profile_closed"), \
				mock.patch.object(engine.edge_devtools, "approval_mode", lambda _: contextlib.nullcontext()), \
				mock.patch.object(engine, "run_bing"), \
				mock.patch.object(engine.edge_process, "close_profile") as close:
			engine.run(CONFIG, mock.Mock(), threading.Event(), mock.MagicMock())
		close.assert_called_once()
		self.assertEqual(close.call_args[0][0], CONFIG["profile_path"])

	def test_close_returns_false_when_edge_could_not_be_closed(self):
		b = browser()
		b.headed = True
		b.edge = mock.MagicMock()
		b.edge.close.return_value = False
		with mock.patch.object(b, "run"):
			self.assertFalse(b.close())
		self.assertTrue(b.headed)  # a failed close can be retried
		b.edge.close.return_value = True
		with mock.patch.object(b, "run"):
			self.assertTrue(b.close())
		self.assertIsNone(b.headed)
		self.assertIsNone(b.edge)

	def test_failure_message_keeps_cli_stderr(self):
		def fake(command, stdout, stderr, **kwargs):
			stderr.write(b"profile is locked")
		with mock.patch.object(cli.subprocess, "run", side_effect=fake):
			with self.assertRaisesRegex(cli.BrowserError, "profile is locked"):
				browser().run("open", "https://example.com")


class EdgeProfileTests(unittest.TestCase):
	def test_profile_folder_uses_its_parent_and_profile_directory(self):
		with tempfile.TemporaryDirectory() as root:
			profile = os.path.join(root, "Profile 2")
			os.makedirs(profile)
			open(os.path.join(profile, "Preferences"), "w").close()
			open(os.path.join(root, "Local State"), "w").close()
			self.assertEqual(edge_profile.resolve(profile), (os.path.normpath(root), "Profile 2"))

	def test_user_data_folder_is_used_as_is(self):
		with tempfile.TemporaryDirectory() as root:
			open(os.path.join(root, "Local State"), "w").close()
			self.assertEqual(edge_profile.resolve(root), (os.path.normpath(root), None))

	def test_custom_profile_folder_is_used_as_is(self):
		with tempfile.TemporaryDirectory() as root:
			open(os.path.join(root, "Preferences"), "w").close()
			self.assertEqual(edge_profile.resolve(root), (os.path.normpath(root), None))

	def test_default_user_data_dir_detection(self):
		with tempfile.TemporaryDirectory() as root:
			with mock.patch.object(edge_profile, "default_user_data_dir", return_value=root):
				self.assertTrue(edge_profile.is_default_user_data_dir(root))
				self.assertTrue(edge_profile.is_default_user_data_dir(root + os.sep + "."))
			with mock.patch.object(edge_profile, "default_user_data_dir", return_value=os.path.join(root, "other")):
				self.assertFalse(edge_profile.is_default_user_data_dir(root))


class ProfileTests(unittest.TestCase):
	def test_missing_profile_never_starts_browser(self):
		ui = mock.MagicMock()
		with mock.patch.object(engine, "ensure_cli", return_value="ab"), \
				mock.patch.object(engine, "find_edge", return_value="edge"), \
				mock.patch.object(engine, "AgentBrowser") as launched:
			engine.run(dict(CONFIG, profile_path=""), mock.Mock(), threading.Event(), ui)
		launched.assert_not_called()
		ui.show_error.assert_called_once()

	def test_profile_folder_is_launched_through_its_user_data_dir(self):
		ui = mock.MagicMock()
		with tempfile.TemporaryDirectory() as root:
			profile = os.path.join(root, "Profile 2")
			os.makedirs(profile)
			open(os.path.join(profile, "Preferences"), "w").close()
			with open(os.path.join(root, "Local State"), "w", encoding="utf-8") as f:
				f.write("{}")
			config = dict(CONFIG, profile_path=profile, do_searches=False, do_offers=False, do_leetcode=False)
			with mock.patch.object(engine, "ensure_cli", return_value="ab"), \
					mock.patch.object(engine, "find_edge", return_value="edge"), \
					mock.patch.object(engine, "AgentBrowser") as launched, \
					mock.patch.object(engine.edge_devtools, "ensure_profile_closed"):
				engine.run(config, mock.Mock(), threading.Event(), ui)
			launched.assert_called_once_with("ab", "edge", os.path.normpath(root), mock.ANY, "Profile 2", mock.ANY)

	def test_default_user_data_folder_uses_approval_mode_without_an_alias(self):
		ui = mock.MagicMock()
		with tempfile.TemporaryDirectory() as root:
			profile = os.path.join(root, "Profile 2")
			os.makedirs(profile)
			open(os.path.join(profile, "Preferences"), "w").close()
			local_state = os.path.join(root, "Local State")
			with open(local_state, "w", encoding="utf-8") as f:
				f.write('{"profile": {"last_used": "Profile 2"}}')
			seen = {}

			def make_browser(path, executable, user_data_dir, cancel_event, profile_directory, log):
				with open(local_state, encoding="utf-8") as f:
					data = json.load(f)
				seen.update(
					user_data_dir=user_data_dir,
					profile_directory=profile_directory,
					pref=data["devtools"]["remote_debugging"]["user-enabled"],
				)
				return mock.MagicMock()

			config = dict(CONFIG, profile_path=profile, do_searches=False, do_offers=False, do_leetcode=False)
			with mock.patch.object(engine, "ensure_cli", return_value="ab"), \
					mock.patch.object(engine, "find_edge", return_value="edge"), \
					mock.patch.object(engine, "AgentBrowser", side_effect=make_browser), \
					mock.patch.object(engine.edge_devtools, "ensure_profile_closed"):
				engine.run(config, mock.Mock(), threading.Event(), ui)
			self.assertEqual(seen["user_data_dir"], os.path.normpath(root))
			self.assertEqual(seen["profile_directory"], "Profile 2")
			self.assertTrue(seen["pref"])
			with open(local_state, encoding="utf-8") as f:
				after = json.load(f)
			self.assertEqual(after, {"profile": {"last_used": "Profile 2"}})

	def test_running_edge_is_reported_before_local_state_is_changed(self):
		ui = mock.MagicMock()
		with tempfile.TemporaryDirectory() as root:
			profile = os.path.join(root, "Profile 2")
			os.makedirs(profile)
			open(os.path.join(profile, "Preferences"), "w").close()
			local_state = os.path.join(root, "Local State")
			with open(local_state, "w", encoding="utf-8") as f:
				f.write('{"profile": {"last_used": "Profile 2"}}')
			config = dict(CONFIG, profile_path=profile, do_searches=False, do_offers=False, do_leetcode=False)
			with mock.patch.object(engine, "ensure_cli", return_value="ab"), \
					mock.patch.object(engine, "find_edge", return_value="edge"), \
					mock.patch.object(engine, "AgentBrowser") as launched, \
					mock.patch.object(engine.edge_devtools, "approval_mode") as approval, \
					mock.patch.object(
						engine.edge_devtools, "ensure_profile_closed",
						side_effect=edge_devtools.EdgeAlreadyRunning("Edge is already running with this profile."),
					):
				engine.run(config, mock.Mock(), threading.Event(), ui)
			launched.assert_not_called()
			approval.assert_not_called()
			self.assertIn("Close every Edge window", ui.show_error.call_args[0][1])
			with open(local_state, encoding="utf-8") as f:
				self.assertEqual(json.load(f), {"profile": {"last_used": "Profile 2"}})

	def test_profile_directory_is_launched_and_cli_attaches_over_external_cdp(self):
		b = cli.AgentBrowser("ab.exe", "edge.exe", "user-data", threading.Event(), "Profile 2", mock.Mock())
		ws = "ws://127.0.0.1:9222/devtools/browser/guid"
		edge = mock.MagicMock()
		edge.launch.return_value = ws
		with mock.patch.object(cli.edge_devtools, "ApprovedEdge", return_value=edge) as cls, \
				mock.patch.object(b, "run") as run:
			b.start("https://www.bing.com", headed=False)
		cls.assert_called_once_with("edge.exe", "user-data", "Profile 2")
		edge.launch.assert_called_once_with(headed=False)
		self.assertEqual(run.call_args_list, [
			mock.call("open", "about:blank", options=["--cdp", ws]),
			mock.call("open", "https://www.bing.com"),
		])
		self.assertIs(b.edge, edge)
		self.assertFalse(b.headed)

	def test_locked_profile_stops_the_run(self):
		b = browser()
		with mock.patch.object(cli.edge_devtools, "ApprovedEdge") as cls:
			cls.return_value.launch.side_effect = edge_devtools.EdgeAlreadyRunning("profile in use")
			with self.assertRaisesRegex(cli.BrowserError, "Close every Edge window"):
				b.start("https://example.com", headed=True)
		cls.return_value.close.assert_called_once()
		self.assertIsNone(b.edge)

	def test_failed_attach_closes_the_launched_edge(self):
		b = browser()
		edge = mock.MagicMock()
		edge.launch.return_value = "ws://127.0.0.1:9222/devtools/browser/guid"
		edge.close.return_value = True
		with mock.patch.object(cli.edge_devtools, "ApprovedEdge", return_value=edge), \
				mock.patch.object(b, "run", side_effect=[cli.BrowserError("attach failed"), None]):
			with self.assertRaisesRegex(cli.BrowserError, "Close every Edge window"):
				b.start("https://example.com", headed=True)
		edge.close.assert_called_once()
		self.assertIsNone(b.edge)


class SearchCapTests(unittest.TestCase):
	"""Searches stop when the flyout says today's 60 search points are earned."""

	def run_searches(self, progress, count=3):
		browser = mock.MagicMock()
		log = mock.Mock()
		with mock.patch.object(bing, "get_trends", return_value=["a", "b", "c"]), \
				mock.patch.object(bing, "get_search_progress", side_effect=progress):
			bing.perform_searches(browser, count, 1, log)
		presses = [c for c in browser.run.call_args_list if c.args[:1] == ("press",)]
		return presses, log

	def test_complete_daily_points_skip_searches(self):
		presses, log = self.run_searches([{"earned": 60, "cap": 60}])
		self.assertEqual(presses, [])
		log.assert_any_call("Daily search points already earned (60/60); skipping searches.", "warn")

	def test_stops_as_soon_as_the_cap_is_reached(self):
		presses, log = self.run_searches([
			{"earned": 54, "cap": 60}, {"earned": 57, "cap": 60}, {"earned": 60, "cap": 60},
		])
		self.assertEqual(len(presses), 2)
		log.assert_any_call("Daily search cap reached (60/60); skipping the remaining searches.")

	def test_unknown_progress_still_searches(self):
		presses, _ = self.run_searches([None, None, None, None])
		self.assertEqual(len(presses), 3)

	def test_search_count_is_limited_to_the_daily_maximum(self):
		browser = mock.MagicMock()
		with mock.patch.object(bing, "get_trends", return_value=["t"] * 30) as trends, \
				mock.patch.object(bing, "get_search_progress", return_value={"earned": 0, "cap": 60}):
			bing.perform_searches(browser, 99, 1, mock.Mock())
		trends.assert_called_once_with(browser, MAX_SEARCHES, 1, mock.ANY)

	def test_page_wait_is_used_for_plain_result_pages(self):
		browser, log = mock.MagicMock(), mock.Mock()
		bing.wait_on_results(browser, 5, False, log)
		browser.sleep.assert_called_once_with(5)
		browser.run.assert_not_called()

	def test_early_result_pages_wait_and_scroll(self):
		browser, log = mock.MagicMock(), mock.Mock()
		bing.wait_on_results(browser, 6, True, log)
		scroll = browser.run.call_args
		self.assertEqual(scroll.args[:2], ("scroll", "down"))
		self.assertTrue(300 <= int(scroll.args[2]) <= 500)
		self.assertEqual([c.args[0] for c in browser.sleep.call_args_list], [1.5, 4.5])

	def test_only_first_two_search_pages_scroll(self):
		browser = mock.MagicMock()
		with mock.patch.object(bing, "get_trends", return_value=["a", "b", "c", "d"]), \
				mock.patch.object(bing, "get_search_progress", return_value={"earned": 0, "cap": 60}):
			bing.perform_searches(browser, 4, 1, mock.Mock(), page_wait=2)
		scrolls = [c for c in browser.run.call_args_list if c.args[:1] == ("scroll",)]
		self.assertEqual(len(scrolls), 2)


class FakeLeetcode:
	"""Answers leetcode._fetch: submit replies and verdicts are consumed in order."""
	def __init__(self, status="NotStart", signed_in=True, submits=(), checks=()):
		self.status, self.signed_in = status, signed_in
		self.submits, self.checks = list(submits), list(checks)
		self.posted = []

	def __call__(self, browser, url, body=None):
		if url == "/graphql/":
			if "streakCounter" in body["query"]:
				return {"status": 200, "body": {"data": {"streakCounter": {"streakCount": 7}}}}
			return {"status": 200, "body": {"data": {
				"userStatus": {"isSignedIn": self.signed_in},
				"activeDailyCodingChallengeQuestion": {"userStatus": self.status, "question": {"titleSlug": "x", "questionId": "1"}},
			}}}
		if url.endswith("/submit/"):
			self.posted.append(body["typed_code"])
			status, ident = self.submits.pop(0)
			return {"status": status, "body": {"submission_id": ident} if ident else None}
		verdict = self.checks.pop(0) if self.checks else None
		return {"status": 200, "body": {"state": "SUCCESS", "status_msg": verdict} if verdict else {"state": "PENDING"}}


class LeetcodeFlowTests(unittest.TestCase):
	def solve(self, fake):
		with mock.patch.object(leetcode, "_fetch", fake), \
				mock.patch.object(leetcode, "python_solutions", return_value=iter("abcd")):
			return leetcode.solve_daily(mock.MagicMock(), mock.Mock())

	def test_already_solved_is_skipped(self):
		fake = FakeLeetcode(status="Finish")
		self.assertEqual(self.solve(fake), "skipped")
		self.assertEqual(fake.posted, [])

	def test_accepted(self):
		fake = FakeLeetcode(submits=[(200, 1)], checks=["Accepted"])
		self.assertEqual(self.solve(fake), "accepted")
		self.assertEqual(fake.posted, ["a"])

	def test_wrong_answer_then_accepted(self):
		fake = FakeLeetcode(submits=[(200, 1), (200, 2)], checks=["Wrong Answer", "Accepted"])
		self.assertEqual(self.solve(fake), "accepted")
		self.assertEqual(fake.posted, ["a", "b"])

	def test_stops_after_three_solutions(self):
		fake = FakeLeetcode(submits=[(200, 1)] * 3, checks=["Wrong Answer"] * 3)
		self.assertEqual(self.solve(fake), "failed")
		self.assertEqual(fake.posted, ["a", "b", "c"])

	def test_rate_limit_retries_same_solution(self):
		fake = FakeLeetcode(submits=[(429, None), (200, 1)], checks=["Accepted"])
		self.assertEqual(self.solve(fake), "accepted")
		self.assertEqual(fake.posted, ["a", "a"])

	def test_poll_timeout_does_not_submit_again(self):
		fake = FakeLeetcode(submits=[(200, 1)])
		self.assertEqual(self.solve(fake), "failed")
		self.assertEqual(fake.posted, ["a"])

	def test_signed_out_and_declined_never_submits(self):
		fake = FakeLeetcode(signed_in=False)
		ui = mock.MagicMock()
		ui.confirm.return_value = False
		with mock.patch.object(leetcode, "_fetch", fake):
			leetcode.run(mock.MagicMock(), CONFIG, mock.Mock(), ui)
		self.assertEqual(fake.posted, [])
		ui.confirm.assert_called_once()

	def test_headless_setting_is_respected(self):
		b = mock.MagicMock()
		b.headed = None
		with mock.patch.object(leetcode, "_fetch", FakeLeetcode(status="Finish")):
			leetcode.run(b, CONFIG, mock.Mock(), mock.MagicMock())
		b.start.assert_called_once_with(mock.ANY, headed=False)

	def test_signed_out_headless_run_opens_a_window_for_the_user(self):
		b = mock.MagicMock()
		b.headed = False
		ui = mock.MagicMock()
		ui.confirm.return_value = False
		with mock.patch.object(leetcode, "_fetch", FakeLeetcode(signed_in=False)):
			leetcode.run(b, CONFIG, mock.Mock(), ui)
		self.assertEqual(b.start.call_args_list[-1], mock.call(mock.ANY, headed=True))

	def test_solved_run_shows_streak(self):
		ui = mock.MagicMock()
		with mock.patch.object(leetcode, "_fetch", FakeLeetcode(status="Finish")):
			leetcode.run(mock.MagicMock(), CONFIG, mock.Mock(), ui)
		ui.set_summary.assert_called_once_with("LeetCode streak: 7")


if __name__ == "__main__":
	unittest.main()
