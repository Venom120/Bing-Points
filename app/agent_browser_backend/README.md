# agent-browser engine

An alternative engine built on the [agent-browser](https://github.com/vercel-labs/agent-browser) CLI. It uses CSS ids and in-page API calls instead of XPath. Back to the [main README](../../README.md).

## Requirements

* [Node.js](https://nodejs.org/) and Microsoft Edge.
* The CLI: `npm i -g agent-browser`. The app checks at startup, shows an **Install** button when it is missing, and offers to install it on first run.
* No `msedgedriver` and no extra browser download.
* The same Edge profile as the Selenium engine (**Profile Path**), already signed in.

## Before you run

* **Close Edge first:** every Edge window using the selected profile must be closed, or the run stops with a profile error. Tick **Force-close Edge** in the Browser box to close those processes automatically (it also closes unsaved tabs). The selected folder may be the user data root or a profile folder; a profile folder is passed on as `--user-data-dir=<parent> --profile-directory=<name>`, so the bot uses your real profile instead of creating a nested one.
* **Background Edge:** if Startup boost or background apps are on, Edge can keep holding the profile after its window closes. The app shows a red warning; turn both off in `edge://settings/system`.
* **Sign in beforehand** with your normal Edge. Google refuses sign-in inside an automated browser. If a sign-in or human check appears, solve it yourself in the bot's window and press **Yes**; the bot never solves it.
* **Search points are capped.** Bing gives 3 points per search up to 60 per day in India. The bot reads today's counter from the flyout, logs it, and stops searching once the cap is reached.

## Files

| File | Role |
|------|------|
| `__init__.py` | `run(config, log, cancel_event, ui)`: checks the CLI, Edge and profile, then runs Bing and LeetCode |
| `cli.py` | Thin wrapper around the CLI: no shell strings, timeouts, install helper, close on cancel |
| `bing.py` | Points, trending searches and offers, done with small JS snippets |
| `leetcode.py` | LeetCode through GraphQL and the submit/check endpoints, called from inside the signed-in page |

## Run flow

```mermaid
flowchart TD
  A[run] --> B{CLI, Edge, profile OK?}
  B -->|no| X[Show error, stop]
  B -->|yes| C{Searches or offers?}
  C -->|yes| D[Start Edge on profile]
  D --> E{Points readable?}
  E -->|no| F[Open sign-in, user signs in, press Yes]
  F --> D2[Restart, read points]
  E -->|yes| G[Searches until the daily cap, then offers]
  D2 --> G
  G --> H[Read points after]
  H --> I{LeetCode on?}
  C -->|no| I
  I -->|yes| J[leetcode.run]
  I -->|no| Z[Close browser]
  J --> Z
```

## LeetCode flow

Submitting needs no visible window, because the endpoints are called from inside the page. So this engine follows the **Run Headless** setting and only opens a window when you must pass a check or sign in.

```mermaid
flowchart TD
  A[Open LeetCode] --> B{API answers?}
  B -->|no, human check| C[Show window, user solves, press Yes]
  C --> B
  B -->|yes| D{Signed in?}
  D -->|no| E[Show sign-in, user signs in, press Yes]
  E --> D
  D -->|yes| F{Daily already solved?}
  F -->|yes| S[Skip]
  F -->|no| G[Fetch next Python3 solution]
  G --> H[POST submit]
  H --> I[Poll check until verdict]
  I -->|Accepted| OK[Done]
  I -->|Wrong Answer, under 3 tries| G
  I -->|no verdict or 3 tries used| FAIL[Report, check manually]
  S --> T[Show streak]
  OK --> T
  FAIL --> T
```

* Readiness is decided by the API answering, not by the page title, because Cloudflare shows "Just a moment" even when the API works.
* An unknown result is never retried, since submitting again could duplicate a pending submission.
* The CSRF token is read inside the page and never logged.
* Retries on Wrong Answer: at most 3 different solution posts.

## How the CLI is driven

```mermaid
flowchart LR
  P[Python engine] -->|"subprocess, --json, --session bing-points"| C[agent-browser CLI]
  C --> D[Daemon] --> E[Edge on your profile]
  P -->|eval --stdin| C
```

* The session is named `bing-points`, so other agent-browser sessions are never touched.
* On Windows the native `.exe` is used instead of the npm `.cmd` shim, so search terms never pass through `cmd.exe`.
* Output goes to a temp file rather than a pipe, because the daemon can inherit and hold pipes open. stderr is captured too and logged at debug level (profile switches and launch warnings only appear there).
* A slow page load is logged and tolerated; callers wait for what they need.

## Tests

```bash
python -m unittest tests.test_agent_browser tests.test_leetcode
```

The CLI is mocked, so no browser is needed.

## Known gaps

* Special offers were not found live, so their selectors are unverified.
* Headless Bing and Cloudflare behavior on other networks are untested.
