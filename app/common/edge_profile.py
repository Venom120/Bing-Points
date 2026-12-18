"""Maps the folder selected in the GUI to browser launch arguments."""
import os


def resolve(path):
	"""Returns (user_data_dir, profile_directory).

	Edge's `--user-data-dir` is the folder that holds profiles ("User Data"),
	not a profile folder itself. Pointing it at ".../User Data/Profile 2" makes
	Edge create a nested ".../Profile 2/Default" profile instead of using the
	selected one, so sign-in and history silently diverge from the real profile.
	Detect a profile folder and return its parent plus `--profile-directory`.
	"""
	path = os.path.normpath(path)
	parent = os.path.dirname(path)
	if os.path.isfile(os.path.join(path, "Preferences")) and os.path.isfile(os.path.join(parent, "Local State")):
		return parent, os.path.basename(path)
	return path, None


def default_user_data_dir():
	"""Edge's real default user data folder for the current OS."""
	if os.name == "nt":
		base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
		return os.path.join(base, "Microsoft", "Edge", "User Data")
	return os.path.expanduser("~/.config/microsoft-edge")


def _normalize(path):
	return os.path.normcase(os.path.normpath(os.path.abspath(os.path.expandvars(str(path)))))


def canonical_user_data_dir(path):
	"""Real (symlink-resolved, case-normalized) user data folder for a path."""
	return os.path.normcase(os.path.realpath(_normalize(path)))


def is_default_user_data_dir(path):
	"""True when path is Edge's real default User Data folder."""
	return canonical_user_data_dir(path) == canonical_user_data_dir(default_user_data_dir())
