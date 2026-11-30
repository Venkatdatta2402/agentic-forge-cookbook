"""relate's points: states unless a call names others, any field with 10 or more groups, or the
period (each period a point, the levels, as across states). Made-up tables: two monthly ones over
12 months, and two annual ones whose education has 45 groups and no states."""

from datetime import date

import pytest

from stats_desk.agents.analyst import compact
from stats_desk.agents.checks import DIRECTION
from stats_desk.analysis.analyses import recheck, relate
from stats_desk.analysis.data import Refusal, Release
from stats_desk.datasets import DATASETS
from stats_desk.release.store import Table, write

MONTHLY = ["year", "month", "period", "measure", "age", "gender", "sector"]
UR = [5.1, 5.6, 5.0, 5.2, 5.4, 4.9, 4.7, 5.3, 5.5, 5.0, 4.8, 5.2]


def monthly(values):
    return [{"year": 2025, "month": m, "period": date(2025, m, 1), "measure": "CWS", "age": "15 years and above",
             "gender": g, "sector": "rural + urban", "value": round(v + d, 2)}
            for m, v in enumerate(values, 1) for g, d in (("person", 0), ("female", 0.5), ("male", -0.3))]


def annual(f):
    groups = [f"group {i:02d}" for i in range(45)]
    return ([{"year": 2025, "measure": "PS+SS", "education": e, "value": f(i)} for i, e in enumerate(groups)]
            + [{"year": 2025, "measure": "PS+SS", "education": "all", "value": f(22)}])   # between its parts


@pytest.fixture(scope="module")
def made_up(tmp_path_factory):
    path = tmp_path_factory.mktemp("relate") / "plfs.duckdb"
    write(path, DATASETS["plfs"], [
        Table("ur_monthly", "UR, monthly", MONTHLY, monthly(UR)),
        Table("lfpr_monthly", "LFPR, monthly", MONTHLY, monthly([60 - 2 * v for v in UR])),
        Table("ur_annual", "UR, annual", ["year", "measure", "education"], annual(lambda i: 3 + i / 10)),
        Table("lfpr_annual", "LFPR, annual", ["year", "measure", "education"], annual(lambda i: 50 + (i % 7))),
    ])
    release = Release(path)
    yield release
    release.close()


def test_over_time_each_period_both_tables_have_is_a_point(made_up):
    text = relate(made_up, "ur_monthly", "lfpr_monthly", across="period")
    assert "x: UR, monthly, 2025-01 to 2025-12 |" in text
    assert "12 months: ordinary correlation r = -1.00" in text
    assert "across months the two tend to go opposite ways" in text
    assert "this describes these months, not causes" in text
    assert text.endswith("2025-12 5.2, 49.6")
    # the finding's direction is read with its points' name; the lead's short form drops the pairs
    assert DIRECTION["relate"].search(text)["points"] == "months"
    assert "(x, y)" not in compact(text)
    # rechecking "in another period" means nothing for a correlation over every period
    assert "in 2025-" not in recheck(made_up, "relate", {"x_table": "ur_monthly", "y_table": "lfpr_monthly",
                                                          "across": "period"})


def test_over_time_takes_like_periods_and_every_period(made_up):
    with pytest.raises(Refusal, match="ur_monthly is monthly, ur_annual annual"):
        relate(made_up, "ur_monthly", "ur_annual", across="period")
    with pytest.raises(Refusal, match="leave period out of where"):
        relate(made_up, "ur_monthly", "lfpr_monthly", x_where={"period": "2025-06"}, across="period")


def test_any_field_with_ten_or_more_groups_can_be_the_points(made_up):
    text = relate(made_up, "ur_annual", "lfpr_annual", across="education")
    assert "45 education groups: ordinary correlation r = " in text
    assert "this describes education groups, not causes" in text
    # 45 points: the 5 with the highest x and the 5 with the lowest, not every one
    assert "education groups (x, y), the 5 highest and lowest x of 45: group 44 7.4, 52; " in text
    assert "(x, y)" not in compact(text)


def test_a_refusal_says_which_points_the_table_can_take(made_up):
    with pytest.raises(Refusal, match="ur_annual has no states; relate works across states, and no table here has "
                                      "states; or give across: education"):
        relate(made_up, "ur_annual", "lfpr_annual")
    with pytest.raises(Refusal, match="ur_monthly: gender has 2 groups; a correlation needs 10 or more points; "
                                      "across can be: period"):
        relate(made_up, "ur_monthly", "lfpr_monthly", across="gender")
