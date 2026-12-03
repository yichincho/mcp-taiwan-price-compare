"""Data models for price comparison service."""

from msgspec import Struct


class Product(Struct, frozen=True):
    """Represents a product from any platform.

    ``pieces`` / ``grams`` are parsed from the product name (see
    ``unit_price.parse_pack``) and ``per_piece`` / ``per_gram`` are the
    total price divided by them. All four are None when the name states
    no pack size -- a product without a parseable pack has no unit price,
    and callers must not invent one.
    """

    name: str
    price: int
    url: str
    platform: str
    pieces: int | None = None
    grams: float | None = None
    per_piece: float | None = None
    per_gram: float | None = None


class SearchResult(Struct):
    """Aggregated search results from all platforms."""

    query: str
    products: list[Product]
    total_count: int
    # Platforms a fan-out did not query (fast mode only). Empty in full mode
    # and in single-platform searches. Callers must show this, so a fast
    # search is never mistaken for a search of all 14 platforms.
    skipped_platforms: tuple[str, ...] = ()
