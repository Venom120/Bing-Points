"""Microsoft Rewards: points, trending searches and offers."""
import json
import random

from common import DEFAULT_PAGE_WAIT, MAX_SEARCHES, SCROLL_PAGES, SCROLL_PIXELS

from .cli import BrowserError

FLYOUT = "https://www.bing.com/rewards/panelflyout"
FALLBACK_SEARCHES = [
	"news", "weather", "sports", "technology", "entertainment",
	"health", "science", "finance", "travel", "food",
	"music", "movies", "books", "fashion", "gaming",
	"shopping", "education", "business", "fitness", "politics"
]

POINTS_JS = """(() => {
	const el = document.querySelector('#bingRewards > div > div:nth-of-type(1) > div:nth-of-type(1) > a > div > div:nth-of-type(1) > span')
		|| document.querySelector('#id_rc');
	const text = el ? el.textContent.replace(/[,\\s]/g, '') : '';
	return /^\\d+$/.test(text) ? text : null;
})()"""

# Reads today's search points from the flyout, e.g. "You earned 9 points already!
# Keep searching and earn up to 60 Rewards points daily".
SEARCH_PROGRESS_JS = """(() => {
	const text = (document.querySelector('#bingRewards') || document.body).innerText.replace(/\\s+/g, ' ');
	const section = text.match(/SEARCH ON MICROSOFT BING(.{0,300})/i);
	if (!section) return null;
	const earned = section[1].match(/You earned (\\d+) points/i);
	const cap = section[1].match(/up to (\\d+) Rewards points daily/i);
	return cap ? { earned: earned ? +earned[1] : 0, cap: +cap[1] } : null;
})()"""

TRENDS_JS = """(() => [...document.querySelectorAll('#trend-table > div:nth-of-type(1) > table > tbody:nth-of-type(2) > tr')]
	.map(tr => (tr.querySelector('td:nth-of-type(2) > div') || tr).innerText.trim())
	.filter(t => t && t.length < 100))()"""

# Tags the next open offer with data-bp-offer and returns its name.
OFFER_JS = """((done) => {
	document.querySelectorAll('[data-bp-offer]').forEach(e => e.removeAttribute('data-bp-offer'));
	const groups = document.querySelectorAll('#bingRewards > div > div[class="flyout_control_halfUnit"]');
	if (!groups.length) return null;
	for (const div of groups[groups.length - 1].querySelectorAll(':scope > div')) {
		const link = div.querySelector('a');
		if (!link) continue;
		const label = div.getAttribute('aria-label') || '';
		let name = null;
		if (div.id === 'exclusive_promo_cont') {
			const img = div.querySelector('img');
			if (img && img.alt !== 'Locked Image' && !link.querySelector(':scope > div[class*="slim"]')) name = 'Exclusive Promo';
		} else if (!div.className.includes('slim') && label.includes('Offer not Completed') && !label.startsWith('Turn referrals')) {
			name = label.split('-')[0].trim();
		}
		if (name && !done.includes(name)) {
			link.setAttribute('data-bp-offer', '1');
			return name;
		}
	}
	return null;
})"""


def get_points(browser, timeout):
	browser.open(FLYOUT)
	text = browser.wait_for(POINTS_JS, timeout)
	return int(text) if text else None


def get_search_progress(browser, timeout):
	"""Today's search points as {"earned": n, "cap": n}, or None."""
	browser.open(FLYOUT)
	return browser.wait_for(SEARCH_PROGRESS_JS, timeout)


def get_trends(browser, count, timeout, log):
	browser.open("https://trends.google.com/trending")
	trends = browser.wait_for(TRENDS_JS, timeout)
	if not trends:
		log("Using fallback search list.", "warn")
		trends = FALLBACK_SEARCHES
	return trends[:count]


def wait_on_results(browser, page_wait, scroll, log):
	"""Waits on a results page; the first few pages scroll down a little like a reader."""
	wait = max(0, page_wait)
	if not scroll:
		browser.sleep(wait)
		return
	scroll_at = min(1.5, wait / 2)
	browser.sleep(scroll_at)
	try:
		browser.run("scroll", "down", str(random.randint(*SCROLL_PIXELS)))
	except BrowserError as e:
		log(f"Could not scroll the search page: {e}", "warn")
	browser.sleep(max(0, wait - scroll_at))


def perform_searches(browser, count, timeout, log, page_wait=DEFAULT_PAGE_WAIT):
	count = min(count, MAX_SEARCHES)
	progress = get_search_progress(browser, timeout)
	if not progress:
		log("Could not read today's search points; searching anyway.", "warn")
	elif progress["earned"] >= progress["cap"]:
		# Bing silently drops searches past the daily cap, so there is nothing to gain.
		log(f"Daily search points already earned ({progress['earned']}/{progress['cap']}); skipping searches.", "warn")
		return
	else:
		log(f"Search points before: {progress['earned']}/{progress['cap']}")
	trends = get_trends(browser, count, timeout, log)
	performed = 0
	for i, term in enumerate(trends):
		log(f"Performing search {i+1}/{len(trends)}: {term}")
		try:
			browser.open("https://www.bing.com/")
			browser.run("wait", "#sb_form_q", timeout=timeout + 30)
			browser.run("fill", "#sb_form_q", "--", term)
			browser.sleep(random.uniform(0.0, 1.0))
			browser.run("press", "Enter")
			wait_on_results(browser, page_wait, i < SCROLL_PAGES, log)
		except BrowserError as e:
			log(f"Error during search for '{term}': {e}", "warn")
		performed += 1
		progress = get_search_progress(browser, timeout)
		if progress and progress["earned"] >= progress["cap"]:
			log(f"Daily search cap reached ({progress['earned']}/{progress['cap']}); skipping the remaining searches.")
			break
	if progress:
		log(f"Search points after: {progress['earned']}/{progress['cap']} ({performed} searches)")


def collect_offers(browser, timeout, log):
	main_tab = next((t["tabId"] for t in browser.tabs() if t.get("active")), None)
	done = []  # each offer is tried once, even if it stays "not completed"
	while True:
		browser.open(FLYOUT)
		name = browser.wait_for(f"{OFFER_JS}({json.dumps(done)})", timeout)
		if not name:
			break
		done.append(name)
		log(f"Attempting to click offer: {name}")
		try:
			browser.run("click", "[data-bp-offer]")
			browser.sleep(2)
		except BrowserError as e:
			log(f"Failed to click offer '{name}': {e}", "warn")
		for tab in browser.tabs():
			if tab["tabId"] != main_tab:
				browser.run("tab", "close", tab["tabId"])
		if main_tab:
			browser.run("tab", main_tab)
	log(f"Finished processing offers ({len(done)} tried).")
