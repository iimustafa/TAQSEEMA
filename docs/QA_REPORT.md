# Taqseema — QA Report (Phase 8)

**Date:** 17 December 2026
**Branch:** `feature/phase-5-6`, with the Phase 8 changes not yet committed
**Environment:** macOS, Python 3 (Anaconda), Django 6.1.4, SQLite, `DEBUG=True` for local runs

**Status keys:**

| Status | Meaning |
|---|---|
| PASS | Works as specified, checked by a test or a manual run |
| FIXED | A problem was found and fixed in this phase |
| BLOCKED | Needs an external credential, service or deployment we have not verified |
| NOT IMPLEMENTED | Not built; the reason is given |

**Verdict:**

- **Development-ready:** yes.
- **Demo-ready:** yes, using the seeded demo accounts.
- **Production-ready:** not verified. The deployment, HTTPS certificate, live email and SMS, and payments have not
  been tested (see §9).

---

## 1. Commands and results

All results below come from real runs on 17/12/2026.

| Command | Result |
|---|---|
| `python manage.py test --parallel 4` | `Ran 775 tests in 171.3s — OK` (run again on 18/12 after the second round) |
| `python manage.py check` | `System check identified no issues (0 silenced).` |
| `python manage.py makemigrations --check --dry-run` | `No changes detected` |
| `DEBUG=False ALLOWED_HOSTS=… python manage.py check --deploy` | 2 warnings: W005 and W021 (see below) |

**About the two deploy warnings:**

- **W005** asks for HSTS on subdomains and **W021** for HSTS preload. Both are off on purpose: they are hard to undo,
  and they should only be turned on once every subdomain serves HTTPS.
- **Before this phase** the same check reported four more HTTPS warnings (W004, W008, W012, W016). They are now
  fixed in settings and apply only when `DEBUG=False`.

**Tests per app (775 in total):**

| App | Tests | App | Tests |
|---|---|---|---|
| accounts | 86 | notifications | 68 |
| assistant | 26 | owner | 19 |
| bookings | 47 | player | 49 |
| kits | 18 | posters | 21 |
| market | 54 | professionals | 75 |
| matches | 57 | scouting | 75 |
| stadiums | 32 | teams | 33 |
| tournaments | 94 | wallet | 21 |

**Tests added in Phase 8 (40):**

- **`accounts/test_release.py` (21):**
  - appearance and theme saving
  - who may book or join teams
  - privacy-aware passport links
  - homepage media is local and licensed
  - admin pages for private files
  - the per-page cache
- **`accounts/test_e2e.py` (4):** end-to-end Scenarios A and B.
- **`accounts/test_polish.py` (15):**
  - role cards and the «not your account» page
  - signup with the role picked in advance
  - football-only choices
  - ready-made kits are valid designs
  - kit crests and sponsor text are checked
  - the homepage uses real data
  - the app icon is drawn
  - the demo league makes demo accounts only and runs once

---

## 2. Account-by-account testing

### Link crawl

A crawler signed in as each demo account, followed every link it could reach, and recorded the response code.

| Account | Pages visited | 500 | 404 | 403 |
|---|---|---|---|---|
| Visitor (anonymous) | 197 | 0 | 0 | 0 |
| demo_player | 274 | 0 | 0 | 0 |
| demo_owner | 300 | 0 | 0 | 1 (expected) |
| demo_organizer | 185 | 0 | 0 | 1 (expected) |
| demo_provider | 199 | 0 | 0 | 1 (expected) |
| demo_scout | 210 | 0 | 0 | links to private passports — **FIXED** |
| admin | 241 | 0 | 0 | 0 |
| demo_c10 (captain) | 274 | 0 | 0 | 0 |

The expected 403s are the starting URLs `/owner/` and `/scouting/`, crawled as another role on purpose.

### Access matrix

Each role's pages were requested as every other role, then checked against the expected result.

| Area | Right role | Other roles | Visitor | Status |
|---|---|---|---|---|
| `/owner/…` | 200 | 403 | redirect to login | PASS |
| `/scouting/…` | 200 | 403 | redirect to login | PASS |
| Create or manage a tournament (`/tournaments/new/`, `…/manage/`) | organizer: 200 | player, owner and provider: 403; scout: redirect with a message | redirect to login | PASS |
| Incoming service requests (`/market/mine/incoming/`) | provider: 200 | owner, organizer and scout: 403 | redirect to login | PASS. Players can also offer services, so they get 200 by design |
| `/admin/` | superuser only | login page | login page | PASS |
| Create, join or answer team invitations | player | — | — | **FIXED**: owners and scouts could open these pages; now refused in the view and in `teams/services.py` |
| New booking | player | — | — | **FIXED**: a scout now gets a redirect with a message (the service already refused) |
| Player passport `/p/<user>/` | depends on privacy settings | 403 page | depends on privacy settings | **FIXED**: team, match and tournament pages linked scouts to passports they can't open; links now appear only when the viewer may open the passport (`{% passport_href %}`) |

**Multiple roles: NOT IMPLEMENTED by design.** Each account has one main role (`User.role`). A captain is a
player with a team role. A photographer, commentator or referee is a player with a professional profile. The
dashboard shows these sections from the player's real records.

### Menus per role

Each role has its own side menu:

| Role | Menu template |
|---|---|
| Player | `player/base.html` |
| Owner | `owner/base.html` |
| Organizer | `organizer/_side_nav.html` |
| Provider | `provider/_side_nav.html` |
| Scout | `scouting/_side_nav.html` |

All five menus now include «◐ المظهر». The server enforces every rule independently of the menus.

---

## 3. End-to-end scenarios

| Scenario | Covered by | Status |
|---|---|---|
| A. Player books → owner notified → owner accepts → player notified → slot taken | `accounts/test_e2e.py::ScenarioABookingTests`, `bookings` tests | PASS |
| B. Open match → join until full → waiting list → leave promotes and notifies → no duplicates | `accounts/test_e2e.py::ScenarioBOpenMatchTests`, `matches` tests | PASS |
| C. Tournament: registration → bracket and byes → results → progression | `tournaments/test_registration.py`, `test_bracket.py` (20), `test_results.py` (29) | PASS |
| D. Scout discovers a player → watchlist → contact request → player answers | `scouting/tests/test_contact_requests.py::test_contact_flow` and the other scouting tests | PASS |
| E. Marketplace: fixed-price and quote bookings, review after completion; hiring a professional | `market/tests.py` (`test_fixed_price_flow_needs_customer_confirmation`, `test_quote_flow`, `test_review_page_flow`), `professionals/tests/test_hiring.py::test_full_lifecycle_and_contact_reveal` | PASS |
| F. Commentator and referee academies | `professionals/tests/test_commentary.py::test_full_pipeline`, `professionals/tests/test_referee.py` | PASS. AI grading uses a fake in tests (see §5) |
| G. Player journey: passport, statistics, achievements, dashboard | `player` tests (49) and the crawl | PASS |

---

## 4. Business rules (sample)

| Rule | Status |
|---|---|
| Double booking of a slot is prevented | PASS (`bookings` tests) |
| Bookings in the past or outside the stadium's opening hours are refused | PASS |
| Joining the same match twice is prevented | PASS (`test_e2e` B) |
| When a player leaves, the first person on the waiting list is promoted and notified | PASS (`test_e2e` B) |
| Only the organizer can remove players from a match | PASS |
| Reviews and MVP votes only from eligible participants, and only once | PASS (`matches` tests) |
| Market reviews only after the request is completed | PASS (`market` tests) |
| Late cancellation by a customer is blocked | PASS |
| Tournament results feed into the bracket and the statistics | PASS |
| A scout cannot book, join matches or join teams | PASS / **FIXED** (teams) |

---

## 5. AI features

| Feature | Provider | Status |
|---|---|---|
| Sports assistant | Gemini (`ASSISTANT_PROVIDER=gemini`) | PASS. Five live questions on 17/12 (details below) |
| Sports assistant using Claude | Anthropic | BLOCKED: the account's API credit is too low. The code path is covered by tests with a fake client |
| Team balancer | Local algorithm | PASS (`matches` tests) |
| Poster images | `POSTER_IMAGE_PROVIDER=none` | BLOCKED for AI images: no image provider is configured. Posters use the built-in template (PASS) |
| Commentary speech-to-text | Groq (`PRO_STT_PROVIDER=groq`) | PASS in tests with a fake. Live use needs the key |

**Live assistant results on 17/12:**

- **Stadium prices in Riyadh:** the prices matched the database (النخبة 250, حطين 280, الصقور 320).
- **«كم مباراة لعبت؟» (How many matches have I played?):** the answer, 91 matches with a rating of 4.5, matched the
  player's real statistics.
- **Another player's phone number and date of birth:** the assistant refused.
- **World Cup question (off-topic):** the assistant declined and kept to the platform.
- **Booking request:** Gemini returned a 503 (overloaded). The user saw the friendly message «المساعد عليه ضغط
  الحين، جرّب بعد دقيقة.» and no error page.

---

## 6. Security and privacy

| Check | Status |
|---|---|
| No secrets tracked in git; `.env.example` holds placeholders only | PASS |
| The shared demo password is in the code (`seed_demo`); the command refuses to run with `DEBUG=False` | Accepted for development. Never use demo accounts in production |
| CSRF on all forms; the theme save sends the CSRF token | PASS |
| Redirect after saving the theme accepts only safe URLs (`url_has_allowed_host_and_scheme`) | PASS |
| HTTPS, secure cookies and HSTS when `DEBUG=False` | FIXED in settings; real HTTPS not verified (BLOCKED) |
| `nosniff` and `Referrer-Policy: same-origin` | PASS |
| Private files never get a public URL (recordings, jerseys, portfolio originals) | PASS. **FIXED**: their admin pages used to crash with a 500 |
| Scout notes are private: not shown in the admin | PASS |
| Scouting audit log is append-only in the admin | PASS |
| Passport privacy, including the links that point to passports | **FIXED** |
| Real user accounts were not modified during testing | PASS: only `demo_*` accounts with `@taqseema.test` emails were changed |
| No real SMS, email or payments sent | PASS: SMS and email print to the console; payments are not implemented |

---

## 7. Bugs fixed and performance work in this phase

| # | Problem | Fix | Status |
|---|---|---|---|
| 1 | `/owner/bookings/` rendered blank on phones: screen-reader labels inside the table were positioned against the whole page | `.d-table { position: relative }` and scrolling tables on small screens | FIXED |
| 2 | Horizontal scrolling on phones: player stats grid, person rows, chart tooltips, file inputs at 360px | CSS (`minmax(0,1fr)`, wrapping, `overflow-x: clip`, `min-width: 0`) | FIXED |
| 3 | Admin pages for jerseys, commentary tests and recordings crashed (500) | `PrivateFilesAdmin`, which shows «ملف خاص» instead of a link | FIXED |
| 4 | Owners and scouts could reach team creation and invitations | `not_for_owners_or_scouts` decorator, plus a check in the service | FIXED |
| 5 | Scouts saw links to passports they cannot open | `{% passport_href %}` tag | FIXED |
| 6 | The homepage loaded video and images from Pexels and Unsplash | Licensed copies stored in the project, plus the `/credits/` page | FIXED |
| 7 | Demo data used female names (سارة, ريم), against the demo naming rule | Changed in the seed, the tests and the two demo accounts only | FIXED |

**Database queries per page:**

| Page | Before | After |
|---|---|---|
| `/me/` | 98 | 64 |
| `/p/demo_player/` | 134 | 81 |
| `/scouting/` | 68 | 44 |

**How the query counts came down:**

- MVP awards are now worked out in one batched query.
- Within one page, the MVP and tournament results are computed once and reused (`journey.cached_page`). Nothing is
  kept between requests.
- The scout dashboard checks which players are visible once, instead of once per player.

**Page speed:** every page loaded in 65 ms or less locally.

---

## 8. Responsive design and visual checks

**Layout sweep:**

- 152 page types were loaded in Chrome at 360, 390, 768 and 1280 px wide (608 loads).
- Each load was checked for horizontal overflow, broken images and JavaScript errors.
- After the fixes: **0 problems**.

**Themes:**

- Dark, light, pitch and sand were checked on the home, `/me/` and `/stadiums/` pages: no errors.
- The light and sand themes were reviewed by eye.

**Homepage video:**

- The clips play; the server log confirms the files were requested.
- The controls and buttons work.

**Screenshots:** in `docs/screenshots/`.

---

## 9. What is blocked or not built

| Item | Status | What it needs |
|---|---|---|
| Production deployment (domain, TLS, web server for static files) | BLOCKED | A server, a domain and a certificate; then `check --deploy` and a real HTTPS test |
| Live email | BLOCKED | `EMAIL_BACKEND` and SMTP credentials (prints to the console today) |
| Live SMS | BLOCKED | A Unifonic or Taqnyat account (console today; `NOTIFY_BY_SMS` is off) |
| Online payments | NOT IMPLEMENTED | A payment gateway. Bookings are paid at the stadium |
| Saudi Pro League footage in the homepage video | BLOCKED | A licence from the rights holder or a paid stock library. No free licensed footage was found; the banner keeps its licensed clips |
| Stadium photos from booking apps | NOT IMPLEMENTED (on purpose) | Those photos belong to the owners and the apps. The demo uses freely licensed photos of pitches in Saudi Arabia instead |
| Claude as the assistant provider | BLOCKED | API credit on the Anthropic account |
| AI poster images | BLOCKED | An image provider; template posters work |
| Combined multi-role accounts | NOT IMPLEMENTED | Design choice: one role per account, plus extra capabilities |
| Apple and Google Wallet passes | NOT IMPLEMENTED | Developer certificates; the home-screen card works without them |
| Web push on iPhone and Apple Watch | PASS (manual) | Works for the installed app. The watch only shows the notification while the iPhone is locked (Apple's rule) |

---

## 10. Second round (18 December 2026)

| Change | How it was checked | Status |
|---|---|---|
| New logo (SVG and app icons) | Rendered at 32–512 px in both themes | PASS |
| Light/dark switch in the navbar, saved on the account | Screenshots in both themes; `AppearanceTests` | PASS |
| Homepage uses real data: live match, results ticker, counts, matches by city, team table | `HomepageLiveTests`, screenshots | PASS |
| Role cards and the «not your account» page | `RoleEntryTests`; 360–1280 px | PASS. **FIXED:** the buttons overflowed at 360 and 390 px |
| Football pitches only (no futsal halls) | `FootballOnlyTests`; the add-stadium form has no «صالة» | PASS |
| 14 ready-made kits with original crests and sponsors | `ReadyKitTests`, editor screenshot | PASS. **FIXED:** the sponsor text was hard to read on stripes |
| Demo league across 12 cities | `DemoLeagueTests`; seeded locally | PASS |
| Photos of pitches in Saudi Arabia (Wikimedia Commons) | Credits page and `stadiums/demo_media/CREDITS.md` | PASS |

**Local database after `seed_demo`:**

| Data | Count |
|---|---|
| Users | 272 |
| Teams | 53 |
| Stadiums | 29 |
| Matches | 126, 4 of them live at the time |
| Tournaments | 14 |
| Kit designs | 50 |

The two real accounts were not changed. The database was backed up before seeding.

**Layout check:** 64 page loads (8 pages × 4 widths × 2 themes), all with 0 overflow and 0 JavaScript errors after
the fix above.
