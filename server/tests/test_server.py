import pytest

import datetime as dt
from textwrap import dedent
from pathlib import Path

from bin_computer_server.graphics import WasteSymbol, BinIcon, BinInfo
from bin_computer_server.fetch_collections import BinType
from bin_computer_server.server import (
    format_collections,
    FormattedCollections,
    Config,
    UserLocation,
)


class TestFormatCollections:

    def test_empty(self) -> None:
        now = dt.date(2000, 1, 3)
        out = format_collections(now, {})
        assert out.bins == []
        assert out.next_update == now + dt.timedelta(days=1)

    def test_formatting(self) -> None:
        now = dt.date(2000, 1, 3)  # Monday
        out = format_collections(
            now,
            {
                BinType("Black", WasteSymbol.bin): [now],
                BinType("Blue", WasteSymbol.paper): [now + dt.timedelta(days=1)],
                BinType("Brown", WasteSymbol.bottle): [now + dt.timedelta(days=2)],
                BinType("Green", WasteSymbol.leaf): [],
            },
        )

        assert out.bins == [
            BinInfo(
                name="Black",
                annotation="Today",
                # NB: Open, but not highlighted on the day the bin is collected
                icon=BinIcon(WasteSymbol.bin, open=True),
                highlight=False,
            ),
            BinInfo(
                name="Blue",
                annotation="Tomorrow",
                # NB: Open *and* highlighted the day before collection
                icon=BinIcon(WasteSymbol.paper, open=True),
                highlight=True,
            ),
            BinInfo(
                name="Brown",
                annotation="Wednesday",
                icon=BinIcon(WasteSymbol.bottle, open=False),
                highlight=False,
            ),
            BinInfo(
                name="Green",
                annotation="None scheduled",
                icon=BinIcon(WasteSymbol.leaf, open=False),
                highlight=False,
            ),
        ]

    def test_some_collections_in_past(self) -> None:
        now = dt.date(2000, 1, 3)  # Monday
        out = format_collections(
            now,
            {
                BinType("Black", WasteSymbol.paper): [
                    # Yesterday (i.e. in past)
                    now + dt.timedelta(days=-1),
                    # Tomorrow
                    now + dt.timedelta(days=1),
                    # Later on
                    now + dt.timedelta(days=2),
                ],
            },
        )

        # Should show the next collection in the future
        assert out.bins == [
            BinInfo(
                name="Black",
                annotation="Tomorrow",
                icon=BinIcon(WasteSymbol.paper, open=True),
                highlight=True,
            ),
        ]

    def test_next_update_typical_case(self) -> None:
        now = dt.date(2000, 1, 3)  # Monday
        out = format_collections(
            now,
            {
                # All on Wednesdays 1, 2 and 3 weeks out
                BinType("Black", WasteSymbol.bin): [now + dt.timedelta(days=10)],
                BinType("Grey", WasteSymbol.recycling): [now + dt.timedelta(days=17)],
                BinType("Green", WasteSymbol.leaf): [now + dt.timedelta(days=24)],
            },
        )

        # Black bin switches from "Next week" to "Wednesday" on Thursday
        exp = now + dt.timedelta(days=4)
        assert out.next_update == exp

    def test_next_update_some_unknown(self) -> None:
        now = dt.date(2000, 1, 3)  # Monday
        out = format_collections(
            now,
            {
                # All on Wednesdays 1 and 2 weeks out
                BinType("Black", WasteSymbol.bin): [now + dt.timedelta(days=10)],
                BinType("Grey", WasteSymbol.recycling): [now + dt.timedelta(days=17)],
                # No known collections
                BinType("Green", WasteSymbol.leaf): [],
            },
        )

        # Black bin switches from "Next week" to "Wednesday" on Thursday, but we'll
        # check tomorrow anyway in case the green bin gets some collection data...
        exp = now + dt.timedelta(days=1)
        assert out.next_update == exp


class TestConfig:

    def test_defaults(self, tmp_path: Path) -> None:
        config_file = tmp_path / "config.toml"
        config_file.write_text("")
        config = Config.from_toml_file(config_file)
        assert config == Config()

    def test_valid(self, tmp_path: Path) -> None:
        config_file = tmp_path / "config.toml"

        config_file.write_text(
            dedent(
                """
                    update_time = 04:05:06

                    [users.foobar]
                    local_authority = "Cheshire East"
                    uprn = 1234

                    [users.quxquo]
                    local_authority = "Stockport"
                    uprn = 5678
                """,
            ),
        )

        config = Config.from_toml_file(config_file)

        assert config == Config(
            users={
                "foobar": UserLocation("Cheshire East", 1234),
                "quxquo": UserLocation("Stockport", 5678),
            },
            update_time=dt.time(4, 5, 6),
        )

    def test_unknown_local_authority(self, tmp_path: Path) -> None:
        config_file = tmp_path / "config.toml"

        config_file.write_text(
            dedent(
                """
                    [users.foobar]
                    local_authority = "XXX"
                    uprn = 1234
                """,
            ),
        )

        with pytest.raises(ValueError) as exc_info:
            Config.from_toml_file(config_file)
        assert str(exc_info.value).startswith(
            "Unknown local_authority 'XXX' for user 'foobar'. Expected one of "
        )
