"""SPENDS TOKENS (a little, on the grouping model). A task's indicator tick-box call
(agents/choosing.py `indicators_for`) on its own, on data/indicators.json: saved tasks, with what
their analysts used, and new ones naming an indicator in words off its list. For each task, the
indicators the analyst would be shown (ticked plus named by the words, as analyst.tables_for
does) against what it needs, beside what the words alone showed. A needed indicator not shown is
the costly mistake: the analyst can't see its tables. Boxes for every dataset, as on a question
that ticked them all.

    python -m evals.indicators [--only S1,N1] [--repeat N]

Each reply is saved as it comes (runs/indicators_<date>.jsonl), so a rate limit loses nothing.
"""

import asyncio
import json
import os
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent


def listing():
    from stats_desk.analysis.analyses import tables
    from stats_desk.analysis.data import Release
    release = Release(HERE.parent / "data" / "release")
    try:
        return tables(release)
    finally:
        release.close()


def shown(text, task, datasets, ticked):
    from stats_desk.agents.analyst import TABLE_LINE, tables_for
    return sorted({m[1] for line in tables_for(text, task, datasets, ticked).split("\n") if (m := TABLE_LINE.match(line))})


async def run(todo, repeat, out):
    from stats_desk import config
    from stats_desk.agents.choosing import indicators_for
    from stats_desk.core import meter
    from stats_desk.datasets import DATASETS
    datasets = list(DATASETS.values())
    text = listing()
    rows = []
    for case in todo:
        words = shown(text, case["task"], datasets, None)
        for rep in range(1, repeat + 1):
            raw = []
            with meter.metered() as usage:
                ticked = await indicators_for(case["task"], datasets, keep=raw)
            got = shown(text, case["task"], datasets, ticked)
            row = {"id": case["id"], "rep": rep, "model": config.GROUPING_MODEL, "task": case["task"],
                   "reply": raw, "ticked": sorted(ticked) if ticked else None, "shown": got, "words_shown": words,
                   "needs": case["needs"], "tokens": usage.total,
                   "missing": [g for g in case["needs"] if not set(g) & set(got)],
                   "words_missing": [g for g in case["needs"] if not set(g) & set(words)],
                   "read": bool(raw and isinstance(raw[0], dict))}
            rows.append(row)
            with out.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            mark = "MISSING " + str(row["missing"]) if row["missing"] else "ok"
            print(f"{case['id']} #{rep}: {usage.total} tokens, ticked {row['ticked']} -> shown {got} {mark}"
                  + (f" (today's rule missed {row['words_missing']})" if row["words_missing"] else "")
                  + ("" if row["read"] else ", REPLY NOT READ"), flush=True)
    return rows


def main(argv):
    os.environ.setdefault("LANGFUSE_TRACING_ENVIRONMENT", "span")
    only = set(argv[argv.index("--only") + 1].split(",")) if "--only" in argv else None
    repeat = int(argv[argv.index("--repeat") + 1]) if "--repeat" in argv else 1
    cases = json.loads((HERE / "data" / "indicators.json").read_text(encoding="utf-8"))["cases"]
    todo = [c for c in cases if not only or c["id"] in only]
    out = HERE / "runs" / f"indicators_{date.today().isoformat()}.jsonl"
    rows = asyncio.run(run(todo, repeat, out))
    n = len(rows)
    print(f"\n{n} calls: a needed indicator not shown {sum(bool(r['missing']) for r in rows)} "
          f"(today's rule, option c: {sum(bool(r['words_missing']) for r in rows)}); ticked none "
          f"{sum(r['ticked'] is None for r in rows)} (the words then choose: a 'shown' that passes hides it); reply not read "
          f"{sum(not r['read'] for r in rows)}; ~{sum(r['tokens'] for r in rows) // max(n, 1)} tokens a call; "
          f"indicators shown a task {sum(len(r['shown']) for r in rows) / max(n, 1):.1f} "
          f"(today's rule {sum(len(r['words_shown']) for r in rows) / max(n, 1):.1f})")
    print(f"Saved: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
