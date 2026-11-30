"""SPENDS TOKENS (a little, on the grouping model). The tick-box call (agents/choosing.py) on its
own, on the span cases that say which profiles a question needs (data/spans.json "pick"; the
eval's questions from golden.json): for each question, the datasets it ticks against those of
the profiles it needs. A needed dataset left unticked is the costly mistake: the lead would not
be told of it. A dataset ticked beyond them is listed, to read: a link worth checking, or noise.

    python -m evals.choosing [--only Q1,I2] [--repeat N]

Each reply is saved as it comes (runs/choosing_<date>.jsonl), so a rate limit loses nothing.
"""

import asyncio
import json
import os
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent


def cases(only=None):
    from stats_desk.datasets import CATALOG
    spans = json.loads((HERE / "data" / "spans.json").read_text(encoding="utf-8"))
    golden = {q["id"]: q["question"] for q in json.loads((HERE / "data" / "golden.json").read_text(encoding="utf-8"))["questions"]}
    out = []
    for c in spans["pick"]:
        if only and c["id"] not in only:
            continue
        needed = sorted({CATALOG.dataset_of(n.split("_")[0].lower()).key for n in c["needed"]})
        out.append({"id": c["id"], "question": c.get("question") or golden[c["id"]], "needed": needed})
    return out


async def run(todo, repeat, out):
    from stats_desk import config
    from stats_desk.agents.choosing import datasets_for
    from stats_desk.core import meter
    from stats_desk.datasets import DATASETS
    rows = []
    for case in todo:
        for rep in range(1, repeat + 1):
            raw = []
            with meter.metered() as usage:
                got = [d.key for d in await datasets_for(case["question"], list(DATASETS.values()), keep=raw)]
            row = {"id": case["id"], "rep": rep, "model": config.GROUPING_MODEL, "question": case["question"],
                   "reply": raw, "got": got, "needed": case["needed"], "tokens": usage.total,
                   "missing": [k for k in case["needed"] if k not in got],
                   "extra": [k for k in got if k not in case["needed"]],
                   "read": bool(raw and isinstance(raw[0], dict))}
            rows.append(row)
            with out.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            mark = "MISSING " + ",".join(row["missing"]) if row["missing"] else "ok"
            print(f"{case['id']} #{rep}: {usage.total} tokens, ticked {got} (needs {case['needed']}) {mark}"
                  + (f", also {row['extra']}" if row["extra"] else "") + ("" if row["read"] else ", REPLY NOT READ"),
                  flush=True)
    return rows


def main(argv):
    os.environ.setdefault("LANGFUSE_TRACING_ENVIRONMENT", "span")
    only = set(argv[argv.index("--only") + 1].split(",")) if "--only" in argv else None
    repeat = int(argv[argv.index("--repeat") + 1]) if "--repeat" in argv else 1
    out = HERE / "runs" / f"choosing_{date.today().isoformat()}.jsonl"
    rows = asyncio.run(run(cases(only), repeat, out))
    n = len(rows)
    print(f"\n{n} calls: needed dataset missing {sum(bool(r['missing']) for r in rows)}; "
          f"extra ticked {sum(bool(r['extra']) for r in rows)}; reply not read {sum(not r['read'] for r in rows)}; "
          f"~{sum(r['tokens'] for r in rows) // max(n, 1)} tokens a call")
    print(f"Saved: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
