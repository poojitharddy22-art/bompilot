"""BOMPilot, Stage 3: a person checks the AI's work before anything is ordered.

Run:  .venv\\Scripts\\python -m streamlit run review_app.py
"""
import csv
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st
from pydantic import ValidationError

from review_logic import blank, corrections, problems, read_bom

LOG = Path(__file__).with_name("corrections.csv")
SAMPLE = """ACME Cart Assy rev C  -- pls quote by fri!!
PN BR-1001 / steel bracket, L-shape ...... 4 ea @ $2.50
WH-220   caster wheel 3in   qty: 1 doz   3.75 each
bolt M8x40 zinc (part no. BLT-840)  x 48   $0.12
HND-07 handle, rubber grip   qty TBD   $6.10
paint - customer supplied, do not quote
AX-55 axle rod 12mm, 2 pcs, price on request"""

st.set_page_config(page_title="BOMPilot", layout="wide")
st.title("BOMPilot")
st.caption("The AI reads the BOM. Python does the math. You approve it.")

bom_text = st.text_area("Paste a Bill of Materials", SAMPLE, height=200)

if st.button("Read BOM", type="primary"):
    try:
        with st.spinner("Reading..."):
            rows = read_bom(bom_text)
        st.session_state.update(rows=rows, source=bom_text, run=st.session_state.get("run", 0) + 1, approved=None)
    except ConnectionError:
        st.error("Can't reach Ollama. Start the Ollama app and try again.")
    except ValidationError:
        st.error("The AI's reply was not in the right format. Try again.")

if "rows" in st.session_state:
    if bom_text != st.session_state.source:
        st.warning("You changed the BOM text. Press Read BOM again to update the rows.")

    original = pd.DataFrame(st.session_state.rows)
    original[["Quantity", "Unit price"]] = original[["Quantity", "Unit price"]].astype(float)
    flagged = int((original["Why check"] != "").sum())
    st.subheader(f"{flagged} of {len(original)} rows need your check")

    edited = st.data_editor(
        original, key=f"table{st.session_state.run}", num_rows="dynamic", hide_index=True, width="stretch",
        column_order=["Checked", "Include", "Part", "Quantity", "Unit price", "Why check", "Original line", "Description"],
        disabled=["Why check", "Original line"],
        column_config={
            "Checked": st.column_config.CheckboxColumn(default=False),
            "Include": st.column_config.CheckboxColumn(default=True),
            "Quantity": st.column_config.NumberColumn(min_value=0, step=1, format="%d"),
            "Unit price": st.column_config.NumberColumn(min_value=0.0, format="$%.4f"),
            "Why check": st.column_config.TextColumn(width="medium"),
            "Original line": st.column_config.TextColumn(width="large"),
        })

    after = {key: {k: (bool(v) if k in ("Include", "Checked") and not blank(v) else v) for k, v in row.items()}
             for key, row in edited.to_dict("index").items()}
    before = original.to_dict("index")
    included = edited[edited["Include"] == True].copy()  # noqa: E712
    included["Line total"] = included["Quantity"] * included["Unit price"]
    incomplete = int(included["Line total"].isna().sum())
    st.metric("Total of priced rows", f"${included['Line total'].sum():,.2f}",
              help="Python works this out, not the AI.")
    if incomplete:
        st.info(f"{incomplete} included row(s) have no quantity or price, so the total is not complete.")

    todo = problems(list(after.values()))
    if todo:
        st.warning("Before you can approve:\n\n" + "\n".join(f"- {item}" for item in todo))

    if st.button("Approve BOM", disabled=bool(todo) or bom_text != st.session_state.source):
        changes = corrections(before, after)
        if changes:
            is_new = not LOG.exists()
            with LOG.open("a", newline="", encoding="utf-8") as file:
                writer = csv.DictWriter(file, ["time", "part", "field", "ai_value", "human_value"])
                if is_new:
                    writer.writeheader()
                now = datetime.now().isoformat(timespec="seconds")
                writer.writerows({"time": now, **change} for change in changes)
        output = included[["Part", "Description", "Quantity", "Unit price", "Line total"]]
        # Remember the exact table approved, so later edits need a new approval.
        st.session_state.approved = (edited.to_csv(), output.to_csv(index=False), len(changes))

    approved = st.session_state.get("approved")
    if approved and approved[0] == edited.to_csv() and bom_text == st.session_state.source:
        st.success(f"Approved. {approved[2]} correction(s) saved to corrections.csv.")
        st.download_button("Download approved BOM", approved[1], "approved_bom.csv", "text/csv")
