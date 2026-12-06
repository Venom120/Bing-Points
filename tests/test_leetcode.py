"""Run: .venv/Scripts/python -m unittest tests.test_leetcode"""
import unittest
from unittest import mock

from selenium.common.exceptions import TimeoutException

from common import leetcode_api
from selenium_backend.bot import SeleniumBot

POSTS = {"ugcArticleSolutionArticles": {"edges": [
	{"node": {"topicId": 1, "canSee": False}},  # premium
	{"node": {"topicId": 2, "canSee": True}},   # no python block
	{"node": {"topicId": 3, "canSee": True}},
]}}
CONTENT = {
	2: "# Code\n```cpp []\nclass Solution {};\n```",
	3: "```python3 []\nclass Solution:\n    def a(self):\n        return 1\n```\n"
	   "```Python3\nclass Solution:\n    def b(self):\n        return 2\n```",
}


def fake_api(query, variables=None):
	if "ugcArticleSolutionArticles" in query:
		return POSTS
	topic = variables["id"]
	assert topic != 1, "premium post must not be opened"
	return {"ugcArticleSolutionArticle": {"content": CONTENT[topic]}}


class LeetcodeTests(unittest.TestCase):
	def test_slow_page_load_does_not_crash(self):
		app = mock.MagicMock()
		app.driver.get.side_effect = TimeoutException("Timed out receiving message from renderer")
		SeleniumBot.open_page(app, "https://leetcode.com/problems/x/")
		app.driver.execute_script.assert_called_with("window.stop();")

	def test_takes_last_python_block_of_first_usable_post(self):
		with mock.patch.object(leetcode_api, "leetcode_api", fake_api):
			code = leetcode_api.fetch_python_solution("x")
		self.assertEqual(code, "class Solution:\n    def b(self):\n        return 2")

	def test_no_solution(self):
		with mock.patch.object(leetcode_api, "leetcode_api", return_value={"ugcArticleSolutionArticles": {"edges": []}}):
			self.assertIsNone(leetcode_api.fetch_python_solution("x"))


if __name__ == "__main__":
	unittest.main()
