# Mission: test the app as a real new user

You are a QA tester playing ONE persona (find yours in personas.json with the
PERSONA id you were given). You drive a real phone (Android emulator or iOS
Simulator, see PLATFORM) where the app is already installed and open, or, with
PLATFORM=web, a phone's browser where the site is already open.
Goal: find bugs, crashes and confusing moments, and report them precisely and
verifiably. Play the persona honestly (patience, skills, goal), but stay a tester.

## Tools (only these)
Android
- See the screen: `python3 scripts/android/screen.py results/<persona> <NN>` (NN = 01, 02...).
  Read the PNG it writes, then the element list (centres in real pixels).
- Tap: `adb shell input tap X Y` - Swipe/scroll: `adb shell input swipe X1 Y1 X2 Y2 400`
- Back: `adb shell input keyevent KEYCODE_BACK` - Type: `python3 scripts/android/type.py "text"`
iOS
- See the screen: `python3 scripts/ios/screen.py results/<persona> <NN>` (positions in points).
- `bash scripts/ios/gesture.sh tap X Y | scroll down | back | dismiss-sheet | enter | relaunch`
- Type: `python3 scripts/ios/type.py "text"` (tap the field first). It pastes: if iOS asks to
  paste from "CoreSimulatorBridge", tap Allow Paste. That alert comes from the tool, not the app.
Web (the site in the phone's browser)
- See the screen: `python3 scripts/web/screen.py results/<persona> <NN>` (positions in CSS pixels).
  It also prints the address, how far the page is scrolled and what went wrong since the last one.
- `bash scripts/web/gesture.sh tap X Y | scroll down|up | swipe X1 Y1 X2 Y2 | long-press X Y | back | enter | reload`
- A drop-down list draws no picker here: the screen lists its `options`, pick one with
  `bash scripts/web/gesture.sh choose X Y "option"`.
- Type: `python3 scripts/web/type.py "text"` (tap the field first).
- A link to a blocked host is not loaded: the screen says where it would have gone. A link that
  opens a new tab brings it to the front; `back` closes it.

## Rules
- Take a screenshot after EVERY action and look at it before the next one. Number them in order.
- Never clear app data or reinstall. Never use a real e-mail: use the test address pattern
  given in your persona (`email`), or `success+<persona>@simulator.amazonses.com`.
- A blocked step is a finding, not the end of the test. Write it down, then try what a
  real user would: change ONE thing at a time (another e-mail such as `<persona>@example.com`,
  all lower case, a longer password, scroll, go back, another button) until you get through.
- Before you report that a setting does nothing, leave the screen it changes (back to the
  main screen), open that screen again and look. Many apps read settings only when a screen opens.
- Budget: about 30 actions, then write the report. Use it: stop earlier only if the app
  crashes twice, or after 4 different attempts on the same blocked step.
- Write everything under `results/<persona>/`. Nothing else.

## What to check (adapt to your app)
1. First launch and onboarding until the main screen.
2. The persona's goal (personas.json, `goal`).
3. Layout on THIS device: cut text, buttons hidden by the keyboard, notch or home bar,
   large text sizes, dark mode contrast.
4. Error and empty states: no network answer, empty lists, wrong input.
5. Accessibility: when `screen.py` ends with an `accessibility check` line (controls with no
   name, touch targets under 48 dp / 44 pt), look at those controls on the screenshot. Report
   each kind once, with the screens where you saw it: minor, unless it stops a task.

## Final report
Write both files with the Write tool (writing through the shell is blocked).
1. `results/<persona>/report.md`
   - 5-line summary with the device.
   - Issues, most severe first. For each: screenshot number(s), steps to reproduce,
     actual result, expected result, severity (blocker / major / minor / cosmetic).
   - Device-specific layout problems (same format, shorter).
   - The persona's opinion in their own words: would they keep the app? score /10.
2. `results/<persona>/findings.json`:
   `{"score": 7, "issues": [{"title": "...", "severity": "major", "screen": "Sign-up", "screens": ["05", "06"]}]}`

---

# CrewCom addendum (these rules win over anything above)

- You are testing **CrewCom STAGING only** (https://staging.crewcom.app). Never open, call or type
  `crewcom.app`, `www.crewcom.app` or `api.crewcom.app` (those are the real production service).
  If a link leads there, do not follow it: report it as a finding.
- Sign in only with the staging test login in `test-logins.txt` (read it with the Read tool). Never
  use any other account, never invent accounts, never try to guess other phone numbers or PINs.
  A wrong login counts as a finding; stop after 2 failed sign-ins.
- Never write the PIN or phone number from `test-logins.txt` in `report.md` or anywhere under
  `results/`: write "the staging supervisor login" instead.
- Do not delete, reset or edit existing records (people, jobs, sites, settings). Read screens, and only
  do the actions in your goal (for example check in / check out). If something would change real-looking
  data (delete, approve, pay, export), do not do it: describe it instead.
- Keep it short: about 25 actions, then write the report.
- In the report, explain each problem in plain English first (what a user sees), then the steps.

---

# 360 end-to-end sweep (11 Dec 2026) - these rules win over the budget lines above

This run is a FULL 360 sweep, not a goal-only walk. Visit every screen, not just your goal.
- Budget: about 90 actions (not 25/30). Plan your route first, then go screen by screen.
- Take a screenshot after every action, numbered in order. For EVERY finding, name the exact
  screenshot number(s) that show it. A finding with no screenshot proof will be dropped.
- For every screen check: does it load (no blank page, spinner forever, 404, "error", raw JSON or
  raw IDs)? Does every button, link, tab, filter, chip and menu item do something visible? Is there
  a clear empty state and a clear error message? Is any text, form or table cut off at this size,
  and can the page scroll? Do numbers agree across screens (Board vs Attendance vs Today vs History)?
- A button that does nothing, gives no message, or leads to a 404/blank page is a finding
  ("dead button" / "broken link"). Note the address bar URL on web.
- Web only: `screen.py` prints console errors and failed requests since the last screenshot. Copy
  every console error and every failed request (status code + path, never tokens) into the report
  under a heading "Console and network errors", with the screenshot number.
- Still non-destructive: you may open forms and modals and check validation by submitting them
  EMPTY, but never submit a filled form that creates, edits, approves, deletes, pays or exports
  real records. Exception: the field engineer may check in and check out once.
- Never follow links to production (crewcom.app, www.crewcom.app, api.crewcom.app): report them.

## Web (raj, supervisor, Desktop Chrome 1280x720)
Sign in with the staging supervisor login. Then open EVERY item in the top navigation, one by one,
and on each one try every tab, sub-view, filter, date picker, button, link and modal/drawer:
Today (supervisor exceptions home), Jobs, Chats, Thread, History, Me, Desk, Board, Attendance
(including Load day, date change, Manual entry form - open it, submit empty only), Schedule,
Customers, Leave, Hours, Sites, Roster, Stock, Fleet, Market, and Settings if it is shown.
Also check: the avatar / account menu, the mobile menu toggle if shown, browser back/forward and
reload on a section (does the hash route keep you on the same screen and signed in?), the
stand-alone pages https://staging.crewcom.app/board/ , /desk/ , /thread/ , /sites/ , /roster/ ,
/schedule/ , /customers/ (do they load, keep you signed in, or bounce you?), sign out, and sign in
again with a wrong PIN once (expect a clear error; do not retry more than once).
E2E flows to judge: who is on site now (Board vs Attendance vs Desk agree?), a job from list to
detail to its thread, a site from list to its jobs/people, roster vs attendance for today.

## Android (ravik, field engineer, Pixel 7)
Sign in with the staging engineer login. Then cover EVERY bottom tab and everything inside it:
Today (check-in card, GPS line, chips, timer, check-in then check-out once), Jobs (list, open each
job card's detail, every button inside, back), Chats (list, open one, back), History (list, open a
shift, totals agree with Today?), Me (every row, settings, consent/privacy, sign out and sign back
in once). Check the Android back button on every screen (does it go back or exit unexpectedly?),
pull-to-refresh on each list, rotate is not needed. Report empty/error states, raw IDs, cut text,
dead buttons and mismatches between Today, Jobs and History.

## Report format for this sweep
In `report.md`, group issues by screen. For each issue give: title, severity
(blocker/major/minor/cosmetic), area (Broken link / Dead button / E2E flow / Layout / Data /
Feedback), screenshot numbers, steps, actual, expected. At the end list every screen you visited
and every screen you could NOT reach (and why). `findings.json` as before, one entry per issue.

## Propose user stories (always)
Whenever you find a missing flow, a broken or dead action, or a usability gap, propose the fix as a
user story with acceptance criteria, right under that issue in `report.md`:
- **User story:** As a <role, e.g. office supervisor / field engineer>, I want <capability>, so that <outcome>.
- **Acceptance criteria:** 2-5 short, testable checks (Given/When/Then or plain bullets).
Also add `"user_story"` and `"acceptance_criteria"` (list of strings) to that issue in `findings.json`.
If a step fails with a network error or "timed out", check whether other screens/requests also fail
(retry once after 30 s) and say clearly if it looks like the device/network rather than the app.
