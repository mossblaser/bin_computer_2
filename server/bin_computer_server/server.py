from typing import NamedTuple

import datetime as dt

import sys
from dataclasses import dataclass, field
import traceback
from pathlib import Path
from tempfile import TemporaryDirectory
from argparse import ArgumentParser
import tomllib

import dacite
import aiohttp
from aiohttp import web

from .graphics import render_bin_timetable, BinInfo, BinIcon
from .fetch_collections import Collections, fetchers
from .relative_date import relative_date, next_relative_date, none_scheduled_message


class FormattedCollections(NamedTuple):
    """
    Formatted bin collection information, ready for rendering to a display.
    """

    bins: list[BinInfo]
    """The bin icons to display."""

    next_update: dt.date
    """
    The date on which the generated graphic may next change.
    """


def format_collections(now: dt.date, collections: Collections) -> FormattedCollections:
    """
    Given available bin collection dates, return the
    :py:class:`~bin_computer_server.graphics.BinInfo` graphics parameters which describe
    the collections.

    Also returns the date at which the generated graphics may next change on the
    assumption that the collection dates provided are not subject to change.
    """
    bins: list[BinInfo] = []
    next_collections: set[dt.date] = set()
    some_collections_unknown = False

    tomorrow = now + dt.timedelta(days=1)

    for bin_type, collection_dates in collections.items():
        # Work out next collection date
        next_collection = min(
            (d for d in collection_dates if d >= now),
            default=None,
        )
        if next_collection is not None:
            next_collections.add(next_collection)
        else:
            some_collections_unknown = True

        is_today = next_collection == now
        is_tomorrow = next_collection == tomorrow

        # Format the collection info
        bins.append(
            BinInfo(
                name=bin_type.name,
                annotation=(
                    relative_date(now, next_collection)
                    if next_collection is not None
                    else none_scheduled_message
                ),
                icon=BinIcon(
                    symbol=bin_type.symbol,
                    open=is_today or is_tomorrow,
                ),
                highlight=is_tomorrow,
            )
        )

    # Find next change in displayed information
    if some_collections_unknown:
        # Cautiously report a change the next day if some collections are unknown: maybe
        # the collection data will appear tomorrow?
        next_update = tomorrow
    else:
        next_update = min(
            (next_relative_date(now, d) for d in next_collections),
            default=tomorrow,
        )

    return FormattedCollections(
        bins=bins,
        next_update=next_update,
    )


@dataclass
class UserLocation:
    local_authority: str
    """
    The local authority in which the user's bins reside.
    
    Must be one of those enumerated in
    :py:data:`bin_computer_server.fetch_collections.fetchers`.
    """

    uprn: int
    """
    The Unique Property Reference Number (UPRN) of the user's address.
    """


@dataclass
class Config:
    """
    The top-level server configuration parameters.
    """

    users: dict[str, UserLocation] = field(default_factory=dict)
    """
    For each (ideally hard-to-guess) user_id, the user's location.
    """

    update_time: dt.time = dt.time(3, 0, 0)
    """The time of day the display should be updated."""

    @classmethod
    def from_toml_file(cls, filename: Path) -> "Config":
        """
        Load a :py:class:`Config` from a TOML file.
        """
        with filename.open("rb") as f:
            config_dict = tomllib.load(f)
        config = dacite.from_dict(
            data_class=cls,
            data=config_dict,
            config=dacite.Config(strict=True),
        )

        # Validate local authority is known
        for user_id, user_config in config.users.items():
            if user_config.local_authority not in fetchers:
                raise ValueError(
                    f"Unknown local_authority {user_config.local_authority!r} "
                    f"for user {user_id!r}. "
                    f"Expected one of {', '.join(map(repr, sorted(fetchers)))}."
                )

        return config


routes = web.RouteTableDef()


@routes.get("/{user_id}.png")
async def get_image(request: web.Request) -> web.Response:
    config: Config = request.app["config"]
    
    offset = dt.timedelta()
    if "offset" in request.query:
        try:
            offset = dt.timedelta(days=int(request.query["offset"]))
        except ValueError:
            raise http.HTTPBadRequest("Invalid offset")

    user_id: str = request.match_info["user_id"]
    if user_id not in config.users:
        raise web.HTTPNotFound(text=f"Unknown user ID {user_id}")
    user_location = config.users[user_id]

    # Fetch bin collection data
    try:
        fetcher = fetchers[user_location.local_authority]
        async with aiohttp.ClientSession() as client:
            collections = await fetcher(client, user_location.uprn)
    except Exception as exc:
        traceback.print_exception(exc, file=sys.stderr)
        raise web.HTTPServiceUnavailable(
            text=f"Problem while fetching bin collection data"
        )

    # Generate image
    now = dt.datetime.now() + offset
    bins, next_update_date = format_collections(now.date(), collections)
    with TemporaryDirectory() as tmp_dir:
        png_filename = Path(tmp_dir) / "bins.png"
        render_bin_timetable(png_filename, bins)
        png_data = png_filename.read_bytes()

    next_update = dt.datetime.combine(next_update_date, config.update_time)
    next_update_seconds = (next_update - now).total_seconds()

    return web.Response(
        body=png_data,
        headers={
            "Content-Type": "image/png",
            "X-Next-Update": str(round(next_update_seconds)),
        },
    )


def make_app(config: Config) -> web.Application:
    app = web.Application()
    app.add_routes(routes)
    app["config"] = config
    return app


def main() -> None:
    parser = ArgumentParser(description="""
            Bin collection date eink display image server.
        """)

    parser.add_argument(
        "config",
        type=Path,
        help="""
            TOML config file.
        """,
    )
    parser.add_argument(
        "--host",
        "-H",
        type=str,
        default="127.0.0.1",
        help="""
            The hostname/IP to listen on. Default: %(default)s.
        """,
    )
    parser.add_argument(
        "--port",
        "-P",
        type=int,
        default=8296,
        help="""
            The port to listen on. Default: %(default)s.
        """,
    )

    args = parser.parse_args()

    config = Config.from_toml_file(args.config)
    app = make_app(config)
    web.run_app(app, host=args.host, port=args.port)
