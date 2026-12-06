# Bing Points Bot - Automated Microsoft Rewards & Leetcode Solver (GUI Application)

A Tkinter-based GUI application that automates Microsoft Rewards point collection and Leetcode daily question solving in Microsoft Edge, with a choice of two browser engines: Selenium or [agent-browser](https://github.com/vercel-labs/agent-browser).

**Key Features:**
* **User-Friendly GUI:** Configure settings and run the bot through an intuitive Tkinter interface.
* **Automated Bing Searches:** Performs configurable trending searches from Google Trends to earn daily search points.
* **Special Offers Collection:** Automatically clicks through available Microsoft Rewards special offers.
* **Leetcode Daily Solver:** Fetches user-submitted Python3 solutions from Leetcode's public API and submits one to solve the daily question.
* **Two Engines:** Switch between Selenium (default) and agent-browser in the GUI.
* **Profile Management:** Uses your existing Microsoft Edge user profile to stay logged in.
* **Headless Mode:** Run browser searches in the background without a visible window.
* **Smart Driver Management (Selenium):** Tries webdriver-manager first, then auto-downloads the matching Edge driver from Microsoft if versions mismatch.
* **Cross-Platform:** Works on both Linux and Windows.

---

## Disclaimer & Limitations

* **Disclaimer:** This application automates actions likely against the Microsoft Terms of Service. Using this bot may lead to suspension of your Microsoft Rewards account. **Use at your own risk.** The creators are not responsible for lost points or banned accounts.
* **Limitations:** The bot relies on Bing/Leetcode pages and undocumented Leetcode endpoints. Changes by Microsoft or Leetcode can break it. If this happens, please [open an issue](https://github.com/Venom120/Bing-Points/issues).

---

## Installation

### Arch Linux (AUR)

```bash
yay -S bing_points-git
```

This installs the package from AUR, resolves dependencies (`python-selenium`, `python-webdriver-manager`), and creates a desktop entry.

### Manual Linux Installation

**Prerequisites:** `git`, `make`, `python3`, `python3-venv`

```bash
git clone https://github.com/Venom120/Bing-Points.git
cd Bing-Points
sudo make install
```

This copies files to `/usr/share/bing_points/`, creates a venv, installs dependencies, and sets up a desktop entry.

### Windows

1. Install Python 3 from [python.org](https://www.python.org/downloads/) (check "Add Python to PATH").
2. Clone or download the repository.
3. Double-click `bing_points.bat` — it installs dependencies and launches the GUI.

### agent-browser engine (optional)

Needs [Node.js](https://nodejs.org/) and Microsoft Edge. Install the CLI yourself, or accept the app's offer to do it on first run:

```bash
npm i -g agent-browser
```

No `msedgedriver` and no extra browser download are needed.

---

## Usage

### Linux
* **Application Menu:** Search for "Bing Points Bot".
* **Terminal:**
  ```bash
  /usr/share/bing_points/bing_points.sh
  ```

### Windows
* Double-click `bing_points.bat`.

### GUI Settings

1. **Edge Path Settings:**
   * **Profile Path:** Your Edge user data directory.
     * Windows: `%LOCALAPPDATA%\Microsoft\Edge\User Data`
     * Linux: `~/.config/microsoft-edge/`
     * Must be logged into your Microsoft account (and Leetcode, for the Leetcode Bot) in this profile. Both engines use it.
   * **Driver Path:** Selenium only. Path to `msedgedriver`. Auto-downloaded if not set or version mismatches.
   * **Binary Path:** Path to `msedge.exe` if not in a standard location.

2. **Bot Settings:**
   * **Browser Engine:** a switch in the Browser box, Selenium on the left, agent-browser on the right. Stored as `engine` in `config.json` when you save. The switch turns red and an **Install** button appears if agent-browser is not installed. The app checks at startup and saves the result as `agent_browser_installed`; once it is `true` the check is skipped.
   * **Run Headless:** Run browser in background (Selenium's Leetcode Bot always uses a visible window; agent-browser follows this setting and only opens a window when you must sign in or pass a check).
   * **Perform Searches:** Earn points via trending searches.
   * **Collect Offers:** Click through special rewards offers.
   * **Leetcode Bot:** Solve the daily Leetcode question automatically.

3. **Controls:**
   * **Save Settings:** Persists configuration to `config.json`.
   * **Run Bot:** Starts automation; status bar shows progress.
   * **Cancel:** Stop a running bot session.
   * **Log Viewer (>>):** View, search, and copy full log output.

---

## The agent-browser Engine

* **Close Edge first:** every Edge window using the selected profile must be closed, or the run stops with a profile error.
* **Signing in:** sign in with your normal Edge before running. Google refuses sign-in inside an automated browser. If a sign-in or human check appears, solve it yourself in the bot's window and press **Yes**; the bot never solves it.
* **Leetcode:** an already solved day is skipped. Otherwise up to 3 solutions are submitted until one is accepted, and your streak is shown in the status bar.

---

## Project Layout

| Path | Contents |
|------|----------|
| `main.py` | Single entry point and GUI |
| `common/` | Leetcode public API, shared by both engines |
| `selenium_backend/` | Selenium engine and driver management |
| `agent_browser_backend/` | agent-browser engine, with its `PLAN.md` and `TODO.md` |

Each engine exposes `run(config, log, cancel_event, ui)` and is imported only when selected.

Tests:

```bash
python -m unittest test_leetcode test_engine test_agent_browser
```

---

## How Driver Management Works (Selenium)

1. **webdriver-manager** is tried first (cached or freshly downloaded).
2. If that fails, the bot auto-downloads the correct `msedgedriver` version matching your installed Edge browser from `msedgedriver.microsoft.com`.
3. The downloaded driver is extracted to a temp directory and moved to your configured `driver_path`.
4. If no valid driver path is configured, you'll be prompted to select one manually.

---

## Contributing

Contributions are welcome\! If you'd like to help improve the bot, please feel free to:

  * [Open an issue](https://github.com/Venom120/Bing-Points/issues) to report a bug or suggest a new feature.
  * Fork the repository and submit a pull request with your changes.

When contributing, please try to:

  * Write clear and descriptive commit messages.
  * Ensure your code works on both Linux and Windows.
  * Address any potential breakages (e.g., if you are updating selectors, explain why the new ones are more robust).
