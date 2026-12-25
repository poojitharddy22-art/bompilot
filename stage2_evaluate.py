"""BOMPilot, Stage 2: compare three versions on several BOMs.

  python stage2_evaluate.py           practice set (use this while improving)
  python stage2_evaluate.py --final   final set (run once, when you are finished)

Keep in the same folder: stage1_extract.py, test_set.json

V1  the model returns numbers (your Stage 1 version)
V2  the model copies the text ("1 doz"); Python turns it into a number (12)
V3  V2, plus: a clearer prompt, Python tidies part numbers, and Python flags
    part codes that are in the BOM but missing from the result
"""
import json
import re
import sys
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field, ValidationError

from stage1_extract import MODEL, PROMPT as PROMPT_V1, Bom as BomV1


class CopiedLine(BaseModel):
    part_number: str
    description: str
    quantity_text: Optional[str] = Field(description="Quantity words copied exactly. null if not stated.")
    price_text: Optional[str] = Field(description="Price words copied exactly, with any 'per 100'. null if not stated.")


class BomV2(BaseModel):
    lines: list[CopiedLine]


PROMPT_V2 = """Extract every part to be ordered from this Bill of Materials as JSON.
Rules:
- Only include lines that have a part number and are to be ordered.
- Copy the quantity and price words exactly as written. Do not calculate or convert.
- Keep words such as doz, boxes of, packs of, per 100.
- If a quantity or price is missing, use null.

Example line:  ZZ-9 clip, 2 packs of 10, $4.00 per 100
Example result: part_number "ZZ-9", quantity_text "2 packs of 10", price_text "$4.00 per 100"

BOM:
"""

PROMPT_V3 = """Extract every part from this Bill of Materials as JSON.
Rules:
- Include every line that has a part number, even if its quantity or price is unknown.
- Skip lines without a part number, and parts marked discontinued or do not order.
- part_number is only the code. Put the words after it in description.
- Copy the quantity and price words exactly as written. Do not calculate or convert.
- Keep words such as doz, boxes of, packs of, per 100.
- If a quantity or price is missing or undecided, use null, but still include the part.

Example line:  ZZ-9 spring clip, 2 packs of 10, $4.00 per 100
Example result: part_number "ZZ-9", description "spring clip", quantity_text "2 packs of 10", price_text "$4.00 per 100"

Example line:  QX-7 cover plate, qty not decided, $5.00
Example result: part_number "QX-7", description "cover plate", quantity_text null, price_text "$5.00"

BOM:
"""

# The part-number style in our test BOMs: letters, a dash, then a digit (WH-220, BLT-2M).
# A real customer may use other styles, so this is a question to ask them.
PART_CODE = re.compile(r"\b[A-Z]{2,}-\d\w*\b")

NUMBER = r"\d[\d,]*(?:\.\d+)?|\.\d+"


def to_number(text: str) -> float:
    return float(text.replace(",", ""))


def parse_quantity(text: Optional[str]) -> Optional[int]:
    """'1 doz' -> 12, '3 boxes of 100' -> 300, 'TBD' -> None"""
    if not text:
        return None
    text = text.lower()
    pack = re.search(rf"({NUMBER})\s*(?:box(?:es)?|packs?|bags?)\s+of\s+({NUMBER})", text)
    if pack:
        return round(to_number(pack[1]) * to_number(pack[2]))
    numbers = re.findall(NUMBER, text)
    if len(numbers) != 1:  # nothing, or unclear: leave blank for a human
        return None
    return round(to_number(numbers[0]) * (12 if re.search(r"\bdoz", text) else 1))


def parse_price(text: Optional[str]) -> Optional[float]:
    """'$2.50' -> 2.5, '$1.50 per 100' -> 0.015, 'call' -> None"""
    if not text:
        return None
    text = text.lower()
    per = re.search(rf"({NUMBER})\s*(?:per|/)\s*({NUMBER})", text)
    if per and to_number(per[2]):
        return to_number(per[1]) / to_number(per[2])
    numbers = re.findall(NUMBER, text)
    if len(numbers) != 1:
        return None
    return to_number(numbers[0]) / (12 if re.search(r"(?:per|/)\s*doz", text) else 1)


def ask(prompt: str, schema):
    from ollama import chat

    reply = chat(model=MODEL, messages=[{"role": "user", "content": prompt}],
                 format=schema.model_json_schema(), options={"temperature": 0})
    return schema.model_validate_json(reply.message.content)


def run_v1(text):
    return [(r.part_number, r.quantity, r.unit_price) for r in ask(PROMPT_V1 + text, BomV1).lines]


def run_v2(text):
    return [(r.part_number, parse_quantity(r.quantity_text), parse_price(r.price_text))
            for r in ask(PROMPT_V2 + text, BomV2).lines]


def clean_part_number(text: str) -> str:
    """'SCR-416 wood screw #8' -> 'SCR-416'. Unclear text is left as it is."""
    codes = PART_CODE.findall(text.upper())
    return codes[0] if len(codes) == 1 else text


def run_v3(text):
    return [(clean_part_number(r.part_number), parse_quantity(r.quantity_text), parse_price(r.price_text))
            for r in ask(PROMPT_V3 + text, BomV2).lines]


def find_unlisted_codes(text, rows) -> list[str]:
    """Part codes written in the BOM that are not in the result, for a human to check."""
    listed = {part.strip().upper() for part, _, _ in rows}
    return sorted(set(PART_CODE.findall(text.upper())) - listed)


def same(got, expected) -> bool:
    if got is None or expected is None:
        return got is expected
    return abs(got - expected) < 1e-6


def evaluate(run, boms, flag_missing=False) -> dict:
    totals = dict(fields=0, correct=0, blank=0, dangerous=0, real=0, returned=0, matched=0, silent_missed=0)
    notes = []
    for bom in boms:
        try:
            rows = run(bom["text"])
        except ValidationError:
            rows = []
            notes.append(f"{bom['name']}: reply did not match the schema")
        key = bom["key"]
        flagged = find_unlisted_codes(bom["text"], rows) if flag_missing else []
        found = {}
        for part, quantity, price in rows:
            part = part.strip().upper()
            if part in key and part not in found:
                found[part] = (quantity, price)
            else:
                notes.append(f"{bom['name']}: invented or repeated row {part}")
        totals["real"] += len(key)
        totals["returned"] += len(rows)
        totals["matched"] += len(found)
        for part, truth in key.items():
            totals["fields"] += 2
            if part not in found:
                caught = part in flagged
                totals["silent_missed"] += not caught
                notes.append(f"{bom['name']}: missed row {part}" + (" [flagged for human]" if caught else ""))
                continue
            for name, got, expected in zip(("quantity", "price"), found[part], truth):
                if same(got, expected):
                    totals["correct"] += 1
                    continue
                kind = "blank" if got is None else "dangerous"
                totals[kind] += 1
                notes.append(f"{bom['name']}: {part} {name} expected {expected}, got {got} [{kind}]")
    totals["notes"] = notes
    return totals


def percent(part, whole):
    return f"{100 * part / whole:.0f}%" if whole else "n/a"


if __name__ == "__main__":
    which = "final" if "--final" in sys.argv else "practice"
    boms = json.loads(Path(__file__).with_name("test_set.json").read_text(encoding="utf-8"))[which]
    results = {}
    for name, run, flag in (("V1", run_v1, False), ("V2", run_v2, False), ("V3", run_v3, True)):
        print(f"Running {name} on {len(boms)} {which} BOMs...")
        try:
            results[name] = evaluate(run, boms, flag)
        except ConnectionError:
            raise SystemExit("Can't reach Ollama. Start the Ollama app and try again.")

    for name, r in results.items():
        print(f"\n{name} mistakes:")
        print("\n".join(f"  x {note}" for note in r["notes"]) or "  none")

    print(f"\n{which.upper()} SET{'':<17}{'V1':>8}{'V2':>8}{'V3':>8}")
    for label, value in (
        ("Fields correct", lambda r: f"{r['correct']}/{r['fields']}"),
        ("Recall (parts found)", lambda r: percent(r["matched"], r["real"])),
        ("Precision (rows real)", lambda r: percent(r["matched"], r["returned"])),
        ("Wrong but looks fine", lambda r: str(r["dangerous"])),
        ("Missed, nobody told", lambda r: str(r["silent_missed"])),
        ("Left blank by mistake", lambda r: str(r["blank"])),
    ):
        print(f"{label:<25}{value(results['V1']):>8}{value(results['V2']):>8}{value(results['V3']):>8}")
