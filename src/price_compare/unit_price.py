"""Parse pack sizes from Taiwanese product names and compute per-unit prices.

The upstream tool only sorts by total price, so a cheap small pack always
beats a cheaper-per-unit multi-pack (a 72-piece $1,411 eye-mask set loses
to a $2 single piece). These helpers are pure string parsing, so they are
covered by offline tests and need no network.

Rules, in order:
- a weight with a multiplier, e.g. "1000公克 X 2入" -> 2000 g
- a piece count with a multiplier, e.g. "12入*6盒", "12片X6" -> 72 pieces
- a single piece count, e.g. "36片裝", "5枚入", "1盒5入" -> pieces
- a single weight, e.g. "500克", "380g", "2公斤", "7台斤" -> grams

When a weight is present, "入" alone is a pack count, not a piece count,
so it does not set ``pieces`` (only 片/顆/枚 do). When no pack can be
parsed, both fields are None and the product simply has no unit price --
callers must show that, never invent one.
"""

import re
from dataclasses import dataclass

_MULT = r"(?:x|×|X|Ｘ|\*)"
_WEIGHT_UNIT = r"(?:公克|克|g|G)"
_PIECE_UNIT = r"(?:片|顆|枚|支)"

# "1000公克 X 2入" / "500g*3包"
_WEIGHT_MULT_RE = re.compile(rf"(\d+(?:\.\d+)?)\s*{_WEIGHT_UNIT}\s*{_MULT}\s*(\d+)\s*(?:入|包|盒|組)")
# "2公斤" / "7台斤"
_KG_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:公斤|kg|KG)")
_TAIJIN_RE = re.compile(r"(\d+(?:\.\d+)?)\s*台斤")
# "12入*6盒" / "12片X6" / "12枚入*3盒"
_PIECE_MULT_RE = re.compile(rf"(\d+)\s*(?:入|片|顆|枚|支)\s*{_MULT}\s*(\d+)\s*(?:盒|包|入|組)?")
# "1盒5入" (one box, five pieces in it)
_BOX_PIECE_RE = re.compile(r"(\d+)\s*盒\s*(\d+)\s*(?:入|片|顆|枚)")
# "36片裝" / "5枚入" / "12入"
_PIECE_RE = re.compile(rf"(\d+)\s*{_PIECE_UNIT}")
_PACK_ONLY_RE = re.compile(r"(\d+)\s*入")
# "500克" / "380g"
_WEIGHT_RE = re.compile(rf"(\d+(?:\.\d+)?)\s*{_WEIGHT_UNIT}")


@dataclass(frozen=True)
class PackInfo:
    """What a product name says about its quantity, if anything."""

    pieces: int | None = None
    grams: float | None = None
    raw: str = ""


def parse_pack(name: str) -> PackInfo:
    """Extract pieces and/or grams from a product name."""
    text = (name or "").strip()
    if not text:
        return PackInfo(raw=text)
    pieces: int | None = None
    grams: float | None = None

    if match := _WEIGHT_MULT_RE.search(text):
        grams = float(match.group(1)) * int(match.group(2))
    elif match := _KG_RE.search(text):
        grams = float(match.group(1)) * 1000.0
    elif match := _TAIJIN_RE.search(text):
        grams = float(match.group(1)) * 600.0
    elif match := _WEIGHT_RE.search(text):
        grams = float(match.group(1))

    if match := _PIECE_MULT_RE.search(text):
        pieces = int(match.group(1)) * int(match.group(2))
    elif match := _BOX_PIECE_RE.search(text):
        pieces = int(match.group(1)) * int(match.group(2))
    elif grams is None and (match := _PIECE_RE.search(text)):
        pieces = int(match.group(1))
    elif grams is not None and (match := _PIECE_RE.search(text)):
        # Weight is the unit that matters (e.g. soybeans); 片/顆 still count.
        pieces = int(match.group(1))
    elif grams is None and (match := _PACK_ONLY_RE.search(text)):
        pieces = int(match.group(1))

    return PackInfo(pieces=pieces, grams=grams, raw=text)


def unit_prices(price: int, pack: PackInfo) -> dict[str, float | None]:
    """Per-unit prices for a total price, or None where the pack is unknown."""
    per_piece = price / pack.pieces if pack.pieces else None
    per_gram = price / pack.grams if pack.grams else None
    return {
        "per_piece": per_piece,
        "per_gram": per_gram,
        "per_kg": per_gram * 1000.0 if per_gram else None,
        "per_taijin": per_gram * 600.0 if per_gram else None,
    }
