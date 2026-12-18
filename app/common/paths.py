"""Config paths may use %USERPROFILE%, $HOME or ~ so the file works on other machines."""
import os


def _home():
	return os.path.expanduser("~")


def expand(path):
	"""Expands ~, %VAR% and $VAR in a configured path."""
	if not path:
		return ""
	return os.path.expanduser(os.path.expandvars(str(path)))


def _normalized(path):
	return os.path.normcase(path).replace("\\", "/")


def portable(path):
	"""Writes the home folder back as %USERPROFILE% (or $HOME) so a saved config stays shareable."""
	if not path:
		return path
	path = str(path)
	home = _home()
	# Windows accepts either slash, so compare both sides in one form.
	if not _normalized(path).startswith(_normalized(home).rstrip("/") + "/"):
		return path
	variable = "%USERPROFILE%" if os.name == "nt" else "$HOME"
	return variable + path[len(home):]
