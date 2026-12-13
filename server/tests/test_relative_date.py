import pytest

import datetime as dt

from bin_computer_server.relative_date import (
    DateInPastError,
    relative_date,
    next_relative_date,
)


class TestRelativeDate:

    @pytest.mark.parametrize(
        "now, then, exp",
        [
            # Same day
            (
                dt.date(2000, 1, 1),  # Sat
                dt.date(2000, 1, 1),  # Sat
                "Today",
            ),
            # Tomorrow (different weeks)
            (
                dt.date(2000, 1, 2),  # Sun
                dt.date(2000, 1, 3),  # Mon
                "Tomorrow",
            ),
            # Tomorrow (same week)
            (
                dt.date(2000, 1, 3),  # Mon
                dt.date(2000, 1, 4),  # Tue
                "Tomorrow",
            ),
            # Weekday names
            (
                dt.date(2000, 1, 1),  # Sat
                dt.date(2000, 1, 3),  # Mon
                "Monday",
            ),
            (
                dt.date(2000, 1, 1),  # Sat
                dt.date(2000, 1, 4),  # Tue
                "Tuesday",
            ),
            (
                dt.date(2000, 1, 1),  # Sat
                dt.date(2000, 1, 5),  # Wed
                "Wednesday",
            ),
            (
                dt.date(2000, 1, 1),  # Sat
                dt.date(2000, 1, 6),  # Thu
                "Thursday",
            ),
            (
                dt.date(2000, 1, 1),  # Sat
                dt.date(2000, 1, 7),  # Fri
                "Friday",
            ),
            (
                dt.date(2000, 1, 2),  # Sun
                dt.date(2000, 1, 8),  # Sat
                "Saturday",
            ),
            (
                dt.date(2000, 1, 3),  # Mon
                dt.date(2000, 1, 9),  # Sun
                "Sunday",
            ),
            # Next week
            (
                dt.date(2000, 1, 5),  # Wed
                dt.date(2000, 1, 12),  # Wed
                "Next week",
            ),
            (
                dt.date(2000, 1, 5),  # Wed
                dt.date(2000, 1, 13),  # Thu
                "Next week",
            ),
            (
                dt.date(2000, 1, 5),  # Wed
                dt.date(2000, 1, 14),  # Fri
                "Next week",
            ),
            (
                dt.date(2000, 1, 5),  # Wed
                dt.date(2000, 1, 15),  # Sat
                "Next week",
            ),
            (
                dt.date(2000, 1, 5),  # Wed
                dt.date(2000, 1, 16),  # Sun
                "Next week",
            ),
            # Two weeks time (NB: by calendar week)
            (
                dt.date(2000, 1, 5),  # Wed
                dt.date(2000, 1, 17),  # Mon
                "Week after next",
            ),
            (
                dt.date(2000, 1, 5),  # Wed
                dt.date(2000, 1, 23),  # Sun
                "Week after next",
            ),
            # Three weeks time (NB: by calendar week)
            (
                dt.date(2000, 1, 5),  # Wed
                dt.date(2000, 1, 24),  # Mon
                "Three weeks",
            ),
            (
                dt.date(2000, 1, 5),  # Wed
                dt.date(2000, 1, 30),  # Sun
                "Three weeks",
            ),
            # Four weeks time (NB: by calendar week)
            (
                dt.date(2000, 1, 5),  # Wed
                dt.date(2000, 1, 31),  # Mon
                "Four weeks",
            ),
            (
                dt.date(2000, 1, 5),  # Wed
                dt.date(2000, 2, 6),  # Sun
                "Four weeks",
            ),
            # Beyond that: a long time!
            (
                dt.date(2000, 1, 5),  # Wed
                dt.date(2000, 2, 7),  # Mon
                "A very long time",
            ),
        ],
    )
    def test_valid(self, now: dt.date, then: dt.date, exp: str) -> None:
        assert relative_date(now, then) == exp

    def test_in_past(self) -> None:
        with pytest.raises(DateInPastError):
            relative_date(dt.date(2000, 1, 1), dt.date(1999, 1, 1))


class TestNextRelativeDate:

    def test_not_already_today(self) -> None:
        now = dt.date(2000, 1, 3)  # Monday
        then = dt.date(2000, 1, 12)  # The next Wednesday

        assert relative_date(now, then) == "Next week"
        next = next_relative_date(now, then)
        assert next == dt.date(2000, 1, 6)  # The Thursday before
        assert relative_date(next, then) == "Wednesday"

    def test_already_today(self) -> None:
        now = dt.date(2000, 1, 3)  # Monday
        then = dt.date(2000, 1, 3)  # Monday (Today!)

        assert relative_date(now, then) == "Today"
        next = next_relative_date(now, then)
        assert next == dt.date(2000, 1, 4)  # The day after

    def test_in_past(self) -> None:
        with pytest.raises(DateInPastError):
            next_relative_date(dt.date(2000, 1, 1), dt.date(1999, 1, 1))
