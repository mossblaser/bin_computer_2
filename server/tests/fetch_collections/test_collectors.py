import pytest

from typing import Callable

from pathlib import Path

from bin_computer_server.fetch_collections import (
    Collections,
    fetchers,
    stockport,
    cheshire_east,
)

example_responses_dir = Path(__file__).parent / "example_responses"

parsers: dict[str, Callable[[str], Collections]] = {
    "Stockport": stockport._parse_collections_html,
    "Cheshire East": cheshire_east._parse_collections_html,
}


@pytest.mark.parametrize("local_authority", fetchers)
def test_basic_collection(
    local_authority: str,
) -> None:
    parser = parsers[local_authority]

    example_file_stem = local_authority.lower().replace(" ", "_")
    example_file = example_responses_dir / f"{example_file_stem}.html"

    html = example_file.read_text()
    out = parser(html)

    # We assume the examples include at least one collection for all bin types provided
    # (and that at least one bin type is defined!)
    assert len(out) > 0
    for bin_type, collections in out.items():
        assert len(collections) > 0

        # Should be provided in-order
        assert collections == sorted(collections)
