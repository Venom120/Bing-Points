"""Edge's approval-mode remote debugging on the real, default profile.

Edge refuses `--remote-debugging-port` / `--remote-debugging-pipe` when the
default user data directory is used, and otherwise disables app-bound (v20)
cookie decryption, which wipes saved site sessions. Edge's newer approval mode
is different: when the `devtools.remote_debugging.user-enabled` Local State
preference is on, Edge starts a local DevTools endpoint on its real profile
without any remote-debugging switch. Each WebSocket connection asks the user
to approve it ("Allow remote debugging?"); the engine accepts that prompt
automatically for its own connection, then restores the preference after the
run so normal Edge launches are unaffected.
"""
import contextlib
import ctypes
import json
import logging
import os
import subprocess
import tempfile
import threading
import time

from . import edge_process, edge_profile

try:
	import websocket
except ImportError:  # optional: only used for a graceful CDP Browser.close
	websocket = None

APPROVAL_TITLE = "Allow remote debugging?"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PREF_PATH = ("devtools", "remote_debugging", "user-enabled")
_MISSING = object()

APPROVE_SCRIPT = r"""
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
try {
  $el = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr][long]%d)
  $cond = New-Object System.Windows.Automation.PropertyCondition(
    [System.Windows.Automation.AutomationElement]::NameProperty, "Allow")
  $btn = $el.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $cond)
  if ($btn) {
    $pattern = $btn.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
    $pattern.Invoke()
    Write-Output "clicked"
  } else {
    Write-Output "missing"
  }
} catch {
  Write-Output "error"
}
"""


class SetupError(Exception):
	"""Edge's approval-mode debugging could not be prepared or started."""


class EdgeAlreadyRunning(SetupError):
	"""Another Edge instance already owns the profile."""


def _local_state_path(user_data_dir):
	return os.path.join(user_data_dir, "Local State")


def active_port_path(user_data_dir):
	return os.path.join(user_data_dir, "DevToolsActivePort")


def remove_active_port(user_data_dir):
	try:
		os.remove(active_port_path(user_data_dir))
	except OSError:
		pass


def read_active_port(user_data_dir):
	"""Returns (port, websocket_path) from DevToolsActivePort, or None while incomplete."""
	try:
		with open(active_port_path(user_data_dir), "r", encoding="utf-8") as f:
			lines = [line.strip() for line in f.read().splitlines() if line.strip()]
	except OSError:
		return None
	if len(lines) < 2:
		return None
	try:
		port = int(lines[0])
	except ValueError:
		return None
	if not 0 < port < 65536:
		return None
	path = lines[1]
	if not path.startswith("/devtools/browser/"):
		return None
	return port, path


def _read_local_state(path):
	try:
		with open(path, "r", encoding="utf-8-sig") as f:
			data = json.load(f)
	except FileNotFoundError:
		return {}
	except (OSError, ValueError) as e:
		raise SetupError(f"Could not read Edge's Local State file ({path}): {e}") from e
	if not isinstance(data, dict):
		raise SetupError(f"Edge's Local State file is not a JSON object: {path}")
	return data


def _write_local_state(path, data):
	folder = os.path.dirname(path) or "."
	fd, temp_path = tempfile.mkstemp(prefix=".local-state-", dir=folder)
	try:
		with os.fdopen(fd, "w", encoding="utf-8") as f:
			json.dump(data, f, ensure_ascii=False)
		os.replace(temp_path, path)
	except OSError as e:
		raise SetupError(f"Could not update Edge's Local State file ({path}): {e}") from e
	finally:
		try:
			if os.path.exists(temp_path):
				os.remove(temp_path)
		except OSError:
			pass


def _get_pref(data):
	current = data
	for key in PREF_PATH:
		if not isinstance(current, dict) or key not in current:
			return _MISSING
		current = current[key]
	return current


def _set_pref(data, value):
	current = data
	for key in PREF_PATH[:-1]:
		next_value = current.get(key)
		if not isinstance(next_value, dict):
			next_value = {}
			current[key] = next_value
		current = next_value
	current[PREF_PATH[-1]] = value


def _remove_pref(data):
	parents = []
	current = data
	for key in PREF_PATH[:-1]:
		next_value = current.get(key)
		if not isinstance(next_value, dict):
			return
		parents.append((current, key))
		current = next_value
	current.pop(PREF_PATH[-1], None)
	for parent, key in reversed(parents):
		value = parent.get(key)
		if isinstance(value, dict) and not value:
			parent.pop(key)
		else:
			break


def ensure_profile_closed(user_data_dir):
	"""Raises SetupError when Edge already owns the user data folder."""
	try:
		existing = edge_process.user_data_processes(user_data_dir)
	except (OSError, subprocess.SubprocessError) as e:
		raise SetupError(f"Could not check for running Edge processes: {e}") from e
	if existing:
		raise EdgeAlreadyRunning("Edge is already running with this profile.")


@contextlib.contextmanager
def approval_mode(user_data_dir):
	"""Temporarily enables Edge's approval-mode debugging pref for a run."""
	path = _local_state_path(user_data_dir)
	original_data = _read_local_state(path)
	original = _get_pref(original_data)
	current = json.loads(json.dumps(original_data))
	_set_pref(current, True)
	_write_local_state(path, current)
	remove_active_port(user_data_dir)
	try:
		yield
	finally:
		try:
			try:
				current = _read_local_state(path)
			except SetupError:
				# Keep the profile safe even if Edge left an unreadable file.
				current = json.loads(json.dumps(original_data))
			if original is _MISSING:
				_remove_pref(current)
			else:
				_set_pref(current, original)
			_write_local_state(path, current)
		except (OSError, SetupError) as e:
			logging.warning(f"Could not restore Edge remote debugging setting: {e}")
		remove_active_port(user_data_dir)


def launch_args(executable, user_data_dir, profile_directory=None, headed=True):
	"""Command line that starts Edge normally on the real profile.

	The default user data directory is told to Edge by omitting
	`--user-data-dir`; passing it explicitly still counts as default, but
	omitting it keeps the launch identical to a normal Edge start. A
	background (headless) run keeps the browser window off-screen because
	Edge's approval prompt needs a browser window to exist.
	"""
	args = [executable, "--no-first-run", "--no-default-browser-check"]
	if not edge_profile.is_default_user_data_dir(user_data_dir):
		args.append(f"--user-data-dir={os.path.abspath(user_data_dir)}")
	if profile_directory:
		args.append(f"--profile-directory={profile_directory}")
	if not headed:
		args += ["--window-position=-32000,-32000", "--window-size=800,600"]
	args.append("about:blank")
	return args


def find_approval_dialogs(pid):
	"""HWNDs of Edge's remote-debugging approval dialogs owned by pid."""
	if os.name != "nt":
		return []
	user32 = ctypes.windll.user32
	found = []
	callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

	def callback(hwnd, _):
		window_pid = ctypes.c_ulong()
		user32.GetWindowThreadProcessId(hwnd, ctypes.byref(window_pid))
		if window_pid.value != pid:
			return True
		length = user32.GetWindowTextLengthW(hwnd)
		buf = ctypes.create_unicode_buffer(length + 1)
		user32.GetWindowTextW(hwnd, buf, length + 1)
		if buf.value.strip() == APPROVAL_TITLE:
			found.append(hwnd)
		return True

	try:
		user32.EnumWindows(callback_type(callback), 0)
	except Exception as e:
		logging.debug(f"Could not look for Edge approval dialogs: {e}")
	return found


def _approve_dialog(hwnd):
	"""Hides and accepts Edge's approval dialog with UI Automation."""
	if os.name != "nt":
		return False
	try:
		ctypes.windll.user32.ShowWindow(ctypes.c_void_p(hwnd), 0)
	except Exception:
		pass
	try:
		result = subprocess.run(
			["powershell", "-NoProfile", "-NonInteractive", "-Command", APPROVE_SCRIPT % int(hwnd)],
			capture_output=True, text=True, errors="replace", timeout=20, creationflags=NO_WINDOW,
		)
	except (OSError, subprocess.SubprocessError) as e:
		logging.debug(f"Could not approve Edge remote debugging: {e}")
		return False
	if result.returncode == 0 and "clicked" in result.stdout.lower():
		return True
	logging.debug(f"Could not approve Edge remote debugging: {result.stdout.strip()} {result.stderr.strip()}")
	return False


class ApprovalWatcher:
	"""Accepts Edge's debugging approval prompt for this engine's own Edge."""

	def __init__(self, pid, interval=0.15):
		self.pid = pid
		self.interval = interval
		self._stop_event = threading.Event()
		self._thread = None
		self._attempted = {}

	def start(self):
		if os.name != "nt" or (self._thread and self._thread.is_alive()):
			return
		self._thread = threading.Thread(target=self._run, name="edge-approval-watcher", daemon=True)
		self._thread.start()

	def stop(self, timeout=3.0):
		self._stop_event.set()
		if self._thread:
			self._thread.join(timeout)
			self._thread = None

	def _run(self):
		while not self._stop_event.wait(self.interval):
			windows = find_approval_dialogs(self.pid)
			now = time.monotonic()
			for hwnd in windows:
				if now - self._attempted.get(hwnd, 0.0) < 1.5:
					continue
				self._attempted[hwnd] = now
				if _approve_dialog(hwnd):
					logging.debug("Accepted Edge's remote debugging approval dialog.")


class ApprovedEdge:
	"""Launches Edge normally on the real profile and exposes its approved CDP URL."""

	start_timeout = 20.0

	def __init__(self, executable, user_data_dir, profile_directory=None):
		self.executable = executable
		self.user_data_dir = os.path.abspath(user_data_dir)
		self.profile_directory = profile_directory
		self.ws_url = None
		self._proc = None
		self._watcher = None
		self._close_lock = threading.Lock()

	def launch(self, headed=True):
		if self._proc is not None:
			self.close()
		ensure_profile_closed(self.user_data_dir)
		remove_active_port(self.user_data_dir)
		args = launch_args(self.executable, self.user_data_dir, self.profile_directory, headed)
		try:
			self._proc = subprocess.Popen(
				args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
			)
		except OSError as e:
			self._proc = None
			raise SetupError(f"Could not launch Edge: {e}") from e
		try:
			port, path = self._wait_for_port()
		except SetupError:
			self.close()
			raise
		self.ws_url = f"ws://127.0.0.1:{port}{path}"
		self._watcher = ApprovalWatcher(self._proc.pid)
		self._watcher.start()
		return self.ws_url

	def _wait_for_port(self):
		deadline = time.monotonic() + self.start_timeout
		while time.monotonic() < deadline:
			info = read_active_port(self.user_data_dir)
			if info:
				return info
			if self._proc.poll() is not None:
				raise SetupError(f"Edge exited during startup (exit code {self._proc.returncode}).")
			time.sleep(0.2)
		raise SetupError(
			"Edge did not enable remote debugging approval mode. "
			"Make sure Edge is up to date and remote debugging is not blocked by policy."
		)

	def _request_browser_close(self, timeout=10.0):
		"""Asks Edge to shut down through CDP so it flushes the profile and exits cleanly."""
		if not self.ws_url or websocket is None:
			return False
		ws = None
		try:
			ws = websocket.create_connection(self.ws_url, timeout=timeout)
			ws.send(json.dumps({"id": 1, "method": "Browser.close"}))
			try:
				ws.recv()
			except Exception:
				pass
		except Exception as e:
			logging.debug(f"Could not close Edge through CDP: {e}")
			return False
		finally:
			if ws is not None:
				try:
					ws.close()
				except Exception:
					pass
		try:
			self._proc.wait(timeout=timeout)
			return True
		except subprocess.TimeoutExpired:
			return self._proc.poll() is not None

	def close(self, log=None):
		with self._close_lock:
			return self._close_locked(log)

	def _close_locked(self, log=None):
		if self._watcher is not None:
			# Keep the watcher running while the closing CDP connection prompts.
			watcher = self._watcher
		else:
			watcher = None
		if self._proc is None:
			if watcher is not None:
				watcher.stop()
				self._watcher = None
			return True
		if self._proc.poll() is not None:
			self._proc = None
			if watcher is not None:
				watcher.stop()
				self._watcher = None
			return True
		closed = self._request_browser_close()
		if not closed:
			try:
				edge_process.close_user_data(self.user_data_dir, log)
			except Exception as e:
				logging.debug(f"Error while closing Edge: {e}")
			try:
				self._proc.wait(timeout=2)
			except subprocess.TimeoutExpired:
				pass
			closed = self._proc.poll() is not None
		if watcher is not None:
			watcher.stop()
			self._watcher = None
		if closed:
			self._proc = None
		return closed
