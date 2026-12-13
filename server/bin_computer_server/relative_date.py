import datetime as dt


class DateInPastError(Exception):
    """
    Thrown when relative_date is called with a 'now' which is after 'then'.
    """


def relative_date(now: dt.date, then: dt.date) -> str:
    """
    Describe the relative delta between dates 'now' and 'then' as one of:

    * Today
    * Tomorrow
    * Monday
    * Tuesday
    * Wednesday
    * Thursday
    * Friday
    * Saturday
    * Sunday
    * Next week
    * Week after next
    * Three weeks
    * A very long time
    """
    if then < now:
        raise DateInPastError("Date 'then' is before date 'now'")

    if then == now:
        return "Today"

    delta = (then - now).days

    if delta == 1:
        return "Tomorrow"

    # Weekday
    if delta < 7:
        return then.strftime("%A")

    # Make 'X week' messages tick over on sundays/mondays
    delta += now.weekday()

    # Next week
    if 7 <= delta < 14:
        return "Next week"
    elif 14 <= delta < 21:
        return "Week after next"
    elif 21 <= delta < 28:
        return "Three weeks"
    elif 28 <= delta < 35:
        return "Four weeks"

    return "A very long time"


none_scheduled_message = "None scheduled"
"""Message to show when no next bin collection is known."""


def next_relative_date(now: dt.date, then: dt.date) -> dt.date:
    """
    Return the ``now`` date on which :py:class:`relative_date` will return a different
    string to the one it does ``now``.
    """
    current_relative_date = relative_date(now, then)

    while True:
        now += dt.timedelta(days=1)
        try:
            if relative_date(now, then) != current_relative_date:
                return now
        except DateInPastError:
            return now
