"""Edge settings that can keep the browser alive after its last window closes.

Edge stores "Startup boost" and background mode in the same "Local State" file
that sits next to the profile folders. A running background Edge process holds
the profile lock, which makes both engines fail with "profile is locked" even
when no Edge window is visible. The GUI checks this file before a run and warns
instead of failing silently.
"""
import json
import os

from . import edge_profile


def _read_json(path):
	try:
		with open(path, "r", encoding="utf-8") as f:
			return json.load(f)
	except (OSError, ValueError):
		return {}


def _fast_startup():
	"""Windows Fast Startup (hiberboot) can keep processes alive across a shutdown."""
	if os.name != "nt":
		return False
	try:
		import winreg
		with winreg.OpenKey(
			winreg.HKEY_LOCAL_MACHINE,
			r"SYSTEM\CurrentControlSet\Control\Session Manager\Power"
		) as key:
			return bool(winreg.QueryValueEx(key, "HiberbootEnabled")[0])
	except (OSError, ImportError):
		return False


def read(profile_path):
	"""Returns the background settings that apply to the selected profile."""
	settings = {
		"checked": False,
		"profile": None,
		"startup_boost": False,
		"background_mode": False,
		"background_apps": False,
		"fast_startup": False,
	}
	if not profile_path or not os.path.isdir(profile_path):
		return settings

	user_data_dir, profile_directory = edge_profile.resolve(profile_path)
	state = _read_json(os.path.join(user_data_dir, "Local State"))
	profile = profile_directory or state.get("profile", {}).get("last_used")
	info = state.get("profile", {}).get("info_cache", {}).get(profile, {})

	settings.update({
		"checked": True,
		"profile": profile,
		"startup_boost": bool(state.get("startup_boost", {}).get("enabled")),
		"background_mode": bool(state.get("background_mode", {}).get("enabled")),
		"background_apps": bool(info.get("background_apps")),
		"fast_startup": _fast_startup(),
	})
	return settings


def warnings(profile_path):
	"""Full warning lines for the log, one per setting that is on."""
	settings = read(profile_path)
	if not settings["checked"]:
		return []

	lines = []
	if settings["startup_boost"]:
		lines.append("Edge Startup boost is ON; Edge may relaunch in the background. Turn it off in edge://settings/system.")
	if settings["background_apps"] or settings["background_mode"]:
		name = settings["profile"] or "this profile"
		lines.append(f"Edge background apps are ON for {name}; Edge keeps running after its last window closes. Turn it off in edge://settings/system.")
	if settings["fast_startup"]:
		lines.append("Windows Fast Startup is ON; it can keep Edge processes alive across a shutdown. Turn it off in Control Panel > Power Options.")
	return lines


def summary(profile_path):
	"""One warning line for the GUI, or an empty string when nothing is on."""
	settings = read(profile_path)
	if not settings["checked"]:
		return ""

	edge_reasons = []
	if settings["startup_boost"]:
		edge_reasons.append("Startup boost")
	if settings["background_apps"] or settings["background_mode"]:
		edge_reasons.append("background apps")
	reasons = edge_reasons + (["Windows Fast Startup"] if settings["fast_startup"] else [])

	if not reasons:
		return ""
	if not edge_reasons:
		return "Windows Fast Startup is on; Edge can survive a shutdown. Turn it off in Control Panel > Power Options."
	turn_off = "it" if len(edge_reasons) == 1 else "them"
	return (
		"Edge may keep running after you close it (" + ", ".join(reasons) + "). "
		f"Turn {turn_off} off in edge://settings/system."
		+ (" Windows Fast Startup is also on (Control Panel > Power Options)." if settings["fast_startup"] else "")
	)
