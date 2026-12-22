"""Regression tests for bugs fixed in commits 5d862d4, d724d53 and 3e12a36, and in
1.2.2 and 1.3.0.

Each test was confirmed to fail with its fix temporarily reverted before
being committed.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib.dates as mdates
import pandas as pd
import pytest

import dashboard
from src.formatting import money
from src.metrics import (
    change_impact_summary,
    forecast_completion_date,
    load_change_register,
    load_milestones,
    load_risk_register,
)

# --- 5d862d4 -----------------------------------------------------------------

def test_negative_money_puts_the_sign_before_the_symbol():
    assert money(-120000) == "-$120,000"
    assert money(120000) == "$120,000"


# --- d724d53 -----------------------------------------------------------------

def test_forecast_rounds_to_the_nearest_day():
    """10 planned days at SPI 0.6 stretch to 16.67 days. The forecast has to
    land on day 17, not carry a fractional day that later floors to 16."""
    forecast = forecast_completion_date(
        spi=0.6, project_start="2026-01-01", planned_finish="2026-01-11"
    )
    assert forecast == pd.Timestamp("2026-01-18")


# --- 3e12a36 -----------------------------------------------------------------

def test_milestone_with_missing_date_is_flagged_not_called_delayed(tmp_path):
    csv = tmp_path / "milestones.csv"
    csv.write_text(
        "milestone,planned_date,current_date,date_type,status\n"
        "Has dates,2026-03-01,2026-03-05,Actual,Complete\n"
        "No current date,2026-04-01,,Forecast,Open\n",
        encoding="utf-8",
    )
    statuses = load_milestones(str(csv)).set_index("milestone")["milestone_status"]
    assert statuses["Has dates"] == "At Risk"
    assert statuses["No current date"] == "Date Missing"


def test_free_text_cannot_break_the_markdown_table():
    assert dashboard._escape_md_cell("a|b\nc") == r"a\|b c"
    assert dashboard._escape_md_cell(None) == ""


# --- 1.2.2 -------------------------------------------------------------------

def test_risk_status_matching_ignores_case_and_whitespace(tmp_path):
    """A " closed" or "CLOSED" risk used to count as open and could be flagged overdue."""
    csv = tmp_path / "risks.csv"
    csv.write_text(
        "risk_id,description,category,probability,impact,status,mitigation_owner,mitigation_due_date\n"
        "R1,a,Tech,3,3, closed ,PM,2026-01-01\n"
        "R2,b,Tech,2,2,CLOSED,PM,2026-01-01\n"
        "R3,c,Tech,1,1,open,PM,2026-01-01\n",
        encoding="utf-8",
    )
    risks = load_risk_register(str(csv), "2026-06-01").set_index("risk_id")
    assert list(risks.loc[["R1", "R2", "R3"], "status"]) == ["Closed", "Closed", "Open"]
    assert list(risks.loc[["R1", "R2", "R3"], "overdue"]) == [False, False, True]


def test_change_status_matching_ignores_case_and_whitespace(tmp_path):
    csv = tmp_path / "changes.csv"
    csv.write_text(
        "change_id,description,category,cost_impact,schedule_impact_days,status,date_raised\n"
        "C1,a,Scope,100,1,approved,2026-01-01\n"
        "C2,b,Scope,200,2, Pending ,2026-01-02\n",
        encoding="utf-8",
    )
    changes = load_change_register(str(csv))
    assert sorted(changes["status"]) == ["Approved", "Pending"]

    raw = pd.DataFrame({"status": ["approved", " Pending "], "cost_impact": [100, 200],
                        "schedule_impact_days": [1, 2]})
    summary = change_impact_summary(raw, bac=1000)
    assert summary["approved_cost_impact"] == 100
    assert summary["pending_count"] == 1


def test_money_does_not_print_minus_zero():
    assert money(-0.4) == "$0"
    assert money(-0.6) == "-$1"


# --- 1.3.0 -------------------------------------------------------------------

DATA = Path(dashboard.DATA_DIR)


def _capture_figure(monkeypatch, tmp_path, draw):
    """Run a chart function and hand back its axes instead of discarding them."""
    monkeypatch.setattr(dashboard, "ASSETS_DIR", str(tmp_path))
    kept = []
    monkeypatch.setattr(dashboard.plt, "close", kept.append)
    draw()
    return kept[0].axes[0]


def _sample():
    ts = dashboard.metrics.load_timeseries(str(DATA / "cost_schedule_timeseries.csv"))
    summary = dashboard.metrics.project_summary(ts, dashboard.BAC)
    forecast = forecast_completion_date(summary["spi"], dashboard.PROJECT_START, dashboard.PLANNED_FINISH)
    return ts, summary, forecast


def test_s_curve_marker_sits_at_the_eac_not_the_budget(monkeypatch, tmp_path):
    """The marker was labelled with the EAC ($1,393,548) but drawn at BAC."""
    ts, summary, forecast = _sample()
    ax = _capture_figure(monkeypatch, tmp_path, lambda: dashboard.chart_s_curve(ts, summary, forecast))
    marker, = ax.collections
    x, y = marker.get_offsets()[0]
    assert y == pytest.approx(summary["eac"])
    assert pd.Timestamp(mdates.num2date(x)).date() == forecast.date()


def test_s_curve_plots_each_period_at_its_month_end(monkeypatch, tmp_path):
    """Month-end figures were drawn on the 1st, so the gap from the end of the
    plan to the forecast marker read 77 days when it is 47."""
    ts, summary, forecast = _sample()
    ax = _capture_figure(monkeypatch, tmp_path, lambda: dashboard.chart_s_curve(ts, summary, forecast))
    planned = next(line for line in ax.lines if line.get_label().startswith("Planned Value"))
    last = pd.Timestamp(planned.get_xdata()[-1])
    assert last == pd.Timestamp(dashboard.PLANNED_FINISH)
    assert (forecast - last).days == 47


def test_s_curve_without_an_eac_draws_no_marker(monkeypatch, tmp_path):
    ts, summary, forecast = _sample()
    ax = _capture_figure(monkeypatch, tmp_path,
                         lambda: dashboard.chart_s_curve(ts, {**summary, "eac": float("nan")}, forecast))
    assert not ax.collections


def test_unavailable_figures_print_na_with_no_verdict(capsys):
    """With nothing earned yet the EAC is NaN. It printed as "$nan (under budget)"."""
    ts = pd.DataFrame({"period_label": [pd.Timestamp("2026-02-01")], "planned_value_cum": [60000],
                       "earned_value_cum": [0], "actual_cost_cum": [62000]})
    summary = dashboard.metrics.project_summary(ts, 1_200_000)
    dashboard.print_summary(summary, None)
    out = capsys.readouterr().out
    assert "nan" not in out
    assert "under budget" not in out
    assert "Variance at Completion (VAC):  n/a\n" in out


def test_closed_risks_are_left_out_of_the_top_list():
    """A closed risk with a high last score used to head the list."""
    risks = pd.DataFrame({"risk_id": ["R1", "R2", "R3"], "status": ["Closed", "Open", "Mitigating"],
                          "exposure": [25, 12, 6]})
    assert list(dashboard._top_open_risks(risks)["risk_id"]) == ["R2", "R3"]


def _milestone(date_type, planned, current, status):
    planned, current = pd.Timestamp(planned), pd.Timestamp(current)
    return pd.Series({"date_type": date_type, "planned_date": planned, "current_date": current,
                      "slip_days": (current - planned).days, "milestone_status": status})


def test_a_finished_milestone_is_not_called_at_risk():
    assert dashboard._milestone_label(_milestone("Actual", "2026-03-01", "2026-03-05", "At Risk")) == "Completed Late"
    assert dashboard._milestone_label(_milestone("Actual", "2026-04-01", "2026-04-01", "On Track")) == "Completed"
    assert dashboard._milestone_label(_milestone("Forecast", "2026-12-01", "2026-12-05", "At Risk")) == "At Risk"


def test_a_forecast_behind_the_status_date_is_flagged():
    assert "DATE PASSED" in dashboard._date_tag(_milestone("Forecast", "2026-09-15", "2026-10-25", "Delayed"))
    assert dashboard._date_tag(_milestone("Forecast", "2026-09-15", "2026-11-03", "Delayed")) == "forecast"
    assert dashboard._date_tag(_milestone("Actual", "2026-09-15", "2026-10-25", "Delayed")) == "actual"


def test_sample_data_agrees_with_its_own_status_date():
    """The sample forecast an unfinished milestone for a date already past, and
    kept the switchgear delivery and ground-condition risks open after delivery
    and civil works were done."""
    status = pd.Timestamp(dashboard.STATUS_DATE)
    milestones = load_milestones(str(DATA / "milestones.csv")).set_index("milestone")
    assert (milestones.loc[milestones["date_type"] == "Forecast", "current_date"] >= status).all()
    assert (milestones.loc[milestones["date_type"] == "Actual", "current_date"] <= status).all()

    risks = load_risk_register(str(DATA / "risk_register.csv"), dashboard.STATUS_DATE).set_index("risk_id")
    assert milestones.loc["Equipment Delivery", "date_type"] == "Actual"
    assert risks.loc["R01", "status"] == "Closed"
    assert milestones.loc["Civil Works Complete", "date_type"] == "Actual"
    assert risks.loc["R02", "status"] == "Closed"


@pytest.mark.parametrize("name", ["milestones", "risk_matrix"])
def test_legend_stays_outside_the_plot(monkeypatch, tmp_path, name):
    """The legends covered the Final Handover bar and risk R09."""
    if name == "milestones":
        data = load_milestones(str(DATA / "milestones.csv"))
    else:
        data = load_risk_register(str(DATA / "risk_register.csv"), dashboard.STATUS_DATE)
    ax = _capture_figure(monkeypatch, tmp_path, lambda: getattr(dashboard, f"chart_{name}")(data))
    renderer = ax.figure.canvas.get_renderer()
    assert not ax.get_legend().get_window_extent(renderer).overlaps(ax.get_window_extent(renderer))
