# Plan: two browser engines, one app

Status: **implemented; open checks are listed in TODO.md.**

## Target layout

```
main.py                  single entry point + Tk frontend (unchanged look, one new switch)
common/leetcode_api.py   public LeetCode GraphQL calls, used by both engines
selenium_backend/        today's Selenium + driver code, moved
agent_browser_backend/   new engine (this folder)
config.json              new key: "engine": "selenium" | "agent_browser"
```

```mermaid
flowchart LR
  UI[main.py: Tk UI + engine switch] -->|engine=selenium| S[selenium_backend]
  UI -->|engine=agent_browser| A[agent_browser_backend]
  S --> L[common/leetcode_api]
  A --> L
  A -->|subprocess --json| CLI[agent-browser CLI] --> E[Edge, configured profile]
```

## Settled answers

| Question | Answer |
|---|---|
| Direction | LeetCode public API + agent-browser |
| Engines | Both kept, in separate root folders; single entry point; same frontend plus a switch saved in `config.json` |
| Profile | Changed during research: the Edge profile from `profile_path` (Profile 2), because Google refused sign-in in a new automated profile |
| Submit (agent-browser) | LeetCode submit/check endpoints called from inside the signed-in page |
| Missing agent-browser | App asks, then runs `npm i -g agent-browser` |
| Extras | Show streak, skip if already solved, try next solution on Wrong Answer |

## Defaults chosen (veto any)

- Default engine stays `selenium` until agent-browser passes the parity check.
- Shared LeetCode code lives in `common/` so it is not written twice.
- Edge windows using that profile must be closed before an agent-browser run.
- Edge is passed with `--executable-path` from the existing Binary Path field; no Chrome download.
- Session name `bing-points`, so the bot never touches other agent-browser sessions.
- Extras are built in the agent-browser engine only.
- Wrong Answer retries: at most 3 different solution posts.
- If npm itself is missing, the app only shows instructions.
- No new Python dependencies.

## Evidence so far (2026-12-05, agent-browser 0.43.0)

| Checked | Result |
|---|---|
| Bing: `snapshot -i`, `fill "#sb_form_q"`, `press Enter` with the default browser | works |
| LeetCode in a fresh session using Edge | stopped at a Cloudflare human check |
| API: daily question, Python3 solution list and post content, no login | works |
| API: `userStatus.isSignedIn` without login | returns false |
| Dedicated Edge profile, submit/check endpoints, streak query, Rewards pages | **not tested** (need sign-in) |

Selectors: agent-browser takes CSS (`#id`, `[data-e2e-locator=...]`, `[aria-label*=...]`) and snapshot refs (`@e3`), so XPath is not needed. Refs change between page loads: never store them.

Alternatives seen in a web search (webctl, browser-hybrid, wavexis) are young projects and were not tested. agent-browser is already installed.

## Risks (each pauses its phase and returns to the user)

- Cloudflare check on LeetCode: the bot shows the window and waits for the user to solve it. It never solves or bypasses it. If it appears on every run, stop.
- Submit/check endpoints are undocumented and can change.
- Microsoft Rewards and LeetCode terms may forbid automation; account risk already noted in the README.
- Auto-submitting other users' solutions can affect the LeetCode account.

## Phases

DB: none in any phase.

### 1. Research (sign-in spike)
- Goal: prove the untested rows above with the dedicated profile, headed and headless.
- Blast radius: scratch scripts only.
- API: `/problems/{slug}/submit/`, `/submissions/detail/{id}/check/`, `streakCounter`, Rewards flyout.
- Optimization: none.
- Skills: debugging-and-error-recovery.
- Test: user signs in by hand; a real submit only after the user says yes.

### 2. Split without behavior change
- Goal: move Selenium code to `selenium_backend/`, API functions to `common/`; `main.py` keeps UI, config and threading.
- Blast radius: `main.py`, new folders, `test_leetcode.py`, `test_driver_update.py`, `Makefile`, `PKGBUILD`.
- API: each backend exposes `run(config, log, cancel_event, ui)`; `ui` covers the existing info/error/yes-no dialogs.
- Optimization: none.
- Skills: code-simplification, incremental-implementation.
- Test: existing tests pass; one manual Selenium run; `bing_points.bat` launches.

### 3. Engine switch (frontend + config)
- Goal: a "Browser engine" choice in Bot Settings, saved as `engine`.
- Blast radius: `main.py` (`DEFAULT_CONFIG`, vars, widgets).
- API: unknown or missing value falls back to `selenium`. Driver Path is disabled for agent-browser.
- Optimization: backend imported only when selected.
- Skills: test-driven-development.
- Test: old config without `engine`; save and reload; unknown value; widget state per engine.

### 4. agent-browser engine: setup and Bing
- Goal: CLI wrapper, install offer, first-run sign-in, points, searches, offers.
- Blast radius: this folder.
- API: `ab(*args)` runs the CLI with `--session bing-points --json`, with a timeout; JavaScript goes through `eval --stdin`. Resolve `agent-browser.cmd` with `shutil.which`; never build a shell string (search terms are untrusted).
- Optimization: reuse one browser; `close` in `finally` and on Cancel.
- Skills: security-and-hardening, test-driven-development.
- Test: mocked CLI for missing binary, user declines install, install fails, command timeout, cancel.

### 5. agent-browser engine: LeetCode and extras
- Goal: daily question, skip if solved, submit in page, check result, retry next solution, show streak.
- Blast radius: this folder, `common/leetcode_api.py`.
- API: `userStatus == "Finish"` skips; submit with the `csrftoken` cookie read inside the page (never logged or saved); poll check until done, with a limit.
- Optimization: no editor or solutions-tab loading.
- Skills: api-and-interface-design, test-driven-development.
- Test: solved, unsolved, signed out, Accepted, Wrong Answer then Accepted, 3 failures, rate limit, poll timeout.

### 6. Packaging and docs
- Goal: ship the new folders; README covers the switch, Node/npm and first sign-in.
- Blast radius: `Makefile`, `PKGBUILD`, `bing_points.bat`, `bing_points.sh`, `README.md`.
- API / Optimization: none.
- Skills: documentation-and-adrs.
- Test: `make install` file list; `.bat` start on Windows.

## Verification matrix

| Flow | Selenium | agent-browser |
|---|---|---|
| Points before/after | manual | mocked + manual |
| Searches, offers | manual | mocked + manual |
| LeetCode daily | manual | mocked + manual |
| Cancel mid-run | manual | mocked + manual |
| Switch persists | unit | unit |

## Pipeline steps skipped

`/egm-*` design (user-typed commands), `be-ambitious` (extras already chosen), `spec-driven-development` (need is clear).
