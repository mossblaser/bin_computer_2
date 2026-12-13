import pytest

from typing import Any

import datetime as dt
from pathlib import Path

from bin_computer_server.relative_date import relative_date, none_scheduled_message
from bin_computer_server.graphics import render_bin_timetable, BinInfo

all_display_parameters = [
    pytest.param({}, id="default"),
]
"""
Sets of kwargs for :py:func:`bin_computer_server.graphics.render_bin_timetable` which
define different display configurations.
"""

all_bin_name_combinations = [
    pytest.param(
        [
            "Black",
            "Blue",
            "Brown",
            "Green",
        ],
        id="stockport",
    ),
    pytest.param(
        [
            "Black",
            "Grey",
            "Green",
        ],
        id="cheshire-east",
    ),
]
"""
Enumeration of all expected combinations of bin names.
"""


all_relative_date_strings = sorted(
    {
        relative_date(
            now=(start := dt.date(2000, 1, 3) + dt.timedelta(days=start_day)),
            then=start + dt.timedelta(days=days_in_future),
        )
        for start_day in range(7)
        for days_in_future in range(60)
    }
    | {none_scheduled_message}
)
"""
Enumeration of all relative date strings.
"""


@pytest.mark.parametrize("display_parameters", all_display_parameters)
@pytest.mark.parametrize("bin_names", all_bin_name_combinations)
@pytest.mark.parametrize("relative_date_string", all_relative_date_strings)
def test_all_text_fits(
    tmp_path: Path,
    display_parameters: dict[str, Any],
    bin_names: list[str],
    relative_date_string: str,
) -> None:
    # We rely on the text drawing routines producing exceptions if insufficient space
    # is available -- we assume if image generation works, the text fits!
    render_bin_timetable(
        tmp_path / "out.png",
        bins=[
            BinInfo(
                name=name,
                annotation=relative_date_string,
                **display_parameters,
            )
            for name in bin_names
        ],
    )
