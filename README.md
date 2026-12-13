# Klase: Learning Management System

Klase is a web-based learning management system where instructors run courses and students enroll, submit work, take quizzes and study together. A separate administration area covers accounts, courses, moderation and support. It was built for **Information Management 2** at Cebu Institute of Technology – University (CSIT327, Group 7, BSIT 3) and covers the full cycle from requirements and design to a working Django app.

## Features

**For students**
- Register, log in, recover a forgotten password, and manage a profile with a photo and password
- Enroll in courses with a course key and withdraw from them
- View announcements, materials and assignments, and submit assignment files before the deadline
- Take quizzes and see the results
- See grades across all courses, with a calendar and a planner for tasks and deadlines
- Study with flashcard decks and join study groups
- Join course discussions, message instructors and get notifications
- Open support tickets

**For instructors**
- Create, edit and delete courses
- Post announcements with a rich-text editor and upload course materials
- Create assignments with a deadline and a maximum mark, and grade each submission
- Build, publish and review quizzes
- Use the gradebook, a students overview (with CSV export) and course analytics
- Message students, take part in discussions and open support tickets
- Instructor accounts are created by an administrator

**For administrators**
- A dedicated administration area at `/manage/` with its own sign-in:
  - users, with CSV export, detail pages, and suspend and restore
  - courses, with instructor assignment and unenrolling
  - departments, programs, terms and sections
  - content moderation, support tickets, reports and a login activity log
- The Django admin at `/admin/` for low-level data, such as creating instructors

**Across the app**
- Course search and dashboards for each role
- Friendly error pages with a short error ID, and a maintenance mode
- Sign-in rate limits, and an idle timeout for administrators
- Uploaded files are removed from storage when their assignment, submission or material is deleted

## Tech stack

| Area | Tools |
|---|---|
| Backend | Python 3.12, Django 5.1 |
| Database | SQLite for local development, PostgreSQL through `DATABASE_URL` in production |
| Frontend | Django templates, Bootstrap, custom CSS |
| Rich text | django-froala-editor, with nh3 for sanitizing |
| Files and images | Pillow, django-cleanup, optional Vercel Blob storage |
| Static files | WhiteNoise |
| Hosting | Vercel |

## Planning and design documents

The project was planned and designed before it was built. The documents are part of this repository or linked from it.

| Document | Where |
|---|---|
| Functional requirements | [`FunctionalRequirements.docx`](FunctionalRequirements.docx) in this repository |
| Gantt chart | [`Project Gantt Chart.xlsx`](Project%20Gantt%20Chart.xlsx) in this repository, also on [Google Sheets](https://docs.google.com/spreadsheets/d/1DcrNyWu0C5bChdr00rlghfwas8pG24TgNMvCMtA2_tY/edit?gid=0#gid=0) |
| Entity relationship diagram | [Figma board](https://www.figma.com/board/UQNcDgun2TJrc0eVdP9ABQ/ERD--(LEARNING-MANAGEMENT-SYSTEM)?node-id=0-1&t=Ux4GpxGwlumqt3Dj-1) |
| UI/UX design | [Figma file](https://www.figma.com/design/Ckwwg8ZgcVIjSnhG7iSwuW/Klase?node-id=0-1&t=pzWP1kOPiEt2Ndh6-1) |

The UI follows the "Redesign" frames in the Figma design file, not the original UI/UX file above. A few designs have no matching screen yet. The known gaps are listed in the descriptions of pull requests [#54](https://github.com/Mr-cmd-pip/Klase/pull/54) and [#55](https://github.com/Mr-cmd-pip/Klase/pull/55).

## Original functional requirements

1. **User authentication:** students register with a username, email and password and can log in and out. Instructors are created by an administrator and can log in and out.
2. **Course management:** instructors create, update and delete courses with a title, description and other details.
3. **Enrollment management:** students view available courses, enroll in a course and withdraw from it.
4. **Assignment submission:** students submit assignments in different formats, such as documents or code files. Instructors view and download submissions, grade them and give feedback.
5. **Discussion forum:** students and instructors post and reply in course discussions.

The app has grown well beyond these five. The feature list above is the current scope.

## Data model

Each app defines its own models:

| App | Models |
|---|---|
| `main` | Student, Instructor, Course, Announcement, Assignment, Material, Submission |
| `discussion` | StudentDiscussion, InstructorDiscussion |
| `quizzes` | Quiz, Question, Choice, Attempt, Answer |
| `flashcards` | Deck, Card |
| `planner` | Task |
| `studygroups` | Group, Membership, Post |
| `messaging` | Message |
| `support` | Ticket, Reply |
| `academics` | Department, Program, Term, Section |
| `throttle` | FailedLogin, AdminLoginEvent |

A student can submit once per assignment.

## Getting started

### Requirements

- Python 3.12 (the version in `.python-version`). Django 5.1 needs Python 3.10 or newer, so on macOS the built-in `python3`, which is 3.9, is too old. Install a newer one, for example with `uv` or `pyenv`.
- pip

### Run locally

The Django project lives in `Klase/Klase/` inside this repository. Run the commands below from there.

1. Create and activate a virtual environment.

   Windows:
   ```bash
   python -m venv .venv
   .venv\Scripts\activate
   ```

   macOS or Linux:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

2. Install the dependencies.
   ```bash
   pip install -r requirements.txt
   ```

3. Apply the database migrations. They are committed, so you do not need `makemigrations`.
   ```bash
   python manage.py migrate
   ```

   The repository includes an old development database, `Klase/Klase/db.sqlite3`, with a few demo accounts. `migrate` upgrades it in place, so git will show it as modified. Do not commit that change. To start with an empty database instead, point `DATABASE_URL` at a new file before running `migrate`. Use an absolute path, with four slashes after `sqlite:`:
   ```bash
   export DATABASE_URL="sqlite:////absolute/path/to/local.sqlite3"
   ```

4. Create an administrator account. You need it for the administration area and to add instructors.
   ```bash
   python manage.py createsuperuser
   ```

5. Start the server.
   ```bash
   python manage.py runserver
   ```

The app runs at [http://127.0.0.1:8000/](http://127.0.0.1:8000/). The administration area is at `/manage/login/` and the Django admin is at `/admin/`. Both accept the superuser from step 4.

You do not need to set any environment variables for local development. Without `DATABASE_URL`, the app uses the local SQLite file `db.sqlite3`. Locally, debug mode is on and a development secret key is used.

### Add an instructor

Instructors cannot register on their own. Either:

- log in to the Django admin at `/admin/`, open **Instructors** and add one, or
- create a starter instructor and a sample course from the command line. The password comes from the environment and is never stored in the repository:
  ```bash
  KLASE_SEED_PASSWORD='choose-a-password' python manage.py seed_demo
  ```
  This creates `instructor@klase.example` (change it with `KLASE_SEED_EMAIL`) and a course called KLASE101 with student key `1234`.

Then log in from the app's login page with that account.

### Configuration

Settings are read from environment variables. The app does **not** load `.env` files by itself, so export the variables in your shell or set them in your host's dashboard. [`Klase/Klase/.env.example`](Klase/Klase/.env.example) lists the names, with placeholders only. Never commit real values.

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Required in production |
| `DATABASE_URL` | PostgreSQL connection string. Local development falls back to SQLite when it is unset |
| `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` | Extra hosts and trusted origins |
| `BLOB_READ_WRITE_TOKEN` | Use Vercel Blob for uploaded files |
| `SUPPORT_EMAIL` | Shown on error pages to visitors who are not signed in |
| `SITE_URL`, `EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | Password-reset email. With `SITE_URL` or `EMAIL_HOST` unset in production, no email is sent |
| `MAINTENANCE_MODE`, `MAINTENANCE_UNTIL` | Show the maintenance page. `MAINTENANCE_UNTIL` is an optional ISO time |
| `ADMIN_IDLE_MINUTES`, `ADMIN_LOGIN_IP_LIMIT`, `LOGIN_IP_LIMIT` | Admin idle timeout and sign-in rate limits |

### Run the tests and the copy check

From `Klase/Klase/`:

```bash
python manage.py test
```

From the repository root, `scripts/copy_check.py` checks the templates for spelling mistakes, UK spellings, inconsistent terms and legacy buttons. It exits with code 1 when it finds something, so it can run in CI. The dictionary check needs `pyspellchecker`. Without it, the script skips that check and says so. Run it with your virtual environment active:

```bash
pip install pyspellchecker
python scripts/copy_check.py
```

## Deploying

> **Migrations are not run on deploy.** When a release adds a migration, run `python manage.py migrate` against the production database yourself, with its `DATABASE_URL` set, as part of the release. Until you do, pages that use the new columns return a 500 error. Take a database snapshot first.

Klase is deployed on Vercel with a PostgreSQL database set through `DATABASE_URL`. Also:

- Set `SECRET_KEY` and the other variables in the project settings and mark secrets as sensitive. Debug mode is off on Vercel.
- Run the tests before deploying a change to shared styles or templates.

## Project structure

```
Klase/Klase/
├── manage.py
├── requirements.txt
├── .env.example
├── klase/             # project settings and root URLs
├── main/              # students, instructors, courses, announcements, assignments, submissions, materials, error pages
├── discussion/        # course discussion
├── quizzes/           # quizzes, attempts and results
├── gradebook/         # gradebook, students overview and analytics, student grades
├── planner/           # planner tasks and the calendar
├── flashcards/        # flashcard decks
├── studygroups/       # study groups
├── messaging/         # direct messages
├── support/           # support tickets
├── siteadmin/         # the administration area at /manage/
├── academics/         # departments, programs, terms and sections
├── throttle/          # sign-in rate limits and the admin login log
├── templates/         # landing, login, registration, dashboard, recovery and error pages
├── static/            # Bootstrap, stylesheets and icons
└── media/             # uploaded files in local development
scripts/
└── copy_check.py      # copy and spelling check for the templates
```

## Project status

Klase is a course project that is also deployed on Vercel. It is not a hardened production service. Some designs in the Figma file have no matching screen yet. See the known gaps in the descriptions of pull requests [#54](https://github.com/Mr-cmd-pip/Klase/pull/54) and [#55](https://github.com/Mr-cmd-pip/Klase/pull/55).

## Team

Cebu Institute of Technology – University, CSIT327, Group 7, BSIT 3.

| Member | Role in the repository |
|---|---|
| Matthew Rimar S. Martus | Repository owner |
| Earl Owen V. Calzada | Team member |
| Emmanuel A. Cagampang Jr. | Team member |

## License

Released under the MIT License. See the `LICENCE` file in the project folder.
