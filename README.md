<div align="center">

<img src="static/img/logo-mark.svg" width="96" height="96" alt="Taqseema logo">

# تقسيمة · Taqseema

### جمّع الربع، وابدأ التقسيمة.

**Gather the crew, start the game.**

A Saudi football platform that brings players, stadium owners, tournament organizers, sports service providers and scouts together in one place.

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Django](https://img.shields.io/badge/Django-6.1-092E20?style=for-the-badge&logo=django&logoColor=white)](https://www.djangoproject.com/)
[![Tests](https://img.shields.io/badge/Tests-795_passing-19C99A?style=for-the-badge)](#-testing--quality)
[![Claude API](https://img.shields.io/badge/AI-Claude_API-7B3CFF?style=for-the-badge)](https://docs.anthropic.com/)
[![RTL](https://img.shields.io/badge/UI-Arabic_RTL-07060B?style=for-the-badge)](#-design--brand)

<img src="docs/screenshots/home.jpg" alt="Taqseema homepage" width="100%">

</div>

---

## 📑 Contents

1. [About](#-about)
2. [Roles](#-roles)
3. [Features](#-features)
4. [Screenshots](#-screenshots)
5. [Wireframes](#-wireframes)
6. [Architecture](#-architecture)
7. [UML: data model and relationships](#-uml-data-model-and-relationships)
8. [Getting started](#-getting-started)
9. [Testing & quality](#-testing--quality)
10. [Security & business rules](#-security--business-rules)
11. [Design & brand](#-design--brand)
12. [Roadmap](#-roadmap)
13. [Contributing](#-contributing)
14. [Team](#-team)

**More documentation:** [Technical reference](docs/TECHNICAL.md) · [Demo script](docs/DEMO.md) · [QA report](docs/QA_REPORT.md) · [Image credits](stadiums/demo_media/CREDITS.md)

---

## 🔵 About

**تقسيمة (Taqseema)** is the word Saudi players use for splitting into two sides before a friendly game. The platform is built around that moment: find the people, find the pitch, and play.

| The usual way | With Taqseema |
|---|---|
| Asking around for a missing player | Open matches anyone nearby can join, with a waiting list |
| Calling stadiums to ask about free hours | Live free slots, booked online and confirmed by the owner |
| Arguing over who plays with whom | A team balancer that splits players into two even sides |
| Tournaments run from a group chat | Registration, brackets, results and stats in one place |
| Hunting for a referee or photographer | One marketplace for sports services, with reviews |

The interface is in Saudi-dialect Arabic, right-to-left, and works on phones and desktops. It is football pitches only (no futsal halls).

---

## 👥 Roles

Every account has one main role. Each role has its own area. The homepage role cards send each visitor to theirs, and the server refuses another role's pages with a «هذي الصفحة مو لحسابك» page (HTTP 403). Hiding a link is never the only check.

<img src="docs/screenshots/roles.jpg" alt="Role cards on the homepage" width="100%">

<table>
<tr>
<td width="50%" valign="top">

### ⚽ Player · لاعب
Finds and joins open matches, books stadiums, joins teams and tournaments, rates players and votes MVP after a match, designs kits, and carries a **Player Passport** with stats and achievements.

**Area:** `/me/`

<img src="docs/screenshots/dash-player.jpg" alt="Player dashboard">

</td>
<td width="50%" valign="top">

### 🏟️ Stadium owner · مالك ملعب
Lists pitches with photos, hours, peak and weekend prices. Accepts or declines bookings, records attendance and payment, and follows occupancy, revenue and reviews.

**Area:** `/owner/`

<img src="docs/screenshots/dash-owner.jpg" alt="Stadium owner dashboard">

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 🏆 Tournament organizer · منظم بطولات
Creates tournaments, approves team registrations, generates knockout brackets with seeding and byes, confirms results, and hires referees, commentators and photographers.

**Area:** `/me/` (organizer desk)

<img src="docs/screenshots/dash-organizer.jpg" alt="Organizer dashboard">

</td>
<td width="50%" valign="top">

### 🛍️ Service provider · مقدم خدمات
Publishes services (photography, refereeing, commentary, kit printing, and more), answers requests with a price, blocks busy days, and builds a reputation from reviews.

**Area:** `/me/` (provider desk)

<img src="docs/screenshots/dash-provider.jpg" alt="Service provider dashboard">

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 🔭 Scout · كشّاف
Discovers players who chose to be discoverable, keeps watchlists and private notes, compares players and sends contact or trial requests. Players decide what scouts can see.

**Area:** `/scouting/`

<img src="docs/screenshots/dash-scout.jpg" alt="Scout dashboard">

</td>
<td width="50%" valign="top">

### 🛡️ Staff · الإدارة
Approves stadiums and scouts, moderates reviews, grades referee tests, and manages every model from the Django Admin. The admin is restyled to match the site: the same dark theme, colours, fonts and cut-corner buttons, and a start page with the key numbers and what is waiting for staff. Private files are only served through permission checks.

**Area:** `/admin/`

<img src="docs/screenshots/dash-admin.jpg" alt="Django admin">

</td>
</tr>
</table>

**What happens when someone opens another role's page:**

<img src="docs/screenshots/gate.jpg" alt="Not your account page" width="70%">

---

## ✨ Features

<table>
<tr>
<td width="33%" valign="top">

#### 🏟️ Stadiums & bookings
- Search by city, size, surface, price and time
- Free slots from working hours, closures and bookings
- Peak and weekend pricing
- Owner confirmation, cancellation with a reason
- Reviews with owner replies

</td>
<td width="33%" valign="top">

#### ⚽ Open matches
- Open a match from a booking
- Join, leave and an automatic waiting list
- QR check-in and no-show tracking
- Team balancer for two even sides
- Player ratings and MVP votes

</td>
<td width="33%" valign="top">

#### 🏆 Teams & tournaments
- Teams with captains and invites
- Registration windows and approval
- Knockout brackets with seeding and byes
- Scores, penalties, scorers, assists
- Standings and leaderboards

</td>
</tr>
<tr>
<td valign="top">

#### 🛍️ Services marketplace
- Photographers, referees, commentators, kit printing
- Request → quote → agreement → done
- Reviews and reports
- No payments in the app: the price is agreed between both sides

</td>
<td valign="top">

#### 🎨 Kit designer
- 14 ready-made kits inspired by Saudi and world clubs (original crests and sponsors)
- Colours, patterns, crest, sponsor, names and numbers
- Front and back preview, PNG export

</td>
<td valign="top">

#### 🪪 Player Passport
- Stats, form, achievements and match history
- Public, members-only or private
- Home-screen card with a QR code
- Six animated designs in Taqseema's colours; the QR opens the card full screen

</td>
</tr>
<tr>
<td valign="top">

#### 🤖 AI assistant (Claude API)
- Answers from Taqseema's own data with read-only tools
- Separate assistants for players, organizers and providers
- Stays on football; never invents bookings or payments

</td>
<td valign="top">

#### 🔔 Smart notifications
- In-app notification centre, email, SMS and Web Push
- Per-category preferences and quiet hours
- Installable app (PWA); notifications reach a paired Apple Watch through iOS

</td>
<td valign="top">

#### 🎙️ Sports professionals
- Photographer portfolios with albums
- Commentator and referee academies with internal skill badges
- A Taqseema referee certificate the moment a test is passed, one per field (never an official licence)
- Hiring requests and reviews

</td>
</tr>
</table>

---

## 📸 Screenshots

| Homepage (light) | Matches in your city | Page-change screen |
|---|---|---|
| <img src="docs/screenshots/home-light.jpg" alt="Homepage light"> | <img src="docs/screenshots/cities.jpg" alt="City tabs"> | <img src="docs/screenshots/loader.jpg" alt="Animated logo loader"> |
| **Stadiums** | **Stadium page and free slots** | **Open matches** |
| <img src="docs/screenshots/stadiums.jpg" alt="Stadiums"> | <img src="docs/screenshots/stadium-detail.jpg" alt="Stadium detail"> | <img src="docs/screenshots/matches.jpg" alt="Matches"> |
| **Tournament** | **Services marketplace** | **Player Passport** |
| <img src="docs/screenshots/tournament.jpg" alt="Tournament"> | <img src="docs/screenshots/market.jpg" alt="Marketplace"> | <img src="docs/screenshots/passport.jpg" alt="Player passport"> |
| **Ready-made kits** | **Kit designer** | **Sign in** |
| <img src="docs/screenshots/kits.jpg" alt="Kits"> | <img src="docs/screenshots/kit-editor.jpg" alt="Kit editor"> | <img src="docs/screenshots/login.jpg" alt="Login"> |
| **Choosing a passport design** | **Referee certificates** | |
| <img src="docs/screenshots/passport-designs.jpg" alt="Passport design picker"> | <img src="docs/screenshots/referee-license.jpg" alt="Referee certificates by field"> | |

**Scanning the passport QR:** the card opens full screen, and its background moves with the phone.

| Taqseema | Violet | Sand |
|---|---|---|
| <img src="docs/screenshots/card-signature.jpg" alt="Passport card, Taqseema design" width="260"> | <img src="docs/screenshots/card-stripes.jpg" alt="Passport card, violet design" width="260"> | <img src="docs/screenshots/card-sand.jpg" alt="Passport card, sand design" width="260"> |

<details>
<summary><b>Themes and phone layout</b></summary>

| Dark | Pitch | Sand |
|---|---|---|
| <img src="docs/screenshots/home-dark.jpg" alt="Dark theme"> | <img src="docs/screenshots/home-pitch.jpg" alt="Pitch theme"> | <img src="docs/screenshots/home-sand.jpg" alt="Sand theme"> |

| Phone: homepage | Phone: player area | Phone: owner bookings |
|---|---|---|
| <img src="docs/screenshots/mobile-home.jpg" alt="Mobile home" width="260"> | <img src="docs/screenshots/mobile-player.jpg" alt="Mobile player" width="260"> | <img src="docs/screenshots/owner-bookings-390.jpg" alt="Mobile owner" width="260"> |

</details>

All screenshots use demo data. Names of real accounts are blurred.

---

## 📐 Wireframes

Low-fidelity layouts of the main screens. The interface is right-to-left, so navigation and headings start on the right.

**1. Homepage**: video hero with the live match, what you can do in one line, city tabs and role cards.

<img src="docs/wireframes/home.svg" alt="Homepage wireframe" width="100%">

**2. Player dashboard**: side navigation, key numbers, next match and activity.

<img src="docs/wireframes/player-dashboard.svg" alt="Player dashboard wireframe" width="100%">

**3. Booking flow on a phone**: find a stadium, pick a slot, get confirmed, open it as a match.

<img src="docs/wireframes/booking-flow.svg" alt="Booking flow wireframe" width="100%">

**4. Role gate and page-change screen**

<img src="docs/wireframes/gate-and-loader.svg" alt="Role gate and loader wireframe" width="100%">

---

## 🏗️ Architecture

A server-rendered Django monolith split into focused apps. Pages are Django templates with plain CSS and JavaScript, with no front-end framework.

```mermaid
flowchart LR
    subgraph Client["Browser / installed PWA"]
        UI["Django templates<br/>site.css · site.js"]
        SW["Service worker<br/>offline + Web Push"]
    end

    subgraph Django["Django 6.1 (config/)"]
        ACC[accounts<br/>users · roles · profiles]
        STA[stadiums]
        BOO[bookings]
        OWN[owner]
        MAT[matches]
        TEA[teams]
        TOU[tournaments]
        MAR[market]
        KIT[kits]
        PRO[professionals]
        SCO[scouting]
        PLA[player]
        WAL[wallet]
        POS[posters]
        AST[assistant]
        NOT[notifications]
    end

    DB[(SQLite / PostgreSQL)]
    MEDIA[(media/ and private_media/)]
    CLAUDE{{Claude API}}
    MAIL{{Email · SMS · Web Push}}

    UI --> Django
    SW --> NOT
    Django --> DB
    Django --> MEDIA
    AST --> CLAUDE
    NOT --> MAIL
```

| App | Responsibility |
|---|---|
| `accounts` | Custom `User` with one role, profiles, sign-up and login by phone or email, role gate, appearance |
| `stadiums` | Stadiums, working hours, closures, photos, search, homepage data |
| `bookings` | Bookings, conflict checks, cancellation, stadium reviews |
| `owner` | Stadium owner dashboard: calendar, bookings, customers, finance, reviews |
| `matches` | Open matches, participants, waiting list, check-in, ratings, MVP, team balancer |
| `teams` | Teams, memberships, invites |
| `tournaments` | Tournaments, entries, brackets, fixtures, events, appearances, stats |
| `market` | Services, requests, quotes, reviews, blocked days |
| `kits` | Jersey designs, ready-made kits, validation of the design schema |
| `professionals` | Photographer, commentator and referee profiles, academies, badges, hiring |
| `scouting` | Scout profiles, player privacy, watchlists, notes, requests, audit log |
| `player` | Player dashboard, passport, journey stats, achievements, demo league |
| `wallet` | Home-screen player card and app icons |
| `posters` | Match and tournament posters drawn with Pillow |
| `assistant` | AI assistant on the Claude API with read-only tools |
| `notifications` | Notification centre, preferences, email, SMS and Web Push delivery |

```text
TAQSEEMA/
├── config/            settings, URLs, WSGI
├── accounts/  stadiums/  bookings/  owner/  matches/  teams/  tournaments/
├── market/  kits/  professionals/  scouting/  player/  wallet/  posters/
├── assistant/  notifications/
├── templates/         page templates (RTL)
├── static/            css/site.css · js/*.js · img/logo-mark.svg
├── docs/              TECHNICAL.md · DEMO.md · QA_REPORT.md · screenshots/ · wireframes/
├── requirements.txt
└── manage.py
```

---

## 🧩 UML: data model and relationships

These diagrams are drawn from the real models (62 in total). They show the main classes and how they relate. The full field lists are in each app's `models.py`.

### 1. Core overview

```mermaid
classDiagram
    direction LR
    class User {
        +username
        +phone
        +email
        +role: player, stadium_owner, organizer, provider, scout
        +home_url()
    }
    class Profile {
        +city
        +position
        +preferred_foot
        +skill_level
        +theme
        +passport_visibility
    }
    class Stadium {
        +name
        +city
        +size
        +surface
        +price_per_hour
        +status
    }
    class Booking {
        +reference
        +start
        +end
        +total_price
        +status
        +attendance
    }
    class Match {
        +title
        +start
        +level
        +capacity
        +status
    }
    class Team {
        +name
        +city
        +formation
        +is_open
    }
    class Tournament {
        +name
        +format
        +starts_on
        +status
    }
    class Service {
        +category
        +title
        +pricing
        +price
    }
    class ProfessionalProfile {
        +kind
        +display_name
        +city
    }
    class ScoutProfile {
        +organization
        +verification
    }

    User "1" -- "1" Profile : has
    User "1" --> "*" Stadium : owns
    User "1" --> "*" Booking : books
    Stadium "1" --> "*" Booking : receives
    Booking "1" -- "0..1" Match : opened as
    User "1" --> "*" Match : organizes
    User "1" --> "*" Team : captains
    User "1" --> "*" Tournament : organizes
    Team "1" --> "*" Tournament : enters (Entry)
    User "1" --> "*" Service : provides
    User "1" --> "*" ProfessionalProfile : works as
    User "1" -- "0..1" ScoutProfile : scouts as
```

### 2. Stadiums, bookings and matches

```mermaid
classDiagram
    direction LR
    class Stadium
    class WorkingHours {
        +weekday
        +opens_at
        +closes_at
        +is_closed
    }
    class Closure
    class StadiumPhoto
    class Booking
    class Review {
        +overall
        +cleanliness
        +pitch
        +facilities
        +reply
    }
    class Match
    class Participant {
        +status: joined, waiting, left, removed
        +side
        +checkin_code
        +no_show
    }
    class PlayerRating {
        +score 1..5
        +comment
    }
    class MvpVote
    class User

    Stadium "1" *-- "7" WorkingHours
    Stadium "1" *-- "*" Closure
    Stadium "1" *-- "*" StadiumPhoto
    Stadium "1" --> "*" Booking
    Booking "1" -- "0..1" Review : reviewed by player
    Booking "1" -- "0..1" Match
    Match "*" --> "1" Stadium
    Match "1" *-- "*" Participant
    Participant "*" --> "1" User : player
    Match "1" *-- "*" PlayerRating
    PlayerRating "*" --> "1" User : rater
    PlayerRating "*" --> "1" User : rated
    Match "1" *-- "*" MvpVote
    MvpVote "*" --> "1" User : voter / nominee
```

### 3. Teams and tournaments

```mermaid
classDiagram
    direction LR
    class Team
    class Membership {
        +role: captain, vice, player
        +joined_at
    }
    class Invite
    class Tournament
    class Entry {
        +status: pending, approved, rejected, withdrawn
        +seed
    }
    class Fixture {
        +round
        +slot
        +home_score
        +away_score
        +penalties
        +is_bye
        +walkover
    }
    class FixtureEvent {
        +kind: goal, own_goal, yellow, red
        +minute
    }
    class Appearance
    class TournamentLog
    class JerseyDesign {
        +template
        +config (JSON)
        +visibility
    }
    class User

    Team "1" *-- "*" Membership
    Membership "*" --> "1" User : player
    Team "1" *-- "*" Invite
    Team "1" --> "*" JerseyDesign
    Tournament "1" *-- "*" Entry
    Entry "*" --> "1" Team
    Tournament "1" *-- "*" Fixture
    Fixture "*" --> "0..1" Entry : home
    Fixture "*" --> "0..1" Entry : away
    Fixture "*" --> "0..1" Entry : winner
    Tournament "*" --> "0..1" Entry : champion
    Fixture "1" *-- "*" FixtureEvent
    FixtureEvent "*" --> "1" User : scorer / assist
    Fixture "1" *-- "*" Appearance
    Tournament "1" *-- "*" TournamentLog
```

### 4. Marketplace, professionals and scouting

```mermaid
classDiagram
    direction LR
    class User
    class Service
    class ServiceRequest {
        +needed_on
        +estimated_price
        +agreed_price
        +status
    }
    class ServiceQuote
    class ServiceReview {
        +rating
        +quality
        +punctuality
        +communication
    }
    class ProfessionalProfile
    class ProRequest
    class ProReview
    class BadgeAward
    class ScoutProfile
    class PlayerPrivacy {
        +discoverable
        +show_stats
        +accept_contact
        +accept_trials
    }
    class Watchlist
    class WatchEntry
    class ScoutingNote
    class ScoutRequest

    User "1" --> "*" Service : provider
    Service "1" --> "*" ServiceRequest
    ServiceRequest "*" --> "1" User : requester
    ServiceRequest "1" *-- "*" ServiceQuote
    ServiceRequest "1" -- "0..1" ServiceReview
    ServiceRequest "*" --> "0..1" JerseyDesign : design
    User "1" --> "*" ProfessionalProfile
    ProfessionalProfile "1" --> "*" ProRequest
    ProRequest "1" -- "0..1" ProReview
    User "1" --> "*" BadgeAward
    User "1" -- "0..1" ScoutProfile
    User "1" -- "1" PlayerPrivacy
    ScoutProfile .. Watchlist : keeps
    Watchlist "1" *-- "*" WatchEntry
    WatchEntry "*" --> "1" User : player
    ScoutingNote "*" --> "1" User : about player
    ScoutRequest "*" --> "1" User : to player
```

### 5. Booking sequence

```mermaid
sequenceDiagram
    actor P as Player
    participant W as Taqseema
    participant DB as Database
    actor O as Stadium owner
    P->>W: Pick a free slot on the stadium page
    W->>DB: Lock and check for overlapping bookings
    DB-->>W: Slot is free
    W->>DB: Create Booking (pending)
    W-->>O: Notification: new booking request
    O->>W: Accept
    W->>DB: Booking confirmed
    W-->>P: Notification + email: booking confirmed
    P->>W: Open the booking as a match
    W->>DB: Create Match linked to the Booking
```

---

## ⚙️ Getting started

### Prerequisites

- Python 3.12+
- Git and pip

### 1. Clone and set up

```bash
git clone https://github.com/OWNER-USERNAME/TAQSEEMA.git
cd TAQSEEMA

python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure the environment

Copy `.env.example` to `.env` and fill in your own values:

```env
SECRET_KEY=your-secret-key
DEBUG=True
SITE_URL=http://127.0.0.1:8000
# Email (without EMAIL_BACKEND, emails are printed in the terminal)
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.example.com
EMAIL_HOST_USER=no-reply@example.com
EMAIL_HOST_PASSWORD=your-smtp-password
# SMS: console (default), unifonic or taqnyat
SMS_BACKEND=console
# AI assistant (Claude API)
ANTHROPIC_API_KEY=your-anthropic-api-key
```

> **Never commit your real `.env` or any API key.**

### 3. Database and admin

```bash
python manage.py migrate
python manage.py createsuperuser
```

### 4. Demo data (optional, development only)

```bash
python manage.py seed_demo
```

This creates one demo account per role: `demo_player`, `demo_owner`, `demo_organizer`, `demo_provider` and `demo_scout`. It also creates a demo league across 12 Saudi cities: players, teams, stadiums, finished, upcoming and live matches, tournaments, kits and services. The command prints the shared demo password. Running it again changes nothing. It never touches real accounts.

### 5. Run

```bash
python manage.py runserver
```

Open **http://127.0.0.1:8000/**

---

## ✅ Testing & quality

```bash
python manage.py test --parallel 4               # 795 tests
python manage.py check
python manage.py makemigrations --check --dry-run
DEBUG=False python manage.py check --deploy
```

| Area | What is covered |
|---|---|
| Permissions | Every role's pages, the role gate, private files, owner-only actions |
| Business rules | Booking overlaps, cancellation windows, waiting list promotion, rating and MVP eligibility, tournament registration and brackets |
| Notifications | Categories, preferences, quiet hours, email, SMS and push delivery |
| AI | The assistant's tools, prompts and refusals, with the API mocked |
| UI | Responsive layouts at 360–1440 px in all themes, link crawl for every role |

Details and results are in [docs/QA_REPORT.md](docs/QA_REPORT.md).

**Readiness:** development-ready and demo-ready. Production needs real email/SMS providers, PostgreSQL, HTTPS settings and a review of the two intentional `check --deploy` warnings described in the QA report.

---

## 🔐 Security & business rules

- **Role-based access on the server:** every view checks the role and ownership. Hiding a link is never the check.
- **Bookings:** overlapping bookings are blocked inside a database transaction, and dates are checked against working hours and closures.
- **Matches:** no double joining, automatic waiting list promotion, and secure QR check-in codes.
- **Reviews and votes:** only players who took part can rate or vote, once.
- **Privacy:** players choose what the passport and scouts can see. Scout actions are written to an audit log. Private files are never served by a public URL.
- **Secrets:** read from the environment only and never stored in the repository.
- **No payments:** the app never takes or claims a payment.

---

## 🎨 Design & brand

<div align="center">

| | Role | Hex |
|:---:|---|:---:|
| <img src="https://dummyimage.com/32x32/7B3CFF/7B3CFF.png" width="32" alt="Violet"> | Violet: brand, primary actions | `#7B3CFF` |
| <img src="https://dummyimage.com/32x32/19F2B4/19F2B4.png" width="32" alt="Mint"> | Mint: the player who completes the team, highlights | `#19F2B4` |
| <img src="https://dummyimage.com/32x32/07060B/07060B.png" width="32" alt="Night"> | Night: dark background | `#07060B` |
| <img src="https://dummyimage.com/32x32/FFC94D/FFC94D.png" width="32" alt="Gold"> | Gold: awards, attention | `#FFC94D` |
| <img src="https://dummyimage.com/32x32/FF2E55/FF2E55.png" width="32" alt="Red"> | Red: live, errors | `#FF2E55` |

</div>

- **Logo:** six players in a ring around the ball. The sixth, in mint, is the one who completes the team.
- **Page-change screen:** when a page opens, the six players light up one by one, and «تقسيمة» shines on the same beat. With «reduce motion» on, the logo stays still.
- **Themes:** dark (default), light, pitch, sand, or follow the system. Switch from the navbar.
- **Type:** Alexandria for headings, IBM Plex Sans Arabic for text, Oswald for numbers.
- **Media:** stadium photos are freely licensed and credited on `/credits/`. There is no broadcast footage.

---

## 🗺️ Roadmap

| Phase | Scope | Developer | Day | Date | Status |
|---|---|---|---|---|:---:|
| 1 | Foundation, accounts, roles and profiles | Murad Al Shehri | Monday | 14 Dec 2026 | ✅ |
| 2 | Stadium marketplace and bookings | Mustafa Al Ali | Tuesday | 15 Dec 2026 | ✅ |
| 3 | Open matches, waiting list, QR check-in, ratings, MVP | Murad Al Shehri | Tuesday | 15 Dec 2026 | ✅ |
| 4 | Team balancer, AI assistant, posters | Mustafa Al Ali | Wednesday | 16 Dec 2026 | ✅ |
| 5 | Teams, tournaments, organizer area, sports professionals | Murad Al Shehri | Wednesday | 16 Dec 2026 | ✅ |
| 6 | Sports services marketplace and kit designer | Mustafa Al Ali | Thursday | 17 Dec 2026 | ✅ |
| 7 | Player Passport, stats, achievements and dashboards | Murad Al Shehri · Mustafa Al Ali | Thursday | 17 Dec 2026 | ✅ |
| 8 | Testing, performance, responsive polish, admin, docs and demo | Murad Al Shehri · Mustafa Al Ali | Friday | 18 Dec 2026 | ✅ |
| 9 | Referee certificates, passport designs, admin restyle, homepage, menus and player area polish | Murad Al Shehri · Mustafa Al Ali | Sunday | 20 Dec 2026 | ✅ |

**Next:** online payments · real-time chat · live match updates · native mobile apps · personalised recommendations.

---

## 🤝 Contributing

We use the **fork and pull request** workflow.

```bash
git clone https://github.com/YOUR-USERNAME/TAQSEEMA.git
cd TAQSEEMA
git remote add upstream https://github.com/OWNER-USERNAME/TAQSEEMA.git

git checkout -b feature/your-feature-name
# ...make and test your changes...
git commit -m "Add stadium booking filters"
git push origin feature/your-feature-name
```

Then open a pull request against `main`. To stay up to date: `git fetch upstream && git merge upstream/main`.

**Guidelines**
- Never commit directly to `main`. Use descriptive branch names and focused commits.
- Include migrations with model changes, and never delete existing migrations.
- Run the tests before opening a pull request.
- Never commit `.env`, virtual environments or local databases.

---

## 👥 Team

| Member | Role |
|---|---|
| Mustafa Osama Al Ali | Developer |
| Murad Musa Al Shehri | Developer |

Taqseema is a collaborative software engineering project: a practical sports platform built with Django, database design, modern web technologies and AI features.

---

<div align="center">

<img src="static/img/logo-mark.svg" width="48" alt="">

**تقسيمة · جمّع الربع، وابدأ التقسيمة.**

*Built for the love of the game.*

</div>
