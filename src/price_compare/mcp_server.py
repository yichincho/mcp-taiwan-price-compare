"""MCP server for price comparison across Taiwan e-commerce platforms."""

import asyncio
from typing import Literal

from etoon import dumps as toon_encode
from fastmcp import FastMCP
from msgspec import structs

from price_compare.models import Product
from price_compare.service import PriceCompareService, SearchMode, SortBy


def _to_toon(products: list[Product]) -> str:
    """Convert products to TOON format for LLM token efficiency."""
    return toon_encode([structs.asdict(p) for p in products])


mcp = FastMCP(name="price-compare")
service = PriceCompareService()

# Valid platform names
PlatformName = Literal[
    "pchome",
    "momo",
    "coupang",
    "etmall",
    "rakuten",
    "yahoo_shopping",
    "yahoo_auction",
    "costco",
    "pxbox",
    "uniprosperity",
    "books",
    "ruten",
    "buy123",
    "pcone",
]


@mcp.tool()
async def compare_prices(
    query: str,
    top_n: int = 20,
    min_price: int = 0,
    max_price: int = 0,
    require_words: list[list[str]] | None = None,
    include_auction: bool = False,
    platform: PlatformName | None = None,
    mode: SearchMode = "full",
    sort_by: SortBy = "price",
    filter_noise: bool = False,
    exclude_words: list[str] | None = None,
) -> str:
    """
    Search cheapest products across all platforms (or single platform if specified).

    Platforms: Coupang, momo, PChome, ETMall, Rakuten, Yahoo Shopping, Yahoo Auction, Costco, 全聯全電商, 萬家福, 博客來, 露天市集, 生活市集, 松果購物

    Args:
        query: Complete product description (brand + type + specs).
            ✅ "SONY 50吋電視", "Apple AirPods Pro"
            ❌ "電視", "耳機" (too broad, returns accessories)

        top_n: Results count (default: 20)

        min_price: Min price filter, 0=off (default: 0).
            Recommended when a broad query returns $2 single-piece noise:
            eye masks min_price=50, soybeans min_price=50.

        max_price: Max price filter, 0=off (default: 0)

        require_words: Require results to contain specific words. AND between groups, OR within group.
            Example: [["SONY", "索尼"], ["50"]] → must have (SONY OR 索尼) AND 50
            Recommended for multi-packs: [["花王", "Kao"], ["蒸氣眼罩"]] finds the
            72-piece $1,411 momo set; without it the cheapest total prices are
            single pieces and the multi-pack never reaches top_n.

        include_auction: Include bid listings on the marketplaces that carry them,
            Yahoo Auction and Ruten (default: False, buy-now only)

        platform: Search single platform only. Options: pchome, momo, coupang, etmall, rakuten, yahoo_shopping, yahoo_auction, costco, pxbox, uniprosperity, books, ruten, buy123, pcone
            None = search platforms per `mode` (default). A named platform is
            always queried, whatever `mode` says -- so platform="momo" with
            mode="fast" still queries momo.

        mode: Which platforms a multi-platform search covers (default: "full")
            "full" = all 14 platforms, ~2s, best price coverage
            "fast" = the 9 sub-second platforms, ~0.5s, skips pcone/coupang/momo/rakuten/ruten
            Ignored when `platform` is set - a named platform is always queried.
            WARNING: a fast search is NOT a search of all 14 platforms. If the
            cheapest pack is on momo, a fast search will miss it entirely.

        sort_by: How to rank results (default: "price")
            "price" = cheapest total price first (a $2 single piece beats a
            $1,411 72-piece set on total price -- do not use this to judge
            multi-packs)
            "per_piece" = cheapest price per piece first, from pack sizes
            parsed out of product names (12入*6盒=72片, 36片裝, 12片X6)
            "per_gram" = cheapest price per gram first (1000公克 X 2入=2000g,
            500克, 380g). Products with no parseable pack sort last, never
            dropped. Verify the winning pack on its product page before
            buying: the unit price comes from the name, not the page.

        filter_noise: Drop single-piece listings under $20 (names containing
            單片 / 1片 / 試用包 / 試用). Default False -- off unless asked,
            so no valid cheap product is ever silently removed.

        exclude_words: Drop results whose name contains any of these words.
            Example: ["肥料", "粕"] removes soybean-meal fertiliser from an
            organic-soybean search, where require_words alone cannot tell
            food soybeans from fertiliser.

    Returns:
        TOON format: name, price, url, platform, pieces, grams, per_piece, per_gram
        (per_piece / per_gram are null when the name states no pack size)
    """
    products = await service.get_cheapest(
        query,
        top_n,
        min_price=min_price,
        max_price=max_price,
        require_words=require_words,
        include_auction=include_auction,
        mode=mode,
        platform=platform,
        sort_by=sort_by,
        filter_noise=filter_noise,
        exclude_words=exclude_words,
    )
    return _to_toon(products)


def main() -> None:
    """Entry point for MCP server."""
    try:
        mcp.run()
    finally:
        # One platform holds a connection open across searches; release it on the way
        # out rather than leaving it to interpreter teardown.
        asyncio.run(service.aclose())


if __name__ == "__main__":
    main()
