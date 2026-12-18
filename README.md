# Bing Points Bot - Automated Microsoft Rewards & Leetcode Solver (GUI Application)

A Tkinter-based GUI application that automates Microsoft Rewards point collection and Leetcode daily question solving in Microsoft Edge, with a choice of two browser engines: Selenium or [agent-browser](https://github.com/vercel-labs/agent-browser).

**Key Features:**
* **User-Friendly GUI:** Configure settings and run the bot through an intuitive Tkinter interface.
* **Automated Bing Searches:** Performs configurable trending searches from Google Trends to earn daily search points.
* **Special Offers Collection:** Automatically clicks through available Microsoft Rewards special offers.
* **Leetcode Daily Solver:** Fetches user-submitted Python3 solutions from Leetcode's public API and submits one to solve the daily question.
* **Two Engines:** Switch between Selenium (default) and agent-browser in the GUI.
* **Profile Management:** Uses your existing Microsoft Edge user profile to stay logged in.
* **Edge Cleanup:** An opt-in red **Force-close Edge** checkbox asks every process using the selected profile to close, force-closing only a process that does not exit, and a red warning is shown when Edge's own Startup boost or background apps can keep it running.
* **Headless Mode:** Run browser searches in the background without a visible window.
* **Smart Driver Management (Selenium):** Tries webdriver-manager first, then auto-downloads the matching Edge driver from Microsoft if versions mismatch.
* **Cross-Platform:** Works on both Linux and Windows.

---

## How It Works (High Level)

```mermaid
flowchart LR
  U[User] --> UI["main.py: Tk GUI + engine switch"]
  UI --> CFG[(config.json)]
  UI -->|engine = selenium| S[selenium_backend]
  UI -->|engine = agent_browser| A[agent_browser_backend]
  S --> L[common: LeetCode public API]
  A --> L
  S -->|WebDriver| E[Microsoft Edge, your profile]
  A -->|agent-browser CLI| E
  E --> B[Bing Rewards]
  E --> LC[LeetCode]
```

* `main.py` is the only entry point. It owns the GUI, `config.json` and the log; it imports the chosen engine only when you run.
* Every engine exposes `run(config, log, cancel_event, ui)`, so the GUI never depends on an engine's internals.
* Both engines use your existing Edge profile, so you stay signed in.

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
3. Double-click `app/bing_points.bat` — it installs dependencies and launches the GUI.

### agent-browser engine (optional)

Needs [Node.js](https://nodejs.org/) and Microsoft Edge. Install the CLI yourself, or accept the app's offer to do it on first run:

```bash
npm i -g agent-browser
```

No `msedgedriver` and no extra browser download are needed. See the [agent-browser README](app/agent_browser_backend/README.md) before the first run.

---

## Usage

### Linux
* **Application Menu:** Search for "Bing Points Bot".
* **Terminal:**
  ```bash
  /usr/share/bing_points/bing_points.sh
  ```

### Windows
* Double-click `app/bing_points.bat`.

### GUI Settings

1. **Edge Path Settings:**
   * **Profile Path:** Your Edge profile, either the user data folder or a profile folder.
     * Windows: `%LOCALAPPDATA%\Microsoft\Edge\User Data` or `%LOCALAPPDATA%\Microsoft\Edge\User Data\Profile 2`
     * Linux: `~/.config/microsoft-edge/` or `~/.config/microsoft-edge/Default`
     * Must be logged into your Microsoft account (and Leetcode, for the Leetcode Bot) in this profile. Both engines use it. A profile folder is launched as `--user-data-dir=<parent> --profile-directory=<name>`, so the bot uses that exact profile instead of creating a nested one. The agent-browser engine launches Edge normally on the selected profile and uses Edge's approval-mode remote debugging, so Edge's app-bound cookie encryption keeps working and your existing Bing and LeetCode sessions stay signed in; it restores Edge's debugging setting and closes Edge when the run ends. Close every Edge window using it first, or tick **Force-close Edge** in the Browser box, and do not open Edge with that profile while a run is active.
   * **Driver Path:** Selenium only. Path to `msedgedriver`. Auto-downloaded if not set or version mismatches.
   * **Binary Path:** Path to `msedge.exe` if not in a standard location.
   * Paths may use `%USERPROFILE%` / `%LOCALAPPDATA%` (Windows), `$HOME` or `~` (Linux). **Save Settings** writes your home folder back as `%USERPROFILE%` / `$HOME`, so `config.json` stays shareable and does not contain your username.

2. **Bot Settings:**
   * **Browser Engine:** a switch in the Browser box, Selenium on the left, agent-browser on the right. Stored as `engine` in `config.json` when you save. The switch turns red and an **Install** button appears if agent-browser is not installed. The app checks at startup and saves the result as `agent_browser_installed`; once it is `true` the check is skipped.
   * **Force-close Edge:** a red checkbox in the Browser box. Before and after a run it closes every Edge process using the selected profile's user data folder. It asks Edge to exit normally first so cookies, history and saved logins are flushed to disk, and only force-closes a process that does not exit within a few seconds. Use it when no Edge window is visible but a run still fails with a profile lock error. It closes every Edge window on that folder, including unsaved tabs, so it is opt-in.
   * **Edge background settings:** the app reads Edge's `Local State` and shows a red warning when **Startup boost** or **Continue running background extensions and apps** (background apps) can keep Edge alive after its window closes. Turn them off in `edge://settings/system`. Windows Fast Startup is checked too (Control Panel > Power Options).
   * **Run Headless:** Run browser in background (Selenium's Leetcode Bot always uses a visible window; agent-browser follows this setting using an off-screen window, because Edge's remote-debugging approval prompt needs a browser window to exist, and opens a visible window when you must sign in or pass a check).
   * **Perform Searches:** Earn points via trending searches. Capped at 20 searches (Bing gives 3 points per search and 60 per day in India). The bot reads today's search points first and stops when the daily cap is reached, so it never wastes searches.
   * **Page Wait (sec):** How long to stay on each search results page. The first 2 result pages are also scrolled down a little, since Bing only credits searches that look like real reader activity. Default: 5 seconds.
   * **Collect Offers:** Click through special rewards offers.
   * **Leetcode Bot:** Solve the daily Leetcode question automatically.

3. **Controls:**
   * **Save Settings:** Persists configuration to `config.json`.
   * **Run Bot:** Starts automation; status bar shows progress.
   * **Cancel:** Stop a running bot session.
   * **Log Viewer (>>):** View, search, and copy full log output.

---

## Engines

| Engine | Best for | Details |
|--------|----------|---------|
| Selenium (default) | Established path, drives the real LeetCode page | [selenium_backend/README.md](app/selenium_backend/README.md) |
| agent-browser | No driver to manage, API-based LeetCode, streak and skip-if-solved | [agent_browser_backend/README.md](app/agent_browser_backend/README.md) |

Each engine README has its own logic diagrams, requirements and known limits.

---

## Project Layout

| Path | Contents |
|------|----------|
| `app/main.py` | Single entry point and GUI |
| `app/common/` | Leetcode public API and Edge helpers (profile mapping, background settings, process closing, approval-mode remote debugging), shared by both engines |
| `app/selenium_backend/` | Selenium engine and driver management |
| `app/agent_browser_backend/` | agent-browser engine |
| `app/` (other files) | `req.txt`, `config.json` and the launch scripts (`bing_points.bat`, `.sh`, `.desktop`) |
| `tests/` | Unit tests |

To add an engine, create a folder with such a `run` and register it in `ENGINES` in `app/main.py`.

Tests:

```bash
python -m unittest tests.test_leetcode tests.test_engine tests.test_agent_browser tests.test_driver_update tests.test_edge_close tests.test_edge_devtools tests.test_paths
```

---

## Status & Roadmap

Selenium is the default engine. agent-browser is newer and covers the same tasks plus extras (streak display, skip if already solved, retry on Wrong Answer).

Help wanted, especially testing on your own setup:

* Run agent-browser headless against Bing searches and special offers (offers were not found live to verify the selectors).
* Check Cloudflare behavior in headless mode on your network.
* Compare both engines on your machine, to decide whether agent-browser should become the default.
* Verify the Selenium engine's LeetCode page selectors; they may be outdated.

---

## Contributing

Contributions are welcome! If you'd like to help improve the bot, please feel free to:

  * [Open an issue](https://github.com/Venom120/Bing-Points/issues) to report a bug or suggest a new feature.
  * Fork the repository and submit a pull request with your changes.

When contributing, please try to:

  * Write clear and descriptive commit messages.
  * Ensure your code works on both Linux and Windows.
  * Address any potential breakages (e.g., if you are updating selectors, explain why the new ones are more robust).

---

## License

Released under the [MIT License](LICENSE).
