"""CLI entry point for price comparison."""

import argparse
import asyncio

from price_compare.service import PriceCompareService

# ANSI Color Codes
COLORS = {
    "momo": "\033[38;5;206m",  # Pink
    "pchome": "\033[38;5;196m",  # Red
    "coupang": "\033[38;5;40m",  # Green
    "etmall": "\033[38;5;214m",  # Orange
    "rakuten": "\033[38;5;160m",  # Dark Red
    "yahoo_shopping": "\033[38;5;93m",  # Purple
    "yahoo_auction": "\033[38;5;129m",  # Light Purple
    "default_plat": "\033[38;5;250m",  # Gray
    "reset": "\033[0m",
    "bold": "\033[1m",
    "price": "\033[38;5;51m",  # Cyan
    "url": "\033[38;5;244m",  # Gray
    "header": "\033[1;38;5;226m",  # Bold Yellow
}

PLATFORMS = (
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
)


def get_platform_color(platform: str) -> str:
    """Get color code for platform."""
    return COLORS.get(platform, COLORS["default_plat"])


def format_price(price: int) -> str:
    """Format price with thousand separators."""
    return f"${price:,}"


def parse_require_args(values: list[str] | None) -> list[list[str]] | None:
    """Turn repeated --require flags into keyword groups.

    Each flag is one AND group; commas inside a flag are OR words:
    --require "花王,Kao" --require "蒸氣眼罩" ->
    [["花王", "Kao"], ["蒸氣眼罩"]].
    """
    if not values:
        return None
    groups = [[word.strip() for word in value.split(",") if word.strip()] for value in values]
    return [group for group in groups if group] or None


def format_unit(product) -> str:
    """One-line per-unit price, or an honest 'no pack size' note."""
    parts = []
    if product.per_piece is not None:
        parts.append(f"每片 ${product.per_piece:.2f}")
    if product.per_gram is not None:
        parts.append(f"每公斤 ${product.per_gram * 1000:,.0f}")
    return " · ".join(parts) if parts else "未標示包裝數量，無法換算單價"


async def run(
    query: str,
    top_n: int = 10,
    min_price: int = 0,
    max_price: int = 0,
    descending: bool = False,
    require_words: list[list[str]] | None = None,
    exclude_words: list[str] | None = None,
    platform: str | None = None,
    mode: str = "full",
    sort_by: str = "price",
    filter_noise: bool = False,
) -> None:
    """Run price comparison and display results."""
    print(f"\n{COLORS['bold']}搜尋商品:{COLORS['reset']} {COLORS['header']}{query}{COLORS['reset']}")

    if min_price > 0 or max_price > 0:
        price_range = []
        if min_price > 0:
            price_range.append(f"最低 {COLORS['price']}${min_price:,}{COLORS['reset']}")
        if max_price > 0:
            price_range.append(f"最高 {COLORS['price']}${max_price:,}{COLORS['reset']}")
        print(f"價格範圍: {' ~ '.join(price_range)}")

    if descending:
        print("排序: 高→低")
    if sort_by != "price":
        print(f"排序: 單價 ({sort_by})，包裝數量取自商品名稱，購買前請到商品頁核對")
    if platform:
        print(f"平台: {platform}（指定單一平台，mode 設定無效）")
    elif mode == "fast":
        service = PriceCompareService()
        skipped = ", ".join(service.skipped_platforms(mode))
        print(f"快速模式: 跳過 {skipped}，不是全部 14 個平台")

    print(f"{COLORS['url']}={'=' * 60}{COLORS['reset']}")

    service = PriceCompareService()
    products = await service.get_cheapest(
        query,
        top_n,
        min_price=min_price,
        max_price=max_price,
        descending=descending,
        require_words=require_words,
        mode=mode,  # type: ignore[arg-type]
        platform=platform,
        exclude_words=exclude_words,
        sort_by=sort_by,  # type: ignore[arg-type]
        filter_noise=filter_noise,
    )

    if not products:
        print(f"{COLORS['bold']}找不到任何商品{COLORS['reset']}")
        print("提示: 試試放寬關鍵字（例如只查「蒸氣眼罩」），或指定 --platform momo 單查一個平台；單一平台回 0 筆不代表缺貨。")
        return

    print(f"\n找到 {COLORS['header']}{len(products)}{COLORS['reset']} 筆商品:\n")

    for i, product in enumerate(products, 1):
        plat_color = get_platform_color(product.platform)
        plat_tag = f"[{plat_color}{product.platform:7}{COLORS['reset']}]"
        price_tag = f"{COLORS['price']}{format_price(product.price):>10}{COLORS['reset']}"
        name = f"{product.name[:50]}{'...' if len(product.name) > 50 else ''}"

        print(f"{i:2}. {plat_tag} {price_tag}  {format_unit(product)}")
        print(f"    {COLORS['bold']}商品:{COLORS['reset']} {name}")
        print(f"    {COLORS['bold']}網址:{COLORS['reset']} {COLORS['url']}{product.url}{COLORS['reset']}")
        print()

    cheap = [p for p in products if p.price < 20]
    if cheap and not filter_noise and min_price == 0:
        print(f"提示: 其中 {len(cheap)} 筆低於 $20，多半是單片或配件；要排除可加 --min 50 或 --filter-noise。")
    if sort_by == "price":
        print("提示: 這是總價排序，多盒組合的總價高、每片反而便宜；比多盒組合請用 --sort-by per_piece 或 --sort-by per_gram。")


def main() -> None:
    parser = argparse.ArgumentParser(description="比價工具 - 支援全台大電商平台最低價搜尋 (momo, PChome, Coupang, Yahoo等)")
    parser.add_argument("query", help="搜尋關鍵字")
    parser.add_argument("-n", "--top", type=int, default=10, help="顯示筆數 (預設: 10)")
    parser.add_argument("--min", type=int, default=0, help="最低價格過濾")
    parser.add_argument("--max", type=int, default=0, help="最高價格過濾")
    parser.add_argument("--desc", action="store_true", help="價格由高到低排序")
    parser.add_argument(
        "--platform",
        choices=PLATFORMS,
        default=None,
        help="只查單一平台（指定後 mode 無效；查 momo 請用它，不要用 fast）",
    )
    parser.add_argument("--mode", choices=("full", "fast"), default="full", help="full=全部 14 平台；fast=9 個次秒級平台，跳過 momo/coupang/pcone/rakuten/ruten")
    parser.add_argument(
        "--require",
        action="append",
        default=None,
        metavar="WORDS",
        help="關鍵字分組過濾，可重複使用；組間 AND，組內以逗號分隔為 OR，例如 --require 花王,Kao --require 蒸氣眼罩",
    )
    parser.add_argument(
        "--sort-by",
        choices=("price", "per_piece", "per_gram"),
        default="price",
        help="排序方式：price=總價；per_piece=每片價；per_gram=每公克價（包裝數量取自商品名稱）",
    )
    parser.add_argument("--filter-noise", action="store_true", help="排除 $20 以下的單片/試用 listing（預設不過濾）")
    parser.add_argument("--exclude", default=None, metavar="WORDS", help="exclude results whose name contains these comma-separated words")

    args = parser.parse_args()
    asyncio.run(
        run(
            args.query,
            args.top,
            args.min,
            args.max,
            args.desc,
            require_words=parse_require_args(args.require),
            exclude_words=[w.strip() for w in args.exclude.split(",") if w.strip()] if args.exclude else None,
            platform=args.platform,
            mode=args.mode,
            sort_by=args.sort_by,
            filter_noise=args.filter_noise,
        )
    )


if __name__ == "__main__":
    main()
