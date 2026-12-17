"""Each dataset's source: what only that dataset needs to become stored tables. A dataset whose
description says everything (the importer's, reviewed) has none of its own: the generic source
reads its description (generic.py). Every source has the same shape (tests/test_check.py checks
it is there):

    jobs(mospi) -> [Job]           the downloads that make up the whole dataset (release/update.Job)
    check(mospi, raw) -> [Job]     those with something new at MoSPI, in a few small requests
    build(raw: Path) -> Built      its downloaded rows (data/raw/<key>) as clean tables
                                   (release/store.Table), with what its profiles must say

and everything after that is every dataset's: storing the tables, their cards, the release line,
the check that shared names match (release/store.py), the profiles (release/build.py), the
whole build (release/builder.py). A source holds only its dataset's quirks: PLFS's copies of one
figure in two tables and its unstated ages; CPI's two bases and MoSPI's spellings.
"""

from dataclasses import dataclass, field
from importlib import import_module
from importlib.util import find_spec


@dataclass
class Built:
    tables: list                                       # release/store.Table, in the order stored
    # {table: [line]}: what only the source knows that a table's profile must say (PLFS: the band
    # its age-less rows were read as, how its monthly measure was found); none for CPI
    notes: dict = field(default_factory=dict)
    log: list = field(default_factory=list)            # what the build found, for whoever runs it


def source(key):
    """The source of a dataset: its own module, release/sources/<key>.py, where its rows have
    quirks no description says; else the generic source, built from its description alone
    (sources/generic.py)."""
    if find_spec(f"{__name__}.{key}") is not None:
        return import_module(f"{__name__}.{key}")
    from ...datasets import DATASETS
    from .generic import Generic
    return Generic(DATASETS[key])
