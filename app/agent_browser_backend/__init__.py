"""agent-browser engine."""
import os
import shutil

from common import edge_profile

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
	browser = AgentBrowser(path, edge, user_data_dir, cancel_event, profile_directory)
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
		browser.close()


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
		bing.perform_searches(browser, config["num_searches"], timeout, log)
	if config["do_offers"]:
		bing.collect_offers(browser, timeout, log)
	after = bing.get_points(browser, timeout)
	log(f"Points after: {after}")
	if before is None or after is None:
		ui.show_info("Bing Bot Finished", "Bot run complete.\n\nCould not read point values. Please check Bing manually.")
	else:
		ui.show_info("Bing Bot Finished", f"Bot run complete.\n\nPoints Gained: {after - before}\nPoints Before: {before}\nPoints After: {after}")
