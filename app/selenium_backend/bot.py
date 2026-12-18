"""Selenium + msedgedriver automation."""
import logging
import os
import random
import re
import time

import pyperclip
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.edge.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.edge.service import Service
from webdriver_manager.microsoft import EdgeChromiumDriverManager
from selenium.common.exceptions import SessionNotCreatedException, TimeoutException

from common import DEFAULT_PAGE_WAIT, SCROLL_PAGES, SCROLL_PIXELS, edge_profile
from common.leetcode_api import fetch_python_solution, get_daily_question
from .driver import ensure_edge_driver


def run(config, log, cancel_event, ui):
	"""Engine entry point. Blocks until the run is over."""
	SeleniumBot(config, log, cancel_event, ui).run()


class SeleniumBot:
	def __init__(self, config, log, cancel_event, ui):
		self.thread_config = dict(config)
		self.log_status = log
		self.cancel_event = cancel_event
		self.ui = ui
		self.show_info = ui.show_info
		self.show_error = ui.show_error
		self.driver: webdriver.Edge | None = None

	def close(self):
		"""Quits the browser (cancel button, window close)."""
		try:
			if self.driver:
				self.driver.quit()
		except Exception as e:
			logging.debug(f"Error while quitting driver: {e}")

	def prompt_close_driver(self):
		"""Ask the user whether to close the active driver."""
		driver = self.driver
		if not driver:
			return
		def _close():
			try:
				driver.quit()
				self.log_status("Browser closed after Leetcode completion.")
			except Exception as e:
				logging.debug(f"Error while closing driver: {e}")
		self.ui.ask_yes_no("Close Browser?", "Leetcode completed successfully. Close the browser now?", _close)

	def run(self):
		self.ui.set_closer(self.close)
		try:
			# --- 1. Setup Driver ---
			self.log_status("[1/5] Setting up Edge driver...")
			self.driver = self.setup_driver()
			if not self.driver:
				# setup_driver() will have already shown a specific error
				# and logged it. We just need to stop this thread, which
				# will trigger the 'finally' block for cleanup.
				self.log_status("Driver setup failed. Halting bot run.")
				return # Simply exit the function

			# If cancellation requested right after setup, stop early
			if self.cancel_event.is_set():
				self.log_status("Run cancelled before navigation.")
				return

			# --- 2. Get Initial Points ---
			if self.thread_config["do_searches"] or self.thread_config["do_offers"]:
				self.log_status("[2/4] Retrieving initial points...")
				points_before = self.get_current_points()
				self.log_status(f"Points before: {points_before}")
				
				initial_tab = self.driver.current_window_handle

				# --- 3. Perform Searches ---
				if self.thread_config["do_searches"]:
					progress = self.get_search_progress()
					if progress:
						self.log_status(f"Search points before: {progress['earned']}/{progress['cap']}")
					if progress and progress["earned"] >= progress["cap"]:
						self.log_status("Daily search points already earned. Skipping searches.", "warn")
					else:
						self.log_status("[3/4] Performing trending searches...")
						self.perform_trending_searches(initial_tab)
						self.driver.switch_to.window(initial_tab)
						self.driver.get("https://www.bing.com/") # Refresh
						time.sleep(2)
				else:
					self.log_status("[3/4] Skipping searches.")

				# --- 4. Collect Offers ---
				if self.thread_config["do_offers"]:
					self.log_status("[4/4] Collecting special offers...")
					self.collect_special_offers(initial_tab)
					valid_handles = self.driver.window_handles
					if initial_tab in valid_handles:
						self.driver.switch_to.window(initial_tab)
					elif valid_handles:
						self.driver.switch_to.window(valid_handles[0])
					self.driver.get("https://www.bing.com/") # Refresh
					time.sleep(3)
				else:
					self.log_status("[4/4] Skipping offers. Feature coming soon.")

				# --- 5. Get Final Points ---
				self.log_status("Retrieving final points...")
				points_after = self.get_current_points()
				self.log_status(f"Points after: {points_after}")

				# Handle case where points couldn't be read
				if points_before == 0 and points_after == 0:
					self.log_status("Could not read points before or after. Check UI manually.")
					self.show_info("Bing Bot Finished", "Bot run complete.\n\nCould not read point values. Please check Bing manually.")
				else:
					total_gained = points_after - points_before
					self.log_status(f"Total points gained: {total_gained}")
					self.show_info("Bing Bot Finished", f"Bot run complete.\n\nPoints Gained: {total_gained}\nPoints Before: {points_before}\nPoints After: {points_after}")

			# --- 6. Leetcode Bot ---
			if self.thread_config["do_leetcode"]:
				self.log_status("Preparing Leetcode bot...")
				if self.thread_config["headless"]:
					self.log_status("Leetcode requires non-headless mode. Restarting driver...")
					try:
						if self.driver:
							self.driver.quit()
					except Exception as e_close:
						logging.debug(f"Error while closing driver before Leetcode: {e_close}")

					self.driver = None
					self.thread_config["headless"] = False
					self.driver = self.setup_driver()
					if not self.driver:
						self.log_status("Driver restart failed. Skipping Leetcode bot.")
						return
				else:
					self.log_status("Non-headless mode already enabled. Continuing with current driver.")

				self.log_status("Running Leetcode bot...")
				self.run_leetcode_bot()
				self.log_status("Leetcode bot finished.")
		finally:
			# --- Cleanup ---
			if self.driver:
				if self.thread_config["headless"]:
					self.log_status("Headless mode: Quitting driver.")
					self.driver.quit()
				else:
					self.log_status("Browser left open. Close UI to quit driver (if not detached).")
			self.driver = None

	# --- Selenium Core Functions ---
	def setup_driver(self):
		"""Sets up and configures the WebDriver based on UI settings."""
		try:
			cfg = self.thread_config
			edge_options = Options()
			
			if cfg["headless"]:
				edge_options.add_argument("--headless=new")
			
			# Anti-detection options
			edge_options.add_argument("--no-sandbox")
			edge_options.add_argument("--disable-gpu")
			edge_options.add_argument("--disable-dev-shm-usage")
			edge_options.add_argument("--disable-blink-features=AutomationControlled")
			edge_options.add_argument("--disable-extensions")
			edge_options.add_experimental_option("excludeSwitches", ["enable-automation"])
			edge_options.add_experimental_option("useAutomationExtension", False)
			# Keep browser open for non-headless runs, except during Leetcode where users may opt to close it.
			edge_options.add_experimental_option(
				"detach",
				not cfg["headless"] and not cfg.get("do_leetcode", False)
			)
			
			edge_options.add_argument("user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) edge/119.0.0.0 Safari/537.36")
			
			# Use user-selected profile path. A profile folder (e.g. "Profile 2") needs
			# its parent as --user-data-dir, or Edge opens a nested, unsigned profile.
			if not cfg["profile_path"] or not os.path.exists(cfg["profile_path"]):
				error_msg = f"Profile path is invalid or not set:\n{cfg['profile_path']}"
				self.show_error("Profile Error", error_msg)
				raise Exception(error_msg) # This will be caught by the outer catch
			user_data_dir, profile_directory = edge_profile.resolve(cfg["profile_path"])
			edge_options.add_argument(f"--user-data-dir={user_data_dir}")
			if profile_directory:
				edge_options.add_argument(f"--profile-directory={profile_directory}") 

			# Use user-selected binary location (if provided)
			if cfg["binary_path"] and os.path.exists(cfg["binary_path"]):
				edge_options.binary_location = cfg["binary_path"]
			elif cfg["binary_path"] and not os.path.exists(cfg["binary_path"]):
				# If path is given but invalid, it's an error
				error_msg = f"Binary path is set but invalid/not found):\n{cfg['binary_path']}"
				self.show_error("Binary Path Error", error_msg)
				raise Exception(error_msg)
			
			# Initialize the driver service
			service = None
			
			# Priority 1: Try webdriver-manager
			try:
				self.log_status("Attempting driver install via webdriver-manager...")
				service = Service(EdgeChromiumDriverManager().install())
				self.log_status("webdriver-manager successful.")
			except Exception as e_manager: 
				self.log_status(f"webdriver-manager failed: {e_manager}", "warn")
			
			# Priority 2: Auto-download matching driver
			if not service:
				try:
					self.log_status("Attempting auto-download of Edge driver...")
					drivers_path = ensure_edge_driver(cfg.get("binary_path"), cfg.get("driver_path"))
					if drivers_path and os.path.exists(drivers_path):
						self.log_status(f"Auto-downloaded driver found: {drivers_path}")
						service = Service(executable_path=drivers_path)
					else:
						self.log_status("Auto-download failed or driver not found.", "warn")
				except Exception as e_download:
					self.log_status(f"Auto-download failed: {e_download}", "warn")
			
			# Priority 3: Use user-configured driver path
			if not service:
				user_driver_path = cfg.get("driver_path")
				if user_driver_path and os.path.exists(user_driver_path):
					self.log_status(f"Using saved driver path: {user_driver_path}")
					service = Service(executable_path=user_driver_path)
				else:
					self.log_status("No valid driver path configured. Prompting user.")
					self.ui.prompt_driver_path()
					return None

			if not service:
				self.log_status("Could not initialize driver service.")
				return None
				
			driver = webdriver.Edge(service=service, options=edge_options)
			driver.set_window_size(1280, 800)
			driver.set_page_load_timeout(cfg["timeout"])
			driver.execute_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
			
			return driver
		
		except SessionNotCreatedException as e:
			error_str = str(e).lower()
			if "cannot find msedge binary" in error_str:
				error_msg = ("Microsoft Edge binary not found.\n\n"
							"Please ensure Microsoft Edge is installed correctly, "
							f"or manually provide the path to {'msedge.exe' if os.name=='nt' else 'msedge'} in the 'Binary Path' setting.")
				self.show_error("Edge Binary Not Found", error_msg)
			else:
				self.show_error("Driver Session Error", f"Failed to create driver session:\n{e.msg}")
			return None
			
		except Exception as e:
			self.show_error("Driver Setup Failed", f"Failed to initialize WebDriver: {e}")
			return None

	def get_current_points(self):
		"""Retrieves the current point balance from the Bing page."""
		if not self.driver:
			self.log_status("Driver not available. Cannot get points.", "warn")
			return 0

		try:
			self.driver.get("https://www.bing.com/rewards/panelflyout")
			points_element = WebDriverWait(self.driver, self.thread_config["timeout"]).until(
				EC.presence_of_element_located((By.XPATH, '//*[@id="bingRewards"]/div/div[1]/div[1]/a/div/div[1]/span'))
			)
			points_str = points_element.text.replace(',', '')
			return int(points_str)
		except Exception as e:
			self.log_status(f"Could not retrieve points. Defaulting to 0. {e}", "warn")
			# Try one more time with a broader selector
			try:
				points_element = self.driver.find_element(By.ID, "id_rc")
				points_str = points_element.text.replace(',', '')
				return int(points_str)
			except Exception as e2:
				self.log_status(f"Second attempt to get points failed: {e2}. Defaulting to 0.", "warn")
				return 0
		finally:
			self.driver.switch_to.default_content()

	def get_search_progress(self):
		"""Today's search points from the flyout page as {"earned", "cap"}, or None."""
		if not self.driver:
			return None
		try:
			self.driver.get("https://www.bing.com/rewards/panelflyout")
			text = self.driver.execute_script(
				"const el = document.querySelector('#bingRewards'); return (el || document.body).innerText;")
		except Exception as e:
			self.log_status(f"Could not read today's search points: {e}", "warn")
			return None
		section = re.search(r"SEARCH ON MICROSOFT BING(.{0,300})", text or "", re.I | re.S)
		if not section:
			return None
		earned = re.search(r"You earned (\d+) points", section.group(1), re.I)
		cap = re.search(r"up to (\d+) Rewards points daily", section.group(1), re.I)
		if not cap:
			return None
		return {"earned": int(earned.group(1)) if earned else 0, "cap": int(cap.group(1))}


	def get_trending_searches(self):
		"""Extracts trending search titles from Google Trends."""
		if not self.driver:
			self.log_status("Driver not available. Cannot get trends.", "warn")
			return [] # Return empty list

		self.log_status("Getting trending searches from Google...")
		try:
			# honor cancellation
			if self.cancel_event.is_set():
				self.log_status("Cancellation requested. Aborting trend fetch.")
				return []
			self.driver.get("https://trends.google.com/trending")
			timeout = self.thread_config["timeout"]
			
			WebDriverWait(self.driver, timeout).until(
				EC.presence_of_element_located((By.XPATH, '//*[@id="trend-table"]/div[1]/table/tbody[2]/tr[1]'))
			)
			tbody_element =self.driver.find_element(By.XPATH, '//*[@id="trend-table"]/div[1]/table/tbody[2]')
			tr_elements = tbody_element.find_elements(By.TAG_NAME, 'tr')
			
			self.log_status(f"Found {len(tr_elements)} potential trend elements.")
			
			trending_searches = []
			for i, tr in enumerate(tr_elements):
				if i >= self.thread_config["num_searches"]:
					break
				# Check for cancellation inside the loop
				if self.cancel_event.is_set():
					self.log_status("Cancellation requested. Stopping trend extraction.")
					break
				try:
					# Try multiple ways to extract text
					term = None
					try:
						search_title_element = tr.find_element(By.XPATH, './td[2]/div[1]')
						term = search_title_element.text.strip()

					except Exception:
						term = tr.text.strip()
					
					if term and len(term) > 0 and len(term) < 100:
						trending_searches.append(term)
						self.log_status(f"Extracted trend: {term}")
				except Exception as e_row:
					self.log_status(f"Could not extract a search title: {e_row}", "warn")
			
			if trending_searches:
				return trending_searches

		except Exception as e:
			self.log_status(f"Error extracting trending searches: {e}", "warn")
		
		# Fallback list
		self.log_status("Using fallback search list.", "warn")
		return [
			"news", "weather", "sports", "technology", "entertainment",
			"health", "science", "finance", "travel", "food",
			"music", "movies", "books", "fashion", "gaming",
			"shopping", "education", "business", "fitness", "politics"
		][:self.thread_config["num_searches"]] # Ensure list is correct length

	def perform_trending_searches(self, initial_tab):
		"""Performs Bing searches based on trending topics."""
		if not self.driver:
			self.log_status("Driver not available. Skipping searches.", "warn")
			return

		trending_searches = self.get_trending_searches()
		total_searches = len(trending_searches)
		self.log_status(f"Retrieved {total_searches} trending searches.")

		for i, search_term in enumerate(trending_searches):
			# allow user to cancel between searches
			if self.cancel_event.is_set():
				self.log_status("Cancellation requested. Aborting remaining searches.")
				break
			self.log_status(f"Performing search {i+1}/{total_searches}: {search_term}")
			
			try:
				original_handles = self.driver.window_handles
				self.driver.execute_script("window.open('https://www.bing.com/', '_blank');")
				time.sleep(1.5) # Short wait for new tab to open
				
				new_tab_handle = [h for h in self.driver.window_handles if h not in original_handles][0]
				self.driver.switch_to.window(new_tab_handle)

				search_box = WebDriverWait(self.driver, self.thread_config["timeout"]).until(
					EC.presence_of_element_located((By.NAME, "q"))
				)
				search_box.send_keys(search_term)
				time.sleep(random.uniform(0.0, 1.0))
				search_box.send_keys(Keys.RETURN)
				self.log_status(f"Searched for '{search_term}'.")
				self.wait_on_results(i < SCROLL_PAGES, max(0, self.thread_config.get("page_wait", DEFAULT_PAGE_WAIT)))

			except Exception as e:
				self.log_status(f"Error during search for '{search_term}': {e}", "warn")
			
			finally:
				# Close current tab and switch back
				if len(self.driver.window_handles) > 1:
					self.driver.close()
				self.driver.switch_to.window(initial_tab)
				time.sleep(0.5)

	def wait_on_results(self, scroll, page_wait):
		"""Waits on a results page; the first few pages scroll down a little like a reader."""
		if not scroll:
			time.sleep(page_wait)
			return
		scroll_at = min(1.5, page_wait / 2)
		time.sleep(scroll_at)
		try:
			self.driver.execute_script("window.scrollBy(0, arguments[0]);", random.randint(*SCROLL_PIXELS))
		except Exception as e:
			self.log_status(f"Could not scroll the search page: {e}", "warn")
		time.sleep(max(0, page_wait - scroll_at))

	def find_offer(self):
		"""Finds clickable offer elements in the offers flyout."""
		if not self.driver:
			self.log_status("Driver not available. Cannot find offers.", "warn")
			return []

		self.driver.get("https://www.bing.com/rewards/panelflyout")
		try:
			WebDriverWait(self.driver, self.thread_config["timeout"]).until(
				EC.presence_of_element_located((By.XPATH, '//*[@id="bingRewards"]/div/div[@class="flyout_control_halfUnit"]'))
			)
			offers_parent_div = self.driver.find_elements(By.XPATH, '//*[@id="bingRewards"]/div/div[@class="flyout_control_halfUnit"]')
			all_offers = offers_parent_div[-1].find_elements(By.XPATH, './div')
			
			for div in all_offers:
				try:
					aria_label = str(div.get_attribute("aria-label"))
					div_id = str(div.get_attribute('id'))
					class_name = str(div.get_attribute('class'))
					a_tag = div.find_element(By.TAG_NAME, 'a')

					if div_id == "exclusive_promo_cont":
						check_locked = div.find_element(By.TAG_NAME, 'img')
						if check_locked.get_attribute('alt') == "Locked Image" \
							or a_tag.find_elements(By.XPATH, './div[contains(@class, "slim")]'): # Check for already claimed exclusive promo
							continue # Skip locked exclusive promo
						return (a_tag, "Exclusive Promo")

					if aria_label.lower() == "Turn referrals into Rewards - Offer not Completed":
						continue # Skip referral offer

					elif "slim" not in class_name and "Offer not Completed" in aria_label:
						return (a_tag, aria_label.split("-")[0].strip())

				except Exception as e_offer:
					self.log_status(f"Error parsing one offer: {e_offer}", "warn")
			
		except Exception as e_find:
			self.show_error("Offer Error", f"Could not find offers container: {e_find}")
		return None

	def collect_special_offers(self, initial_tab):
		"""Clicks through all available special offers."""
		if not self.driver:
			self.log_status("Driver not available. Skipping offers.", "warn")
			return

		self.log_status("Checking for special offers...")
		try:
			self.driver.switch_to.window(initial_tab)
			offer = self.find_offer()
			while offer and not self.cancel_event.is_set():
				offer_element, offer_label = offer
				self.log_status(f"Attempting to click offer: {offer_label}")
				try:
					handles_before = self.driver.window_handles
					offer_element.click()
					time.sleep(2)
					handles_after = self.driver.window_handles
					# Close any new tabs opened by the offer click
					if len(handles_after) > len(handles_before):
						for handle in handles_after:
							if handle not in handles_before:
								self.driver.switch_to.window(handle)
								self.driver.close()
					# Switch to initial_tab if still valid, else pick first available
					if initial_tab in self.driver.window_handles:
						self.driver.switch_to.window(initial_tab)
					elif self.driver.window_handles:
						self.driver.switch_to.window(self.driver.window_handles[0])
				except Exception as e_click:
					self.log_status(f"Failed to click offer '{offer_label}': {e_click}", "warn")
					try:
						if initial_tab in self.driver.window_handles:
							self.driver.switch_to.window(initial_tab)
						elif self.driver.window_handles:
							self.driver.switch_to.window(self.driver.window_handles[0])
					except:
						pass
				offer = self.find_offer()

		except Exception as e:
			self.log_status(f"Error during offer collection -> {e}", "warn")

		finally:
			try:
				current_handles = self.driver.window_handles
				for h in current_handles:
					if h != initial_tab:
						self.driver.switch_to.window(h)
						self.driver.close()
				if initial_tab in self.driver.window_handles:
					self.driver.switch_to.window(initial_tab)
				elif self.driver.window_handles:
					self.driver.switch_to.window(self.driver.window_handles[0])
			except:
				pass

		self.log_status("Finished processing offers.")

	def open_page(self, url):
		"""Navigates, tolerating a slow page: callers wait for the element they need."""
		try:
			self.driver.get(url)
		except TimeoutException as e:
			self.log_status(f"Page load timed out, continuing: {url} ({e.msg})", "warn")
			self.driver.execute_script("window.stop();")

	def check_leetcode_login_status(self):
		"""Asks Leetcode, from inside the page, whether this browser session is signed in."""
		if not self.driver:
			self.log_status("Driver not available. Cannot check login status.", "warn")
			return False

		try:
			return bool(self.driver.execute_async_script(
				"""
				const done = arguments[arguments.length - 1];
				fetch('/graphql/', {method: 'POST', headers: {'Content-Type': 'application/json'},
					body: JSON.stringify({query: '{ userStatus { isSignedIn } }'})})
					.then(r => r.json()).then(j => done(j.data.userStatus.isSignedIn)).catch(() => done(false));
				"""
			))
		except Exception as e:
			self.log_status(f"Could not check Leetcode login status: {e}", "warn")
			return False

	def log_browser_state(self, context):
		"""Logs current URL and title for diagnostics."""
		if not self.driver:
			return
		try:
			self.log_status(f"{context} | url={self.driver.current_url} | title={self.driver.title}")
		except Exception as e:
			logging.debug(f"Could not read browser state: {e}")

	def wait_for_any(self, locators, timeout, label, clickable=False):
		"""Waits for the first matching locator and returns the element."""
		if not self.driver:
			return None
		last_exc = None
		for by, value in locators:
			try:
				if clickable:
					return WebDriverWait(self.driver, timeout).until(
						EC.element_to_be_clickable((by, value))
					)
				return WebDriverWait(self.driver, timeout).until(
					EC.presence_of_element_located((by, value))
				)
			except Exception as e:
				last_exc = e
				continue
		self.log_status(f"Leetcode step failed: {label}. Last error: {last_exc}", "warn")
		self.log_browser_state(f"Leetcode failure: {label}")
		return None
	
	def select_python_in_editor(self):
		"""Selects Python3 as the language in the Leetcode editor."""
		if not self.driver:
			self.log_status("Driver not available. Cannot select editor language.", "warn")
			return
		try:
			locators = [
				(By.XPATH, '//*[@id="editor"]/div[1]/div[1]/div[1]/button'),
				(By.CSS_SELECTOR, "button[aria-controls='radix-:r21:']")
			]
			language_dropdown = self.wait_for_any(locators, self.thread_config["timeout"], "editor language dropdown", clickable=True)
			if not language_dropdown:
				self.log_status("Editor language dropdown not found.", "warn")
				return False
			
			current_label = language_dropdown.find_element(By.XPATH, "./..").text.strip().lower()
			if current_label == "python3" or current_label == "python 3":
				self.log_status("Editor already set to Python3.")
				return True
			
			language_dropdown.click()
			time.sleep(1) # wait for dropdown to open
			

			python_locators = [
				(By.XPATH, "/html/body/div[7]/div/div/div[1]"),
				(By.XPATH, "//*[@id='radix-:r21:']/div/div[1]")
			]
			python_option = self.wait_for_any(python_locators, self.thread_config["timeout"], "python3 language select", clickable=True)
			if python_option:
				self.log_status("Selecting Python3 in editor language dropdown...")
				python_option.click()
				time.sleep(1) # wait for editor to switch
				self.log_status("Switched editor language to Python3.")
				return True
			else:
				self.log_status("Python3 option not found in editor language dropdown.", "warn")
				return False
		except Exception as e:
			self.log_status(f"Error switching editor language: {e}", "warn")
			return False

	def paste_solution_into_editor(self, solution):
		# paste the solution into the editor using the string we extracted from the solution post.
		if not self.driver:
			self.log_status("Driver not available. Cannot paste solution.", "warn")
			return False
		try:
			editor_flyout = WebDriverWait(self.driver, self.thread_config["timeout"]).until(
				EC.presence_of_element_located((By.CSS_SELECTOR, ".monaco-editor"))
			)
			if not editor_flyout:
				return False
			self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", editor_flyout)
			self.driver.execute_script("arguments[0].click();", editor_flyout)
			time.sleep(0.5)

			# Prefer JS injection for Monaco editor to avoid non-interactable errors.
			injected = self.driver.execute_script(
				"""
				const code = arguments[0];
				try {
					if (window.monaco && monaco.editor && monaco.editor.getModels().length) {
						monaco.editor.getModels()[0].setValue(code);
						return true;
					}
					const editor = document.querySelector('.monaco-editor');
					const textarea = editor ? editor.querySelector('textarea') : null;
					if (textarea) {
						textarea.focus();
						textarea.value = code;
						textarea.dispatchEvent(new Event('input', { bubbles: true }));
						return true;
					}
				} catch (e) {}
				return false;
				""",
				solution
			)
			if injected:
				self.log_status("Injected solution into Monaco editor via JS.")
			else:
				editor_flyout.send_keys(Keys.CONTROL, 'a')
				time.sleep(0.5)
				editor_flyout.send_keys(Keys.CONTROL, 'v')
				self.log_status("Pasted solution into editor from clipboard.")
			time.sleep(1)
			return True

		except Exception as e_editor:
			self.log_status(f"Error pasting solution into editor: {e_editor}", "warn")
			self.show_info("Leetcode Bot", "Could not paste solution into editor.")
			return False

	def confirm_submission_result(self):
		"""Checks the result of the submission and logs it."""
		# Checks for "testcases passed" text in the flyout
		if not self.driver:
			self.log_status("Driver not available. Cannot confirm submission result.", "warn")
			return

		self.log_status("Checking submission result...")
		timeout = self.thread_config["timeout"]
		pending_xpath = './div/div/div/div[2]/div/div/div/div[1]/div[1]/span'

		def wait_for_pending_container():
			return WebDriverWait(solution_flyout, timeout).until(
				EC.presence_of_element_located((By.XPATH, pending_xpath))
			)

		solution_flyout = WebDriverWait(self.driver, timeout).until(
			EC.presence_of_element_located((By.XPATH, '//*[@id="qd-content"]/div/div[6]/div[2]'))
		) # wait for the flyout which contains the solution content to load
		pending_container = wait_for_pending_container()

		iterations_passed = 0
		while pending_container and "Pending" in pending_container.text.strip():
			if iterations_passed > 10:
				return False
			self.log_status("Submission is still pending...")
			time.sleep(2)
			pending_container = wait_for_pending_container()
			iterations_passed += 1
		# if wrong answer is found in the results container, log it and show a message box to the user
		# by finding h3 element inside solution_flyout
		try:
			result_h3 = solution_flyout.find_element(By.TAG_NAME, "h3")
			if result_h3 and "Wrong Answer" in result_h3.text.strip():
				self.log_status("Wrong answer submitted!!!", "warn")
				self.show_info("Leetcode Bot", "Submitted wrong solution. Please submit correct solution manually on Leetcode.")
				return False
		except Exception:
			self.log_status("Successfully submitted solution. Confirming submission result...")
		results_container = WebDriverWait(self.driver, timeout).until(
			EC.presence_of_element_located((By.XPATH, '//*[@data-e2e-locator="submission-result"]'))
		)
		if not results_container:
			self.log_status("Could not find submission result container. It may still be processing.", "warn")
			return False
		try:
			testcase_passed_check = WebDriverWait(results_container, timeout).until(
				EC.presence_of_element_located((By.XPATH, './../div/span'))
			)
			if not testcase_passed_check:
				self.log_status("Could not find submission result. It may still be processing.", "warn")
				return False
			self.log_status(f"Submission result: {testcase_passed_check.text.strip()}")
		except Exception as e_result:
			self.log_status(f"Could not retrieve submission result: {e_result}", "warn")
			return False
		return True

	def run_leetcode_bot(self):
		"""Leetcode daily question solver"""
		if not self.driver:
			self.log_status("Driver not available. Cannot run Leetcode bot.", "warn")
			return

		try:
			if self.cancel_event.is_set():
				return
			url, slug = get_daily_question()
			timeout = max(self.thread_config["timeout"], 30) # Leetcode is much slower to load than Bing
			self.driver.set_page_load_timeout(timeout)
			self.log_status(f"Navigating to daily question: {url}")
			self.open_page(url)
			WebDriverWait(self.driver, timeout).until(
				EC.presence_of_element_located((By.ID, "editor"))
			)
			self.log_status("Daily question page loaded.")

			self.log_status("Checking Leetcode login status...")
			if not self.check_leetcode_login_status():
				self.log_status("Not logged into Leetcode. Please log in and try again.", "warn")
				self.show_info("Leetcode Login Required", "Please log into Leetcode in your Edge browser and run the bot again.")
				return

			# switch the editor to python3 (if not already) by clicking the language dropdown and selecting python3
			if not self.select_python_in_editor():
				self.log_status("Failed to select Python3 in editor.", "warn")
				return

			self.log_status("Fetching a Python3 solution from user solutions...")
			solution: str|None = fetch_python_solution(slug)
			if not solution:
				self.log_status("No Python3 solution found. Cannot proceed with solving the problem.", "warn")
				self.show_info("Leetcode Bot", "Could not find a Python3 solution in the user solutions. Please submit a correct solution manually on Leetcode and try again.")
				return

			# copy the solution to clipboard and paste it into the editor
			try:
				pyperclip.copy(solution)
				self.log_status("Copied solution to clipboard.")
			except Exception as e_clipboard:
				self.log_status(f"Error copying solution to clipboard: {e_clipboard}", "warn")
				self.show_info("Leetcode Bot", "Could not copy solution to clipboard. Please submit a correct solution manually on Leetcode and try again.")
				return

			if not self.paste_solution_into_editor(solution):
				self.log_status("Failed to paste solution into editor.", "warn")
				self.show_info("Leetcode Bot", "Could not paste solution into editor. Please submit a correct solution manually on Leetcode and try again.")
				return

			# clicking the submit button
			try:

				""" Method 1 -> list of possible xpaths"""
				# submit_locators = [
				# 	(By.XPATH, '//*[@id="ide-top-btns"]/div[1]/div/div/div[2]/div/div[2]/div/div[3]/div[3]/div/button')
				# 	(By.XPATH, '//*[@id="ide-top-btns"]//button'),
				# 	(By.XPATH, '//*[@data-e2e-locator="console-submit-button"]'),
				# ]
				# submit_button = self.wait_for_any(submit_locators, self.thread_config["timeout"], "submit button", clickable=True)

				""" Method 2 -> hardcoded xpath"""
				submit_button = WebDriverWait(self.driver, self.thread_config["timeout"]).until(
					EC.element_to_be_clickable((By.XPATH, '//*[@id="ide-top-btns"]/div[1]/div/div/div[2]/div/div[2]/div/div[3]/div[3]/div/button'))
				)

				if not submit_button:
					self.log_status("Submit button not found. Cannot submit solution.", "warn")
					self.show_info("Leetcode Bot", "Could not click submit button. Please submit a correct solution manually on Leetcode and try again.")
					return
				submit_button.click()
				time.sleep(4)
			except Exception as e_submit:
				self.log_status(f"Error clicking submit button: {e_submit}", "warn")
				self.show_info("Leetcode Bot", "Could not click submit button. Please submit a correct solution manually on Leetcode and try again.")
				return
			try:
				if not self.confirm_submission_result():
					self.log_status("Could not confirm submission result. Please check Leetcode manually.", "warn")
					self.show_info("Leetcode Bot", "Submitted solution but could not confirm result. Please check Leetcode manually.")
				else:
					self.log_status("Submission result confirmed successfully.")
					self.prompt_close_driver()
			except Exception as e_confirm:
				self.log_status(f"Error confirming submission result: {e_confirm}", "warn")
				self.show_info("Leetcode Bot", "Submitted solution but an error occurred while confirming result. Please check Leetcode manually.")

		except Exception as e:
			self.log_status(f"Error during Leetcode bot operation: {e}", "warn")
			self.show_error("Leetcode Bot Error", f"An error occurred while running the Leetcode bot:\n{e}")
