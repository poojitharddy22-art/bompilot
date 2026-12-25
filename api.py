"""BOMPilot, Stage 4: the same BOM reader, as an API other systems can call.

Run:   .venv\\Scripts\\python -m uvicorn api:app --reload
Try:   http://127.0.0.1:8000/docs

It runs on your own computer only. Add a login or API key before putting it online.
"""
import json
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

import ollama
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, ValidationError

from review_logic import build_rows
from stage2_evaluate import MODEL, PROMPT_V3, BomV2, ask

TRACES = Path(__file__).with_name("traces.jsonl")
app = FastAPI(title="BOMPilot API", version="1.0")


class BomRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20_000, examples=["GSK-11 gasket sheet .... 1 doz @ $2.10 each"])


class Row(BaseModel):
    part_number: str
    description: str
    quantity: Optional[int]
    unit_price: Optional[float]
    needs_check: bool
    why_check: str
    original_line: str


class BomResponse(BaseModel):
    request_id: str
    status: str = Field(description="Always 'needs_approval'. The API never approves an order.")
    rows_to_check: int
    rows: list[Row]


def save_trace(trace: dict) -> None:
    """One line per request, so we can look back at what the model really said."""
    with TRACES.open("a", encoding="utf-8") as file:
        file.write(json.dumps(trace) + "\n")


@app.get("/health")
def health():
    """Is the API itself running? (This does not test the model.)"""
    return {"status": "ok"}


@app.post("/extract", response_model=BomResponse)
def extract(request: BomRequest):
    if not request.text.strip():
        raise HTTPException(422, "The BOM text is empty.")

    trace = {"request_id": uuid.uuid4().hex[:8], "time": datetime.now().isoformat(timespec="seconds"),
             "model": MODEL, "prompt": "V3", "result": "ok"}
    start = time.perf_counter()
    try:
        items = ask(PROMPT_V3 + request.text, BomV2).lines
        trace["model_said"] = [item.model_dump() for item in items]
        rows = build_rows(request.text, items)
        trace["flags"] = {row["Part"]: row["Why check"] for row in rows if row["Why check"]}
    except (ConnectionError, ollama.ResponseError):
        trace["result"] = "model not available"
        raise HTTPException(503, "The AI model is not available. Check that Ollama is running.")
    except ValidationError:
        trace["result"] = "bad model reply"
        raise HTTPException(502, "The AI's reply was not in the right format. Try again.")
    finally:
        trace["seconds"] = round(time.perf_counter() - start, 2)
        save_trace(trace)

    return BomResponse(
        request_id=trace["request_id"], status="needs_approval",
        rows_to_check=sum(bool(row["Why check"]) for row in rows),
        rows=[Row(part_number=r["Part"], description=r["Description"], quantity=r["Quantity"],
                  unit_price=r["Unit price"], needs_check=bool(r["Why check"]),
                  why_check=r["Why check"], original_line=r["Original line"]) for r in rows])
