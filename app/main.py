import os
import json
import time
import logging
import importlib
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from typing import Literal

from common import DEFAULT_PAGE_WAIT, MAX_SEARCHES, edge_process, edge_settings, paths

# --- Constants ---
APP_DIR = os.path.dirname(os.path.abspath(__file__))  # config and log live next to main.py, wherever it is started from
CONFIG_FILE = os.path.join(APP_DIR, "config.json")
LOG_FILE = os.path.join(APP_DIR, "bing_points.log")
ENGINES = {"selenium": "selenium_backend", "agent_browser": "agent_browser_backend"}
PATH_KEYS = ("profile_path", "driver_path", "binary_path")

# --- Default Configuration ---
DEFAULT_CONFIG = {
	"profile_path": "",
	"driver_path": "",
	"binary_path": "",
	"headless": True,
	"num_searches": 10,
	"timeout": 10,
	"page_wait": DEFAULT_PAGE_WAIT,
	"do_searches": True,
	"do_offers": False,
	"do_leetcode": False,
	"engine": "selenium",
	"agent_browser_installed": False,
	"force_close_edge": False
}

# --- Logging Setup ---
def setup_logging():
	"""Sets up file-based logging using UTF-8 for file and a stdout wrapper that replaces unencodable chars."""
	import sys, io
	root_logger = logging.getLogger()
	root_logger.setLevel(logging.INFO)

	# File handler uses UTF-8
	fh = logging.FileHandler(LOG_FILE, mode='w', encoding='utf-8')
	fh.setLevel(logging.INFO)
	formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
	fh.setFormatter(formatter)

	# Wrap stdout so any characters that cannot be encoded on the console are replaced
	try:
		stdout_wrapper = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace', line_buffering=True)
		sh = logging.StreamHandler(stdout_wrapper)
		sh.setLevel(logging.INFO)
		sh.setFormatter(formatter)
	except Exception:
		# Fallback to default stream handler if wrapping fails
		sh = logging.StreamHandler()
		sh.setLevel(logging.INFO)
		sh.setFormatter(formatter)

	# Clear existing handlers to avoid duplicates in repeated imports/runs
	if root_logger.handlers:
		for h in list(root_logger.handlers):
			root_logger.removeHandler(h)

	root_logger.addHandler(fh)
	root_logger.addHandler(sh)
	root_logger.info("Logging initialized.")

class ToggleSwitch(ttk.Frame):
	"""Two-sided switch: `left` and `right` are (value, label) pairs. The track colour is set by the caller."""
	WIDTH, HEIGHT = 46, 22

	def __init__(self, parent, variable, left, right, command):
		super().__init__(parent)
		self.variable, self.left, self.right, self.command = variable, left, right, command
		self.color = "#9aa0a6"
		self.left_label = ttk.Label(self, text=left[1], cursor="hand2")
		self.canvas = tk.Canvas(self, width=self.WIDTH, height=self.HEIGHT, highlightthickness=0, cursor="hand2")
		self.right_label = ttk.Label(self, text=right[1], cursor="hand2")
		self.left_label.pack(side="left", padx=(0, 6))
		self.canvas.pack(side="left")
		self.right_label.pack(side="left", padx=(6, 0))
		self.left_label.bind("<Button-1>", lambda e: self.select(left[0]))
		self.right_label.bind("<Button-1>", lambda e: self.select(right[0]))
		self.canvas.bind("<Button-1>", lambda e: self.select(left[0] if self.is_right() else right[0]))
		variable.trace_add("write", lambda *args: self.redraw())
		self.redraw()

	def is_right(self):
		return self.variable.get() == self.right[0]

	def select(self, value):
		self.variable.set(value)
		self.command()

	def set_color(self, color):
		self.color = color
		self.redraw()

	def redraw(self):
		w, h, c = self.WIDTH, self.HEIGHT, self.canvas
		c.delete("all")
		c.create_oval(0, 0, h, h, fill=self.color, outline=self.color)
		c.create_oval(w - h, 0, w, h, fill=self.color, outline=self.color)
		c.create_rectangle(h / 2, 0, w - h / 2, h, fill=self.color, outline=self.color)
		x = w - h + 2 if self.is_right() else 2
		c.create_oval(x, 2, x + h - 4, h - 2, fill="white", outline="")
		bold = ("TkDefaultFont", 9, "bold")
		normal = ("TkDefaultFont", 9)
		self.left_label.config(font=normal if self.is_right() else bold)
		self.right_label.config(font=bold if self.is_right() else normal)


# --- Main Application Class ---
class BingPointsApp(tk.Tk):
	"""
	Main Tkinter application window for the Bing Points Bot.
	Handles configuration, UI, and launching the bot logic.
	"""
	def __init__(self):
		super().__init__()
		self.title("Bing Points Bot")
		self.geometry("700x560")
		self.minsize(700, 560)
		
		# Prevent resizing
		self.resizable(True, True)

		self.config = self.load_config()
		self.vars = {
			"profile_path": tk.StringVar(value=self.config.get("profile_path")),
			"driver_path": tk.StringVar(value=self.config.get("driver_path")),
			"binary_path": tk.StringVar(value=self.config.get("binary_path")),
			"headless": tk.BooleanVar(value=self.config.get("headless")),
			"num_searches": tk.IntVar(value=self.config.get("num_searches")),
			"timeout": tk.IntVar(value=self.config.get("timeout")),
			"page_wait": tk.IntVar(value=self.config.get("page_wait")),
			"do_searches": tk.BooleanVar(value=self.config.get("do_searches")),
			"do_offers": tk.BooleanVar(value=self.config.get("do_offers")),
			"do_leetcode": tk.BooleanVar(value=self.config.get("do_leetcode")),
			"engine": tk.StringVar(value=self.config.get("engine")),
			"agent_browser_installed": tk.BooleanVar(value=self.config.get("agent_browser_installed")),
			"force_close_edge": tk.BooleanVar(value=self.config.get("force_close_edge")),
			"status": tk.StringVar(value="Ready. Fill settings and click Run.")
		}
		
		self.closer = None  # set by the running engine
		self.summary = ""
		self.cancel_event = threading.Event()  # Event to signal cancellation from UI
		self.run_active = False
		self._edge_check_job = None
		self._detect_agent_browser()
		self.create_widgets()

	def load_config(self):
		"""Loads configuration from JSON, merging with defaults."""
		logging.info(f"Loading config from {CONFIG_FILE}")
		if not os.path.exists(CONFIG_FILE):
			logging.warning("Config file not found. Creating with defaults.")
			with open(CONFIG_FILE, 'w') as f:
				json.dump(DEFAULT_CONFIG, f, indent=4)
			return DEFAULT_CONFIG
		
		try:
			with open(CONFIG_FILE, 'r') as f:
				saved_config = json.load(f)
			# Merge defaults with saved config to ensure all keys exist
			config = DEFAULT_CONFIG.copy()
			config.update(saved_config)
			if config["engine"] not in ENGINES:
				config["engine"] = "selenium"
			# Older configs may have more searches than can earn points in a day
			try:
				config["num_searches"] = max(1, min(int(config["num_searches"]), MAX_SEARCHES))
			except (TypeError, ValueError):
				config["num_searches"] = DEFAULT_CONFIG["num_searches"]
			try:
				config["page_wait"] = max(0, min(int(config["page_wait"]), 60))
			except (TypeError, ValueError):
				config["page_wait"] = DEFAULT_CONFIG["page_wait"]
			# A saved config can carry %USERPROFILE%/$HOME so it is shareable between machines.
			for key in PATH_KEYS:
				config[key] = paths.expand(config.get(key))
			return config
		except json.JSONDecodeError:
			logging.error("Failed to decode config.json. Using defaults.")
			return DEFAULT_CONFIG

	def save_config(self):
		"""Saves current settings from UI to config.json."""
		logging.info("Saving configuration...")
		current_config = {key: var.get() for key, var in self.vars.items() if key != "status"}
		for key in PATH_KEYS:
			current_config[key] = paths.portable(current_config[key])
		try:
			with open(CONFIG_FILE, 'w') as f:
				json.dump(current_config, f, indent=4)
			self.vars["status"].set("Configuration saved.")
			logging.info("Configuration saved successfully.")
		except Exception as e:
			self.show_error("Save Error", f"Failed to save config: {e}")

	def mixed_text(self, parent_frame, multiple_text: list[tuple[str, str]]):
		"""Create a row of labels with mixed colors. Returns list of labels."""
		labels: list[ttk.Label] = []
		for color, text in multiple_text:
			label = ttk.Label(parent_frame, text=text, foreground=color)
			label.pack(side="left", anchor="w")
			labels.append(label)
		return labels

	def update_mixed_text(self, parent_frame, labels: list[ttk.Label], multiple_text: list[tuple[str, str]]):
		"""Update mixed-color labels; recreate if counts differ."""
		if len(labels) != len(multiple_text):
			for label in labels:
				label.destroy()
			labels.clear()
			for color, text in multiple_text:
				label = ttk.Label(parent_frame, text=text, foreground=color)
				label.pack(side="left", anchor="w")
				labels.append(label)
			return labels
		for label, (color, text) in zip(labels, multiple_text):
			label.config(text=text, foreground=color)
		return labels
		

	def create_widgets(self):
		"""Creates and lays out all UI elements."""
		main_frame = ttk.Frame(self, padding="10")
		main_frame.pack(fill="both", expand=True)
		main_frame.columnconfigure(0, weight=1) # Allow main_frame's column to expand
		main_frame.rowconfigure(0, weight=0) # Path Settings row
		main_frame.rowconfigure(1, weight=0) # Browser row
		main_frame.rowconfigure(2, weight=1) # Bot Settings row (can expand vertically)
		main_frame.rowconfigure(3, weight=0) # Info Note row
		main_frame.rowconfigure(4, weight=0) # Controls row

		# --- Path Settings ---
		path_frame = ttk.LabelFrame(main_frame, text="Edge Path Settings", padding="10")
		path_frame.grid(row=0, column=0, sticky="ew", pady=5) # Use grid for path_frame
		path_frame.columnconfigure(1, weight=1) # Allow the entry column to expand

		self.create_path_entry(path_frame, "Profile Path:", "profile_path", self.select_profile_path, 0)
		self.driver_path_widgets = self.create_path_entry(path_frame, "Driver Path:", "driver_path", self.select_driver_path, 1)
		self.create_path_entry(path_frame, "Binary Path:", "binary_path", self.select_binary_path, 2)

		# --- Browser ---
		browser_frame = ttk.LabelFrame(main_frame, text="Browser", padding="10")
		browser_frame.grid(row=1, column=0, sticky="ew", pady=5)

		ttk.Style(self).configure("Danger.TCheckbutton", foreground="#d93025")

		browser_row = ttk.Frame(browser_frame)
		browser_row.pack(fill="x")

		self.headless_checkbutton = ttk.Checkbutton(browser_row, text="Run Headless (in background)", variable=self.vars["headless"])
		self.headless_checkbutton.pack(side="left", padx=5)
		ttk.Label(browser_row, text="Browser Engine:").pack(side="left", padx=(20, 5))
		self.engine_switch = ToggleSwitch(browser_row, self.vars["engine"], ("selenium", "Selenium"), ("agent_browser", "agent-browser"), self.update_widget_states)
		self.engine_switch.pack(side="left", padx=5)
		self.install_button = ttk.Button(browser_row, text="Install", command=self.install_agent_browser)

		# Force-closing kills the user's Edge windows too, so keep it red and opt-in.
		self.force_close_checkbutton = ttk.Checkbutton(
			browser_frame,
			text="Force-close Edge sessions for the selected profile",
			variable=self.vars["force_close_edge"],
			style="Danger.TCheckbutton",
			command=self.update_widget_states,
		)
		self.force_close_checkbutton.pack(anchor="w", padx=5, pady=(6, 0))

		self.edge_warning_label = ttk.Label(
			browser_frame, text="", foreground="#d93025",
			font=("TkDefaultFont", 9, "italic"), wraplength=620, justify="left",
		)
		self.vars["profile_path"].trace_add("write", lambda *args: self._schedule_edge_check())

		# --- Bot Settings ---
		settings_frame = ttk.LabelFrame(main_frame, text="Bot Settings", padding="10")
		settings_frame.grid(row=2, column=0, sticky="ew", pady=5) # Use grid for settings_frame
		# Options
		options_frame = ttk.Frame(settings_frame)
		options_frame.pack(fill="x", expand=True) # Allow options_frame to expand

		ttk.Checkbutton(options_frame, text="Perform Searches", variable=self.vars["do_searches"], command=self.update_widget_states).pack(side="left", padx=5) # Search option
		ttk.Checkbutton(options_frame, text="Collect Offers", variable=self.vars["do_offers"], command=self.update_widget_states).pack(side="left", padx=5) # Collect Offers option
		ttk.Checkbutton(options_frame, text="Leetcode Bot", variable=self.vars["do_leetcode"], command=self.update_widget_states).pack(side="left", padx=5) # Leetcode Bot option

		# Numeric settings
		numeric_frame = ttk.Frame(settings_frame)
		numeric_frame.pack(fill="x", pady=5, expand=True) # Allow numeric_frame to expand

		self.search_count_label = ttk.Label(numeric_frame, text="Number of Searches:")
		self.search_count_label.pack(side="left", padx=5)
		self.search_count_spinbox = ttk.Spinbox(numeric_frame, from_=1, to=MAX_SEARCHES, width=5, textvariable=self.vars["num_searches"])
		self.search_count_spinbox.pack(side="left", padx=5)

		ttk.Label(numeric_frame, text="Page Timeout (sec):").pack(side="left", padx=5)
		ttk.Spinbox(numeric_frame, from_=5, to=60, width=5, textvariable=self.vars["timeout"]).pack(side="left", padx=5)

		ttk.Label(numeric_frame, text="Page Wait (sec):").pack(side="left", padx=5)
		self.page_wait_spinbox = ttk.Spinbox(numeric_frame, from_=0, to=60, width=5, textvariable=self.vars["page_wait"])
		self.page_wait_spinbox.pack(side="left", padx=5)

		# --- Info Note ---
		info_labels = ttk.Frame(main_frame)
		info_labels.grid(row=3, column=0, sticky="ew", pady=5)
		info_labels.columnconfigure(0, weight=1)

		self.microsoft_info_line = ttk.Frame(info_labels)
		self.microsoft_info_line.grid(row=0, column=0, sticky="ew", pady=(5, 0))
		self.microsoft_info_labels = self.mixed_text(
			self.microsoft_info_line,
			[
				("red", "Important: "),
				("black", "Ensure you are logged into your "),
				("#4d8cf4", "Microsoft "),
				("black", "account in the Edge profile you select.")
			]
		)
		for label in self.microsoft_info_labels:
			label.config(font=("TkDefaultFont", 9, "italic"), wraplength=650)

		self.leetcode_info_line = ttk.Frame(info_labels)
		self.leetcode_info_line.grid(row=1, column=0, sticky="ew", pady=(5, 0))
		self.leetcode_info_labels = self.mixed_text(
			self.leetcode_info_line,
			[
				("red", "Important: "),
				("black", "Ensure you are logged into your "),
				("#dc6128", "Leetcode "),
				("black", "account in the Edge profile you select.")
			]
		)
		for label in self.leetcode_info_labels:
			label.config(font=("TkDefaultFont", 9, "italic"), wraplength=650)
		
		# Call update_widget_states to set initial state based on defaults
		self.update_widget_states()

		# --- Controls ---
		control_frame = ttk.Frame(main_frame)
		control_frame.grid(row=4, column=0, sticky="ew", pady=5) # Use grid for control_frame
		control_frame.columnconfigure(0, weight=1) # Allow space between buttons to expand
		# Ensure we have columns for spacing and buttons
		control_frame.grid_columnconfigure(1, weight=0)
		control_frame.grid_columnconfigure(2, weight=0)
		
		# Save button (left of the action buttons)
		self.save_button = ttk.Button(control_frame, text="Save Settings", command=self.save_config)
		self.save_button.grid(row=0, column=1, sticky="e", padx=5)

		# Run button (right-most by design)
		self.run_button = ttk.Button(control_frame, text="Run Bot", command=self.start_bot_thread)
		self.run_button.grid(row=0, column=2, sticky="e", padx=5)
		
		# Cancel button shown only while a run is active (start hidden)
		self.cancel_button = ttk.Button(control_frame, text="Cancel", command=self.cancel_bot)
		self.cancel_button.grid(row=0, column=2, sticky="e", padx=5)
		self.cancel_button.grid_remove()  # hidden until a run starts

		# --- Status Bar ---
		status_bar = ttk.Frame(self, relief="sunken", padding=(5, 2))
		status_bar.pack(side="bottom", fill="x")
		ttk.Label(status_bar, textvariable=self.vars["status"]).pack(side="left", fill="x", expand=True)
		self.expand_btn = ttk.Button(status_bar, text=">>", width=4, command=self.open_log_window)
		self.expand_btn.pack(side="right", padx=(5, 0))

	def update_widget_states(self):
		"""Enables/disables widgets based on current settings"""
		# Only Selenium needs msedgedriver
		agent = self.vars["engine"].get() == "agent_browser"
		for widget in self.driver_path_widgets:
			widget.config(state="disabled" if agent else "normal")

		# Switch colour: grey for Selenium, green when agent-browser is ready, red when it is missing
		installed = self.vars["agent_browser_installed"].get()
		self.engine_switch.set_color("#9aa0a6" if not agent else "#2e9e4f" if installed else "#d93025")
		if agent and not installed:
			self.install_button.pack(side="left", padx=5)
		else:
			self.install_button.pack_forget()

		# One headless setting for every task. Selenium's Leetcode needs a window, so it does not count there.
		uses_headless = self.vars["do_searches"].get() or self.vars["do_offers"].get() or (agent and self.vars["do_leetcode"].get())
		self.headless_checkbutton.config(state="normal" if uses_headless else "disabled")

		# Handle search count spinbox state
		if self.vars["do_searches"].get():
			self.search_count_label.config(state="normal")
			self.search_count_spinbox.config(state="normal")
		else:
			self.search_count_label.config(state="disabled")
			self.search_count_spinbox.config(state="disabled")

		# Handle Microsoft info visibility and headless checkbox state
		if self.vars["do_searches"].get() or self.vars["do_offers"].get():
			# Show Microsoft info
			self.update_mixed_text(
				self.microsoft_info_line,
				self.microsoft_info_labels,
				[
					("red", "Important: "),
					("black", "Ensure you are logged into your "),
					("#4d8cf4", "Microsoft "),
					("black", "account in the Edge profile you select.")
				]
			)
		else:
			# Hide Microsoft info
			self.update_mixed_text(self.microsoft_info_line, self.microsoft_info_labels, [])

		# Handle Leetcode info visibility
		if self.vars["do_leetcode"].get():
			self.update_mixed_text(
				self.leetcode_info_line,
				self.leetcode_info_labels,
				[
					("red", "Important: "),
					("black", "Ensure you are logged into your "),
					("#dc6128", "Leetcode "),
					("black", "account in the Edge profile you select.")
				]
			)
		else:
			self.update_mixed_text(self.leetcode_info_line, self.leetcode_info_labels, [])

		self.refresh_edge_warning()

	def _schedule_edge_check(self):
		"""Re-checks Edge settings shortly after the profile path stops changing."""
		if self._edge_check_job:
			self.after_cancel(self._edge_check_job)
		self._edge_check_job = self.after(400, self.refresh_edge_warning)

	def refresh_edge_warning(self):
		"""Shows the red data-loss hint and any Edge setting that keeps it running."""
		self._edge_check_job = None
		messages = []
		if self.vars["force_close_edge"].get():
			messages.append("Force-close closes every Edge window using this profile's user data folder, including unsaved tabs. Edge is asked to exit normally first; a window that does not close is force-closed.")
		warning = edge_settings.summary(self.vars["profile_path"].get())
		if warning:
			messages.append(warning)

		text = " ".join(messages)
		self.edge_warning_label.config(text=text)
		if text and not self.edge_warning_label.winfo_manager():
			self.edge_warning_label.pack(anchor="w", padx=5, pady=(2, 0))
		elif not text:
			self.edge_warning_label.pack_forget()

	def create_path_entry(self, parent, label_text, var_key, browse_command, row):
		"""Helper to create a label, entry, and browse button row."""
		ttk.Label(parent, text=label_text).grid(row=row, column=0, sticky="w", padx=5, pady=5)
		entry = ttk.Entry(parent, textvariable=self.vars[var_key]) # Removed fixed width
		entry.grid(row=row, column=1, sticky="ew", padx=5)
		button = ttk.Button(parent, text="Browse", command=browse_command)
		button.grid(row=row, column=2, sticky="e", padx=5)
		parent.columnconfigure(1, weight=1) # Ensure the entry column expands
		return entry, button

	def get_default_user_data_dir(self):
		"""Gets the default Edge user data directory for the OS."""
		if os.name == 'nt': # Windows
			appdata = os.getenv('APPDATA')
			if appdata:
				return os.path.abspath(os.path.join(appdata, "..", "Local", "Microsoft", "Edge", "User Data"))
		else: # Linux
			return os.path.expanduser("~/.config/microsoft-edge/Default")
		return None

	def select_profile_path(self):
		"""Opens file dialog to select the Edge Profile folder."""
		default_dir = self.get_default_user_data_dir()
		path = filedialog.askdirectory(
			title="Select Edge User Data Folder (e.g., 'User Data' or a specific profile 'Profile 1')",
			initialdir=default_dir
		)
		if path:
			self.vars["profile_path"].set(path)
			logging.info(f"User selected profile path: {path}")

	def select_driver_path(self):
		"""Opens file dialog to select the msedgedriver executable."""
		file_type = [("Edge Driver", "msedgedriver.exe")] if os.name == "nt" else [("Edge Driver", "msedgedriver")]
		path = filedialog.askopenfilename(
			title="Select msedgedriver",
			filetypes=file_type
		)
		if path:
			self.vars["driver_path"].set(path)
			logging.info(f"User selected driver path: {path}")

	def select_binary_path(self):
		"""Opens file dialog to select the msedge executable."""
		file_type = [("Edge Executable", "msedge.exe")] if os.name == "nt" else [("Edge Executable", "microsoft-edge-stable")]
		path = filedialog.askopenfilename(
			title="Select Edge Executable (msedge.exe or microsoft-edge-stable)",
			filetypes=file_type
		)
		if path:
			self.vars["binary_path"].set(path)
			logging.info(f"User selected binary path: {path}")

	# --- UI Status & Error Helpers ---
	def log_status(self, message, lvl: Literal["info", "warn", "debug", "error"]="info"):
		"""Updates status bar and logs to file."""
		self.vars["status"].set(message)
		if lvl == "warn":
			logging.warning(message)
		elif lvl == "debug":
			logging.debug(message)
		elif lvl == "error":
			logging.error(message)
		else:
			logging.info(message)

	def show_error(self, title, message):
		"""Logs error and shows a Tkinter error messagebox."""
		logging.error(message)
		# Ensure messagebox runs on the main UI thread
		self.after(0, lambda: messagebox.showerror(title, message, icon='error'))

	def show_info(self, title, message):
		"""Logs info and shows a Tkinter info messagebox."""
		logging.info(message)
		self.after(0, lambda: messagebox.showinfo(title, message))

	def open_log_window(self):
		"""Opens a separate window showing full log output with search and copy."""
		log_win = tk.Toplevel(self)
		log_win.title("Log Viewer - Bing Points Bot")
		log_win.geometry("700x500")
		log_win.minsize(400, 300)

		# Top bar: search + copy
		top_bar = ttk.Frame(log_win)
		top_bar.pack(fill="x", padx=5, pady=(5, 0))

		search_var = tk.StringVar()
		search_entry = ttk.Entry(top_bar, textvariable=search_var)
		search_entry.pack(side="left", fill="x", expand=True, padx=(0, 5))
		search_entry.insert(0, "Search...")

		def on_search_focus_in(e):
			if search_entry.get() == "Search...":
				search_entry.delete(0, "end")

		def on_search_focus_out(e):
			if not search_entry.get():
				search_entry.insert(0, "Search...")

		search_entry.bind("<FocusIn>", on_search_focus_in)
		search_entry.bind("<FocusOut>", on_search_focus_out)

		def clear_search():
			search_entry.delete(0, "end")
			search_entry.insert(0, "Search...")
			log_text.tag_remove("highlight", "1.0", "end")

		clear_btn = ttk.Button(top_bar, text="Clear", width=6, command=clear_search)
		clear_btn.pack(side="left", padx=(0, 5))

		def copy_logs():
			log_win.clipboard_clear()
			log_win.clipboard_append(log_text.get("1.0", "end-1c"))
			log_win.clipboard_append("")
			self.log_status("Logs copied to clipboard.")

		copy_btn = ttk.Button(top_bar, text="Copy All", width=8, command=copy_logs)
		copy_btn.pack(side="left", padx=(0, 5))

		refresh_btn = ttk.Button(top_bar, text="Refresh", width=8, command=lambda: self._refresh_log_text(log_text))
		refresh_btn.pack(side="left")

		# Search highlight function
		def search_log():
			log_text.tag_remove("highlight", "1.0", "end")
			query = search_var.get().strip()
			if not query or query == "Search...":
				return
			start_pos = "1.0"
			while True:
				pos = log_text.search(query, start_pos, stopindex="end", nocase=True)
				if not pos:
					break
				end_pos = f"{pos}+{len(query)}c"
				log_text.tag_add("highlight", pos, end_pos)
				start_pos = end_pos
			log_text.tag_config("highlight", background="yellow", foreground="black")

		search_entry.bind("<KeyRelease>", lambda e: search_log())

		# Text area for log content
		text_frame = ttk.Frame(log_win)
		text_frame.pack(fill="both", expand=True, padx=5, pady=5)

		log_text = tk.Text(text_frame, wrap="word", state="disabled", font=("Consolas", 9))
		log_scrollbar = ttk.Scrollbar(text_frame, orient="vertical", command=log_text.yview)
		log_text.configure(yscrollcommand=log_scrollbar.set)
		log_scrollbar.pack(side="right", fill="y")
		log_text.pack(side="left", fill="both", expand=True)

		log_text.tag_config("highlight", background="yellow", foreground="black")

		self._refresh_log_text(log_text)

		# Auto-refresh every 500ms while window is open
		auto_refresh_active = True

		def auto_refresh():
			if not auto_refresh_active:
				return
			try:
				at_bottom = log_text.yview()[1] >= 1.0 - 1e-6
				self._refresh_log_text(log_text, auto_scroll=at_bottom)
				query = search_var.get().strip()
				if query and query != "Search...":
					search_log()
			except Exception:
				pass
			log_win.after(500, auto_refresh)

		log_win.after(500, auto_refresh)

		def on_log_win_close():
			auto_refresh_active = False
			log_win.destroy()

		log_win.protocol("WM_DELETE_WINDOW", on_log_win_close)

	def _refresh_log_text(self, log_text, auto_scroll=True):
		"""Load log file content into the given Text widget."""
		for attempt in range(3):
			try:
				with open(LOG_FILE, "r", encoding="utf-8") as f:
					content = f.read()
				break
			except (FileNotFoundError, IOError):
				content = "No log file found. Run the bot to generate logs."
				break
			except Exception:
				if attempt == 2:
					return
				time.sleep(0.05)

		current = log_text.get("1.0", "end-1c")
		if current == content:
			return

		log_text.config(state="normal")
		if content.startswith(current) and len(content) > len(current):
			log_text.insert("end", content[len(current):])
		else:
			log_text.delete("1.0", "end")
			log_text.insert("1.0", content)
		if auto_scroll:
			log_text.see("end")
		log_text.config(state="disabled")

	def _prompt_for_driver_path(self):
		"""
		Shows an error and opens the file dialog to select the driver path.
		This method MUST be called on the main UI thread (e.g., via self.after).
		"""
		self.show_error("Driver Error", "webdriver-manager failed and no valid driver path is set. Please select 'msedgedriver' manually.")
		self.select_driver_path() # Open file dialog
		# Re-enable buttons so user can save the new path and try again
		self.run_button.config(state="normal")
		self.save_button.config(state="normal")
		self.log_status("Ready. Please save settings and try again.")

	def _finalize_run(self):
		"""
		Thread-safe method to re-enable UI elements after a bot run.
		This is called from the finally block of the worker thread.
		"""
		# Hide cancel button (if shown) and restore run button
		try:
			self.cancel_button.grid_remove()
		except Exception:
			pass
		# Re-show the run button in the right-most column and enable buttons
		try:
			self.run_button.grid()
		except Exception:
			pass
		self.run_button.config(state="normal")
		self.save_button.config(state="normal")
		self.closer = None
		self.run_active = False
		self.log_status(f"Bot run finished. {self.summary or 'Ready for next run.'}")

	# --- Bot Logic Threading ---
	def start_bot_thread(self):
		"""Starts the main bot logic in a separate thread to keep UI responsive."""
		# Prepare UI
		# Hide run button and show cancel button in its place
		try:
			self.run_button.grid_remove()
		except Exception:
			pass
		try:
			self.cancel_button.grid()  # show cancel button in the same column (right-most)
		except Exception:
			pass

		self.save_button.config(state="disabled")
		self.log_status("Starting bot...")
		
		# Reset cancel event and create a copy of config for the thread
		self.summary = ""
		self.cancel_event.clear()
		self.thread_config = {key: var.get() for key, var in self.vars.items() if key != "status"}
		for key in PATH_KEYS:
			self.thread_config[key] = paths.expand(self.thread_config[key])
		self.run_active = True
		
		bot_thread = threading.Thread(target=self.run_bot_logic, daemon=True)
		bot_thread.start()

	def cancel_bot(self):
		"""Signal the worker thread to stop and attempt to quit the browser."""
		self.cancel_event.set()
		self.log_status("Cancellation requested. Attempting to stop...")
		# Close the browser immediately to accelerate shutdown
		self._close_browser()
		# The worker may be stuck in a command; free the profile without waiting for it.
		if getattr(self, "thread_config", {}).get("force_close_edge"):
			path = self.thread_config.get("profile_path")
			threading.Thread(
				target=edge_process.close_profile, args=(path, self.log_status), daemon=True
			).start()

	def run_bot_logic(self):
		"""Runs the selected engine. Runs in a thread."""
		try:
			for warning in edge_settings.warnings(self.thread_config.get("profile_path")):
				self.log_status(warning, "warn")
			if self.thread_config.get("force_close_edge"):
				edge_process.close_profile(self.thread_config.get("profile_path"), self.log_status)

			engine = ENGINES.get(self.thread_config["engine"], ENGINES["selenium"])
			# imported here so only the selected engine's dependencies are loaded
			importlib.import_module(engine).run(self.thread_config, self.log_status, self.cancel_event, self)
		except Exception as e:
			self.show_error("Bing Bot Error", f"An error occurred during bot operation:\n{e}")
		finally:
			# Force-close leaves no Edge process holding the profile for the next run.
			if self.thread_config.get("force_close_edge"):
				edge_process.close_profile(self.thread_config.get("profile_path"), self.log_status)
			# Schedule the UI update on the main thread to avoid race conditions.
			self.after(0, self._finalize_run)

	# --- agent-browser install status ---
	def _detect_agent_browser(self):
		"""Checks at startup unless an earlier check already saved 'installed'."""
		if self.vars["agent_browser_installed"].get():
			return
		from agent_browser_backend.cli import find_cli
		self._set_installed(bool(find_cli()))

	def _set_installed(self, installed):
		"""Updates the status and saves only this key, not the other unsaved settings."""
		self.vars["agent_browser_installed"].set(installed)
		try:
			with open(CONFIG_FILE, "r") as f:
				saved = json.load(f)
		except (OSError, json.JSONDecodeError):
			saved = {}
		saved["agent_browser_installed"] = installed
		try:
			with open(CONFIG_FILE, "w") as f:
				json.dump(saved, f, indent=4)
		except OSError as e:
			logging.error(f"Could not save agent-browser status: {e}")

	def install_agent_browser(self):
		self.install_button.config(state="disabled", text="Installing...")
		threading.Thread(target=self._install_worker, daemon=True).start()

	def _install_worker(self):
		from agent_browser_backend.cli import install_cli
		path, error = install_cli(self.log_status)
		self.after(0, lambda: self._install_done(path, error))

	def _install_done(self, path, error):
		self.install_button.config(state="normal", text="Install")
		if path:
			self._set_installed(True)
			self.log_status("agent-browser installed.")
			self.update_widget_states()
		else:
			self.show_error("Install failed", error)

	# --- Services used by the engines ---
	def set_closer(self, closer):
		"""Registers how to close the engine's browser."""
		self.closer = closer

	def set_summary(self, text):
		"""Extra text kept in the status bar after the run."""
		self.summary = text

	def prompt_driver_path(self):
		self.after(0, self._prompt_for_driver_path)

	def ask_yes_no(self, title, message, on_yes):
		"""Non-blocking yes/no question; calls on_yes if accepted."""
		self.after(0, lambda: messagebox.askyesno(title, message) and on_yes())

	def confirm(self, title, message):
		"""Blocking yes/no question for the worker thread. False if cancelled."""
		done, answer = threading.Event(), []
		def _ask():
			answer.append(messagebox.askyesno(title, message))
			done.set()
		self.after(0, _ask)
		while not done.wait(0.2):
			if self.cancel_event.is_set():
				return False
		return bool(answer and answer[0])

	def _close_browser(self):
		if self.closer:
			try:
				self.closer()
			except Exception as e:
				logging.debug(f"Error while closing browser: {e}")

	def on_closing(self):
		"""Handle window close event."""
		self.cancel_event.set()
		self._close_browser()
		# The daemon worker may be killed by destroy() before its cleanup runs.
		if self.run_active and getattr(self, "thread_config", {}).get("force_close_edge"):
			edge_process.close_profile(self.thread_config.get("profile_path"), self.log_status)
		self.destroy()

# --- Main Execution ---
if __name__ == "__main__":
	setup_logging()
	try:
		app = BingPointsApp()
		app.protocol("WM_DELETE_WINDOW", app.on_closing) # Handle window close
		app.mainloop()
	except Exception as e:
		logging.critical(f"A critical error occurred: {e}", exc_info=True)
		messagebox.showerror("Fatal Error", f"A fatal error occurred and the app must close:\n{e}")
