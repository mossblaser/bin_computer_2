import re
import datetime as dt

import aiohttp
from bs4 import BeautifulSoup

from ..graphics import WasteSymbol
from . import BinType, Collections


def _parse_collections_html(html: str) -> Collections:
    """
    Parse the collection dates from the collection list page.
    """
    soup = BeautifulSoup(html, "html.parser")

    out: Collections = {
        BinType("Black", WasteSymbol.bin): [],
        BinType("Blue", WasteSymbol.paper): [],
        BinType("Brown", WasteSymbol.bottle): [],
        BinType("Green", WasteSymbol.leaf): [],
    }

    info_soup = soup.find(class_="service-info")
    if info_soup is None:
        raise ValueError("Could not find service info in page")
    for item_soup in info_soup.find_all(class_="service-item"):
        date_str = item_soup.find(
            string=re.compile(
                r"^\s*(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday), "
                r"[0-9]+ "
                r"(January|February|March|April|May|June|July|August|September|October|November|December) "
                r"[0-9]{4}\s*$"
            ),
        )
        if date_str is None:
            raise ValueError("Could not find date in collection info.")
        date = dt.date.strptime(date_str.strip(), "%A, %d %B %Y")

        bin_type_classes = [
            c for c in item_soup["class"] if c.startswith("service-item-")
        ]
        if len(bin_type_classes) == 0:
            raise ValueError("Could not find bin type in CSS classes")
        elif len(bin_type_classes) > 1:
            raise ValueError("Found more than one bin type in CSS classes")

        bin_type: BinType
        match bin_type_classes[0]:
            case "service-item-black":
                bin_type = BinType("Black", WasteSymbol.bin)
            case "service-item-blue":
                bin_type = BinType("Blue", WasteSymbol.paper)
            case "service-item-brown":
                bin_type = BinType("Brown", WasteSymbol.bottle)
            case "service-item-green":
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
    url = f"https://myaccount.stockport.gov.uk/bin-collections/show/{uprn}/"
    async with session.get(url) as resp:
        resp.raise_for_status()
        html = await resp.text()

    return _parse_collections_html(html)
