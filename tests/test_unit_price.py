"""Offline tests for per-unit pricing, CLI parity and the Costco sort fix.

These tests use only product names and hand-made Product objects -- no
network. The live behaviour (momo 72-piece $1,411, Costco $725 eye mask)
is verified separately by the live CLI / MCP runs in FORK_PLAN.md.
"""

import pytest

from price_compare.__main__ import parse_require_args
from price_compare.models import Product
from price_compare.platforms.costco import CostcoPlatform
from price_compare.service import apply_exclude, filter_noise, sort_products
from price_compare.unit_price import parse_pack, unit_prices


def _product(name, price, platform="momo"):
    pack = parse_pack(name)
    units = unit_prices(price, pack)
    return Product(name=name, price=price, url="https://example.test/", platform=platform, pieces=pack.pieces, grams=pack.grams, per_piece=units["per_piece"], per_gram=units["per_gram"])


class TestParsePack:
    """Pack sizes parsed out of the exact names the user was comparing."""

    @pytest.mark.parametrize(
        ("name", "pieces", "grams"),
        [
            ("NEW全新升級蒸氣眼罩 12入*6盒 日本花王境內版", 72, None),
            ("KAO柔舒蒸氣眼罩 12片X6", 72, None),
            ("NEW蒸氣眼罩 12入*3盒 平輸商品", 36, None),
            ("美舒律 蒸氣眼罩 舒緩氛享組 36片裝", 36, None),
            ("蒸氣眼罩 5枚入/12枚入", 5, None),
            ("Kao 花王蒸氣眼罩1盒5入(日本平輸版)", 5, None),
            ("有機穀典 有機黃豆 1000公克 X 2入", None, 2000.0),
            ("云川生機 加拿大 有機黃豆 500克", None, 500.0),
            ("統一生機 有機黃豆(380g/包)", None, 380.0),
            ("有機黃豆(450g)", None, 450.0),
            ("有機地瓜(生)-台農57號(7台斤/箱)", None, 4200.0),
            ("綜合馬芬 6入 (多種口味選擇)", 6, None),
            ("SONY 50吋電視", None, None),
        ],
    )
    def test_parse_pack(self, name, pieces, grams):
        pack = parse_pack(name)
        assert pack.pieces == pieces
        assert pack.grams == grams


class TestUnitPrices:
    """The two rankings the user actually asked for."""

    def test_eye_mask_72_piece_is_cheapest_per_piece(self):
        products = [
            _product("NEW全新升級蒸氣眼罩 12入*6盒 日本花王境內版", 1411),
            _product("NEW蒸氣眼罩 12入*3盒 平輸商品", 899),
            _product("美舒律 蒸氣眼罩 舒緩氛享組 36片裝", 1099),
            _product("蒸氣眼罩 5枚入", 98),
        ]
        assert products[0].per_piece == pytest.approx(1411 / 72)
        assert products[1].per_piece == pytest.approx(899 / 36)
        assert products[2].per_piece == pytest.approx(1099 / 36)
        ranked = sort_products(products, "per_piece")
        assert ranked[0].price == 1411
        assert ranked[0].per_piece == pytest.approx(19.60, abs=0.01)
        assert sort_products(products, "price")[0].price == 98

    def test_soybean_per_gram_ranking(self):
        products = [
            _product("有機穀典 有機黃豆 1000公克 X 2入", 319),
            _product("云川生機 加拿大 有機黃豆 500克", 68),
            _product("統一生機 有機黃豆(380g/包)", 65),
        ]
        assert products[0].per_gram == pytest.approx(319 / 2000)
        assert products[1].per_gram == pytest.approx(68 / 500)
        ranked = sort_products(products, "per_gram")
        assert ranked[0].price == 68
        assert ranked[1].price == 319
        assert ranked[2].price == 65

    def test_unparseable_products_sort_last_not_dropped(self):
        products = [_product("SONY 50吋電視", 10000), _product("美舒律 蒸氣眼罩 舒緩氛享組 36片裝", 725)]
        ranked = sort_products(products, "per_piece")
        assert len(ranked) == 2
        assert ranked[0].price == 725
        assert ranked[1].per_piece is None


class TestFilterNoise:
    """The opt-in noise filter is narrow and never runs by default."""

    def test_drops_only_single_piece_under_20(self):
        products = [
            _product("葉黃素蒸氣眼罩 單片", 2),
            _product("蒸氣眼罩 1片裝", 3),
            _product("美舒律 蒸氣眼罩 舒緩氛享組 36片裝", 725),
            _product("蒸氣眼罩 5枚入", 98),
        ]
        kept = filter_noise(products)
        assert [p.price for p in kept] == [725, 98]


class TestCliParity:
    """--require parses the same groups compare_prices takes."""

    def test_parse_require_args(self):
        assert parse_require_args(["花王,Kao", "蒸氣眼罩"]) == [["花王", "Kao"], ["蒸氣眼罩"]]
        assert parse_require_args(None) is None
        assert parse_require_args(["  "]) is None


class TestCostcoSort:
    """Costco must fetch by relevance, not price -- see costco.py comment."""

    def test_sort_is_relevance(self):
        assert CostcoPlatform._SORT == "relevance"


class TestExclude:
    """--exclude removes fertiliser from a food-soybean search."""

    def test_exclude_fertiliser_keeps_food_soybeans(self):
        products = [
            _product("美又肥2號 500g1kg 混合有機質肥料 黃豆粕", 68),
            _product("云川生機 加拿大 有機黃豆 500克", 68),
            _product("有機穀典 有機黃豆 1000公克 X 2入", 319),
        ]
        kept = apply_exclude(products, ["肥料", "粕"])
        assert [p.price for p in kept] == [68, 319]
        assert sort_products(kept, "per_gram")[0].price == 68
