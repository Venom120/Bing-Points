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
