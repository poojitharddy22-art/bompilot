"""BOMPilot, Stage 3: the rules behind the review screen (no screen code here)."""
import re

from stage2_evaluate import (PART_CODE, PROMPT_V3, BomV2, ask, clean_part_number,
                             parse_price, parse_quantity)

PACK_WORDS = re.compile(r"\bdoz|\b(?:box(?:es)?|packs?|bags?)\s+of\b")
PER_WORDS = re.compile(r"\bper\s*(?:\d|doz)|/\s*doz")


def tidy(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def source_line(bom_text: str, part: str) -> str:
    """The original line that mentions this part."""
    for line in bom_text.splitlines():
        if part and re.search(rf"(?<![\w-]){re.escape(part)}(?![\w-])", line, re.I):
            return line.strip()
    return ""


def reasons_to_check(line: str, item, quantity, price) -> list[str]:
    """Why a person should look at this row. An empty list means no flag."""
    if not line:
        return ["Part number is not in the BOM"]
    reasons = []
    if quantity is None:
        reasons.append("Quantity missing or unclear")
    if price is None:
        reasons.append("Price missing or unclear")
    low = tidy(line)
    for name, copied, words in (("Quantity", item.quantity_text, PACK_WORDS),
                                ("Price", item.price_text, PER_WORDS)):
        if copied and tidy(copied) not in low:
            reasons.append(f"{name} text doesn't match the BOM")
        elif copied and words.search(low) and not words.search(tidy(copied)):
            reasons.append(f"{name} may have lost its unit")
    return reasons


def build_rows(bom_text: str, items) -> list[dict]:
    rows, seen = [], set()
    for item in items:
        part = clean_part_number(item.part_number).strip().upper()
        quantity, price = parse_quantity(item.quantity_text), parse_price(item.price_text)
        line = source_line(bom_text, part)
        reasons = reasons_to_check(line, item, quantity, price)
        if part in seen:
            reasons.append("Part appears twice")
        seen.add(part)
        rows.append({"Include": True, "Checked": False, "Part": part, "Description": item.description,
                     "Quantity": quantity, "Unit price": price,
                     "Why check": "; ".join(reasons), "Original line": line})
    for code in sorted(set(PART_CODE.findall(bom_text.upper())) - seen):
        rows.append({"Include": True, "Checked": False, "Part": code, "Description": "",
                     "Quantity": None, "Unit price": None,
                     "Why check": "In the BOM, but the AI did not return it",
                     "Original line": source_line(bom_text, code)})
    return rows


def read_bom(bom_text: str) -> list[dict]:
    return build_rows(bom_text, ask(PROMPT_V3 + bom_text, BomV2).lines)


def blank(value) -> bool:
    return value is None or value != value or value == ""  # value != value catches NaN


def problems(rows: list[dict]) -> list[str]:
    """Everything that still blocks approval."""
    found = []
    for row in rows:
        name = "New row" if blank(row["Part"]) else row["Part"]
        if not blank(row["Why check"]) and row["Checked"] is not True:
            found.append(f"{name}: tick Checked after you look at it")
        if row["Include"] is not True:
            continue
        if blank(row["Part"]):
            found.append("New row: add a part number")
        if blank(row["Quantity"]) or row["Quantity"] <= 0:
            found.append(f"{name}: enter a quantity, or untick Include")
    if not any(row["Include"] is True for row in rows):
        found.append("No parts are included")
    return found


def corrections(before: dict, after: dict) -> list[dict]:
    """What the person changed. Both arguments are {row id: row}."""
    changes = []
    for key in sorted(set(before) | set(after)):
        old, new = before.get(key), after.get(key)
        for field in ("Include", "Part", "Description", "Quantity", "Unit price"):
            a = None if old is None or blank(old[field]) else old[field]
            b = None if new is None or blank(new[field]) else new[field]
            if a != b:
                changes.append({"part": (old or new)["Part"], "field": field, "ai_value": a, "human_value": b})
    return changes
