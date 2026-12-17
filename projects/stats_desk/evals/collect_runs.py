"""SPENDS TOKENS. The desk's runs on the eval questions, everything kept, for score.py.

Run by hand, never in CI. Each run is one whole investigation (lead, analysts, code's checks) on
the Groq key in .env, traced (environment "eval" in Langfuse). About 40-60k tokens a run, so
about 4 questions a day on Groq's free 200k: runs are appended as they finish, a run stopped by
the daily limit is not saved, and the next start carries on in the same file.

One run per question is one sample of the desk's behaviour, not its average (`--runs N` for more).

    python -m evals.collect_runs [Q2 Q5 ...] [--runs N] [--name X | --into FILE] [--free-keys]

`--free-keys`: on the desk's free keys instead of GROQ_API_KEY, both at once (see FreeKeys).

Each run's record is also saved to the app's file store (STATS_DESK_STORE_DIR, default
data/store), with its steps: start the app with STATS_DESK_STORE=file and open the link printed
for the run, to read the brief or replay how it ran.
"""

import asyncio
import json
import os
import sys
import time
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
GOLDEN = HERE / "data" / "golden.json"
RUNS = HERE / "runs"


def out_path(name=None):
    """The newest runs file, so a collection stopped by the daily limit carries on in it; a new one
    dated today with `name` (runs_<date>_<name>.jsonl)."""
    if name:
        return RUNS / f"runs_{date.today().isoformat()}_{name}.jsonl"
    return max(RUNS.glob("runs_*.jsonl"), default=RUNS / f"runs_{date.today().isoformat()}.jsonl")


def done(path):
    if not path.exists():
        return set()
    return {(r["id"], r["run"]) for r in map(json.loads, path.read_text(encoding="utf-8").splitlines()) if r}


def _daily_limit(error, kind):
    """The daily-limit error inside `error`, or None. The MCP client's task group wraps an error
    raised inside it in an ExceptionGroup (live: the limit crashed the collection)."""
    if isinstance(error, kind):
        return error
    for inner in getattr(error, "exceptions", ()):
        found = _daily_limit(inner, kind)
        if found is not None:
            return found
    return None


def plain(value):
    return value.model_dump() if hasattr(value, "model_dump") else str(value)


class FreeKeys:
    """`--free-keys`: the runs on the desk's free keys (STATS_DESK_FREE_GROQ_KEYS, one per Groq
    organisation), as a lone free question runs in the app: each call on the key with the most
    room in its minute (llm.QuestionKeys borrowing), a key whose day is spent dropped for the
    rest of the collection. On one key, Q3 spent 259 s of 435 waiting for the minute's tokens
    (2026-12-07). Keys are never printed."""

    def __init__(self, keys):
        self.keys, self.spent = list(keys), set()

    def left(self):
        return [k for k in self.keys if k not in self.spent]

    async def spare(self, key, retry_after):
        self.spent.add(key)
        return next(iter(self.left()), None)

    async def borrow(self, key):
        return [k for k in self.left() if k != key]

    async def drop(self, key, retry_after):
        self.spent.add(key)


@asynccontextmanager
async def on_keys(free):
    """Every model call inside on the free keys (`free`, a FreeKeys), or on GROQ_API_KEY (None)."""
    from stats_desk.core import llm
    from stats_desk.core.governor import DailyLimitReached
    if free is None:
        yield
        return
    if not free.left():
        raise DailyLimitReached("every free key's day is spent", None)
    async with llm.using_key(free.left()[0], spare=free.spare, borrow=free.borrow, spent=free.drop):
        yield


def free_keys(argv):
    """`--free-keys` in argv: a FreeKeys on the desk's keys; else None. Exits when there are none."""
    if "--free-keys" not in argv:
        return None
    from stats_desk import config
    if not config.FREE_KEYS:
        sys.exit("--free-keys: STATS_DESK_FREE_GROQ_KEYS is empty")
    print(f"on the {len(config.FREE_KEYS)} free keys, each call on the one with most room", flush=True)
    return FreeKeys(config.FREE_KEYS)


async def collect(question, qid=None, free=None, store=None, release=""):
    """One investigation, with everything score.py reads. `store`: the question's record is saved
    there too, as the app saves a question's, with the steps its page would have shown, each at
    its second into the run: the app opens it at /?brief=<id> and replays it (decided 2026-12-09,
    so the final eval's runs can be shown; STATS_DESK_STORE=file)."""
    from stats_desk.agents.lead import investigate
    from stats_desk.agents.record import Record
    from stats_desk.analysis.client import connect
    from stats_desk.api.progress import update
    from stats_desk.api.store import new_id
    from stats_desk.core import events
    began = time.monotonic()
    kept = Record(new_id(), question, release, free=free is not None)

    def listen(event):
        said = update(event)
        if said:
            kept.steps.append({"t": round(time.monotonic() - began, 2), "step": said})

    async with on_keys(free):
        async with connect() as analyses:
            with events.listening(listen):
                brief, run = await investigate(analyses, question, via="eval", tags=[qid] if qid else (), record=kept)
    if store is not None:
        await store.save(kept.id, kept.to_doc())
    record = asdict(brief)
    return {"question": question, "brief": {k: v for k, v in record.items() if k != "trace"},
            "trace": brief.trace, "results": analyses.results,
            "calls": {i: list(c) for i, c in analyses.calls.items()},
            "transcripts": run.transcripts, "seconds": round(time.monotonic() - began, 1),
            "brief_id": kept.id}


def main(argv):
    os.environ.setdefault("LANGFUSE_TRACING_ENVIRONMENT", "eval")      # eval runs apart in Langfuse
    from stats_desk.core import trace
    from stats_desk.core.governor import DailyLimitReached
    runs = int(argv[argv.index("--runs") + 1]) if "--runs" in argv else 1
    wanted = {a for a in argv if a.startswith("Q")}
    questions = [q for q in json.loads(GOLDEN.read_text(encoding="utf-8"))["questions"]
                 if not wanted or q["id"] in wanted]
    RUNS.mkdir(exist_ok=True)
    path = (Path(argv[argv.index("--into") + 1]) if "--into" in argv else
            out_path(argv[argv.index("--name") + 1] if "--name" in argv else None))
    have = done(path)
    free = free_keys(argv)
    from stats_desk import config
    from stats_desk.analysis.data import Release
    from stats_desk.api.store import file_store
    store = file_store()
    opened = Release(config.RELEASE_PATH)
    release = opened.released
    opened.close()
    print(f"runs go to {path}; {len(have)} already there; each also to {store.folder}, for the app "
          "(STATS_DESK_STORE=file) to open and replay", flush=True)
    for n in range(1, runs + 1):
        for q in questions:
            if (q["id"], n) in have:
                continue
            try:
                record = asyncio.run(collect(q["question"], q["id"], free, store, release))
            except BaseException as error:
                stop = _daily_limit(error, DailyLimitReached)
                if stop is None:
                    raise
                print(f"{q['id']} run {n}: Groq's daily limit ({stop}); not saved. Run again after it frees up.")
                trace.flush()
                return 1
            with path.open("a", encoding="utf-8") as out:
                out.write(json.dumps({"id": q["id"], "run": n, **record}, default=plain, ensure_ascii=False) + "\n")
            t = record["trace"]
            print(f"{q['id']} run {n}: {t['outcome']}, {t['tokens']['total']:,} tokens, {t['seconds']} s "
                  f"({t['waited seconds']} s waiting); in the app: /?brief={record['brief_id']}", flush=True)
            trace.flush()
    print(f"saved to {path}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
