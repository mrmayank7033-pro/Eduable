"""Milestone badges. Two kinds: lessons finished, and time spent learning.

Time is counted on the server and can never run ahead of the clock (see /api/student/heartbeat in app.py).
"""

MINUTE = 60

BADGES = [
    # kind, threshold (lessons, or seconds), tier 1..6 (colour), name, what it means
    {"key": "lessons-1", "kind": "lessons", "n": 1, "tier": 1, "name": "First Page", "blurb": "Finish your first lesson."},
    {"key": "lessons-3", "kind": "lessons", "n": 3, "tier": 2, "name": "Page Turner", "blurb": "Finish 3 lessons."},
    {"key": "lessons-5", "kind": "lessons", "n": 5, "tier": 3, "name": "Bookworm", "blurb": "Finish 5 lessons."},
    {"key": "lessons-10", "kind": "lessons", "n": 10, "tier": 4, "name": "Chapter Champ", "blurb": "Finish 10 lessons."},
    {"key": "lessons-25", "kind": "lessons", "n": 25, "tier": 5, "name": "Library Legend", "blurb": "Finish 25 lessons."},
    {"key": "hours-15m", "kind": "hours", "n": 15 * MINUTE, "tier": 1, "name": "Warm-up", "blurb": "Learn for 15 minutes."},
    {"key": "hours-1", "kind": "hours", "n": 60 * MINUTE, "tier": 2, "name": "One Hour In", "blurb": "Learn for 1 hour."},
    {"key": "hours-3", "kind": "hours", "n": 180 * MINUTE, "tier": 3, "name": "Steady Reader", "blurb": "Learn for 3 hours."},
    {"key": "hours-5", "kind": "hours", "n": 300 * MINUTE, "tier": 4, "name": "Five-Hour Focus", "blurb": "Learn for 5 hours."},
    {"key": "hours-10", "kind": "hours", "n": 600 * MINUTE, "tier": 5, "name": "Ten-Hour Titan", "blurb": "Learn for 10 hours."},
    {"key": "hours-25", "kind": "hours", "n": 1500 * MINUTE, "tier": 6, "name": "Marathon Mind", "blurb": "Learn for 25 hours."},
]
BY_KEY = {b["key"]: b for b in BADGES}


def fmt_time(seconds):
    """'1 h 20 min', '12 min', or 'Under a minute'."""
    seconds = max(0, int(seconds or 0))
    minutes = seconds // 60
    if minutes < 1:
        return "Under a minute" if seconds else "0 min"
    h, m = divmod(minutes, 60)
    if h and m:
        return f"{h} h {m} min"
    return f"{h} h" if h else f"{m} min"


def progress(badge, finished, seconds):
    """How far along a badge is: (done_amount, fraction 0..1, human text)."""
    have = finished if badge["kind"] == "lessons" else seconds
    frac = min(1.0, have / badge["n"]) if badge["n"] else 1.0
    if badge["kind"] == "lessons":
        text = f"{min(finished, badge['n'])} of {badge['n']} lessons"
    else:
        text = f"{fmt_time(min(seconds, badge['n']))} of {fmt_time(badge['n'])}"
    return have, frac, text


def reached(finished, seconds):
    """Keys of every badge these totals have earned."""
    return [b["key"] for b in BADGES if (finished if b["kind"] == "lessons" else seconds) >= b["n"]]


def next_badge(finished, seconds, earned):
    """The unearned badge that is closest to done, or None."""
    best = None
    for b in BADGES:
        if b["key"] in earned:
            continue
        _, frac, text = progress(b, finished, seconds)
        if best is None or frac > best[1]:
            best = (b, frac, text)
    return best
