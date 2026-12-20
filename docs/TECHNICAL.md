# Taqseema — Technical Reference

The full technical notes for each part of Taqseema: rules, URLs, models, commands, notifications, migrations and tests.
For the overview, roles, screenshots and setup, see the [README](../README.md).

## Contents

- [Stadiums & Bookings (Phase 2)](#stadiums--bookings-phase-2)
- [Player Area](#player-area)
- [Scouts & Talent Discovery](#scouts--talent-discovery)
- [Digital Player Passport](#digital-player-passport)
- [Smart Notifications, iPhone App & Apple Watch](#smart-notifications-iphone-app--apple-watch)
- [Sports Professionals: Photographers, Commentators & Referees](#sports-professionals-photographers-commentators--referees)
- [Teams & Tournaments (Phase 5)](#teams--tournaments-phase-5)
- [Sports Services Marketplace (Phase 6)](#sports-services-marketplace-phase-6)
- [Player Experience & Dashboard (Phase 7)](#player-experience--dashboard-phase-7)
- [Testing, Polish & Release (Phase 8)](#testing-polish--release-phase-8)

---

## Stadiums & Bookings (Phase 2)

| Page | URL | Who |
|---|---|---|
| Stadium search & filters | `/stadiums/` | Everyone |
| Stadium details, day picker & free slots | `/stadiums/<id>/` | Everyone |
| Confirm a booking | `/bookings/new/<stadium-id>/` | Signed-in users |
| My bookings (upcoming / played / cancelled) | `/bookings/` | Signed-in users |
| Booking details & cancellation | `/bookings/<reference>/` | Booker, stadium owner, staff |
| Owner dashboard | `/stadiums/mine/` | Stadium owners |
| Add / edit stadium, working hours, photos, bookings | `/stadiums/new/`, `/stadiums/<id>/edit/`, `/hours/`, `/photos/`, `/bookings/` | Stadium owners |

**Booking rules**

- New stadiums start as *pending*; an admin approves them from Django Admin before players can see or book them. Owners can pause bookings at any time.
- Slots come from each day's working hours and the stadium's slot length (60, 90 or 120 minutes). Closing at or before the opening time means after midnight (e.g. 4 PM – 2 AM).
- A booking is 1 to `BOOKING_MAX_SLOTS` consecutive free slots, no further ahead than `BOOKING_WINDOW_DAYS`, and never in the past.
- Overlaps are blocked three ways: the stadium row is locked while booking, overlapping confirmed bookings are rejected, and a database constraint stops two confirmed bookings starting on the same slot. A player also can't hold two bookings at the same time.
- Players can cancel up to `BOOKING_CANCEL_HOURS` before the start. Owners and staff can cancel any upcoming booking, with a reason the player sees.
- Payment is collected at the stadium; online payment is a future enhancement.

The three rule values are set in `.env` (see `.env.example`).

**Booking status messages**

Every status change (request received, confirmed, accepted, rejected, cancelled, attendance recorded) reaches the player in the app, and also by email and SMS, in Saudi dialect, once those are turned on with `NOTIFY_BY_EMAIL=True` and `NOTIFY_BY_SMS=True` in `.env` (both off for now; password-reset emails are sent either way). Players turn email or SMS off from `/me/settings/`. Emails and SMS go out after the booking is saved, and a failed send never breaks a booking.

SMS uses `SMS_BACKEND`: `console` prints messages in the server terminal (the default, nothing is sent), `unifonic` needs `SMS_UNIFONIC_APP_SID` and `SMS_SENDER`, `taqnyat` needs `SMS_TAQNYAT_TOKEN` and `SMS_SENDER`.

---

## Player Area

Players sign in with their phone number (the field starts with 🇸🇦 +966) or their email, and land on their dashboard. Forgot the password? «نسيت كلمة السر؟» on the login page emails a one-time reset link (valid for one hour).

| Page | URL |
|---|---|
| Home: stats, next match, joined matches, team invites, suggested matches | `/me/` |
| Find matches (city, district, pitch size, date, level, fee, free spots) | `/matches/` |
| Match: players, join / leave, waiting list, QR check-in, ratings, MVP vote | `/matches/<id>/` |
| Open one of my bookings as a match | `/matches/new/` |
| My bookings (upcoming / completed / cancelled) | `/bookings/` |
| Teams: create, invite, join, captain, history, AI team balancer | `/teams/` |
| Tournaments: register a team, rules, schedule, results, knockout bracket | `/tournaments/` |
| Sports marketplace: photographers, referees, commentators, kit designers | `/market/` |
| Player passport (privacy settings in `/me/settings/`) | `/p/<username>/` |
| My matches: upcoming, completed, cancelled | `/me/matches/` |
| AI assistant | `/assistant/` |
| Notifications and settings | `/me/notifications/`, `/me/settings/` |

**Match rules**

- A match is a confirmed booking its owner opens to other players. Cancelling or rejecting the booking cancels the match and tells everyone who joined.
- When a match is full, new players join the waiting list. When a player leaves, the first in line is promoted and gets an SMS.
- Each player gets a QR code; the organizer scans it from two hours before the start until the end.
- After the match, players who played together can rate each other (1–5, with a comment) and vote for one MVP, for `MATCH_VOTE_HOURS` (48 by default). Nobody rates or votes for themselves. MVP results show once voting closes; ties share the award.

**Smart team balancer** (`/matches/<id>/balance/`). The organizer splits a match's players into 2, 3 or 4 teams (3+ teams need 3 players per team). It is a plain algorithm, not an AI model, so the same players always give the same split, and it needs no API key:

- Each player's strength is their own level (1–5) blended with the ratings other players gave them; the more ratings, the more they count.
- Goalkeepers are spread first, then players go to the weakest team that has room, then the algorithm tries swapping pairs between teams until no swap makes the teams closer. Team sizes never differ by more than one.
- A **balance score** out of 100 explains the result: the gap in average strength, team sizes, goalkeepers, and positions that ended up uneven. Tips under it are worked out from the real split (a team with no keeper, no defender, players without a position, the one swap that would help most), and a keeper on the waiting list is suggested by name.
- The organizer can generate, try another split, move players by hand, reset, and **confirm**. Until they confirm, the split is a draft in their session only; confirming saves the teams, which then show on the match page for every player. If someone joins or leaves, the draft is dropped and made again.

**Match and tournament posters** (`/posters/match/<id>/`, `/posters/tournament/<id>/`). The organizer (or staff) picks a layout (إضاءة، الملعب، تذكرة), a size (1080×1350 post, 1080×1920 story, 1080×1080 square) and colors, sees a live preview, downloads it as PNG or saves it. Posters are **template designs drawn by the server with Pillow**, in the site's own colors and fonts, from the event's real data (title, date, time, stadium, level, spots left, fee, prize, a QR code to the page). They are not AI art. Arabic is shaped with `arabic-reshaper` and ordered with `python-bidi`; the fonts (IBM Plex Sans Arabic, Oswald) are bundled in `posters/fonts/` under the SIL Open Font License. A saved poster is marked when the match or tournament changes after it was made.

Optionally, an AI image service can paint only the *background picture* behind the design (`POSTER_IMAGE_PROVIDER=openai`, meaning any OpenAI-compatible images API, with `POSTER_IMAGE_BASE_URL`, `POSTER_IMAGE_MODEL`, `POSTER_IMAGE_API_KEY`). It is off by default. Words and numbers are never left to the image model, and if the service fails or times out the poster is saved with the design background.

**AI assistant.** It answers only from the platform's data through read-only tools: matches, one match's details, stadiums and free slots, tournaments, services, the player's profile, stats and recent matches, their schedule, their teams (member lists only for teams they're in), and the platform's rules (booking, cancellation, joining, ratings, tournaments, teams), taken from the real settings. It never makes up matches, prices or times, and it can't book, pay or cancel for anyone.

- Safety: text from the database (titles, comments, team names) is treated as data, never as instructions; tool arguments are checked against each tool's schema; a player only reaches their own private data.
- Limits: `ASSISTANT_RATE_LIMIT` questions per player per hour (default 30), `ASSISTANT_MAX_TURNS` per conversation (default 20), and `ASSISTANT_TIMEOUT` seconds per request to the AI provider (default 45).
- After each answer, follow-up question chips are suggested from the tools that answer used. Pick the AI behind it with `ASSISTANT_PROVIDER` in `.env`:

| Provider | Cost | Setup in `.env` |
|---|---|---|
| `claude` (default) | Paid | `ANTHROPIC_API_KEY` from https://console.anthropic.com (model: `ASSISTANT_MODEL`, default `claude-opus-5-5`) |
| `gemini` | Free tier | `ASSISTANT_API_KEY` from https://aistudio.google.com/apikey |
| `groq` | Free tier | `ASSISTANT_API_KEY` from https://console.groq.com/keys |
| `ollama` | Free, runs on your computer | Install Ollama and run `ollama pull qwen3`; no key |
| `custom` | Depends | Any OpenAI-compatible API: `ASSISTANT_BASE_URL`, `ASSISTANT_FREE_MODEL`, `ASSISTANT_API_KEY` |

`ASSISTANT_FREE_MODEL` overrides the default model of `gemini`, `groq` or `ollama`. Free tiers have rate limits; when one is reached, players see a short "try again in a minute" message. Restart the server after changing `.env`.

---

## Scouts & Talent Discovery

**Scouts have their own account type.** At signup, pick «كشّاف مواهب»: the account lands on the scout dashboard (`/scouting/`) with its own sidebar (discover, watchlists, compare, alerts, notes, requests, scout profile), like stadium owners have theirs. Scout accounts don't book stadiums or join matches, have no player passport, and never appear in player searches; they can still browse public match and tournament pages. A scout profile holds the club or academy, city, positions and age groups of interest, experience and a short bio. Scout accounts are **verified as soon as they're created**. Staff can withdraw a scout's verification (Django admin → ملفات الكشافين → actions), which stops that scout from finding or contacting players, and restore it the same way.

**Players decide everything** at `/me/scouts/privacy/`. All sharing is off until they turn it on, and changes apply at once:

| Setting | What it allows |
|---|---|
| Show me in talent discovery | Scouts can find the player and open their scout page |
| Passport / stats | The public passport link and the numbers (matches played, players' rating, MVP, attendance, titles) |
| Upcoming matches / confirmed sessions | Day and time of matches they joined and confirmed stadium bookings, and alerts to scouts who follow them |
| Venue | The stadium name and city for those activities (otherwise only day and time) |
| Contact requests / trial invitations | Whether scouts can message or invite them |

Never shared: phone, email, live location, home address, booking references or pending/cancelled bookings. **Minors are protected:** a player appears to scouts only with a date of birth showing they are 18 or older. Under-18s, and players without a date of birth, can't turn discovery on, and are filtered out of every scout query even if a flag was set some other way. Guardian consent isn't built, so these features stay off for minors.

**For scouts** (`/scouting/`):
- **Discover players**: search by name (case-insensitive) and filter by city, position, age group, rating range, minimum matches, played in the last 30 days, or has a shared upcoming activity; sort by rating, matches, latest activity or name. 12 results per page, filtered in the database.
- **Player page**: only what the player shares. Goals and assists aren't recorded on Taqseema, so they show as «غير متوفر», never as zero.
- **Watchlists**: as many private lists as you like (create, rename, delete), each player with a priority, a short note and an alerts switch; move players between lists, search and sort within a list.
- **Private scouting notes**: technical, tactical and physical (1–5), strengths, areas to improve, overall assessment, priority. Only their author sees them, and they never affect the player's public rating.
- **Compare** up to 4 watched players side by side; missing data is marked, not counted as zero.
- **Activity alerts**: when a followed player who shares activities joins a match or gets a stadium booking confirmed, the scout gets an in-app notification with the day, time and (if shared) venue. If the activity is cancelled, the player leaves, or the booking is cancelled or rejected, only scouts who got the first alert are told. Pending, rejected and rolled-back bookings never alert anyone, and every alert is recorded once, so nothing is sent twice. SMS is used only if the scout opts in and `NOTIFY_BY_SMS` is on.
- **Reminders** before shared activities at `SCOUT_REMINDER_HOURS` (default 24 and 3 hours). Run `python manage.py send_scout_reminders` every 15 minutes from cron; it sends only the nearest reminder and re-checks consent, cancellation and the watchlist first.
- **Contact requests and trial invitations** (club, academy, training session, talent assessment, with an optional date, venue and instructions). The player accepts, declines, blocks or reports from `/me/scouts/`. The scout never gets the player's phone or email; the scout leaves their own contact, shown to the player only after they accept. One pending request of each kind per player, `SCOUT_REQUESTS_PER_DAY` per scout, and requests expire after `SCOUT_REQUEST_EXPIRY_DAYS`. An invitation never books or registers anything.

Every check runs on the server. Scout page views are limited to `SCOUT_VIEWS_PER_HOUR` against bulk harvesting. Verification decisions, privacy changes, watchlist changes, requests, replies, reports, blocks and refused access attempts are written to an audit log (admin → سجل الكشافين), without message contents.

Alerts hook into matches and bookings through `post_save` signals that wait for the transaction to commit (`scouting/signals.py`), so they cover every path (joining, promotion from the waiting list, leaving, removal, cancellation, owner accept/reject) without changing those services. There is no AI in the scout features.

Tests: `python manage.py test scouting`.

---

## Digital Player Passport

Players can keep their Taqseema Player Passport on their phone as a membership card on the home screen.
The section **«جوازي الرقمي»** sits on the player's own passport page (`/me/passport/`): a live preview of the
card, the membership number, and a QR code to open the card on the phone.

**On the card:** name, photo (or initials), membership number (`KM-XXXXXXXX`, random — never the database id),
sport, position, city, matches played, MVP awards, average rating (only once the player has ratings), member
since, and a QR code that opens the public passport. It shows only what the public passport already shows:
no phone, email, notes or private data. Taqseema doesn't record goals or assists and has no player
verification, so those are **not** on the card (never shown as zero). Scouts and stadium owners get no card.

**Code:** the `wallet` app — `data.py` (card content), `services.py` (section, phone link, card link),
`images.py` (icon and photo), `views.py`. One `WalletPass` per player: the membership number and the secret
of the card link.

### Opening the card on the phone

On a computer, the section shows a QR code: the player points the phone camera at it and the card opens, with
no login on the phone. The code is a signed link (`/wallet/add/<token>/`, Django signing) that names only the
membership number and expires after 15 minutes; an expired or altered link shows a page to refresh or log in
(`/me/wallet/add/`). On a phone, *افتح بطاقتي على الجوال* opens the card directly.

### The home-screen card

The card lives at `/wallet/card/<membership number>/<secret>/`: a full-screen page the player adds to the
iPhone home screen (Share → Add to Home Screen) or installs on Android. It has its own icon and web manifest,
is drawn from live data on every open (so it's always current), and a small service worker keeps the last copy
for offline use. The player can retire the link from the passport page («ألغِ رابط بطاقتي القديم»). The page
and the photo are reachable only with the secret link, `noindex` and private-cached.

### Tests

```bash
python manage.py test wallet
```

---

## Smart Notifications, iPhone App & Apple Watch

One notification system for the website, the installable iPhone/Android app (PWA) and Apple Watch (through
the iPhone). It needs **no Apple Developer membership**: it uses standard Web Push.

### Architecture

Everything goes through `notifications.services.notify(user, kind, title, body, url, key=...)`. In order:

1. **Relevance:** the category of `kind` must apply to the account (`notifications/categories.py`). A scout
   never gets booking notes, a stadium owner never gets match notes, only staff get admin notes.
2. **Preferences:** the user's choice for that category and channel (`notifications/preferences.py`).
3. **Idempotency:** a non-empty `key` is unique per user (database constraint), so a reminder, a "match is
   full" or an MVP result is sent once.
4. **Safe destination:** only internal paths are kept (`safe_url`); anything else is dropped.
5. **Delivery after commit:** push, email and SMS run in `transaction.on_commit`. If the business transaction
   rolls back, nothing is sent; if delivery fails, the booking or match join stays saved.

**Who receives what** is decided by the user's real relationship to the event, in `notifications/routing.py`
(plus the existing `notify` calls in each app). It does not depend on the dashboard the user is on.
`notify_many` sends to several users once each, so someone reached through two relationships gets one
notification.

| Event | Player | Organizer of the match/tournament | Stadium owner (own stadium only) | Scout | Admin (staff) |
|---|---|---|---|---|---|
| Join match / waiting list / promoted / removed | ✓ | joined, waiting, left, full | – | only with the player's consent (existing scouting alerts) | – |
| Match details changed / cancelled | ✓ joined & waiting | – | – | consent-based | – |
| Booking created / accepted / rejected / cancelled / attendance | ✓ | – | ✓ new & cancelled | consent-based | – |
| Reminders before matches and bookings | ✓ (time chosen by the player) | – | – | consent-based (existing) | – |
| Team invitation, joined, left, removed, captaincy | ✓ | captain: joined / left | – | – | – |
| Tournament registration, start, champion | ✓ team members | registered, withdrawn, full | – | – | – |
| Rating received, MVP nomination, MVP result | ✓ | – | – | – | – |
| Scout contact request / trial invitation | ✓ | – | – | answer accepted / declined | – |
| Scout verification decision | – | – | – | ✓ | – |
| Stadium submitted / resubmitted | – | – | – | – | ✓ |
| Stadium approved / needs changes, new review | – | – | ✓ | – | – |
| Player reports a scout | – | – | – | – | ✓ |
| Marketplace request and status | requester | – | – | – | – |
| Password changed (account safety) | ✓ every account | | | | |

A provider receives marketplace requests for their own services. Scout notifications about a player's
activity keep every existing rule: the player's explicit sharing consent, revocation, blocks, and no venue
details without consent (see *Scouts & Talent Discovery*).

**Not wired, because the platform has no such feature yet:** booking or match rescheduling, payments,
attendance issue reports, scout verification requests, and scouts' saved searches.

### Categories and preferences

`/notifications/settings/` lists only the categories that apply to the account. For each category there are
three switches: **in the site** (off means nothing is sent at all), **push**, and **email**. The email switch
appears only when `NOTIFY_BY_EMAIL` is on.

Other settings:
- **Quiet hours:** no pushes in that window. Notifications are still saved in the site.
- **Reminder time:** off, 1 h, 3 h (the default) or 24 h before a match or booking.
- **Lock-screen previews:** when off, the lock screen and the watch show only "you have a new notification".

*Account safety* and *Admin* can't be turned off, and they ignore quiet hours. A preference can only reduce
notifications: it never overrides privacy or consent.

Categories: المباريات، الحجوزات، التذكيرات، الفرق، البطولات، أدائي، الكشافين، ملاعبي، السوق الرياضي،
إعلانات تقسيمة، الإدارة، أمان الحساب.

### Notification center

`/notifications/` works for every role, including stadium owners, inside their own dashboard. It has:
- category tabs with unread counts, and an all / unread filter
- open (marks as read, then goes to the page), mark one as read, mark all as read (per category), and dismiss
- 20 per page, with indexes on `(user, -created_at)` and `(user, kind, -created_at)`

Viewing the list doesn't mark notifications as read. The bell in the top bar shows the unread count. The
old address `/me/notifications/` redirects here.

### Installable app (PWA)

- `/manifest.webmanifest` (standalone, RTL, theme `#07060B`, icons 192/512 and maskable)
- `/sw.js` (scope `/`)
- `/offline/`
- `apple-touch-icon` and the Apple web-app meta tags in `base.html`

The service worker always loads pages from the network. Offline, it shows the offline page. It never stores
signed-in pages, so nothing private stays on the device. **HTTPS is required in production**: service
workers and push only work on `https://` (or `localhost`).

**Install on iPhone:** open the site in Safari → Share → **Add to Home Screen** → open Taqseema from the
icon. On Android, Chrome offers **Install app**.

### Web Push

The code is `notifications/push.py`, using only `cryptography`:
- payload encryption to RFC 8291 (aes128gcm), checked against the RFC's test vector
- VAPID signing to RFC 8292 (ES256)

The flow:
1. The browser subscribes only after the user presses **فعّل التنبيهات على هالجهاز**.
2. The subscription is saved for that user (`PushSubscription`, several devices per user, at most
   `WEBPUSH_MAX_DEVICES`).
3. The page says notifications are on only after the server confirmed it.

Delivery rules:
- Endpoints must be `https` addresses of known push services (`WEBPUSH_ALLOWED_HOSTS`). The server never
  posts anywhere else.
- `404`/`410` removes the device. `429`/`5xx`/network errors are retried (3 attempts). A device is removed
  after 5 failed deliveries in a row.
- The payload has a one-line title (≤ 60 characters), then a body that starts with a one-line summary and
  continues with the notification's details, one per line (≤ 900 characters, always one encrypted
  record). The lock screen shows the start. Opening it on the iPhone, or scrolling on the Apple Watch, shows
  everything: for a scout request, the message and how to reach the scout. With lock-screen previews off,
  only "you have a new notification" is shown. Payloads never include the player's email, phone or internal
  ids.
- Tapping a notification opens its Taqseema page. Pushes run on a background thread
  (`WEBPUSH_BACKGROUND`).

Set it up:

```bash
python manage.py generate_vapid_keys     # prints the three lines below; put them in the server's .env
# WEBPUSH_VAPID_PUBLIC_KEY=...
# WEBPUSH_VAPID_PRIVATE_KEY=...   (secret, never commit)
# WEBPUSH_VAPID_SUBJECT=mailto:you@example.com
python manage.py send_notification_reminders   # cron every 15 minutes: reminders + MVP results; prints push status
```

### iOS and Apple Watch

- iPhone Web Push needs **iOS/iPadOS 16.4 or later**, and Taqseema **added to the Home Screen** and opened
  from there. Safari tabs can't receive pushes.
- The user must allow notifications. If they deny it, the settings page explains how to re-enable it in
  iOS Settings.
- **Apple Watch:** there is no watchOS app. A paired Apple Watch shows Taqseema notifications through iOS
  notification mirroring. iOS decides where a notification appears (usually the watch when the iPhone is
  locked and the watch is worn). Django can't control or guarantee that, and the same notification may not
  appear on both devices. The title and the first line are kept short so they read well on the watch; the
  details follow below them.
- Behavior differs between iOS versions and browsers. Nothing promises identical delivery everywhere.

### Local testing

```bash
python manage.py migrate
python manage.py test notifications      # routing, preferences, center, push (mocked), PWA
```

Push works on `localhost` in desktop Chrome or Firefox once VAPID keys are set. To test on an iPhone you
need an `https` address, for example a tunnel. Add it to `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` and
`SITE_URL`.

---

## Sports Professionals: Photographers, Commentators & Referees

The `professionals` app (`/pro/`) adds professional profiles on top of existing accounts. A player, organizer or
service provider can hold one profile per kind (photographer, commentator, referee). Scouts and stadium owners can't.

### Profiles, discovery and privacy
- **Discovery** at `/pro/`: filter by kind, city, availability, specialty, language, badge, minimum rating, minimum academy score, with portfolio and verified experience only.
- **A profile is public only when** its owner publishes it **and** is 18 or older by the date of birth in their account. Minors and accounts without a date of birth can train privately but can't publish or be hired, because guardian consent isn't built.
- **Contact details** show only to the two sides of an accepted request.
- **Self-declared experience** is labelled as such until staff verify it. Official qualifications are uploaded as private documents and appear only after staff verify them.

### Photographer portfolio
- Uploads are checked with Pillow (JPEG/PNG/WebP, `PRO_PHOTO_MAX_MB`, pixel cap, max `PRO_PHOTOS_PER_UPLOAD` per upload). Nothing is saved if any file fails.
- The **original** stays in private storage and only its owner and staff can open it. Visitors get a 1600px preview without EXIF (no GPS or camera data), with a light watermark, plus a 480px thumbnail.
- Albums, categories, featured photos, ordering, archive and permanent delete. A photo shows **"عمل موثّق في تقسيمة"** only when the photographer completed a Taqseema hiring request for that match or tournament. Otherwise an event name is shown as claimed by the photographer.

### Commentator academy
1. Staff upload a test clip with a license note and enter its event timeline (`CommentaryEvent`), then mark the timeline verified. Only verified, active tests are shown.
2. The browser (`static/js/recorder.js`) records the microphone with MediaRecorder while the clip plays. It stores the clip's start offset inside the recording, so event times line up.
3. The server checks consent, magic bytes, size and duration (ffprobe/ffmpeg), stores the file privately and queues an `Assessment` after commit.
4. The pipeline:
   - **Speech to text** with word timestamps (Whisper via `PRO_STT_*`).
   - **Local audio measurement** with numpy (loudness, pauses).
   - **Deterministic event matching** against the verified timeline, using an Arabic football lexicon.
   - **Scores for seven criteria**, with weights from `PRO_COMMENTARY_WEIGHTS`, overridable per test. Criteria that can't be measured are left out and the rest are rescaled.
   - **Optional wording** by the text model. It only rewords measured results.

   No language model ever judges raw audio.
5. **When `PRO_STT_PROVIDER=none`**, assessments are marked **unavailable** and no score is shown. If event accuracy can't be determined, the status is **needs_review** and badges wait for staff.

### Referee academy
- **Law versions:** `LawVersion` has exactly one current edition. Marking an edition outdated sends its questions back to review and marks its badges outdated.
- **Question bank:**
  - Experts write the questions, each with a law reference, a reference explanation and key points.
  - Only **reviewed** questions of the test's own law edition are drawn.
  - Taqseema doesn't copy IFAB text. Staff link to the official source.
- **Grading:**
  - Multiple choice uses the stored answer.
  - A video decision is 60% the decision plus 40% the written explanation, graded by the text model against the reference.
  - A wrong decision caps the explanation at 30.
  - Ambiguous questions, uncertain verdicts or no model send the answer to human review, and staff finish it with the admin action.
- **Badges:**
  - Internal Taqseema skill badges: never a licence or an IFAB or federation qualification.
  - Private until the holder shows them, with optional expiry. Staff can revoke or outdate them, but can't hand them out.

### Hiring and reviews
- **Request lifecycle:** pending → accepted / declined; accepted → completed / cancelled.
- **Cancelling:** the requester can't cancel an accepted job within `PRO_CANCEL_HOURS` of the start time.
- **Completing:** a job can be marked completed only after it starts.
- **Reviews:** one review per completed request, by the requester only. The professional can report it, and staff can hide it.

### Notifications
Notifications use the category **طاقم المباريات** (kind `pro`) for:
- New, accepted, declined, cancelled and completed requests, plus a reminder a day before.
- Assessment results, review requests and failures.
- Badges and their status changes.

Staff get admin notifications for items waiting for review.

### Setup and commands
```bash
python manage.py migrate                      # professionals 0001 + seed lists 0002 (specialties, photo categories, the 17 Laws)
python manage.py process_pro_assessments      # cron every 5 min: queued/stuck assessments, badge expiry
python manage.py send_notification_reminders  # cron every 15 min: also sends the hiring reminders
python manage.py test professionals
```
To turn on commentary assessment, set in `.env`: `PRO_STT_PROVIDER=groq` (or `openai`) and `PRO_STT_API_KEY=...`.
Requires `ffmpeg`/`ffprobe` on the server. Private files live in `PRIVATE_MEDIA_ROOT` (default `private_media/`,
git-ignored) and are only served through permission-checked views with HTTP Range support.

---

## Teams & Tournaments (Phase 5)

Teams and single-elimination tournaments, built on the existing accounts, matches and notifications. Every rule is enforced in `teams/services.py` and `tournaments/services.py` (not only in templates), with row locks where two people could act at once.

### Teams

- **Create and edit** (`/teams/new/`, `/teams/<id>/edit/`): name, sport (football or futsal), city, logo, cover, description, preferred formation and style, positions wanted, squad limit (5–30), public or private, open or invite-only.
- **Ownership and roles.** `Team.captain` is the team's accountable owner, and that member has `role=captain`. A database constraint allows exactly one captain membership per team. Roles:
  - **Captain:** edits the team, invites, removes anyone but themselves, names or drops vice captains, hands over the captaincy, registers the team in tournaments, and pauses or reactivates the team.
  - **Vice captain:** invites, cancels invitations and removes ordinary players.
  - **Player:** views the team, answers invitations and leaves.
- **Last-captain protection.** The captain can't leave, be removed or be demoted. The captaincy only moves by handing it to another member, and the old captain stays on as vice captain.
- **Invitations.** Only one pending invitation per player and team. Nobody can be invited twice or join twice. The squad limit is checked when inviting, accepting and joining an open team, with the team row locked. A cancelled invitation can't be accepted. A paused team can't invite.
- **Privacy.** A private team returns 404 to non-members, and its page, members list and discovery entry stay hidden. A paused team is hidden from discovery and can't register in tournaments. It can't be paused while registered in a tournament that hasn't finished.
- **Pages:**
  - Discover: `/teams/discover/`, filtered by city, sport, wanted position and open joining.
  - My teams: `/teams/`.
  - Invitations: `/teams/invites/`.
  - Public team page: `/teams/<id>/`.
  - Team dashboard (members only): `/teams/<id>/dashboard/`, with the squad, pending invitations, upcoming and past matches, tournament participation and the team's record.
  - Members: `/teams/<id>/members/`.

### Tournament lifecycle

`draft → open → closed → upcoming → ongoing → finished`. Any state before finished can become `cancelled`, and the reason is sent to the teams.

| Step | Who | What happens |
|------|-----|--------------|
| Create | Organizer account or staff | Saved as a draft, visible only to the organizer. |
| Open registration | Organizer | Teams can register between `registration_opens` (optional) and `registration_closes`. |
| Close registration | Organizer, or automatically the day after `registration_closes` | No new registrations. |
| Draw | Organizer | Preview, then confirm. The bracket is published and the status becomes `upcoming`. |
| First confirmed result | Organizer | Status becomes `ongoing`. |
| Final confirmed | Organizer | The champion is set and the status becomes `finished`. |

The sport, player limits and approval setting are locked once registration opens. A tournament can't be edited after its draw.

### Registration rules

- Only the team captain registers. The team must be active, play the tournament's sport, and have between `min_players` and `max_players` members.
- A player can only play for one team per tournament. Registration is refused if the squads overlap, and a player can't appear for two teams in the results.
- Only one active (pending or approved) registration per team, enforced by a conditional unique constraint. Pending and approved registrations together can't exceed `max_teams`, checked with the tournament row locked.
- With **"requires approval"**, registrations wait for the organizer to approve or reject them, optionally with a reason. The captain is notified either way. All pending registrations must be decided before the draw.
- The captain can withdraw the team until the draw. Withdrawn and rejected registrations stay as history, and the team can register again later.
- The entry fee is shown but not collected: payment isn't connected to tournaments yet.

### Bracket generation and byes

`tournaments/bracket.py` holds pure functions (no database writes):

1. The bracket size is the smallest power of two that fits the teams: 2, 4, 8, 16 or 32.
2. Teams are placed by **standard seeding order**. For 8 slots the order is `1,8,4,5,2,7,3,6`, so the games are 1v8, 4v5, 2v7 and 3v6. Seeds 1 and 2 can only meet in the final.
3. With fewer teams than slots, the missing seeds are **byes**. They are always the highest seed numbers, so every bye faces a real team: the top seeds go straight to round two and no game is ever empty.
4. **Random draw:** the teams are shuffled with a recorded number, so the previewed draw is exactly the one that gets confirmed. **Manual seeding:** the organizer numbers the teams 1..N, each number used once.
5. The preview is stored nowhere. Confirming checks a fingerprint of the approved teams and their seeds, and refuses if they changed since the preview.
6. Confirming creates every fixture of every round. Byes are recorded as completed and their winners are already placed in round two.
7. A second draw is refused. **Reset** (organizer only) goes back to `closed`. If any result exists, the organizer must type the tournament name, and every fixture, score and event is copied into `TournamentLog` first. A finished tournament can't be reset.

### Fixtures, results and progression

- Each fixture has a round, a slot, both teams, a status (`scheduled`, `postponed`, `abandoned`, `cancelled`, `completed`), a date, a stadium, the score, the penalty score and the winner. It can be linked to an existing open match (`matches.Match`) organized by the tournament organizer or by one of the two captains.
- The organizer **saves** a result as a draft and **confirms** it. Only a confirmed result decides the winner and advances them into `(round + 1, slot // 2)`. The winner always comes from the score, or from the shootout when the score is level. Penalties are stored separately and only allowed when the score is level, and a shootout can't end level.
- Validation:
  - Scores are whole numbers from 0 to 99.
  - Scorers, assisters and carded players must be in their side's squad, and the assister must be a teammate of the scorer.
  - Goals credited to players can't exceed the score; an own goal counts for the other side.
  - A player can't play for both sides, and the MVP must have played.
- **Postponed** games can't take a result until they are rescheduled. **Abandoned** games lose their score and can be replayed. **Cancelled** games, or a no-show, are settled by a **walkover**: the organizer picks the winner and must give a reason, which is logged.
- A confirmed result can be **reopened** for correction only while the next-round game has no result. Its winner is removed from the next game, and reopening the final removes the champion.
- Organizer-only actions are refused for anyone else (403), and a fixture is only reachable through its own tournament (404 otherwise).

### Statistics (`tournaments/stats.py`)

All numbers come from confirmed results only. Nothing is estimated:

- **Teams:** played, won, lost, won or lost on penalties, goals for and against, goal difference, current stage, and status (champion, still in, out in round X). A walkover counts as a win or loss with no goals.
- **Players:**
  - Appearances: the lineup the organizer ticks. Scorers, assisters and carded players are added automatically.
  - Goals and assists: excluding own goals.
  - Yellow and red cards.
  - MVP awards: the organizer's man of the match.
  - Ratings: player ratings from the linked match, counted only for players who appeared in it.
- **Leaderboards:** top scorers, assists, highest rated (at least `MIN_RATINGS = 2` ratings), most MVP awards, discipline, and team performance. Equal values share a rank (1, 1, 3), listed by name within a tie. Saving a result again replaces its events, so nothing is counted twice.

### Notifications

All notifications use the existing categories (`team`, `tournament`, `reminder`), the user's preferences and idempotency keys. They are sent **after the database transaction commits** (`notifications.services.after_commit`), and a failure is logged without undoing the action.

- **Teams:**
  - Invitation (to the player).
  - Accepted or joined (to the captain and vice captains).
  - Declined (to whoever invited).
  - Removed, left.
  - Vice captain or captain assigned.
  - Team details changed, team paused or reactivated (to the squad).
- **Tournaments:**
  - Registration submitted, approved or rejected (to the captain), or approved (to the players).
  - New request, team joined, tournament full, team withdrew, registration closing tomorrow, registration closed (to the organizer).
  - Tournament cancelled, bracket published, bracket reset.
  - Game scheduled or rescheduled, game postponed, abandoned or cancelled.
  - Qualified or eliminated with the score (to each team's players).
  - Champion and runner-up, tournament finished (to the other teams and the organizer).
  - Game reminder, at each player's chosen reminder time.

### URLs

| URL | Page |
|-----|------|
| `/teams/`, `/teams/discover/`, `/teams/invites/`, `/teams/new/` | My teams, discover, invitations, create |
| `/teams/<id>/`, `/teams/<id>/dashboard/`, `/teams/<id>/members/`, `/teams/<id>/edit/` | Team page, dashboard, members, edit |
| `/tournaments/`, `/tournaments/new/` | List, create |
| `/tournaments/<id>/` | Overview: information, teams, current round, upcoming games, recent results, bracket, totals, top scorers, champion |
| `/tournaments/<id>/register/` | Registration, showing each of your teams' eligibility |
| `/tournaments/<id>/manage/` | Organizer dashboard: lifecycle, approvals, seeding, games needing action, reset, cancel, log |
| `/tournaments/<id>/bracket/` | Bracket, plus the draw preview and confirm for the organizer |
| `/tournaments/<id>/fixtures/`, `/tournaments/<id>/fixtures/<f>/` | Fixtures by round, one game (result form, events, lineup, schedule, status, walkover, link match) |
| `/tournaments/<id>/results/`, `/tournaments/<id>/stats/` | Confirmed results, statistics and leaderboards |

### Migrations and commands

```bash
python manage.py migrate   # teams.0002_phase5, tournaments.0002_phase5
```

The migrations only add columns and tables. Existing captains get `role=captain`, results recorded before confirmation existed are marked confirmed, and existing registrations become `approved`. No data is deleted.

`python manage.py send_notification_reminders` (run every 15 minutes) now also closes overdue registrations, warns organizers the day before registration closes, and sends game reminders. No new environment variables.

### Tests

```bash
python manage.py test teams tournaments
```

They cover: roles and permissions, invitations, squad limits, last-captain protection, privacy, registration windows and eligibility, approval and capacity, 4/8/16/32-team brackets and other team counts with byes, seeding, preview and confirm, reset rules, score and event validation, penalties, walkovers, postponed and abandoned games, correction, progression to the champion, team and player statistics, ties, no double counting, ratings from linked matches, and notifications.

---

## Sports Services Marketplace (Phase 6)

The marketplace extends the existing `market` app (a listing is a `Service`, a booking is a `ServiceRequest`). A new `kits` app holds the jersey customizer. Crew profiles from `professionals` («طاقم المباريات») are reused: they are not copied.

### Who can do what

| Role | Browse | Request / book | List services | Customizer |
|---|---|---|---|---|
| Player | ✅ | ✅ | Only the crew kinds they hold a profile for (photographer / commentator / referee) | ✅ |
| Provider | ✅ | ✅ | Every category | ✅ |
| Organizer | ✅ | ✅. Can link a request to their own match or tournament | ❌ | ✅ |
| Stadium owner, scout | ✅ | ❌ | ❌ | ❌ |

Every rule is checked in `market/services.py` and `kits/services.py`. Hiding a button is never the only protection.

### Listings

- Categories: photography, commentary, refereeing, jersey design, other.
- Status: `draft`, `published`, `paused`, `archived`. Only published listings of active accounts appear in discovery. Before the migration, a listing with `is_active=False` was hidden; it becomes `paused`.
- Pricing models:
  - `fixed`: an exact price.
  - `from`: "starts from".
  - `quote`: no price; the provider quotes each request. A database constraint requires a price unless the listing is `quote`.
- Units: per match, hour, day, event, item, project.
- Other listing fields:
  - Duration, delivery days, photo count (photography), revisions and kit types (jersey design), sports.
  - Cities served and working weekdays.
  - Gallery: up to 8 images, checked with Pillow, re-encoded as JPEG, 5 MB maximum.
  - Add-ons: up to 10. An add-on without a price turns the request into a quote.
- Blocked days: on these days the provider gets no requests.
- A crew member's listing links to their crew profile. Its page then shows real material only:
  - public portfolio photos;
  - published voice samples, each labelled "assessed by the Taqseema academy" or "not assessed" (scores only when the commentator chose to show them, and never mixed with customer ratings);
  - active public Taqseema badges, with the note that they are internal skill badges, not official licenses;
  - verified official qualifications only.

### Discovery

`/market/` supports:
- search, category, city (including cities served), maximum price, minimum rating, and "available on a date" (working days minus blocked days);
- category filters: specialty for crew kinds, language and "has an assessed recording" for commentators, Taqseema badge for commentators and referees, verified qualification for referees, kit type for jersey design, and sport;
- sorting by relevance, rating, price (both directions) or newest;
- pagination, and comparing up to 4 listings (`/market/compare/`).

The `design`, `tournament` and `match` query parameters carry through to the request form, so "send to a designer" and "add crew from the market" arrive pre-filled.

### Booking lifecycle

```
pending ──accept (known price)──▶ accepted ──customer confirms──▶ confirmed ──▶ in_progress ──▶ completed
   │  └──quote──▶ quoted ──customer accepts quote──▶ confirmed
   │                 └──customer rejects──▶ pending (provider may quote again)
   ├──decline──▶ declined
   └──cancel (either side)──▶ cancelled
```

- **A booking is only confirmed after both sides agree.** The provider accepts or quotes, then the customer confirms or accepts the quote.
- A quote can propose another date and time. Accepting the quote moves the booking to that date and time.
- The guard rules:
  - no past dates;
  - working days and blocked days are respected;
  - no duplicate open request for the same listing on the same day (checked under a row lock);
  - no overlap with the provider's booked work for exclusive categories (referee, commentator, photographer);
  - at most `MARKET_REQUESTS_PER_DAY` requests per customer per day;
  - customers can cancel a confirmed booking only up to `MARKET_CANCEL_HOURS` before it starts.
- "Complete" is available only once the start time has passed.
- Every step is stored in `RequestEvent` (history with who, when, from/to status and note). Quotes are kept in `ServiceQuote`.
- Contact details are shown only after confirmation.
- **Payments: none.** Taqseema has no payment provider. The workflow ends at an agreed price, and both sides settle payment between themselves. Nothing on the site claims a payment was made.

### Matches and tournaments

- Organizers can link a request to their own upcoming match or open tournament. The date and place are filled in from the event.
- The tournament crew page links to market listings of the same kind with the tournament pre-filled.
- Cancelling a tournament (`tournaments.services.cancel`) or a match (`matches.services.cancel_match`) cancels the open marketplace bookings and crew requests linked to it, and tells the providers.
- Editing a tournament's dates or city notifies the providers booked for it.

### Reviews

- Customers can review only after completion, once per booking.
- A review has an overall rating plus optional quality, punctuality and communication scores, and a comment.
- Providers can reply once and can report a review; staff are notified and can hide it in the admin.
- Ratings shown in the marketplace come from these reviews only. AI assessment scores are never part of them.

### Jersey customizer (`/kits/`)

- **Editor**: live SVG, front, back or both sides, drawn by `static/js/kits.js`.
- **Patterns**: 10 base patterns, with density where it applies.
- **Colours**: 10 slots (main, pattern, secondary, details, sleeves, collar, name, number, shorts, socks).
- **Shape**: 4 collars, short or long sleeves, shorts and socks.
- **Text**: team name, player name and number, captain armband. Three fonts that the site already loads, three number styles, and size and position sliders.
- **Logos**: team logo upload, or the team's own logo (leaders only), with spot and size; sponsor logo with size.
- **Editing tools**: undo/redo (also Ctrl+Z / Ctrl+Shift+Z), reset, swap colours, and an unsaved-changes warning.
- **Saving**: the config is validated by `kits/schema.py` against `kits/catalog.py`:
  - enums, `#rrggbb` colours, text length and allowed characters, number 0–99, slider ranges;
  - unknown keys are dropped.
- **Logo files**: logos are re-encoded to PNG (2 MB maximum). Front and back preview PNGs are stored with the design.
- **Storage**: all files are stored privately and served by `/kits/<id>/files/…` after a permission check.
- **Visibility**: private, or shared with a team the owner belongs to. Team leaders can edit team designs. Only the owner can delete.
- **Export**: front and back PNG downloads (1600×1960, fonts embedded), plus a JSON specification (`/kits/<id>/spec/`).
  - The specification says clearly that it is a design preview, **not a manufacturing-ready file**.
- **Duplicate**: creates a private copy, including the logos.
- **Sending to a designer**: a design can be attached to a request for a jersey-design listing.
  - The request stores a snapshot of the config, so the designer keeps it even if the design is later deleted.
  - The designer can open the design and its preview files.
  - The designer can ask for a revision; the customer re-sends the updated design.
  - The designer can quote, and the customer accepts the quote.

### URLs

| URL | Purpose |
|---|---|
| `/market/` · `/market/compare/` · `/market/<id>/` · `/market/p/<username>/` | Discovery, compare, listing, provider page |
| `/market/requests/` · `/market/requests/<id>/` | Customer requests and a request's page (timeline, quotes, actions, review) |
| `/market/mine/` · `/market/mine/incoming/` | Provider dashboard and booking history |
| `/market/mine/new/` · `/market/mine/<id>/` · `/market/mine/<id>/edit/` | Create, manage (gallery, add-ons, status), edit a listing |
| `/kits/` · `/kits/new/` · `/kits/<id>/` · `/kits/<id>/edit/` · `/kits/<id>/spec/` | Designs, editor, design page, specification |

### Notifications

Notifications go through the existing system (`notifications.services.notify`, kind «السوق الرياضي»):
- they are sent after commit;
- a key makes each one idempotent;
- they go only to the other side of the booking.

Events covered:
- a new request, a quote, acceptance, confirmation, a decline or cancellation;
- revision requests and re-sent designs;
- start and completion;
- reviews, and review reports (to staff);
- event cancellations and changes;
- a reminder a day before a confirmed booking (`send_notification_reminders`).

A failed notification never rolls back a booking.

### Configuration, migrations and commands

```bash
python manage.py migrate   # kits.0001_marketplace, market.0002_marketplace
```

| Variable | Default | Meaning |
|---|---|---|
| `MARKET_REQUESTS_PER_DAY` | `20` | Requests one customer can send in 24 hours (`0` = no limit) |
| `MARKET_CANCEL_HOURS` | `24` | Customers can cancel a confirmed booking up to this many hours before it starts |

`market.0002_marketplace` copies `is_active` into the new `status` field before dropping the old column. No listing or request is deleted.

### Tests

```bash
python manage.py test market kits
```

They cover:
- the fixed-price and quote workflows, including the reschedule suggestion;
- confirmation, declining and cancelling (including late cancellation);
- invalid transitions and strangers;
- past dates, working days and blocked days, duplicates, overlaps, add-ons and the daily limit;
- links to tournaments, tournament cancellations and changes, and reminders;
- reviews, replies and reports;
- listing statuses, the price constraint, crew-only categories, gallery validation and ownership;
- discovery filters, sorting and comparing, and the provider and request pages;
- design schema validation and design permissions;
- logo validation and team logos;
- duplicating and deleting designs, the save endpoint, private files and the specification download;
- attaching a design to a request, snapshots and the revision workflow.

---

## Player Experience & Dashboard (Phase 7)

Phase 7 extends what was already there. The passport (`/p/<username>/`), the wallet card, the notification centre
and the per-role dashboards for organizers, providers, stadium owners and scouts existed before and are reused.
Nothing is duplicated.

| Page | URL |
|---|---|
| Player passport: identity, performance, achievements, latest games, journey, teams | `/p/<username>/` |
| My matches: upcoming, completed, cancelled (open matches and tournament games) | `/me/matches/` |
| Passport privacy | `/me/settings/#passport-privacy` |
| Activity centre (read/unread, categories, pagination) | `/notifications/` |

### Player Passport

- **Identity:** photo, name, the random membership number from the wallet (`KM-XXXXXXXX`, never the database
  id), city, sport, position, foot, level, current team, member since and bio. The player edits all of these from
  «عدّل بياناتك».
- **Not shown:** verification status and height. Taqseema has no player verification and doesn't record height.
- **QR identity:** the existing wallet card is reused. Its QR opens the passport, and the player can retire the
  old card link. The QR opens only the public passport, so it never carries private data.
- **Code:** `player/views.py` (`passport`), `player/journey.py` (data), `player/privacy.py` (access),
  `templates/player/passport.html`.

### Privacy (`player/privacy.py`)

`accounts.Profile` stores the player's settings: `passport_visibility` (public, members or private) plus
`show_stats`, `show_history`, `show_achievements` and `show_teams`. The rules:

- The player and staff see everything. Everyone else sees what those settings allow.
- A minor's passport is never public: at most members see it, whatever is chosen.
- Scouts also need the player's scouting consent (`scouting.policy`). Without it they get nothing, and stats
  follow the scout setting too.
- Phone, email, date of birth, bookings and upcoming match places never appear.
- `/accounts/u/<username>/` for a player now redirects to the passport, so the settings can't be bypassed.

### Statistics (`player/journey.py`)

All numbers come from real records:

- **Open matches:** Taqseema records who joined and attended, ratings and MVP votes, but **no score**. Open
  matches never get wins, goals or assists, not even as zero.
- **Tournament games** (organizer-confirmed): wins, draws and losses are decided by the score. A level score
  decided on penalties counts as a draw, and the shoot-out is shown next to it.
- **Tournament events:** goals (own goals don't count), assists, cards, clean sheets and fixture MVPs.
- **Linked games:** a tournament game linked to an open match is counted **once**, with the match's ratings and
  MVP attached.
- **Played:** attended open matches, played stadium bookings (as before), and tournament games not already
  counted.
- **MVP:** open-match MVP results after voting closes, plus tournament fixture MVPs, never the same game twice.
- **Untracked numbers:** a number with no data shows «—» with a note («تنحسب من مباريات البطولات بس»), never 0.
- **Position focus:** each position highlights different numbers. Forwards: goals, assists, MVP, played.
  Midfielders: assists, goals, played, rating. Defenders: played, win rate, clean sheets, rating. Goalkeepers:
  played, clean sheets, win rate, rating.
- **Also on the passport:** the rating per month (shown only with two or more months of data), per-tournament
  numbers and how far the team went, and the last five results.
- **Wallet card:** shows the same numbers as the passport.
- **Cost:** figures are computed per request with aggregate queries. Tournament games load in a fixed number of
  queries however many there are (there's a test for this).

### Achievements (`player/achievements.py`, model `player.Achievement`)

Each rule has a key, an icon, a name, how to earn it, and a function that returns **when** it was earned from
recorded facts. To add an achievement, add one `Rule`.

| Achievement | Earned when |
|---|---|
| First match | Played 1 game |
| ٥ / ١٠ / ٢٠ / ٥٠ مباراة | Played 5, 10, 20 or 50 games |
| First win | Won a tournament game |
| First goal | Scored in a tournament game |
| Hat-trick | Scored 3 goals in one tournament game |
| أفضل لاعب | Won an MVP award |
| نجم الملاعب | Won 5 MVP awards |
| مستوى عالي | Average rating of 4.5 or more, from at least 5 ratings |
| ملتزم | 100% attendance over at least 5 games |
| Tournament champion | The player's team won a tournament |
| Tournament runner-up | The player's team lost a final |
| Top scorer | Most goals in a finished tournament (ties share it) |
| Team player | Joined a team |
| Captain | Became a team captain |
| منظم | Organized 3 matches |

- **Storage:** one row per player and key (unique constraint). The date is the date of the event: the match,
  the result or the final.
- **When awarded:** after an MVP result, after every confirmed tournament result (everyone in the tournament
  when it finishes), on the scheduled `send_notification_reminders` run (players with recent activity), and when
  the player opens their dashboard or passport.
- **Notification:** «إنجاز جديد يا بطل! 🏆 / فتحت إنجاز {name}. كفو عليك!», or «إنجاز جديد في سجلّك! 🏆» for
  top scorer.
  - Sent after commit, once per achievement (dedup key), and only when earned within `ACHIEVEMENT_NOTIFY_DAYS`
    (14). An old account's history is recorded quietly.
  - Champion, runner-up and first MVP get no extra notification, because the tournament or MVP notification
    already announces them.
  - Uses the «أدائي» category, so the player's preferences apply. A failed notification never undoes the award.
- Others see only earned achievements, and only if the player shows them.

### Match history and journey

- **`/me/matches/`** has three tabs, 12 rows a page.
  - **Upcoming:** open matches joined or waited for, with the waiting-list position, and the player's team
    fixtures.
  - **Completed:** score, result, goals, assists, cards, rating, MVP, absence.
  - **Cancelled:** with the reason.
- Rows link to the existing match or fixture page. There is no second match system.
- **The journey on the passport:** games, first game in each tournament, MVP awards, teams joined and
  achievements, newest first. Only real events, and only when history is shown.

### Dashboards

- **Player (`/me/`):** the existing home, plus goals, latest results, achievements, upcoming bookings, the latest
  notifications and more quick actions. It also adapts to what the player does:
  - Matches they organize: players joined, waiting list, links to check-in and team split.
  - Teams they captain or vice-captain: members, pending invites, team dashboard.
- **Other roles keep their existing dashboards:** organizer, provider (incoming requests, listings, reviews),
  stadium owner and scout (watchlists, notes, contact requests, trial invitations).
- **Multiple roles:** Taqseema accounts have one main role, so «multiple roles» means a player who also captains
  teams or organizes matches. The dashboard shows those sections from the player's real records. Notifications
  are decided per category by `notifications.categories.relevant`, never by the page being viewed.
- **Django Admin** is unchanged. `Achievement` is registered there (read-mostly).

### Not built, and why

- **Player verification and height:** not collected on Taqseema.
- **Scores for open matches:** not recorded, so no win/draw/loss or goals from open matches.
- **Personal-record notifications («مستواك في تصاعد»):** not added yet.
- **«جهّز حذاءك» match reminders:** already existed (`routing.reminders`) and are unchanged.
- **Apple and Google Wallet passes:** not integrated. The home-screen card works without them (see «Digital
  Player Passport»).

### Migrations, commands and tests

```bash
python manage.py migrate        # accounts.0007_passport_privacy, notifications.0006_achievement_kind, player.0001_achievements
python manage.py send_notification_reminders   # also awards achievements for recent activity (cron, every 15 minutes)
python manage.py test player accounts wallet
```

There are no new environment variables. `ACHIEVEMENT_NOTIFY_DAYS` is optional and defaults to 14.

---

## Testing, Polish & Release (Phase 8)

Phase 8 tests the whole platform role by role and polishes it for the demonstration. The full results are in
[`docs/QA_REPORT.md`](QA_REPORT.md) and the presentation script in [`docs/DEMO.md`](DEMO.md).

### Running the checks

```bash
python manage.py test --parallel 4          # 795 tests
python manage.py check
python manage.py makemigrations --check --dry-run
DEBUG=False ALLOWED_HOSTS=your.domain python manage.py check --deploy
```

The end-to-end scenarios (booking → owner approval → notification, and open match → waiting list → promotion) are in
`accounts/test_e2e.py`. Release checks (appearance, role rules, passport links, homepage media, admin private files,
per-page caching) are in `accounts/test_release.py`.

### Appearance: light and dark themes

- **Themes:** «ليلي» (dark, the default and original look), «نهاري» (light), «أخضر الملعب», «رملي», and
  «حسب جهازي» (follows the phone or computer setting).
- **Where to change it:** the «◐ المظهر» page in every role's menu (`/accounts/appearance/`), or the selector in the
  footer.
- **Saving:** signed-in users keep the choice on their profile (`Profile.theme`), so it follows them to every
  device. Visitors keep it in the browser (`localStorage`). A small script in `<head>` applies the theme before
  the page paints, so it doesn't flash.
- **Photo and video sections stay dark in every theme** so text over photos stays readable.
- **Migration:** `accounts.0008_profile_theme`.

### Homepage video and stadium photos

- **The homepage banner** plays three short, silent football clips one after another, each with a poster image.
  Visitors can pause the clips or jump between them.
  - The clips don't play when the device asks for reduced motion or data saving, or when the banner is off screen.
  - A clip that fails to load is skipped.
  - The banner has three buttons: دوّر مباراتك الجاية, استكشف الملاعب and انضم للمجتمع.
- **Licensing:** every image and clip is stored in the project; nothing is linked from another site.
  - Sources are Wikimedia Commons (CC BY, CC BY-SA) and Unsplash (Unsplash License). The stadium photos are of
    pitches in Saudi Arabia.
  - Authors and licenses are listed in `static/video/CREDITS.md`, `static/img/home/CREDITS.md`,
    `stadiums/demo_media/CREDITS.md` and on the public page `/credits/`.
- **Demo stadium covers:** `seed_demo` gives demo stadiums photos of pitches in Saudi Arabia
  (`stadiums/demo_media/`). It fills only an empty cover or one the seed put there itself, and only on demo
  accounts' stadiums, so photos uploaded by owners are never replaced. A stadium without a cover shows `static/img/stadium-fallback.jpg`.

### Logo, homepage and role cards

- **Name:** «تقسيمة» (Taqseema), the word for splitting the players into two sides before a friendly game.
  The tagline is «جمّع الربع، وابدأ التقسيمة.» Code names (folders, the `kammelna.test` demo emails) are unchanged.
- **Logo:** a ring of six players around a ball, with the sixth player in mint: the one who completes the team.
- **Page-change screen** (`templates/partials/loader.html`, the loader block in `site.css` and `site.js`): when a
  link or form inside the site opens another page, the logo's six players light up one by one, the mint sixth
  completes the team and the ball pulses. In step with them, a shine sweeps across «تقسيمة» and six bars under it
  fill in. It waits 140 ms before showing, so fast pages never flash it. It stays up on the new page until that page
  has loaded. It is skipped for new tabs, modifier-clicks, downloads, links to another part of the same page and
  `data-no-loader`. With «reduce motion» on, the logo is shown still.
  - The SVG is `static/img/logo-mark.svg`. The app icons are drawn from the same design in `wallet/images.py`.
- **Light/dark switch:** in the navbar on every page. Signed-in users keep their choice on their account. The other
  themes are on the «◐ المظهر» page.
- **Homepage:** shows real data:
  - a match being played right now;
  - the latest tournament results;
  - live counts of stadiums, players, matches and cities;
  - this week's open matches by city, in tabs;
  - a table of Taqseema teams built from tournament results.
- **Role cards:** each card goes to `/accounts/go/<area>/`:
  - Signed in with that kind of account: the card opens its area.
  - Visitors: the login page, which returns them to the area afterwards.
  - Signed in with another kind of account: a page that says the area belongs to another account type, with buttons
    to sign out and in with the right account, or to go back to their own dashboard.
  - The area itself still checks permissions on the server.

### Football pitches only

Taqseema lists football pitches only; indoor futsal halls are not supported:

- **Removed choices:** «صالة مغطاة» (surface) and «صالات» (sport). Migrations: `*_football_only`.
- **Old kit designs:** designs saved with the futsal sport still open, as football.

### Ready-made kits

The jersey designer has 14 ready-made kits:

- **Six** recall well-known Saudi kits and **eight** recall international kits, through colours and patterns only.
- **Crests and sponsors:** original, built-in crests and made-up sponsor names. No club's badge and no sponsor's
  trademark is used.
- **Using one:** pick it on the kits page (`/kits/`), open `/kits/new/?preset=<id>`, or choose it inside the editor;
  then change anything. The team name and number already typed are kept.

### Demo league

`seed_demo` also builds a demo league (`player/league_demo.py`) across 12 cities:

| Data | Amount |
|---|---|
| Players | 240 (male names) |
| Teams | 48, each with a kit |
| Stadiums | 24, with photos of pitches in Saudi Arabia |
| Matches | Played matches with ratings and MVP votes, upcoming open matches, and a few being played right now |
| Tournaments | 12: finished, ongoing and open for registration |
| Stadium reviews | Yes |

Every account it makes is a demo account (`demo_lg_…`, `@kammelna.test`, no usable password). Running
`seed_demo` again changes nothing.

**Homepage video:** no freely licensed footage of the Saudi Pro League was found, and broadcast footage needs the
rights holder's permission. The banner keeps its licensed clips (`static/video/`). To use licensed league footage,
add the files there and list them in `HERO_CLIPS` in `stadiums/views.py`.

### Who sees what

Every role has its own menu. The server enforces every rule; hiding a link is not treated as protection.

| Role | Home | Can do | Gets refused |
|---|---|---|---|
| Player | `/me/` | Book, join matches, join or create teams, passport, marketplace | Owner, scout and organizer areas |
| Stadium owner | `/owner/` | Stadiums, slots, bookings, reports | Booking as a player, teams, scout area |
| Organizer | `/me/` (organizer desk) | Tournaments, fixtures, results | Player-only actions, owner and scout areas |
| Provider | `/me/` (provider desk) | Listings, requests, reviews | Player-only actions, owner and scout areas |
| Scout | `/scouting/` | Discovery, watchlists, contact requests | Booking, joining matches or teams, private passports |
| Admin | `/admin/` | Moderation | — |

A captain is a player with a team role. Photographers, commentators and referees are players with a
professional profile. Each account has one main role; there are no combined accounts.

### Django Admin

- Search, filters and date navigation on the main models.
- **Read-only screens:** scouting privacy settings, blocks, alerts, MVP votes and ratings.
  Admins can still delete them for moderation.
- **Scouting audit log:** append-only.
- **Private files:** recordings, jerseys and portfolio originals show as «ملف خاص», with no download link.
- **Not in the admin:** scouts' private notes.

### Production settings

When `DEBUG=False`:

- **Always on:** HTTPS redirect, secure cookies and HSTS (1 hour by default).
- **Off by default:**
  - `SECURE_HSTS_INCLUDE_SUBDOMAINS` and `SECURE_HSTS_PRELOAD`. Turn them on only once every subdomain serves
    HTTPS.
  - `SECURE_PROXY_SSL_HEADER`. Set it to `1` behind a proxy that terminates TLS.
- **Environment variables:** all of these settings are listed, commented out, in `.env.example`.
- **Static files:** run `python manage.py collectstatic`, which collects them into `staticfiles/`. Serve that
  folder with the web server.
- **Not verified:** the production deployment itself (domain, HTTPS certificate, live email, SMS and payments).
  See the QA report.

---
