# Taqseema — Demo Script

A 12–15 minute live demo of Taqseema (تقسيمة), followed by questions. It runs locally on demo data.

## Before the demo

- **Day before:**
  - Back up the database: `cp db.sqlite3 db-backup-$(date +%F).sqlite3`.
  - Run `python manage.py test --parallel 4`. Expect `OK`, 795 tests.
- **One hour before:**
  - Run `DEBUG=True python manage.py seed_demo` (it refuses to run without `DEBUG=True`). It reuses the demo
    accounts that already exist and only works with the `demo_*` accounts. Note the demo password it prints. Don't
    write it on the slides.
  - Start the server: `python manage.py runserver`.
  - Open http://127.0.0.1:8000/ and check that the homepage video plays.
  - Open a separate browser profile for each account below, so you can switch without signing in again.
- **Phone part (optional):** install the app from the phone's browser (Add to Home Screen) and allow notifications.
  A tunnel such as ngrok gives the phone an HTTPS address.
- **Checklist:**
  - [ ] The five demo stadiums show photos.
  - [ ] `demo_player` has matches, ratings and a passport with achievements.
  - [ ] `demo_owner` has bookings waiting for approval («تحتاج إجراء منك»).
  - [ ] `demo_organizer` has a tournament with a bracket.
  - [ ] `demo_provider` has listings and requests.
  - [ ] `demo_scout` has watchlists.
  - [ ] Theme set to «ليلي» on every account.

## Accounts

| Account | Role | Name shown |
|---|---|---|
| `demo_player` | Player | فيصل العتيبي |
| `demo_c10` | Player and team captain | فهد الدوسري |
| `demo_owner` | Stadium owner | خالد الحربي |
| `demo_organizer` | Tournament organizer | محمد القحطاني |
| `demo_provider` | Service provider | ريان الزهراني |
| `demo_scout` | Talent scout | ماجد الشهري |
| `admin` | Site admin | — |

All accounts are demo data with `@taqseema.test` email addresses.

## Script

| # | Time | Account | Show | Say |
|---|---|---|---|---|
| 1 | 1.5 min | Visitor | Homepage: the live match, the results ticker, the city tabs, the light/dark switch, then click the «منظّم البطولات» card (it asks you to sign in with that account) | «تقسيمة يجمع اللاعب والملعب والمجتمع في مكان واحد» (Taqseema brings players, stadiums and the community together) |
| 2 | 2 min | demo_player | `/stadiums/` → a stadium → choose a slot → send a booking request | Slots that are already booked can't be chosen; double booking is prevented |
| 3 | 1 min | demo_owner | `/owner/` → «تحتاج إجراء منك» → accept the booking | The player gets a notification right away (show the bell, or the phone) |
| 4 | 2 min | demo_player | `/matches/` → an open match → join; show the waiting list and the team balancer | When a player leaves, the first person waiting is promoted and notified |
| 5 | 2 min | demo_player | `/p/demo_player/`: passport, statistics, achievements, timeline; privacy settings | The player decides what others can see |
| 6 | 1.5 min | demo_organizer | Tournament → bracket → record a result | Results move teams through the bracket and update the statistics |
| 7 | 1.5 min | demo_provider, then a player | Listings → an incoming request → quote; then `/kits/` → a ready-made kit → change the name and number | A marketplace for photographers, commentators, referees and kits |
| 8 | 1.5 min | demo_scout | `/scouting/` → discover → watchlist → contact request; then open a private passport (refused) | Scouts only see what the player allows |
| 9 | 1 min | demo_player | AI assistant: «وش أرخص ملعب في الرياض؟» (cheapest stadium in Riyadh?) and «كم مباراة لعبت؟» (how many matches have I played?) | It answers from the platform's real data and won't share other people's private information |
| 10 | 0.5 min | any | «◐ المظهر» page: switch to «نهاري», then back | The choice is saved on the account and follows the user to any device |
| 11 | 0.5 min | admin | `/admin/`: search, filters, a private file shown as «ملف خاص» | Admin tools for moderation; private files have no public link |

## If something fails

| Problem | What to do |
|---|---|
| The AI assistant says «المساعد عليه ضغط الحين، جرّب بعد دقيقة.» | The provider (Gemini) is overloaded. Say so, move on, and come back later. Or show the screenshot of a good answer |
| The video doesn't play (slow network, data saver) | The poster image shows instead. Mention that clips respect the device's reduced-motion and data-saver settings |
| No notification on the phone | Show the bell in the browser. On an Apple Watch, notifications only appear while the iPhone is locked |
| The data looks wrong | Stop the server, restore the backup (`cp db-backup-….sqlite3 db.sqlite3`), start again |
| No internet | Everything except the AI assistant works offline; show its screenshot |

## Screenshots

The folder `docs/screenshots/` holds backup screenshots for the slides:

| Content | Files |
|---|---|
| Role dashboards | `dash-player.jpg`, `dash-owner.jpg`, `dash-organizer.jpg`, `dash-provider.jpg`, `dash-scout.jpg`, `dash-admin.jpg` |
| Homepage | `home.jpg`, `home-light.jpg`, `home-video.jpg`, `cities.jpg`, `roles.jpg` |
| «Not your account» page | `gate.jpg` |
| Ready-made kits | `kits.jpg`, `kit-editor.jpg` |
| Themes | `home-dark.jpg`, `home-light.jpg`, `home-pitch.jpg`, `home-sand.jpg`, `me-light.jpg` |
| Stadiums | `stadiums.jpg`, `stadium-detail.jpg` |
| Passport | `passport.jpg` |
| Appearance page | `appearance.jpg` |
| Credits page | `credits.jpg` |
| Phone layout | `mobile-home.jpg`, `owner-bookings-390.jpg` |

## Presentation outline (about 10 slides)

1. **The problem:** finding a stadium, filling a team, and getting noticed are scattered across WhatsApp groups
   and phone calls.
2. **Taqseema in one sentence**, and the six roles.
3. **Architecture:** Django apps, roles and permissions, notifications (web push, email, SMS), AI providers.
4. **Live demo** (the script above).
5. **Quality:** 795 automated tests, a link crawl for every role, 608 phone and desktop layout checks, query counts
   per page cut by 35–40%.
6. **Privacy and security:** passport privacy, private files, scout limits, production HTTPS settings.
7. **Readiness:**
   - Development-ready and demo-ready: yes.
   - Production: needs a server, a domain with HTTPS, live email and SMS, and payments.
8. **Next steps:** online payments, Apple and Google Wallet passes, combined multi-role accounts.
9. **Team and thanks**, plus the media credits page.
