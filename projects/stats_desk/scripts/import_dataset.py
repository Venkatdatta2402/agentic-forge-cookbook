"""The importer, run by hand (release/importer.py). No model calls, no tokens.

    python scripts/import_dataset.py probe <MCP name>     fetch what the drafter reads: MoSPI's listing,
                                                          indicators, metadata and one whole period of
                                                          rows per base and frequency -> data/probes/<key>.json
    python scripts/import_dataset.py draft <key>          the draft description -> data/drafts/<key>.toml,
                                                          with what to review; beside a hand-written
                                                          description, each fact compared

A draft is reviewed before it becomes datasets/<key>.toml (datasets/README.md, step 2).
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from stats_desk import config
from stats_desk.datasets import DATASETS
from stats_desk.release import importer
from stats_desk.release.mospi import LiveTransport, Mospi

ROOT = Path(__file__).resolve().parent.parent
PROBES, DRAFTS = ROOT / "data" / "probes", ROOT / "data" / "drafts"


async def fetch(mcp):
    transport = LiveTransport(config.MOSPI_URL)
    try:
        return await importer.probe(Mospi(transport), mcp)
    finally:
        await transport.close()


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["probe", "draft"])
    parser.add_argument("name", help="MoSPI's name for the dataset (probe), or its key (draft)")
    args = parser.parse_args(argv)
    key = args.name.lower()
    if args.command == "probe":
        p = asyncio.run(fetch(args.name.upper()))
        PROBES.mkdir(parents=True, exist_ok=True)
        path = PROBES / f"{key}.json"
        path.write_text(json.dumps(p, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"saved {path}: {len(p['samples'])} samples, {sum(len(s['rows']) for s in p['samples']):,} rows")
        return 0
    path = PROBES / f"{key}.json"
    if not path.exists():
        print(f"no probe of {key}: run `import_dataset.py probe {key.upper()}` first")
        return 1
    d = importer.draft(json.loads(path.read_text(encoding="utf-8")))
    DRAFTS.mkdir(parents=True, exist_ok=True)
    (DRAFTS / f"{key}.toml").write_text(importer.to_toml(d), encoding="utf-8")
    print(f"draft: {DRAFTS / f'{key}.toml'}\nto review:")
    for r in d.review:
        print(f"  - {r}")
    if key in DATASETS:
        rows = (importer.compare_coded if "per" in d.facts else importer.compare)(d, DATASETS[key])
        counted = [r for r in rows if r[1] is not None]
        print(f"against datasets/{key}.toml: {sum(1 for r in counted if r[1] is True)} of {len(counted)} facts the same, "
              f"{sum(1 for r in counted if r[1] == importer.MORE)} where MoSPI publishes more than was taken")
        for fact, same, mine, theirs in rows:
            if same is not True:
                said = {False: "differs", None: "names", importer.MORE: "more at MoSPI"}[same]
                print(f"  {said}: {fact}: draft {mine} | hand {theirs}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
