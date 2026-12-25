# BOMPilot

Turns messy Bills of Materials (BOMs) into clean, checked rows, with a person approving the result before anything is ordered.

**The AI reads. Python calculates. A person approves.**

![Review screen](images/review-screen.png)

> Practice project. The customer scenario and all sample BOMs are invented. See [PROBLEM_BRIEF.md](PROBLEM_BRIEF.md).

## The problem

Suppliers send BOMs in different formats. Retyping them is slow, and a wrong quantity (reading "1 doz" as 1) looks normal until the wrong order arrives.

## Results

Tested with `llama3.1:8b` running locally, on six invented BOMs (44 fields).

| | V1: model returns numbers | V2: model copies text | V3: V2 + checks |
|---|---|---|---|
| Practice set (4 BOMs) | 26/30 | 22/30 | **30/30** |
| Final set (2 BOMs) | 12/14 | **14/14** | 13/14 |
| Total | 38/44 | 36/44 | **43/44** |
| Wrong but looks fine | 4 | 0 | **0** |
| Missed, nobody told | 1 | 4 | **0** |

- The final set was not used to make the fixes.
- V3's one mistake was a quantity left blank. The review screen flags blanks.
- V2 scored lower than V1 on the practice set. The main cause was descriptions mixed into part numbers, which V3 fixes.
- This is a small test. It shows the approach works on these samples, not on every supplier's format.

## How it works

1. A local model copies the part, quantity and price text into a fixed schema.
2. Python converts it: "1 doz" becomes 12, "$1.50 per 100" becomes $0.015.
3. Python flags blanks, text that is not in the BOM, lost units and missing part codes.
4. A person fixes and approves the rows. Corrections are saved for future tests.

## Run it

Needs Python and [Ollama](https://ollama.com). Commands are for Windows.

```
ollama pull llama3.1:8b
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

| What | Command |
|---|---|
| Review screen | `.venv\Scripts\python -m streamlit run review_app.py` |
| API (then open http://127.0.0.1:8000/docs) | `.venv\Scripts\python -m uvicorn api:app` |
| Code tests, no model needed | `.venv\Scripts\python -m pytest -q` |
| Accuracy test | `.venv\Scripts\python stage2_evaluate.py` |

## Limits and next steps

- Text only: no PDF or Excel files yet.
- Finds missing parts only when codes look like `WH-220`. Other styles need a new rule.
- The API has no login, so it should stay on a local machine for now.
- Next: more BOMs from more formats, and tests built from `corrections.csv`.
