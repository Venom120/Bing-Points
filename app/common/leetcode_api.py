"""Leetcode public GraphQL API (no login, no XPaths)."""
import json
import logging
import re
import urllib.request

LEETCODE_URL = "https://leetcode.com"


def leetcode_api(query, variables=None):
	"""Runs a GraphQL query against Leetcode and returns the `data` object."""
	request = urllib.request.Request(
		f"{LEETCODE_URL}/graphql/",
		data=json.dumps({"query": query, "variables": variables or {}}).encode(),
		headers={"Content-Type": "application/json", "Referer": LEETCODE_URL, "User-Agent": "Mozilla/5.0"}
	)
	with urllib.request.urlopen(request, timeout=30) as response:
		return json.load(response)["data"]

def daily_url(link, date):
	return f"{LEETCODE_URL}{link}description/?envType=daily-question&envId={date}"

def get_daily_question():
	"""Returns (url, title_slug) of today's daily challenge."""
	daily = leetcode_api("{ activeDailyCodingChallengeQuestion { date link question { titleSlug } } }")["activeDailyCodingChallengeQuestion"]
	return daily_url(daily["link"], daily["date"]), daily["question"]["titleSlug"]

def python_solutions(slug):
	"""Yields the last Python solution block of each usable user post, most popular first."""
	posts = leetcode_api(
		'query($slug: String!) { ugcArticleSolutionArticles(questionSlug: $slug, first: 15, skip: 0, '
		'orderBy: HOT, tagSlugs: ["python3"]) { edges { node { topicId canSee } } } }',
		{"slug": slug}
	)["ugcArticleSolutionArticles"]["edges"]
	for post in (edge["node"] for edge in posts):
		if not post["canSee"]:
			continue
		content = leetcode_api(
			"query($id: ID) { ugcArticleSolutionArticle(topicId: $id) { content } }",
			{"id": post["topicId"]}
		)["ugcArticleSolutionArticle"]["content"]
		blocks = re.findall(r"```[ \t]*(?:python3?|py)\b[^\n]*\n(.*?)```", content.replace("\r\n", "\n"), re.I | re.S)
		blocks = [b.strip("\n") for b in blocks if "class Solution" in b and "return" in b]
		if blocks:
			logging.info(f"Found a Python3 solution in post {post['topicId']}.")
			yield blocks[-1]

def fetch_python_solution(slug):
	"""Returns the first usable Python solution, or None."""
	return next(python_solutions(slug), None)
