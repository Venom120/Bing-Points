"""agent-browser engine."""
import os
import shutil

from common import DEFAULT_PAGE_WAIT, edge_devtools, edge_process, edge_profile

from . import bing, leetcode
from .cli import AgentBrowser, BrowserError, Cancelled, ensure_cli

SIGN_IN_URL = "https://rewards.bing.com/"


def find_edge(configured):
	"""Returns the Edge executable. A configured but wrong path is an error, not a fallback."""
	if configured:
		return configured if os.path.exists(configured) else None
	candidates = [
		os.path.join(os.environ.get(var, ""), "Microsoft", "Edge", "Application", "msedge.exe")
		for var in ("PROGRAMFILES(X86)", "PROGRAMFILES")
	] if os.name == "nt" else [shutil.which("microsoft-edge-stable") or ""]
	return next((c for c in candidates if os.path.isfile(c)), None)


def run(config, log, cancel_event, ui):
	"""Engine entry point. Blocks until the run is over."""
	path = ensure_cli(ui, log)
	if not path or cancel_event.is_set():
		return
	edge = find_edge(config["binary_path"])
	if not edge:
		ui.show_error("Binary Path Error", "Microsoft Edge was not found. Set 'Binary Path' to the Edge executable.")
		return
	profile = config["profile_path"]  # the same Edge profile the Selenium engine uses
	if not profile or not os.path.isdir(profile):
		ui.show_error("Profile Error", f"Profile path is invalid or not set:\n{profile}")
		return
	user_data_dir, profile_directory = edge_profile.resolve(profile)
	log(f"Using Edge profile: {profile_directory or 'last used'} (user data: {user_data_dir})")
	try:
		# Check before touching Local State so a running Edge's writes are never raced.
		edge_devtools.ensure_profile_closed(user_data_dir)
	except edge_devtools.SetupError as e:
		ui.show_error(
			"Edge Profile Error",
			f"Could not start Edge with this profile. Close every Edge window that uses it, then retry.\n{e}",
		)
		return
	try:
		with edge_devtools.approval_mode(user_data_dir):
			browser = AgentBrowser(path, edge, user_data_dir, cancel_event, profile_directory, log)
			ui.set_closer(browser.close)
			try:
				if config["do_searches"] or config["do_offers"]:
					run_bing(browser, config, log, ui)
				if config["do_leetcode"]:
					log("Running Leetcode bot...")
					leetcode.run(browser, config, log, ui)
			except Cancelled:
				log("Run cancelled.")
			except BrowserError:
				if not cancel_event.is_set():
					raise
				log("Run cancelled.")
			finally:
				if not browser.close():
					edge_process.close_profile(profile, log)
	except edge_devtools.SetupError as e:
		ui.show_error("Edge Profile Error", f"Could not prepare Edge for remote debugging:\n{e}")


def run_bing(browser, config, log, ui):
	timeout = config["timeout"]
	log("Starting the bot browser...")
	browser.start(bing.FLYOUT, headed=not config["headless"])
	before = bing.get_points(browser, timeout)
	if before is None:
		# signed out
		browser.start(SIGN_IN_URL, headed=True)
		if not ui.confirm("Microsoft sign-in", "Could not read your points.\nSign in to Microsoft in the bot's browser window, then press Yes."):
			return
		browser.start(bing.FLYOUT, headed=not config["headless"])
		before = bing.get_points(browser, timeout)
	log(f"Points before: {before}")
	if config["do_searches"]:
		page_wait = config.get("page_wait", DEFAULT_PAGE_WAIT)
		bing.perform_searches(browser, config["num_searches"], timeout, log, page_wait)
	if config["do_offers"]:
		bing.collect_offers(browser, timeout, log)
	after = bing.get_points(browser, timeout)
	log(f"Points after: {after}")
	if before is None or after is None:
		ui.show_info("Bing Bot Finished", "Bot run complete.\n\nCould not read point values. Please check Bing manually.")
	else:
		ui.show_info("Bing Bot Finished", f"Bot run complete.\n\nPoints Gained: {after - before}\nPoints Before: {before}\nPoints After: {after}")
