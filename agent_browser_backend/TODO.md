# TODO (mirrors PLAN.md)

## 1. Research
- [x] Sign-in: dedicated profile dropped (Google refused it); Edge `profile_path` works and is signed in
- [ ] Check Cloudflare behavior, headed and headless (headed: passed; headless: not checked)
- [ ] Verify streak query and Rewards page selectors (streak, points: verified; offers: none found to verify)
- [x] Verify submit and check endpoints (one approved submit: Accepted, streak 552 -> 553)
- [x] Checkpoint: review findings with user

## 2. Split
- [x] `common/leetcode_api.py`
- [x] `selenium_backend/` with `run(config, log, cancel_event, ui)`
- [x] Update tests, Makefile, PKGBUILD
- [ ] Checkpoint: tests pass (done), manual Selenium run, `.bat` launches

## 3. Engine switch
- [x] Tests for config default, persistence, unknown value, widget state
- [x] `engine` key and UI switch

## 4. agent-browser: setup and Bing
- [x] Tests with mocked CLI
- [x] CLI wrapper (no shell strings, timeouts, close on cancel)
- [x] Install offer and sign-in prompt
- [x] Points, searches, offers
- [ ] Checkpoint: manual Bing run (points, trends, search box checked; searches and offers not run)

## 5. agent-browser: LeetCode
- [x] Tests for every case in PLAN.md phase 5
- [x] Daily question, skip if solved
- [x] Submit, check, retry (max 3), streak
- [ ] Checkpoint: manual LeetCode run from the app (engine functions verified live)

## 6. Packaging and docs
- [x] Makefile, PKGBUILD (launch scripts need no change)
- [x] README
- [ ] Parity check, then decide the default engine
