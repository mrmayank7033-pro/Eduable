# Eduable: teacher dashboard (prototype)

A web tool that helps teachers adapt lessons for students with dyslexia or low vision.
Teachers sign up and adapt lessons. Students join with a class code and read or listen.
See `ARCHITECTURE.md` for how the front end and back end connect.

## Run (Windows, Mac or Linux)

```
pip install flask
python app.py
```

Open http://127.0.0.1:5000 and sign up.
The app creates `eduable.db` and `.secret_key` next to `app.py`. Do not share or commit either file.

Tests: `python -m unittest -v`

## What works

- Sign up and log in with name, school, email and a password
- Each teacher gets a class code (for example `ABC-123`), which can be regenerated
- Create a lesson, adapt it, review the changes, save as a draft or approve
- Lessons page with Approved and Drafts filters. Approved lessons get a student link
- Instagram-style profile page
- **Login page has two tabs, Teacher and Student.** Students pick Student, then type name, class and the teacher's code (`/login`, or `/join` directly).
- **Students:** They see only their own teacher's approved lessons
- Student reader: read-aloud with sentence highlight, tap a sentence to jump, focus mode, progress saved, "finished" button
- Reading settings (saved per student, follow them to another device): 4 fonts including OpenDyslexic and Atkinson Hyperlegible,
  4 colour themes, text size, line and letter spacing, speed
- **Learn** and **Profile** sections for students. Profile has a badge collection (earned in colour, locked with progress) and a choice of avatar colour
- **Badges:** 5 for lessons finished (1, 3, 5, 10, 25) and 6 for time learned (15 min, 1, 3, 5, 10, 25 hours). A popup celebrates each new badge
- Learning time is counted on the server only while the page is visible and the student is active, and can never run ahead of the real clock
- Student pages use Atkinson Hyperlegible by default (OpenDyslexic, Verdana, Arial are one tap away)
- Teacher dashboard: class activity (active students, total learning time, badges, latest reading), students page shows time and badges
- Teacher Students page: who joined, how many lessons each finished, remove a student
- Settings: edit profile, password, class code, teaching defaults, light/dark/auto theme, delete account

## Turning on the real AI

Without a key the app uses the rule-based fallback (`rules-v1`). To use a language model:

```
# Windows (cmd)
set ANTHROPIC_API_KEY=your-key
python app.py
```

Optional: `EDUABLE_MODEL` (default `claude-haiku-5-5`), `EDUABLE_TIMEOUT` (seconds, default 30),
`EDUABLE_ADAPT_PER_HOUR` (per-teacher cap, default 30, to control cost).

How it is guarded:
- The lesson text is sent as data inside `<lesson>` tags, with instructions to ignore commands inside it
- The model must return the changes it made and anything it is unsure about. These show up as review flags
- Code checks, independent of the model, flag lost or invented numbers, lost names/terms, big length changes and sentences that are still too long
- If the model fails or returns junk, the app falls back to the rules and tells the teacher
- The teacher still has to tick "I checked this" before approving

**Not yet proven:** the model path is tested with mocked replies only. It has not been run against the live API
or checked on real Karnataka-syllabus lessons. Do that before claiming anything about quality.

## Still missing

- No Kannada or other Indian languages
- Students have no password or PIN: anyone with the code can type another student's name and class and see their progress. Add a PIN before real use
- Read-aloud uses the browser voice. Not tested with Kannada
- No password reset and no email verification
- SQLite, single process, in-memory rate limits. Fine for a demo, not for deployment

## Security notes

Password hashing (PBKDF2-SHA256), HttpOnly SameSite cookies, CSRF token on every write, login rate limit,
strict Content-Security-Policy, ownership checks on every lesson API.
Set `EDUABLE_HTTPS=1` when serving over HTTPS. Use a production server (not `python app.py`) before real use.
