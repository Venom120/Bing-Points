# Selenium engine

The default engine. It drives Microsoft Edge with Selenium and `msedgedriver`. Back to the [main README](../../README.md).

## Requirements

* Microsoft Edge, signed in to Microsoft (and LeetCode, for the LeetCode bot) in the profile set as **Profile Path**. The path may be the user data folder or a profile folder; a profile folder is launched as `--user-data-dir=<parent> --profile-directory=<name>`. Close every Edge window using it before running, or tick **Force-close Edge** in the Browser box (Edge is asked to exit normally first; only a window that does not close is force-closed). If Edge's Startup boost or background apps are on, the app shows a red warning; turn them off in `edge://settings/system`.
* `msedgedriver`, matching your Edge version. It is downloaded automatically when missing or mismatched (see below).
* Python packages from `req.txt` (`selenium`, `webdriver-manager`, `pyperclip`, ...).

## Files

| File | Role |
|------|------|
| `bot.py` | `run(config, log, cancel_event, ui)` and the `SeleniumBot` class: Bing points, searches, offers, LeetCode |
| `driver.py` | Edge version detection and `msedgedriver` download helpers |

## Run flow

```mermaid
flowchart TD
  A[run] --> B[setup_driver]
  B -->|fails| X[Stop]
  B --> C{Searches or offers?}
  C -->|yes| D[Read points before]
  D --> E[Trending searches]
  E --> F[Special offers]
  F --> G[Read points after]
  G --> H{LeetCode on?}
  C -->|no| H
  H -->|yes| I[run_leetcode_bot]
  H -->|no| Z[Done]
  I --> Z
```

Cancel is checked between steps; the browser is closed through the UI's closer. Each search result page is left open for the **Page Wait (sec)** setting, and the first 2 result pages are scrolled down a little so Bing counts them as reader activity.

## LeetCode flow

This engine uses the real LeetCode page: it types into the editor and clicks Submit.

```mermaid
flowchart TD
  A[Get daily question URL from public API] --> B[Open page, tolerate slow load]
  B --> C{Signed in?}
  C -->|no| X[Ask user to sign in, stop]
  C -->|yes| D[Select Python3 in editor]
  D --> E[Fetch a Python3 solution from public API]
  E -->|none| X2[Tell user, stop]
  E --> F[Paste into editor]
  F --> G[Click Submit]
  G --> H[Wait for result]
  H --> I[Offer to close browser]
```

* A slow page load is not fatal: the page load is stopped and the bot waits for the editor instead.
* The LeetCode page selectors (language dropdown, submit button, result panel) are XPath based and can break when LeetCode changes its layout. The agent-browser engine does not depend on them.
* This engine needs a visible window for LeetCode, even with **Run Headless** ticked.

## Driver management

```mermaid
flowchart TD
  A[Need msedgedriver] --> B[webdriver-manager]
  B -->|ok| Z[Use it]
  B -->|fails| C[Read installed Edge version]
  C --> D[Download matching driver from Microsoft]
  D --> E[Extract to temp dir, move to driver_path]
  E --> Z
  D -->|fails| F[Ask user to pick a driver file]
```

## Tests

```bash
python -m unittest tests.test_leetcode tests.test_driver_update
```
