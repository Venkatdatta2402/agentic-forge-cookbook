"""Time as data: how often a table is published, and what its periods are.

A table's frequency comes from its columns: a `month` column makes it monthly, a `quarter`
column quarterly, a `july_june` column a year from July to June, none of them annual (one row
per calendar year). Each frequency says how its periods are written ("2025", "2025-Q3",
"2025-10", "2023-24"), the word for one ("year", "quarter", "month", "July-June year"), which
period comes next and which is a year earlier. Code asks the frequency, never "is it monthly?",
so a quarterly dataset (GDP) needs nothing new. Periods are written so that their order as text
is their order in time.

A year that doesn't start in January (PLFS's agricultural years, July to June; a financial year,
April to March; a household survey's year, August to July: one line each here) is written as people write it, "2023-24", and is a
series of its own: it overlaps two calendar years, so it is never lined up with one. Each
frequency's periods are told apart by their shape (`of`), except that a split year from 2000-01
to 2011-12 is written as a month is ("2011-12", December 2011). So code that holds a table asks
its frequency (`Table.freq`; a result's table by its name, `of_name`), never the shape: a
series, trend, streak and the periods not published all take the frequency. `of` is left for
text with no table behind it.
"""

import re
from dataclasses import dataclass

# a month as MoSPI's rows name it, -> its number
MONTH_NAMES = {m: i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July", "August", "September",
     "October", "November", "December"], start=1)}
MONTHS = [m[:3].lower() for m in MONTH_NAMES]


@dataclass(frozen=True)
class Frequency:
    name: str                   # as the description names its tables: annual, quarterly, monthly, julyjune
    unit: str                   # one period: year, quarter, month, July-June year
    per_year: int
    part: str | None            # the column naming the part of a year: month, quarter (None: one a year)
    shape: str                  # a period, as a pattern
    words: str                  # what in a task's words means this frequency (checked in WORDS' order)
    window: int | None = None   # periods averaged to smooth a series (3 months), or None
    starts: int = 1             # the month its year starts in: 1, or 7 for a year from July to June
    column: str = "year"        # the column a table of one period a year keeps it in
    said: str = ""              # its name in a sentence ("annual", "July-June"); its `name` if not given

    def __post_init__(self):
        if not self.said:
            object.__setattr__(self, "said", self.name)

    @property
    def within_year(self) -> bool:
        """More than one period a year: a year earlier is a period of its own."""
        return self.per_year > 1

    @property
    def calendar(self) -> bool:
        """Its years are calendar years, January to December."""
        return self.starts == 1

    @property
    def months(self) -> str:
        """The months its years run: "January to December", "July to June"."""
        return f"{list(MONTH_NAMES)[self.starts - 1]} to {list(MONTH_NAMES)[(self.starts - 2) % 12]}"

    def sql(self) -> str:
        """The period of a row as this frequency writes it, in SQL."""
        if self.part == "month":
            return "strftime(period, '%Y-%m')"
        if self.part == "quarter":
            return "CAST(year AS VARCHAR) || '-Q' || CAST(quarter AS VARCHAR)"
        return "CAST(year AS VARCHAR)" if self.column == "year" else f'"{self.column}"'

    def fits(self, period) -> bool:
        """Whether a period is written as this frequency writes them ("2023-24": a split year's
        second year is the one after its first)."""
        text = str(period)
        return bool(re.fullmatch(self.shape, text)) and (self.calendar or _split(text[:4], text[5:]))

    def written(self, period) -> bool:
        """Whether a period as asked is written as this frequency writes them: "2019" a calendar
        year, "2019-20" (or "2019-2020") a July-June year. An annual table reads "2019-20" as 2019,
        so its own `normal` can't tell."""
        text = str(period).strip()
        if self.per_year == 1 and self.calendar:
            return bool(re.fullmatch(r"\d{4}", text))
        return self.fits(self.normal(text))

    def quarter_in(self, period, months) -> tuple[int, int]:
        """A quarter named by its months inside one of this frequency's years, as a calendar
        (year, quarter): "Jul-Sep" of 2023-24 is 2023's third quarter, "Jan-Mar" 2024's first."""
        first = MONTHS.index(str(months).strip().lower()[:3]) + 1
        if first % 3 != 1:
            raise ValueError(f"'{months}' doesn't start a quarter")
        year = self.step(period) + (1 if first < self.starts else 0)
        return year, (first - 1) // 3 + 1

    def quarter_of(self, period, n) -> tuple[int, int]:
        """This year's n-th quarter (1-4, counted from the month it starts in) as a calendar
        (year, quarter): Q1 of the financial year 2025-26 is April to June, 2025's second."""
        if int(n) not in (1, 2, 3, 4):
            raise ValueError(f"no quarter {n}")
        return self.quarter_in(period, MONTHS[(self.starts - 1 + 3 * (int(n) - 1)) % 12])

    def span(self, period) -> tuple[int, int]:
        """The months a period of one a year covers, counted on one line: (first, last)."""
        first = self.step(period) * 12 + self.starts - 1
        return first, first + 11

    def named_in(self, text) -> bool:
        """Whether a task's words point to this frequency. A price or output index's base year
        ("2022-23 base", "base 2011-12", "2011-12=100") names no period: final eval Q11, a task
        on WPI's "2022-23 base" was refused as asking for PLFS's July-June years."""
        text = BASE_YEAR.sub(" ", plain(text))
        if re.search(self.words, text, re.I):
            return True
        return not self.calendar and any(_split(a, b) for a, b in re.findall(r"\b((?:19|20)\d\d)\s*[-/]\s*(\d\d)\b", text))

    def index(self, period) -> int:
        """Which part of its year a period is: 1-12 (months), 1-4 (quarters), 1 (years)."""
        if self.part == "month":
            return int(period[5:7])
        if self.part == "quarter":
            return int(period[-1])
        return 1

    def step(self, period) -> int:
        """A period's place on a time line, one apart from the next."""
        return int(period[:4]) * self.per_year + self.index(period) - (1 if self.per_year == 1 else 0)

    def label(self, step) -> str:
        if self.per_year == 1:
            return str(step) if self.calendar else f"{step}-{(step + 1) % 100:02d}"
        year, i = divmod(step - 1, self.per_year)
        return f"{year}-{i + 1:02d}" if self.part == "month" else f"{year}-Q{i + 1}"

    def next(self, period) -> str:
        return self.label(self.step(period) + 1)

    def year_ago(self, period) -> str | None:
        """The same period a year earlier; None for annual, where it is the previous period."""
        return self.label(self.step(period) - self.per_year) if self.within_year else None

    def normal(self, period) -> str:
        """A period as asked ("2025-10-01", "2025q3", 2025) written as this frequency writes it,
        or as given when it isn't one."""
        text = plain(period).strip()
        if not self.calendar:               # "2023-24", "2023-2024", "2023/24": "2023-24"
            found = re.fullmatch(r"(\d{4})\s*[-/]\s*(\d{4}|\d{2})", text)
            return self.label(int(found[1])) if found and _split(found[1], found[2][-2:]) else text
        if self.part == "quarter":
            found = re.match(r"^(\d{4})\s*-?\s*[Qq]([1-4])", text)
            return f"{found[1]}-Q{found[2]}" if found else text
        return text[:7] if self.part == "month" else text[:4]

    def part_value(self, value) -> str | None:
        """A part of the year as asked (12, "12", "Dec"; 3, "Q3") as this frequency's periods
        write it ("12", "3"), or None when it isn't one."""
        text = str(value).strip().lower()
        if self.part == "month":
            if text.isdigit() and 1 <= int(text) <= 12:
                return f"{int(text):02d}"
            return f"{MONTHS.index(text[:3]) + 1:02d}" if text[:3] in MONTHS else None
        if self.part == "quarter":
            text = text.removeprefix("q")
            return text if text in ("1", "2", "3", "4") else None
        return None

    def part_of(self, period) -> str:
        """A period's part of the year, written as part_value writes it."""
        return period[5:7] if self.part == "month" else period[-1] if self.part == "quarter" else ""


def plain(text) -> str:
    """Text with every kind of hyphen and dash written "-": models write "July‑June 2023‑24" with
    a non-breaking hyphen (U+2011), and a span test's task on July-June years went unseen."""
    return re.sub(r"[‐‑‒–—−]", "-", str(text or ""))


# an index's base year, written beside "base" or as "=100": "2022-23 base", "(2011-12 base)",
# "base year 2011-12", "base: 2022-23", "1986-87=100", "2012 base" (the CPI's), "2011-12 series base"
BASE_YEAR = re.compile(r"\bbase(?:\s+year)?\s*(?:of\s+|:\s*|=\s*)?\(?(?:19|20)\d\d(?:\s*[-/]\s*\d\d)?\b"
                       r"|\b(?:19|20)\d\d(?:\s*[-/]\s*\d\d)?\)?\s*(?:=\s*100\b|(?:series\s+)?-?\s*base(?:d|\s+year)?\b)",
                       re.I)


def _split(first, second) -> bool:
    """Whether two years' digits are a split year's: "2023" and "24"."""
    return second.isdigit() and int(second) == (int(first) + 1) % 100


ANNUAL = Frequency("annual", "year", 1, None, r"\d{4}", r"\bannual|\byears?\b|\b20\d\d\b")
QUARTERLY = Frequency("quarterly", "quarter", 4, "quarter", r"\d{4}-Q[1-4]", r"\bquarter|\bQ[1-4]\b")
MONTHLY = Frequency("monthly", "month", 12, "month", r"\d{4}-(?:0[1-9]|1[0-2])",
                    r"\bmonth|\b\d{4}-\d{2}\b|\b(?:" + "|".join(MONTHS) + r")[a-z]*\b", window=3)
# a year from July to June (PLFS's agricultural years), written "2023-24"; its words also take a
# split year written in a task ("2022-23"), checked by `named_in`
JULY_JUNE = Frequency("julyjune", "July-June year", 1, None, r"\d{4}-\d{2}",
                      r"\bjul[a-z]*(?:\s+\d{4})?\s*(?:-|–|to)\s*jun|\bagricultur(?:al|e) years?\b",
                      starts=7, column="july_june", said="July-June")
# a financial year, April to March (national accounts), written "2025-26"
FINANCIAL = Frequency("fy", "financial year", 1, None, r"\d{4}-\d{2}",
                      r"\b(?:financial|fiscal) years?\b|\bFY\s?\d{2}|\bapr[a-z]*(?:\s+\d{4})?\s*(?:-|–|to)\s*mar",
                      starts=4, column="fy", said="April-March")
# a survey year from August to July (MoSPI's household consumption surveys: 2023-24 ran August
# 2023 to July 2024, its press note of 2025-01-30), written "2023-24"
AUGUST_JULY = Frequency("augjuly", "August-July year", 1, None, r"\d{4}-\d{2}",
                        r"\baug[a-z]*(?:\s+\d{4})?\s*(?:-|–|to)\s*jul",
                        starts=8, column="aug_july", said="August-July")
FREQUENCIES = (MONTHLY, QUARTERLY, ANNUAL, JULY_JUNE, FINANCIAL, AUGUST_JULY)    # the order a period's shape is read in
# the order a task's words are checked in: the split years first (their words name months and
# years), then from the finest ("2026" alone is a year, "October 2026" a month)
WORDS = (JULY_JUNE, FINANCIAL, AUGUST_JULY, MONTHLY, QUARTERLY, ANNUAL)
# the columns that say when a row is, not who it is about
TIME = ("year", *(f.column for f in FREQUENCIES if f.column != "year"), *(f.part for f in FREQUENCIES if f.part), "period")
# a table's name ends in its frequency's: ur_annual, inflation_monthly, ur_julyjune
NAMES = "|".join(f.name for f in FREQUENCIES)


def of_words(text) -> Frequency | None:
    """The frequency a task's words point to, or None."""
    return next((f for f in WORDS if f.named_in(text)), None)


def of_columns(columns) -> Frequency:
    """A table's frequency, from its columns."""
    return (next((f for f in FREQUENCIES if f.part and f.part in columns), None)
            or next((f for f in FREQUENCIES if f.column != "year" and f.column in columns), ANNUAL))


def of(period) -> Frequency:
    """The frequency a period is written in, from its shape alone: for text with no table behind
    it. A split year from 2000-01 to 2011-12 is read as the month it also is; code holding a
    table asks its `freq` instead."""
    return next(f for f in FREQUENCIES if f.fits(period))


def of_name(name) -> Frequency | None:
    """The frequency a table's name ends in: ur_julyjune's July-June years; None if none does."""
    return next((f for f in FREQUENCIES if str(name).endswith(f"_{f.name}")), None)


# ---- a year of one kind asked where another kind is published
#
# "2023-24" is written alike by July-June and April-March years: only words tell them apart
# ("financial year", "FY24", "agricultural year"). A period naming its kind ("FY 2023-24") is read
# as that kind wherever it is asked; a bare one as its table's kind, or its figure's.

SPLIT = tuple(f for f in FREQUENCIES if f.per_year == 1 and not f.calendar)     # years not starting in January
_SPLIT_YEAR = r"((?:19|20)\d\d)\s*[-–/]\s*(\d{4}|\d{2})"


def kind_named(text) -> Frequency | None:
    """The one kind of split year a text's words name ("financial year", "FY25", "April to
    March"; "July to June", "agricultural year"); None when they name neither, or both."""
    named = [f for f in SPLIT if re.search(f.words, plain(text), re.I)]
    return named[0] if len(named) == 1 else None


def read(period) -> tuple:
    """(the kind of year a period names, the period as that kind writes it), or (None, the period
    as given) when it names none. "FY 2023-24", "FY24" and "FY2024" (the financial year ending in
    2024), "April-March 2023-24": April-March's 2023-24; "July-June 2023-24", "agricultural year
    2023-24": July-June's."""
    text = plain(period).strip()
    kind = kind_named(text)
    if kind is None:
        return None, text
    found = re.search(_SPLIT_YEAR, text)
    if found and _split(found[1], found[2][-2:]):
        return kind, kind.label(int(found[1]))
    fy = re.search(r"\bFY\s?((?:19|20)?\d\d)\b", text, re.I)
    if fy and kind is FINANCIAL:
        return kind, kind.label(int(fy[1]) + (2000 if len(fy[1]) == 2 else 0) - 1)
    return None, text


def words_kind(*texts) -> Frequency | None:
    """The kind of split year the first text naming any names (a task's words, then its
    question's); None when it names both, or none does."""
    for text in texts:
        named = [f for f in SPLIT if re.search(f.words, plain(text), re.I)]
        if named:
            return named[0] if len(named) == 1 else None
    return None


_PERIOD_KEYS = ("period", "year", *(f.column for f in FREQUENCIES if f.column != "year"))
_WHERE_TABLE = {"where": "table", "x_where": "x_table", "y_where": "y_table", "each_where": None}


def tag(args: dict, kind) -> dict:
    """An analysis call with its bare split years ("2023-24") written as `kind`'s ("April-March
    2023-24"): the kind the words asking for it name, which the year alone can't say. A monthly or
    quarterly table's periods are left alone ("2011-12" is also December 2011)."""
    if kind is None:
        return args

    def one(v):
        if isinstance(v, list):
            return [one(x) for x in v]
        split = next((f for f in SPLIT if f.written(v)), None) if isinstance(v, str) else None
        return f"{kind.said} {split.normal(v)}" if split and read(v)[0] is None else v

    def where(w):
        if isinstance(w, list):
            return [where(x) for x in w]
        return {k: one(v) if k in _PERIOD_KEYS else v for k, v in w.items()} if isinstance(w, dict) else w

    out = dict(args)
    for key, table_key in _WHERE_TABLE.items():
        table = out.get(table_key) or (out.get("x_table") if table_key == "y_table" else None) if table_key else None
        if key in out and not (table and (of_name(table) or ANNUAL).within_year):
            out[key] = where(out[key])
    if not (of_name(out.get("table")) or ANNUAL).within_year:
        for key in ("start", "end", "vs_start", "vs_end"):
            if out.get(key) is not None:
                out[key] = one(out[key])
    return out


def shared(a, b) -> int:
    """How many months two stretches of months (first, last) share."""
    return max(0, min(a[1], b[1]) - max(a[0], b[0]) + 1)


def months_text(a, b) -> str:
    """A stretch of months in words: "April to December 2023", "July 2023 to March 2024"."""
    name = list(MONTH_NAMES)
    if a // 12 == b // 12:
        return f"{name[a % 12]} to {name[b % 12]} {a // 12}" if a != b else f"{name[a % 12]} {a // 12}"
    return f"{name[a % 12]} {a // 12} to {name[b % 12]} {b // 12}"


def overlapping(span, freq) -> list:
    """The years of `freq` (one a year) sharing months with a stretch of months, each with how many:
    April-March 2023-24 shares 9 months with calendar 2023 and 3 with 2024; calendar 2023 shares
    6 with each of the July-June years 2022-23 and 2023-24."""
    out = []
    for y in range(span[0] // 12 - 1, span[1] // 12 + 1):
        months = shared(span, freq.span(freq.label(y)))
        if months:
            out.append((freq.label(y), months))
    return out


def inside(span, freq, held) -> list:
    """The periods of `held` (of `freq`, one a year) lying wholly inside a stretch of months."""
    return [p for p in held if span[0] <= freq.span(p)[0] and freq.span(p)[1] <= span[1]]


def missing(periods, freq) -> list:
    """The periods of `freq` between the first and last that aren't in `periods` (in order)."""
    if not periods:
        return []
    f = freq
    held = set(periods)
    return [f.label(s) for s in range(f.step(periods[0]), f.step(periods[-1])) if f.label(s) not in held]
