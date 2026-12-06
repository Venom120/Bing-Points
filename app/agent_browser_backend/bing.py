"""Microsoft Rewards: points, trending searches and offers."""
import json
import random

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


def get_trends(browser, count, timeout, log):
	browser.open("https://trends.google.com/trending")
	trends = browser.wait_for(TRENDS_JS, timeout)
	if not trends:
		log("Using fallback search list.", "warn")
		trends = FALLBACK_SEARCHES
	return trends[:count]


def perform_searches(browser, count, timeout, log):
	trends = get_trends(browser, count, timeout, log)
	for i, term in enumerate(trends):
		log(f"Performing search {i+1}/{len(trends)}: {term}")
		try:
			browser.open("https://www.bing.com/")
			browser.run("wait", "#sb_form_q", timeout=timeout + 30)
			browser.run("fill", "#sb_form_q", "--", term)
			browser.sleep(random.uniform(0.0, 1.0))
			browser.run("press", "Enter")
			browser.sleep(random.uniform(3, 5))
		except BrowserError as e:
			log(f"Error during search for '{term}': {e}", "warn")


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
