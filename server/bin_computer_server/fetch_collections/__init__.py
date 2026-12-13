"""
Modules for fetching bin collection timetables.

Submodules implement fetching next bin collection dates via a ``fetch_collections``
function`` (see :py:type:`FetchCollections`) taking a UK Unversal Property Reference
Number (UPRN) and returning a :py:type:`Collections` dictionary enumerating the next bin
collections.
"""

from collections.abc import Callable, Awaitable

from dataclasses import dataclass
import datetime as dt
from enum import Enum

import aiohttp

from ..graphics import WasteSymbol


@dataclass(frozen=True)
class BinType:
    """A type of bin."""

    name: str
    """A user-facing name for the bin."""

    symbol: WasteSymbol | None = None
    """A symbol to indicate this type of bin."""


type Collections = dict[BinType, list[dt.date]]
"""
The next collection dates (in order from soonest to latest) for each type of bin.
"""


type FetchCollections = Callable[
    [aiohttp.ClientSession, int],
    Awaitable[Collections],
]
"""
The prototype of bin collection fetching functions provided by this module. Takes an
HTTP session and a Universal Property Reference Number (UPRN) for the property whose
collection is to be looked up.
"""


from .stockport import fetch_collections as _fetch_stockport_collections
from .cheshire_east import fetch_collections as _fetch_cheshire_east_collections

fetchers: dict[str, FetchCollections] = {
    "Stockport": _fetch_stockport_collections,
    "Cheshire East": _fetch_cheshire_east_collections,
}
"""
Lookup table from local authority name to the relevant :py:type:`FetchCollections`
function.
"""
