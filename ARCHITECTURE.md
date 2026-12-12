# Eduable: how the front end and back end connect

## What exists today

```
 Teacher browser                     Flask app (app.py)                    SQLite (eduable.db)
 ----------------                    ------------------                    -------------------
 HTML pages (Jinja)  <--- GET ---    page routes (/dashboard, /lessons)    teachers
 app.js / create.js  --- JSON --->   /api/*  (CSRF token + session)        lessons
                                     inference.adapt()  --->  language     students
 Student browser                     model (or rules fallback)             lesson_progress
 ----------------
 HTML pages (Jinja)  <--- GET ---    /join, /student, /student/<id>
 student.js          --- JSON --->   /api/student/prefs, /api/student/progress
 browser speech API  (reads aloud on the student's own device)
```

Two ways the browser talks to the server:

1. **Page loads (GET).** Flask fills a Jinja template with data from SQLite and sends finished HTML.
   Used for every screen. No JavaScript is needed to see a page.
2. **JSON calls (fetch).** JavaScript sends a small JSON body to an `/api/...` route and gets JSON back.
   Used for things that should not reload the page: adapting text, saving settings, saving reading progress.

Every write sends an `X-CSRF-Token` header. The token sits in a `<meta>` tag and `app.js` adds it to each call.
Identity is a signed session cookie: `tid` for a teacher, `sid` for a student. A student cookie never works on teacher routes.

## Student join (the part you asked about)

1. Teacher signs up, the server makes a 6-character code (`ABC-123`) and stores it on the teacher row.
2. Student opens `/join`, types name, class, code.
3. Server normalises the code (any case, dash or not), looks up the teacher, creates or finds the student row
   (same name + class = same student) and sets `sid` in the session.
4. Every student request reads `sid`, loads that student, and only ever queries lessons where
   `lessons.teacher_id = students.teacher_id AND approved = 1`.

Guards: 8 wrong codes per IP per 10 minutes blocks joining; teacher can remove a student and regenerate the code;
max 300 students per teacher; the `next` redirect only accepts `/student` paths.

## API reference (what is built)

| Method | Path | Who | Purpose |
|---|---|---|---|
| POST | /join | student | name + class + code, starts student session |
| GET | /student | student | lesson list, resume card |
| GET | /student/<id> | student | reader (own teacher, approved lessons only) |
| GET | /student/settings | student | reading settings with live sample |
| POST | /api/student/prefs | student | save font, size, spacing, colours, speed, focus mode |
| POST | /api/student/progress | student | save sentence position, mark finished; returns any new badges |
| POST | /api/student/heartbeat | student | credit learning time (server caps it at real elapsed time); returns new badges |
| GET | /student/profile | student | badge collection, totals, avatar colour |
| DELETE | /api/students/<id> | teacher | remove a student from the class |
| POST | /api/adapt | teacher | run the language model on lesson text |
| POST/DELETE | /api/lessons... | teacher | save, approve, delete lessons |

## Badges and learning time

Tables: `students.seconds` (time learned), `students.last_beat`, `student_badges(student_id, badge, earned)`.
Rules live in `badges.py`. After every progress or heartbeat call the server compares the student's totals with the
rules, stores any new badge once, and returns it so the page can show the popup.

Time: the reader sends a heartbeat every 15 active seconds. The server credits at most the time that has really passed
since the last heartbeat, ignores heartbeats closer than 5 s, and caps one credit at 30 s. This stops a script from
claiming hours. It does not stop a student leaving a lesson open and tapping now and then, so treat time as effort, not as proof of learning.

## Ideas for the back end, in the order I would do them

1. **Student PIN (4 digits).** Today anyone with the code can type "Asha Rao, 6B" and read her progress.
   A PIN chosen at first join closes that. Cheap and worth it before a real class uses it.
2. **Per-student need.** Teacher marks a student as dyslexia or low vision; the student only sees matching
   lessons, and low-vision students start with large text and high contrast.
3. **Lesson versions.** Keep the teacher's original text beside the adapted text, so a teacher can compare or re-adapt.
   Needed to prove the tool did not change facts.
4. **Audio on the server.** Browser speech is free but varies by device and has weak Indian-language voices.
   A text-to-speech service that returns an audio file (cached per lesson) gives every student the same voice and
   is the route to Kannada and Hindi.
5. **Kannada.** Needs a prompt written and tested for Kannada, a Kannada voice, and a readability check that is
   not the English Flesch-Kincaid score.
6. **Real-time class view.** A teacher screen that shows who is reading what now. Start with polling every 10 s;
   websockets are not worth it at this scale.
7. **Move off SQLite and `python app.py`.** PostgreSQL, gunicorn behind nginx, HTTPS, daily backups.
   The in-memory rate limits must move to Redis or the database once there is more than one process.
8. **Privacy.** These are children. Store the minimum (name, class), publish a data policy, get school consent,
   and decide what is deleted when a teacher leaves. In India, the DPDP Act 2023 rules on children's data apply.

## Honest limits

- The server stores progress per sentence, not per word. It does not measure comprehension.
- "Finished" means the student pressed the button, not that they understood.
- Browser read-aloud quality depends on the student's device. It has not been tested with Kannada.
