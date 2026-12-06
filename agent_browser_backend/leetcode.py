"""Leetcode daily question, submitted through Leetcode's own endpoints from inside the signed-in page."""
import itertools
import json

from common.leetcode_api import LEETCODE_URL, python_solutions
from .cli import BrowserError

MAX_SOLUTIONS = 3
CHECK_POLLS = 30
RATE_LIMIT_RETRIES = 2

# Ready = Leetcode answers our API calls. The page itself may still show a Cloudflare
# "Just a moment" screen in headless mode, which does not block the signed-in API.
READY_JS = """(async () => {
	try {
		const r = await fetch('/graphql/', {method: 'POST', headers: {'Content-Type': 'application/json'},
			body: JSON.stringify({query: '{ userStatus { isSignedIn } }'})});
		const j = await r.json();
		return !!(j.data && j.data.userStatus);
	} catch (e) { return false; }
})()"""
STATE_QUERY = """{
	userStatus { isSignedIn }
	activeDailyCodingChallengeQuestion { date link userStatus question { questionId titleSlug } }
}"""
STREAK_QUERY = "{ streakCounter { streakCount currentDayCompleted } }"


def _fetch(browser, url, body=None):
	"""Same-origin request from inside the page. The csrf token never leaves the browser."""
	script = """(async (url, body) => {
		const options = {};
		if (body) {
			const token = (document.cookie.match(/(?:^|; )csrftoken=([^;]+)/) || [])[1] || '';
			options.method = 'POST';
			options.headers = {'Content-Type': 'application/json', 'x-csrftoken': token};
			options.body = JSON.stringify(body);
		}
		const response = await fetch(url, options);
		return {status: response.status, body: await response.json().catch(() => null)};
	})(%s, %s)""" % (json.dumps(url), json.dumps(body))
	return browser.eval(script) or {"status": 0, "body": None}


def graphql(browser, query):
	reply = _fetch(browser, "/graphql/", {"query": query})
	return (reply["body"] or {}).get("data") or {}


def get_state(browser):
	state = graphql(browser, STATE_QUERY)
	if not state.get("userStatus") or not state.get("activeDailyCodingChallengeQuestion"):
		raise BrowserError("Leetcode did not return the daily question")
	return state


def get_streak(browser):
	counter = graphql(browser, STREAK_QUERY).get("streakCounter")
	return counter["streakCount"] if counter else None


def submit(browser, slug, question_id, code, log):
	"""Returns a submission id, or None."""
	payload = {"lang": "python3", "question_id": question_id, "typed_code": code}
	for attempt in range(RATE_LIMIT_RETRIES + 1):
		reply = _fetch(browser, f"/problems/{slug}/submit/", payload)
		submission = (reply["body"] or {}).get("submission_id")
		if submission:
			return submission
		if reply["status"] != 429 or attempt == RATE_LIMIT_RETRIES:
			break
		log("Leetcode rate limit hit, waiting before retrying...", "warn")
		browser.sleep(15)
	log(f"Submission refused (HTTP {reply['status']}).", "warn")
	return None


def check(browser, submission_id, log):
	"""Returns the verdict text, or None if it never finished."""
	for _ in range(CHECK_POLLS):
		body = _fetch(browser, f"/submissions/detail/{int(submission_id)}/check/")["body"] or {}
		if body.get("state") == "SUCCESS":
			return body.get("status_msg")
		log("Submission is still pending...")
		browser.sleep(2)
	return None


def solve_daily(browser, log):
	"""Solves today's question on an already signed-in page. Returns "skipped", "accepted" or "failed"."""
	daily = get_state(browser)["activeDailyCodingChallengeQuestion"]
	if daily["userStatus"] == "Finish":
		log("Today's daily question is already solved. Skipping.")
		return "skipped"
	slug = daily["question"]["titleSlug"]
	for number, code in enumerate(itertools.islice(python_solutions(slug), MAX_SOLUTIONS), 1):
		log(f"Submitting solution {number} for {slug}...")
		submission = submit(browser, slug, daily["question"]["questionId"], code, log)
		if not submission:
			return "failed"
		verdict = check(browser, submission, log)
		if verdict is None:
			# unknown result: submitting again could duplicate a pending submission
			log("No verdict in time. Check Leetcode manually.", "warn")
			return "failed"
		log(f"Submission result: {verdict}")
		if verdict == "Accepted":
			return "accepted"
	log("No solution was accepted.", "warn")
	return "failed"


def show_window(browser, url):
	"""Opens url in a visible window, restarting a headless browser if needed."""
	if browser.headed:
		browser.open(url)
	else:
		browser.start(url, headed=True)


def run(browser, config, log, ui):
	url = f"{LEETCODE_URL}/problemset/"
	headed = not config["headless"]  # submitting needs no window: the endpoints are called from inside the page
	if browser.headed == headed:
		browser.open(url)
	else:
		browser.start(url, headed=headed)

	timeout = max(config["timeout"], 30)
	ready = READY_JS
	if not browser.wait_for(ready, timeout):
		# a human check is only ever solved by the user, who needs a window
		show_window(browser, url)
		if not ui.confirm("Leetcode check", "Leetcode is not ready (possibly a human check).\nSolve it in the browser window, then press Yes."):
			return
		if not browser.wait_for(ready, timeout):
			ui.show_info("Leetcode Bot", "Leetcode is still blocked. Stopping.")
			return

	if not get_state(browser)["userStatus"]["isSignedIn"]:
		show_window(browser, f"{LEETCODE_URL}/accounts/login/")
		if not ui.confirm("Leetcode sign-in", "Sign in to Leetcode in the bot's browser window, then press Yes."):
			return
		browser.open(url)
		if not browser.wait_for(ready, timeout) or not get_state(browser)["userStatus"]["isSignedIn"]:
			ui.show_info("Leetcode Login Required", "Still not signed in to Leetcode.")
			return

	outcome = solve_daily(browser, log)
	streak = get_streak(browser)
	if streak is not None:
		log(f"LeetCode streak: {streak}")
		ui.set_summary(f"LeetCode streak: {streak}")
	messages = {
		"accepted": "Daily question accepted.",
		"skipped": "Daily question was already solved.",
		"failed": "Could not solve the daily question. Please check Leetcode manually.",
	}
	ui.show_info("Leetcode Bot", messages[outcome] + (f"\nStreak: {streak}" if streak is not None else ""))
