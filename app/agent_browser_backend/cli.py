"""Thin, shell-free wrapper around the agent-browser CLI."""
import json
import logging
import os
import shutil
import subprocess
import tempfile
import threading
import time

from common import edge_devtools

SESSION = "bing-points"
INSTALL_COMMAND = "npm i -g agent-browser"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class BrowserError(Exception):
	pass


class Cancelled(Exception):
	pass


def find_cli():
	"""Returns a directly executable agent-browser path, or None."""
	path = shutil.which("agent-browser")
	if not path or os.name != "nt":
		return path
	# The npm shim is a .cmd file, which would run arguments (search terms) through cmd.exe.
	native = os.path.join(os.path.dirname(path), "node_modules", "agent-browser", "bin", "agent-browser-win32-x64.exe")
	if os.path.exists(native):
		return native
	return path if path.lower().endswith(".exe") else None


def install_cli(log):
	"""Runs the npm install. Returns (path, "") on success or (None, error text)."""
	npm = shutil.which("npm")
	if not npm:
		return None, f"Install Node.js, then run:\n{INSTALL_COMMAND}"
	log("Installing agent-browser...")
	try:
		result = subprocess.run([npm, "i", "-g", "agent-browser"], capture_output=True, text=True,
			errors="replace", timeout=600, creationflags=NO_WINDOW)
		failure = result.stderr.strip()[-500:] if result.returncode else ""
	except (OSError, subprocess.TimeoutExpired) as e:
		failure = str(e)
	path = None if failure else find_cli()
	if path:
		return path, ""
	return None, f"Could not install agent-browser. Run manually:\n{INSTALL_COMMAND}\n\n{failure}"


def ensure_cli(ui, log):
	"""Returns the CLI path, offering to install it. None if it stays unavailable."""
	path = find_cli()
	if path:
		return path
	if not shutil.which("npm"):
		ui.show_error("agent-browser missing", f"Install Node.js, then run:\n{INSTALL_COMMAND}")
		return None
	if not ui.confirm("agent-browser missing", f"agent-browser is not installed.\n\nRun '{INSTALL_COMMAND}' now?"):
		log(f"agent-browser not installed. Run: {INSTALL_COMMAND}", "warn")
		return None
	path, error = install_cli(log)
	if not path:
		ui.show_error("Install failed", error)
	return path


class AgentBrowser:
	def __init__(self, path, executable, user_data_dir, cancel_event, profile_directory=None, log=None):
		self.path = path
		self.executable = executable
		self.profile = user_data_dir
		self.profile_directory = profile_directory  # a profile inside `profile`, e.g. "Profile 2"
		self.cancel_event = cancel_event
		self.log = log
		self.headed = None  # None = no browser open
		self.edge = None
		self._close_lock = threading.Lock()

	def run(self, *args, timeout=60, stdin=None, options=()):
		"""Runs one command and returns its `data` object."""
		if self.cancel_event.is_set() and args[0] != "close":
			# any command after close would silently start a new browser
			raise Cancelled()
		command = [self.path, "--session", SESSION, "--json", *options, *args]
		# Output goes to a file: the background daemon can inherit pipes and keep them open.
		with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
			try:
				subprocess.run(command, input=(stdin or "").encode("utf-8"), stdout=out, stderr=err,
					timeout=timeout, creationflags=NO_WINDOW)
			except subprocess.TimeoutExpired:
				raise BrowserError(f"agent-browser {args[0]} timed out after {timeout}s")
			except OSError as e:
				raise BrowserError(f"Could not run agent-browser: {e}")
			out.seek(0)
			text = out.read().decode("utf-8", errors="replace").strip()
			err.seek(0)
			stderr = err.read().decode("utf-8", errors="replace").strip()
		if stderr:
			# The daemon reports profile changes, launch warnings and relaunches here only.
			logging.debug(f"agent-browser {args[0]} stderr: {stderr}")
		try:
			reply = json.loads(text.splitlines()[-1])
		except (ValueError, IndexError):
			raise BrowserError(f"agent-browser {args[0]} gave no valid response" + (f": {stderr[-500:]}" if stderr else ""))
		if not reply.get("success"):
			raise BrowserError(f"agent-browser {args[0]}: {reply.get('error') or stderr[-500:]}")
		return reply.get("data") or {}

	def start(self, url, headed):
		"""(Re)launches Edge on the configured profile and opens url."""
		self.close()
		edge = edge_devtools.ApprovedEdge(self.executable, self.profile, self.profile_directory)
		self.edge = edge
		try:
			# Edge is launched normally on the real profile; agent-browser attaches over
			# approval-mode CDP, so the profile's app-bound cookies stay encrypted.
			ws_url = edge.launch(headed=headed)
			self.headed = headed
			self.run("open", "about:blank", options=["--cdp", ws_url])
		except (edge_devtools.SetupError, BrowserError) as e:
			self.close()
			raise BrowserError(f"Could not start Edge with this profile. Close every Edge window that uses it, then retry.\n{e}")
		self.open(url)

	def open(self, url):
		"""A slow page is not fatal: callers wait for what they need."""
		try:
			self.run("open", url)
		except BrowserError as e:
			logging.warning(f"Page load problem, continuing: {url} ({e})")

	def eval(self, script, timeout=60):
		return self.run("eval", "--stdin", stdin=script, timeout=timeout).get("result")

	def wait_for(self, script, timeout):
		"""Polls script until it returns something truthy; returns it, or None."""
		end = time.monotonic() + timeout
		while True:
			try:
				result = self.eval(script)
				if result:
					return result
			except BrowserError as e:
				logging.debug(f"Waiting: {e}")
			if time.monotonic() >= end:
				return None
			self.sleep(1)

	def sleep(self, seconds):
		if self.cancel_event.wait(seconds):
			raise Cancelled()

	def tabs(self):
		return self.run("tab", "list").get("tabs", [])

	def close(self):
		"""Closes the browser. True when no browser is left running."""
		with self._close_lock:
			return self._close_locked()

	def _close_locked(self):
		if self.headed is None and self.edge is None:
			return True
		cli_ok = True
		if self.headed is not None:
			try:
				self.run("close", timeout=20)
			except BrowserError as e:
				logging.debug(f"Error while closing browser: {e}")
				cli_ok = False
		if self.edge is not None:
			# agent-browser only disconnects from an external CDP browser, so Edge
			# itself is closed here (gracefully first, so it flushes its profile).
			if self.edge.close(self.log):
				self.edge = None
				closed = True
			else:
				closed = False
		else:
			closed = cli_ok
		if closed:
			self.headed = None
		return closed
