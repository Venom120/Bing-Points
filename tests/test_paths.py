"""Shareable config paths. Run: .venv/Scripts/python -m unittest tests.test_paths"""
import os
import unittest
from unittest import mock

from common import paths


class ExpandTests(unittest.TestCase):
	def test_empty_stays_empty(self):
		self.assertEqual(paths.expand(""), "")
		self.assertEqual(paths.expand(None), "")

	def test_environment_variable_is_expanded(self):
		with mock.patch.dict(os.environ, {"BING_POINTS_TEST": "Profile 2"}):
			self.assertEqual(paths.expand("User Data/$BING_POINTS_TEST"), "User Data/Profile 2")

	@unittest.skipUnless(os.name == "nt", "Windows-style variables")
	def test_percent_variable_is_expanded_on_windows(self):
		with mock.patch.dict(os.environ, {"BING_POINTS_TEST": "Profile 2"}):
			self.assertEqual(paths.expand("User Data/%BING_POINTS_TEST%"), "User Data/Profile 2")

	def test_home_shorthand_is_expanded(self):
		self.assertFalse(paths.expand("~/profile").startswith("~"))


class PortableTests(unittest.TestCase):
	def setUp(self):
		self.home = os.path.join(os.sep, "home", "tester")
		self.variable = "%USERPROFILE%" if os.name == "nt" else "$HOME"
		patcher = mock.patch.object(paths, "_home", return_value=self.home)
		patcher.start()
		self.addCleanup(patcher.stop)

	def test_home_folder_becomes_the_platform_variable(self):
		path = os.path.join(self.home, "AppData", "Edge")
		self.assertEqual(paths.portable(path), self.variable + os.sep + "AppData" + os.sep + "Edge")

	def test_forward_slashes_are_recognized(self):
		path = self.home.replace(os.sep, "/") + "/AppData"
		self.assertEqual(paths.portable(path), self.variable + "/AppData")

	def test_paths_outside_home_are_unchanged(self):
		self.assertEqual(paths.portable("D:/PATH/msedgedriver.exe"), "D:/PATH/msedgedriver.exe")

	def test_a_sibling_with_the_same_prefix_is_not_replaced(self):
		sibling = self.home + "2" + os.sep + "file"
		self.assertEqual(paths.portable(sibling), sibling)

	def test_expand_and_portable_round_trip(self):
		path = self.variable + os.sep + "AppData" + os.sep + "Edge"
		with mock.patch.dict(os.environ, {"USERPROFILE": self.home, "HOME": self.home}):
			self.assertEqual(paths.portable(paths.expand(path)), path)


if __name__ == "__main__":
	unittest.main()
