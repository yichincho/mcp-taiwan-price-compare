"""Price comparison service - MCP-ready interface."""

import asyncio
from operator import attrgetter
from typing import TYPE_CHECKING, Literal

from price_compare.models import Product, SearchResult
from price_compare.platforms import (
    BooksPlatform,
    Buy123Platform,
    CostcoPlatform,
    CoupangPlatform,
    ETMallPlatform,
    MomoPlatform,
    PChomePlatform,
    PconePlatform,
    PxboxPlatform,
    RakutenPlatform,
    RutenPlatform,
    UniProsperityPlatform,
    YahooAuctionPlatform,
    YahooShoppingPlatform,
)
from price_compare.utils import KeywordGroups, flatten

# Which platforms a multi-platform fan-out covers. Mirrored as a Literal in mcp_server.
type SearchMode = Literal["full", "fast"]
type SortBy = Literal["price", "per_piece", "per_gram"]
MODES: frozenset[str] = frozenset({"full", "fast"})
SORTS: frozenset[str] = frozenset({"price", "per_piece", "per_gram"})

# Opt-in noise filter: only single-piece listings under this price are
# dropped, and only when the caller asks. It never runs by default, so a
# valid cheap product is never silently removed.
NOISE_MAX_PRICE = 20
NOISE_WORDS: tuple[str, ...] = ("單片", "1片", "試用包", "試用")


def sort_products(products: list[Product], sort_by: SortBy = "price", descending: bool = False) -> list[Product]:
    """Sort products by total price or by per-unit price.

    Unit sorting puts products with no parseable pack last (per_piece /
    per_gram None), in their original order -- they are shown, not dropped,
    because a missing pack size is not proof the product is worse.
    """
    if sort_by not in SORTS:
        msg = f"unknown sort_by {sort_by!r}, expected one of {sorted(SORTS)}"
        raise ValueError(msg)
    if sort_by == "price":
        key = attrgetter("price")
        return sorted(products, key=key, reverse=descending)
    field = "per_piece" if sort_by == "per_piece" else "per_gram"
    parseable = [p for p in products if getattr(p, field) is not None]
    unparseable = [p for p in products if getattr(p, field) is None]
    parseable.sort(key=lambda p: getattr(p, field), reverse=descending)  # type: ignore[arg-type]
    return parseable + unparseable


def apply_exclude(products: list[Product], exclude_words: list[str] | None) -> list[Product]:
    """Drop products whose name contains any excluded word.

    Generic counterpart to require_words: the search index cannot tell food
    soybeans from soybean-meal fertiliser ("黃豆粕"), so a caller excludes
    the fertiliser words instead of hoping the keyword groups do it.
    """
    if not exclude_words:
        return products
    lowered = [word.lower() for word in exclude_words if word.strip()]
    return [p for p in products if not any(word in p.name.lower() for word in lowered)]


def filter_noise(products: list[Product]) -> list[Product]:
    """Drop only single-piece listings under NOISE_MAX_PRICE.

    Explicit and narrow: a $2 single eye-mask sheet is not a comparable
    pack, but a $19 multi-pack and a $15 single item that is not marked
    single-piece both survive. Callers opt in; the default is no filtering.
    """
    return [p for p in products if not (p.price < NOISE_MAX_PRICE and any(word in p.name for word in NOISE_WORDS))]

if TYPE_CHECKING:
    from price_compare.platforms.base import BasePlatform


class PriceCompareService:
    """Main service for comparing prices across platforms."""

    __slots__ = ("platforms",)

    # A concurrent search costs as much wall-clock as its slowest member, so a site
    # that stalls or refuses connections would otherwise set the latency for all of
    # them. Healthy platforms answer well inside this; a stalled one is simply dropped.
    PLATFORM_TIMEOUT = 3.0

    # Platforms that answer a 100-result query inside 0.5s reliably, measured over
    # randomised interleaved runs across 10 queries: median <= 0.5s and worst case
    # <= 1.2s. The rest are excluded by their own server render time, not by anything
    # client-side (pcone ~1.9s, coupang ~0.9s, momo ~0.9s, rakuten median 0.59s,
    # ruten median 0.57s with an 8s tail). Every platform stays reachable through the
    # single-platform path regardless of which set a fan-out uses.
    FAST_PLATFORMS = frozenset({"etmall", "pchome", "buy123", "yahoo_auction", "yahoo_shopping", "uniprosperity", "pxbox", "books", "costco"})
    # Everything a fast fan-out skips. Exposed on SearchResult so callers
    # can show it; a fast search must never look like a full search.
    FAST_SKIPPED = frozenset({"momo", "coupang", "pcone", "rakuten", "ruten"})

    def __init__(self) -> None:
        self.platforms: dict[str, BasePlatform] = {
            "books": BooksPlatform(),
            "buy123": Buy123Platform(),
            "costco": CostcoPlatform(),
            "coupang": CoupangPlatform(),
            "etmall": ETMallPlatform(),
            "momo": MomoPlatform(),
            "pchome": PChomePlatform(),
            "pcone": PconePlatform(),
            "pxbox": PxboxPlatform(),
            "rakuten": RakutenPlatform(),
            "ruten": RutenPlatform(),
            "uniprosperity": UniProsperityPlatform(),
            "yahoo_auction": YahooAuctionPlatform(),
            "yahoo_shopping": YahooShoppingPlatform(),
        }

    async def search_all_platforms(
        self,
        query: str,
        max_per_platform: int = 100,
        min_price: int = 0,
        max_price: int = 0,
        require_words: KeywordGroups = None,
        include_auction: bool = False,
        mode: SearchMode = "full",
    ) -> SearchResult:
        """
        Search across platforms concurrently.

        Args:
            mode: "full" queries every platform; "fast" queries only FAST_PLATFORMS,
                trading the slower sites' coverage for a sub-second answer.
        """
        args = (query, max_per_platform, min_price, max_price, require_words)
        platforms = self._select(mode)
        results = await asyncio.gather(
            *(asyncio.wait_for(p.search(*args, include_auction=include_auction), self.PLATFORM_TIMEOUT) for p in platforms),
            return_exceptions=True,
        )
        products = list(flatten(r for r in results if isinstance(r, list)))
        skipped = tuple(sorted(self.FAST_SKIPPED)) if mode == "fast" else ()
        return SearchResult(query=query, products=products, total_count=len(products), skipped_platforms=skipped)

    def _select(self, mode: SearchMode) -> list["BasePlatform"]:
        """
        Return the platforms a fan-out in this mode should query.

        Raises:
            ValueError: The mode is not one of MODES. A typo would otherwise fall through
                to the full set and quietly cost seconds per call.
        """
        if mode not in MODES:
            msg = f"unknown mode {mode!r}, expected one of {sorted(MODES)}"
            raise ValueError(msg)
        if mode == "fast":
            return [p for name, p in self.platforms.items() if name in self.FAST_PLATFORMS]
        return list(self.platforms.values())

    async def aclose(self) -> None:
        """Release any connection a platform is holding open across searches."""
        for platform in self.platforms.values():
            closer = getattr(platform, "aclose", None)
            if closer is not None:
                await closer()

    async def get_cheapest(
        self,
        query: str,
        top_n: int = 10,
        max_per_platform: int = 50,
        min_price: int = 0,
        max_price: int = 0,
        descending: bool = False,
        require_words: KeywordGroups = None,
        include_auction: bool = False,
        mode: SearchMode = "full",
        *,
        platform: str | None = None,
        sort_by: SortBy = "price",
        filter_noise: bool = False,
        exclude_words: list[str] | None = None,
    ) -> list[Product]:
        """Get top N products sorted by total or per-unit price.

        ``sort_by="per_piece"`` / ``"per_gram"`` ranks multi-packs by what
        one piece / gram costs, so a 72-piece $1,411 set ($19.60/piece) beats
        a 36-piece $1,099 set ($30.53/piece) instead of losing on total
        price. Products with no parseable pack sort last, never dropped.
        ``platform`` searches one platform only and ignores ``mode`` -- so
        asking for momo with mode="fast" still queries momo.
        """
        if platform:
            if platform not in self.platforms:
                msg = f"unknown platform {platform!r}, expected one of {sorted(self.platforms)}"
                raise ValueError(msg)
            products = await self.platforms[platform].search(
                query, max_per_platform, min_price, max_price, require_words, include_auction=include_auction
            )
        else:
            result = await self.search_all_platforms(query, max_per_platform, min_price, max_price, require_words, include_auction, mode)
            products = result.products
        if exclude_words:
            products = apply_exclude(products, exclude_words)
        if filter_noise:
            products = filter_noise(products)
        return sort_products(products, sort_by, descending)[:top_n]

    def skipped_platforms(self, mode: SearchMode) -> tuple[str, ...]:
        """Platforms a fan-out in this mode does not query."""
        return tuple(sorted(self.FAST_SKIPPED)) if mode == "fast" else ()
