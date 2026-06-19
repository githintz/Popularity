"""A realistic sample dataset used by the /demo endpoint.

This lets the frontend (and reviewers) exercise the full visualization even
when live scraping is blocked by Google (rate limiting, consent walls, or a
sandboxed network). It mimics a busy downtown coffee shop: morning + lunch
peaks on weekdays, a lazier late-morning bump on weekends.
"""

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _weekday_curve() -> list[int]:
    # index = hour 0..23
    return [0, 0, 0, 0, 0, 0, 8, 22, 55, 78, 62, 70,
            92, 85, 60, 48, 52, 66, 45, 28, 16, 8, 0, 0]


def _friday_curve() -> list[int]:
    return [0, 0, 0, 0, 0, 0, 10, 28, 60, 82, 68, 74,
            95, 88, 66, 55, 60, 78, 84, 70, 52, 34, 18, 6]


def _weekend_curve() -> list[int]:
    return [0, 0, 0, 0, 0, 0, 0, 6, 20, 48, 74, 88,
            96, 90, 76, 64, 58, 50, 44, 36, 30, 22, 12, 4]


def sample_payload() -> dict:
    week = [
        _weekday_curve(),  # Mon
        _weekday_curve(),  # Tue
        _weekday_curve(),  # Wed
        _weekday_curve(),  # Thu
        _friday_curve(),   # Fri
        _weekend_curve(),  # Sat
        _weekend_curve(),  # Sun
    ]
    return {
        "name": "The Daily Grind Coffee (demo data)",
        "url": "https://maps.google.com/?demo",
        "days": DAYS,
        "popular_times": week,
        "demo": True,
    }
