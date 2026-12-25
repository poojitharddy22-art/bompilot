"""BOMPilot, Stage 1: turn one messy Bill of Materials into clean rows, then score it.

Run:  python stage1_extract.py
Needs: Ollama running, `ollama pull llama3.1:8b`, `pip install ollama pydantic`
"""
from typing import Optional

from pydantic import BaseModel, Field, ValidationError

MODEL = "llama3.1:8b"

# 1. THE INPUT: an invented BOM, messy on purpose.
MESSY_BOM = """
ACME Cart Assy rev C  -- pls quote by fri!!
PN BR-1001 / steel bracket, L-shape ...... 4 ea @ $2.50
WH-220   caster wheel 3in   qty: 1 doz   3.75 each
bolt M8x40 zinc (part no. BLT-840)  x 48   $0.12
HND-07 handle, rubber grip   qty TBD   $6.10
paint - customer supplied, do not quote
AX-55 axle rod 12mm, 2 pcs, price on request
"""


# 2. THE SCHEMA: the exact shape we want back.
class BomLine(BaseModel):
    part_number: str
    description: str
    quantity: Optional[int] = Field(description="Units as a whole number. null if not stated.")
    unit_price: Optional[float] = Field(description="Price per unit in dollars. null if not stated.")


class Bom(BaseModel):
    lines: list[BomLine]


# 3. THE ANSWER KEY: typed by a human, never by the model.
ANSWER_KEY = {
    "BR-1001": {"quantity": 4, "unit_price": 2.50},
    "WH-220": {"quantity": 12, "unit_price": 3.75},
    "BLT-840": {"quantity": 48, "unit_price": 0.12},
    "HND-07": {"quantity": None, "unit_price": 6.10},
    "AX-55": {"quantity": 2, "unit_price": None},
}

PROMPT = """Extract every part line from this Bill of Materials as JSON.
Rules:
- Only include lines that have a part number.
- If a quantity or price is not stated, use null. Never guess.

BOM:
"""


def extract(text: str) -> Bom:
    from ollama import chat

    response = chat(
        model=MODEL,
        messages=[{"role": "user", "content": PROMPT + text}],
        format=Bom.model_json_schema(),  # forces the shape
        options={"temperature": 0},      # makes runs more repeatable
    )
    return Bom.model_validate_json(response.message.content)


def score(bom: Bom, key: dict) -> dict:
    """Compare the model's rows with the answer key, field by field."""
    found = {line.part_number.strip().upper(): line for line in bom.lines}
    missed = sorted(set(key) - set(found))
    invented = sorted(set(found) - set(key))
    correct, mistakes = 0, []
    for part, truth in key.items():
        for field, expected in truth.items():
            got = getattr(found[part], field) if part in found else "MISSING ROW"
            if got == expected:
                correct += 1
            else:
                mistakes.append(f"{part}.{field}: expected {expected}, got {got}")
    total = sum(len(truth) for truth in key.values())
    return {"correct": correct, "total": total, "missed": missed,
            "invented": invented, "mistakes": mistakes}


if __name__ == "__main__":
    try:
        bom = extract(MESSY_BOM)
    except ValidationError as error:
        raise SystemExit(f"The model's reply did not match the schema:\n{error}")

    print("\nEXTRACTED ROWS")
    for line in bom.lines:
        print(f"  {line.part_number:<10} qty={line.quantity!s:<6} price={line.unit_price!s:<6} {line.description}")

    result = score(bom, ANSWER_KEY)
    print(f"\nSCORE: {result['correct']}/{result['total']} fields correct")
    print("Missed rows:  ", result["missed"] or "none")
    print("Invented rows:", result["invented"] or "none")
    for mistake in result["mistakes"]:
        print("  x", mistake)
