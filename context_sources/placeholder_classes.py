"""Placeholder classifier classes for the demo scenes, by band.

The demo files carry no output from the signal classifier, so the report's "How sure?"
chips would never show. This gives each demo row the class its band and width suggest,
marked "class_source": "placeholder" so the page can say it is a sample classification.
Rows from `python -m pipeline.ingest --classify` carry a real `signal_class` and no
`class_source`, so they are shown as real with no code change.

    python -m context_sources.placeholder_classes data/observations-site-demo.jsonl

rewrites that file in place. Andrew's scenes get the same through
context_sources/scenarios.py.
"""

import json
import sys
from pathlib import Path

PLACEHOLDER = "placeholder"
FIELDS = ("signal_class", "class_confidence", "class_source")

# (class, low MHz, high MHz, widest it can be in MHz). Width keeps, say, wide noise at
# 915 MHz from being called a sensor; widths follow data/context/radios.json, with room.
BANDS = (
    ("wifi", 2400, 2483.5, 40, 10),  # (..., narrowest MHz) for the two 2.4 GHz classes below
    ("bluetooth", 2400, 2483.5, 2.5, 0.5),
    ("other_ism", 433.05, 434.79, 2, 0),
    ("other_ism", 902, 928, 2, 0),
    ("lora", 863, 870, 0.6, 0),
    ("gnss_jammer", 1559, 1610, 25, 0),
    ("drone_link", 5650, 5950, 25, 0),
)


def placeholder_class(row):
    """The class this row's band and width suggest, or None."""
    mhz = row["center_frequency_hz"] / 1e6
    width = (row.get("bandwidth_hz") or 0) / 1e6
    for name, low, high, widest, narrowest in BANDS:
        if low <= mhz <= high and narrowest <= width <= widest:
            return name
    return None


def annotate(row):
    """Add placeholder class fields to a row, unless it already has a real class."""
    if row.get("signal_class") and row.get("class_source") != PLACEHOLDER:
        return row  # a real classifier result: leave it alone
    row = {key: value for key, value in row.items() if key not in FIELDS}
    name = placeholder_class(row)
    if name:
        # No model produced this, so there is no confidence to report.
        row.update(signal_class=name, class_confidence=None, class_source=PLACEHOLDER)
    return row


def main():
    for path in map(Path, sys.argv[1:]):
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        rows = [annotate(row) for row in rows]
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        named = sum("signal_class" in row for row in rows)
        print(f"{path}: {named} of {len(rows)} rows got a placeholder class")


if __name__ == "__main__":
    main()
