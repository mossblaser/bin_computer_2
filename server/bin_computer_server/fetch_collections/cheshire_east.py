"""
Web-scraping based client for (one of!) Cheshire East's bin collections websites.
"""

import urllib
import re
import datetime as dt

import aiohttp
from bs4 import BeautifulSoup

from ..graphics import WasteSymbol
from . import BinType, Collections


def _parse_collections_html(html: str) -> Collections:
    """
    Parse the collection dates from the job list page.
    """
    soup = BeautifulSoup(html, "html.parser")

    out: Collections = {
        BinType("Black", WasteSymbol.bin): [],
        BinType("Grey", WasteSymbol.recycling): [],
        BinType("Green", WasteSymbol.leaf): [],
    }

    table_soup = soup.find("table", class_="job-details")
    assert table_soup
    for row_soup in table_soup.find_all("tr", class_="data-row"):
        date_str = row_soup.find(string=re.compile(r"^[0-9]{2}/[0-9]{2}/[0-9]{4}$"))
        if date_str is None:
            raise ValueError("Could not find date in table row.")
        date = dt.date.strptime(date_str, "%d/%m/%Y")

        bin_type_classes = [c for c in row_soup["class"] if c.endswith("-bin-type")]
        if len(bin_type_classes) == 0:
            raise ValueError("Could not find bin type in CSS classes")
        elif len(bin_type_classes) > 1:
            raise ValueError("Found more than one bin type in CSS classes")

        bin_type: BinType
        match bin_type_classes[0]:
            case "non-recyclable-bin-type":
                bin_type = BinType("Black", WasteSymbol.bin)
            case "recyclable-bin-type":
                bin_type = BinType("Grey", WasteSymbol.recycling)
            case "green-waste-bin-type":
                bin_type = BinType("Green", WasteSymbol.leaf)
            case unknown:
                raise ValueError(f"Unknown bin type: {unknown}")

        out[bin_type].append(date)

    return {bt: sorted(ds) for bt, ds in out.items()}


async def fetch_collections(
    session: aiohttp.ClientSession,
    uprn: int,
) -> Collections:
    """
    Look up the next bin collections for the provided Universal Property Reference
    Number (UPRN).
    """
    url = "https://online.cheshireeast.gov.uk/MyCollectionDay/SearchByAjax/GetBartecJobList?"
    url += urllib.parse.urlencode({"uprn": str(uprn)})
    async with session.get(url) as resp:
        resp.raise_for_status()
        html = await resp.text()

    return _parse_collections_html(html)
