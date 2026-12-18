"""Finds and closes Edge processes that use the selected profile.

A Chromium profile belongs to one `--user-data-dir`. Edge may keep that
directory locked after its last window closes, so the next engine start fails
with "Lock file can not be created". The GUI can opt into closing those
processes before and after a run. Edge is asked to exit normally first, so it
flushes cookies, history and logins; a process that does not exit is
force-killed as a last resort. Only Edge browser processes are matched;
renderer and utility children are closed together with their parent process.
"""
import json
import logging
import os
import re
import signal
import subprocess
import threading
import time

from . import edge_profile

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
CLOSE_LOCK = threading.Lock()

WINDOWS_QUERY = r"""
$ErrorActionPreference = 'SilentlyContinue'
$items = @(Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" | Where-Object {
    $_.CommandLine -and $_.CommandLine -notmatch '--type='
} | ForEach-Object {
    [pscustomobject]@{ pid = [int]$_.ProcessId; command_line = [string]$_.CommandLine }
})
ConvertTo-Json -InputObject $items -Compress
"""


def _normalize(path):
	return edge_profile.canonical_user_data_dir(path)


def _default_user_data():
	if os.name == "nt":
		base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
		return os.path.join(base, "Microsoft", "Edge", "User Data")
	return os.path.expanduser("~/.config/microsoft-edge")


def _switch_value(command_line, name):
	"""Value of `--name=value`, quoted or not, or None."""
	match = re.search(rf'--{re.escape(name)}=(?:"([^"]*)"|(\S+))', command_line, re.IGNORECASE)
	if not match:
		return None
	return match.group(1) if match.group(1) is not None else match.group(2)


def _parse_process_list(text):
	"""Turns PowerShell JSON into [{"pid", "user_data_dir"}] browser processes."""
	if not text.strip():
		return []
	try:
		data = json.loads(text)
	except ValueError as e:
		raise OSError(f"Could not read the Edge process list: {e}")
	if isinstance(data, dict):
		data = [data]

	processes = []
	for item in data:
		try:
			command_line = str(item.get("command_line") or "")
			pid = int(item["pid"])
		except (KeyError, TypeError, ValueError):
			continue
		processes.append({
			"pid": pid,
			"user_data_dir": _switch_value(command_line, "user-data-dir") or _default_user_data(),
		})
	return processes


def _windows_processes():
	result = subprocess.run(
		["powershell", "-NoProfile", "-NonInteractive", "-Command", WINDOWS_QUERY],
		capture_output=True, text=True, errors="replace", timeout=30, creationflags=NO_WINDOW,
	)
	if result.returncode != 0:
		raise OSError(result.stderr.strip() or f"PowerShell exited with {result.returncode}")
	return _parse_process_list(result.stdout)


def _posix_processes():
	result = subprocess.run(
		["ps", "-eo", "pid=,args="],
		capture_output=True, text=True, errors="replace", timeout=20,
	)
	if result.returncode != 0:
		raise OSError(result.stderr.strip() or f"ps exited with {result.returncode}")

	processes = []
	for line in result.stdout.splitlines():
		parts = line.strip().split(None, 1)
		if len(parts) != 2:
			continue
		pid, command_line = parts
		executable = os.path.basename(command_line.split(None, 1)[0].strip('"'))
		if not executable.startswith(("msedge", "microsoft-edge")) or "--type=" in command_line:
			continue
		try:
			processes.append({
				"pid": int(pid),
				"user_data_dir": _switch_value(command_line, "user-data-dir") or _default_user_data(),
			})
		except ValueError:
			continue
	return processes


def _list_processes():
	return _windows_processes() if os.name == "nt" else _posix_processes()


def user_data_processes(user_data_dir):
	"""PIDs of Edge browser processes that use a user data folder."""
	if not user_data_dir or not os.path.isdir(user_data_dir):
		return []
	wanted = _normalize(user_data_dir)
	return [p["pid"] for p in _list_processes() if _normalize(p["user_data_dir"]) == wanted]


def profile_processes(profile_path):
	"""PIDs of Edge browser processes that use the selected profile's user data folder."""
	if not profile_path or not os.path.isdir(profile_path):
		return []
	user_data_dir, _ = edge_profile.resolve(profile_path)
	return user_data_processes(user_data_dir)


def _is_running(pid):
	"""True while the process exists. A failed check counts as still running."""
	if os.name == "nt":
		try:
			result = subprocess.run(
				["tasklist", "/FI", f"PID eq {pid}", "/FI", "IMAGENAME eq msedge.exe", "/NH"],
				capture_output=True, text=True, errors="replace", timeout=10, creationflags=NO_WINDOW,
			)
		except (OSError, subprocess.SubprocessError):
			return True
		for line in result.stdout.splitlines():
			columns = line.split()
			if len(columns) > 1 and columns[1] == str(pid):
				return True
		return False

	try:
		os.kill(pid, 0)
	except ProcessLookupError:
		return False
	except OSError:
		return True
	return True


def _wait_for_exit(pid, timeout=10.0):
	"""Waits for a process to exit. True if it is gone by the deadline."""
	end = time.monotonic() + timeout
	while time.monotonic() < end:
		if not _is_running(pid):
			return True
		time.sleep(0.2)
	return not _is_running(pid)


def _request_close(pid):
	"""Asks Edge to exit normally so it can flush cookies, history and logins."""
	if os.name == "nt":
		try:
			result = subprocess.run(
				["taskkill", "/T", "/PID", str(pid)],
				stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
				timeout=20, creationflags=NO_WINDOW,
			)
			return result.returncode == 0
		except (OSError, subprocess.SubprocessError):
			return False

	try:
		os.kill(pid, signal.SIGTERM)
		return True
	except ProcessLookupError:
		return True
	except OSError:
		return False


def _force_kill(pid):
	"""Last resort: kill the process tree without letting Edge finish its writes."""
	if os.name == "nt":
		try:
			result = subprocess.run(
				["taskkill", "/F", "/T", "/PID", str(pid)],
				stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
				timeout=20, creationflags=NO_WINDOW,
			)
			return result.returncode == 0
		except (OSError, subprocess.SubprocessError):
			return False

	try:
		os.kill(pid, signal.SIGKILL)
	except ProcessLookupError:
		return True
	except OSError:
		return False
	return True


def _kill(pid, log=None):
	"""Closes Edge normally first; force-kills only if it does not exit.

	`taskkill /F` (or SIGKILL) can interrupt Edge while it writes its profile,
	which corrupts databases such as Login Data and makes saved logins look
	cleared. Asking Edge to close lets it flush and release the profile first.
	"""
	if _request_close(pid):
		if _wait_for_exit(pid):
			return True
	elif not _is_running(pid):
		return True
	_log(log, f"Edge process {pid} did not close in time; force-closing it.", "warn")
	if not _force_kill(pid):
		return False
	# Give Windows a moment to finish tearing the process down before the
	# caller checks that the profile is free.
	return _wait_for_exit(pid, timeout=2.0)


def _log(log, message, level="info"):
	if log:
		log(message, level)
	elif level == "warn":
		logging.warning(message)
	else:
		logging.info(message)


def _close_processes(pids, log):
	"""Closes the given Edge browser processes; returns how many closed."""
	if not pids:
		return 0
	_log(log, f"Closing {len(pids)} Edge process(es) using this profile...")
	closed = sum(1 for pid in pids if _kill(pid, log))
	if closed:
		# Give Windows a moment to release the profile lock before the engine starts.
		time.sleep(0.5)
		_log(log, f"Closed {closed} Edge process(es).")
	else:
		_log(log, "Edge processes could not be closed. Close Edge manually.", "warn")
	return closed


def close_profile(profile_path, log=None):
	"""Closes Edge processes using the selected profile. Returns how many were closed."""
	if not profile_path or not os.path.isdir(profile_path):
		return 0

	# A cancel from the UI and the worker thread's cleanup can both call this.
	with CLOSE_LOCK:
		try:
			pids = profile_processes(profile_path)
		except (OSError, subprocess.SubprocessError) as e:
			_log(log, f"Could not find Edge processes for this profile: {e}", "warn")
			return 0
		return _close_processes(pids, log)


def close_user_data(user_data_dir, log=None):
	"""Closes Edge processes using a user data folder. Returns how many were closed."""
	if not user_data_dir or not os.path.isdir(user_data_dir):
		return 0
	with CLOSE_LOCK:
		try:
			pids = user_data_processes(user_data_dir)
		except (OSError, subprocess.SubprocessError) as e:
			_log(log, f"Could not find Edge processes for this profile: {e}", "warn")
			return 0
		return _close_processes(pids, log)
