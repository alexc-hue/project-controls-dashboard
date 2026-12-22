"""
Project Controls Dashboard
---------------------------
Reads a fictional infrastructure project's cost/schedule timeseries, milestone
log, risk register, and change register, computes standard project controls
metrics (EVM, milestone slippage, risk exposure, change impact), prints a
status report, and saves charts.

Run:
    pip install -r requirements.txt
    python dashboard.py
"""

import math
import os

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import pandas as pd

from src import chart_style, metrics
from src.formatting import money

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
ASSETS_DIR = os.path.join(os.path.dirname(__file__), "assets")

# Edit these to match your own project: see README ("point this at your
# own data"). They aren't read from the CSVs: BAC/PROJECT_START/
# PLANNED_FINISH/STATUS_DATE are this fictional project's assumptions, and
# swapping in your own CSVs without also updating these will compute a real
# schedule/cost against the wrong budget, dates, and status cutoff.
BAC = 1_200_000  # Budget at Completion
PROJECT_START = "2026-02-01"
PLANNED_FINISH = "2027-01-31"
STATUS_DATE = "2026-10-31"


def _forecast_str(forecast_finish) -> str:
    return forecast_finish.date().isoformat() if forecast_finish is not None else "not yet forecastable"


def _slip_str(slip_days) -> str:
    """Format a milestone's slip in days, or 'n/a' if the date data was incomplete
    (slip_days is NaN: see metrics.load_milestones' "Date Missing" status)."""
    return f"{int(slip_days):+d}d" if pd.notna(slip_days) else "n/a"


def _num(value, spec: str) -> str:
    """Format an index or percentage, or 'n/a' where metrics.project_summary
    returned NaN because the figure has no meaning yet (nothing earned, say)."""
    return format(value, spec) if pd.notna(value) else "n/a"


def _money(value) -> str:
    return money(value) if pd.notna(value) else "n/a"


def _vac_note(vac) -> str:
    if pd.isna(vac):
        return ""
    return f"({'over' if vac < 0 else 'under'} budget)"


def _milestone_label(row) -> str:
    """Status shown for a milestone. metrics.load_milestones grades every row on
    slip alone, so a finished milestone would read "At Risk"; a finished one is
    reported as completed, on time or late."""
    if row["date_type"] == "Actual" and pd.notna(row["slip_days"]):
        return "Completed Late" if row["slip_days"] > 0 else "Completed"
    return row["milestone_status"]


def _date_tag(row) -> str:
    """'actual' or 'forecast', with a flag on a forecast that is already behind
    the status date: the milestone is unfinished, so its date needs updating."""
    if row["date_type"] == "Actual":
        return "actual"
    stale = pd.notna(row["current_date"]) and row["current_date"] < pd.Timestamp(STATUS_DATE)
    return "forecast, DATE PASSED" if stale else "forecast"


FORECAST_NOTE = ("The milestone log is the forecast. The SPI-adjusted date is a cross-check: "
                 "it assumes the pace to date continues.")
IMPACT_NOTE = "Days are the sum of each change's own estimate, not a time impact analysis."
TOP_RISKS = 5


def _top_open_risks(risks):
    """The highest-exposure risks that are still open. A closed risk keeps its
    last score in the register but is no longer something to act on."""
    return risks[risks["status"] != "Closed"].head(TOP_RISKS)


def _escape_md_cell(value) -> str:
    """Escape/normalize a free-text value so it can't corrupt a markdown table.

    A raw `|` splits into extra columns, a backslash can escape the delimiter
    that follows it, and embedded newlines break the row onto multiple lines.
    """
    if value is None or value != value:  # covers None and NaN (NaN != NaN)
        return ""
    text = str(value)
    text = text.replace("\\", "\\\\").replace("|", "\\|")
    return text.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")


def print_summary(summary: dict, forecast_finish) -> None:
    print("=" * 60)
    print(f"PROJECT STATUS REPORT, as of {summary['status_period']}")
    print("=" * 60)
    print(f"Percent complete (earned):  {_num(summary['percent_complete'], '.1f')}%")
    print()
    print(f"Planned Value (PV):         {_money(summary['pv'])}")
    print(f"Earned Value (EV):          {_money(summary['ev'])}")
    print(f"Actual Cost (AC):           {_money(summary['ac'])}")
    print()
    print(f"Schedule Variance (SV):     {_money(summary['sv'])}  ({_num(summary['sv_pct'], '+.1f')}%)")
    print(f"Cost Variance (CV):         {_money(summary['cv'])}  ({_num(summary['cv_pct'], '+.1f')}%)")
    print(f"SPI (schedule performance): {_num(summary['spi'], '.2f')}")
    print(f"CPI (cost performance):     {_num(summary['cpi'], '.2f')}")
    print()
    print("Original scope, before approved changes:")
    print(f"Estimate at Completion (EAC):  {_money(summary['eac'])}")
    print(f"Estimate to Complete (ETC):    {_money(summary['etc'])}")
    print(f"Variance at Completion (VAC):  {_money(summary['vac'])}  {_vac_note(summary['vac'])}".rstrip())
    print(f"To-Complete Perf. Index (TCPI): {_num(summary['tcpi'], '.2f')}")
    print()
    print(f"Forecast completion (SPI-adjusted): {_forecast_str(forecast_finish)} "
          f"(planned: {PLANNED_FINISH})")


def print_milestones(milestones) -> None:
    print()
    print("-" * 60)
    print("MILESTONES")
    print("-" * 60)
    for _, row in milestones.iterrows():
        print(f"[{_milestone_label(row):>14}] {row['milestone']:<34} "
              f"planned {row['planned_date'].date()}  {_date_tag(row)} {row['current_date'].date()} "
              f"({_slip_str(row['slip_days'])})")
    print()
    print(FORECAST_NOTE)


def print_risks(risks) -> None:
    print()
    print("-" * 60)
    print("TOP OPEN RISKS BY EXPOSURE (probability x impact)")
    print("-" * 60)
    for _, row in _top_open_risks(risks).iterrows():
        overdue_flag = "  [MITIGATION OVERDUE]" if row["overdue"] else ""
        print(f"{row['risk_id']}  exposure={row['exposure']:>2}  "
              f"({row['category']})  {row['description']}{overdue_flag}")

    overdue_count = int(risks["overdue"].sum())
    open_count = int((risks["status"] != "Closed").sum())
    print()
    print(f"Open risks: {open_count}   Overdue mitigations: {overdue_count}")


def print_changes(changes, change_summary: dict) -> None:
    print()
    print("-" * 60)
    print("CHANGE REGISTER")
    print("-" * 60)
    for _, row in changes.iterrows():
        print(f"{row['change_id']}  {money(row['cost_impact']):>10}  "
              f"{row['schedule_impact_days']:+3d}d  ({row['category']}, {row['status']})  "
              f"{row['description']}")
    print()
    print(f"Approved changes: {money(change_summary['approved_cost_impact'])}  "
          f"({change_summary['approved_schedule_days']:+d} days)")
    print(f"Revised budget (BAC + approved changes): {money(change_summary['revised_budget'])}")
    print(f"Pending: {change_summary['pending_count']} change(s), "
          f"{money(change_summary['pending_cost_exposure'])} exposure, "
          f"{change_summary['pending_schedule_exposure_days']:+d} days exposure")
    print(IMPACT_NOTE)


# Per-item charts show at most this many changes or risk labels. Past a few
# dozen, labels overlap and drawing thousands of them is what made large
# registers slow. Every item is still listed in the console report and
# assets/report.md.
CHART_TOP_N = 30


def _largest_changes(changes):
    """The CHART_TOP_N changes with the largest cost impact either way."""
    if len(changes) <= CHART_TOP_N:
        return changes
    keep = changes["cost_impact"].abs().sort_values(ascending=False, kind="stable").index[:CHART_TOP_N]
    return changes.loc[changes.index.isin(keep)]


def _labelled_risks(risks):
    """The risks that get an ID label on the matrix: all of them, or the
    CHART_TOP_N with the highest exposure."""
    if len(risks) <= CHART_TOP_N:
        return risks
    keep = risks["exposure"].sort_values(ascending=False, kind="stable").index[:CHART_TOP_N]
    return risks.loc[risks.index.isin(keep)]


def chart_change_register(changes) -> None:
    ranked = _largest_changes(changes).sort_values("cost_impact")
    colors = [chart_style.STATUS_GOOD if s == "Approved" else chart_style.STATUS_WARNING for s in ranked["status"]]
    fig, ax = plt.subplots(figsize=(9, 5))
    ax.barh(ranked["change_id"] + " - " + ranked["category"], ranked["cost_impact"], color=colors)
    ax.axvline(0, color=chart_style.INK, linewidth=0.8, alpha=0.6)
    ax.set_xlabel("Cost impact ($)")
    title = "Change Register: Cost Impact by Change"
    if len(ranked) < len(changes):
        title += f" ({len(ranked)} largest of {len(changes)})"
    ax.set_title(title)
    handles = [plt.Rectangle((0, 0), 1, 1, color=chart_style.STATUS_GOOD, label="Approved"),
               plt.Rectangle((0, 0), 1, 1, color=chart_style.STATUS_WARNING, label="Pending")]
    ax.legend(handles=handles, loc="lower right", fontsize=8)
    ax.grid(color=chart_style.GRID, linewidth=0.6, axis="x")
    chart_style.apply_chrome(fig, ax)
    fig.tight_layout()
    fig.savefig(os.path.join(ASSETS_DIR, "change_register.png"), dpi=140)
    plt.close(fig)


def write_report_markdown(summary: dict, forecast_finish, milestones, risks, changes, change_summary: dict) -> None:
    lines = [
        f"# Project Status Report, as of {summary['status_period']}",
        "",
        f"**Percent complete (earned):** {_num(summary['percent_complete'], '.1f')}%",
        "",
        "## Earned Value",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Planned Value (PV) | {_money(summary['pv'])} |",
        f"| Earned Value (EV) | {_money(summary['ev'])} |",
        f"| Actual Cost (AC) | {_money(summary['ac'])} |",
        f"| Schedule Variance (SV) | {_money(summary['sv'])} ({_num(summary['sv_pct'], '+.1f')}%) |",
        f"| Cost Variance (CV) | {_money(summary['cv'])} ({_num(summary['cv_pct'], '+.1f')}%) |",
        f"| SPI | {_num(summary['spi'], '.2f')} |",
        f"| CPI | {_num(summary['cpi'], '.2f')} |",
        f"| Estimate at Completion (EAC), original scope | {_money(summary['eac'])} |",
        f"| Estimate to Complete (ETC), original scope | {_money(summary['etc'])} |",
        f"| Variance at Completion (VAC), original scope | {_money(summary['vac'])} "
        f"{_vac_note(summary['vac'])} |",
        f"| To-Complete Performance Index (TCPI) | {_num(summary['tcpi'], '.2f')} |",
        "",
        f"**Forecast completion (SPI-adjusted):** {_forecast_str(forecast_finish)} "
        f"(planned: {PLANNED_FINISH})",
        "",
        "## Milestones",
        "",
        "| Status | Milestone | Planned | Actual/Forecast | Slip |",
        "|---|---|---|---|---|",
    ]
    for _, row in milestones.iterrows():
        lines.append(
            f"| {_milestone_label(row)} | {_escape_md_cell(row['milestone'])} | {row['planned_date'].date()} "
            f"| {row['current_date'].date()} ({_date_tag(row)}) | {_slip_str(row['slip_days'])} |"
        )
    lines += ["", FORECAST_NOTE]

    lines += ["", "## Top Open Risks by Exposure (probability x impact)", "",
              "| Risk | Category | Exposure | Description | Overdue |",
              "|---|---|---|---|---|"]
    for _, row in _top_open_risks(risks).iterrows():
        overdue_flag = "Yes" if row["overdue"] else ""
        lines.append(
            f"| {row['risk_id']} | {_escape_md_cell(row['category'])} | {row['exposure']} "
            f"| {_escape_md_cell(row['description'])} | {overdue_flag} |"
        )

    overdue_count = int(risks["overdue"].sum())
    open_count = int((risks["status"] != "Closed").sum())
    lines += ["", f"**Open risks:** {open_count}   **Overdue mitigations:** {overdue_count}", ""]

    lines += ["", "## Change Register", "",
              "| Change | Cost Impact | Schedule Impact | Category | Status | Description |",
              "|---|---|---|---|---|---|"]
    for _, row in changes.iterrows():
        lines.append(
            f"| {row['change_id']} | {money(row['cost_impact'])} "
            f"| {row['schedule_impact_days']:+d}d | {_escape_md_cell(row['category'])} | {row['status']} "
            f"| {_escape_md_cell(row['description'])} |"
        )
    lines += [
        "",
        f"**Approved changes:** {money(change_summary['approved_cost_impact'])} "
        f"({change_summary['approved_schedule_days']:+d} days)  ",
        f"**Revised budget (BAC + approved changes):** {money(change_summary['revised_budget'])}  ",
        f"**Pending:** {change_summary['pending_count']} change(s), "
        f"{money(change_summary['pending_cost_exposure'])} exposure, "
        f"{change_summary['pending_schedule_exposure_days']:+d} days exposure",
        "",
        IMPACT_NOTE,
        "",
    ]

    with open(os.path.join(ASSETS_DIR, "report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def _period_ends(ts) -> pd.Series:
    """Month-end dates for a timeseries. load_timeseries parses "2026-10" as
    1 October, but the figures are cumulative to the end of the month, so that
    is where they belong on an axis shared with a forecast date."""
    return ts["period_label"] + pd.offsets.MonthEnd(0)


def chart_s_curve(ts, summary, forecast_finish) -> None:
    fig, ax = plt.subplots(figsize=(9, 5.5))
    ax.axhline(BAC, color=chart_style.BASELINE, linestyle="--", linewidth=1,
               label=f"Budget at completion (BAC {money(BAC)})")
    ax.plot(_period_ends(ts).to_numpy(), ts["planned_value_cum"].to_numpy(),
            label="Planned Value (PV)", color=chart_style.SERIES_1, linewidth=2)
    actuals = metrics.actuals_only(ts)
    ax.plot(_period_ends(actuals).to_numpy(), actuals["earned_value_cum"].to_numpy(),
            label="Earned Value (EV)", color=chart_style.SERIES_2, linewidth=2, marker="o", markersize=4)
    ax.plot(_period_ends(actuals).to_numpy(), actuals["actual_cost_cum"].to_numpy(),
            label="Actual Cost (AC)", color=chart_style.SERIES_3, linewidth=2, marker="o", markersize=4)
    if forecast_finish is not None and pd.notna(summary["eac"]):
        ax.scatter([forecast_finish], [summary["eac"]], color=chart_style.SERIES_3, marker="x", s=80,
                   label=f"Forecast cost at completion (EAC {money(summary['eac'])})", zorder=5)
    ax.set_title("Cost & Schedule Performance (S-Curve)")
    ax.set_ylabel("Cumulative value ($)")
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"${x/1000:.0f}k"))
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonthday=-1, interval=2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b %Y"))
    ax.legend(loc="upper left", fontsize=8)
    ax.grid(color=chart_style.GRID, linewidth=0.6)
    chart_style.apply_chrome(fig, ax)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(os.path.join(ASSETS_DIR, "s_curve.png"), dpi=140)
    plt.close(fig)


def chart_spi_cpi_trend(ts) -> None:
    scored = metrics.add_performance_indices(metrics.actuals_only(ts))
    fig, ax = plt.subplots(figsize=(9, 4.5))
    ax.plot(scored["period_label"].to_numpy(), scored["spi"].to_numpy(), label="SPI",
            color=chart_style.SERIES_1, linewidth=2, marker="o")
    ax.plot(scored["period_label"].to_numpy(), scored["cpi"].to_numpy(), label="CPI",
            color=chart_style.SERIES_2, linewidth=2, marker="o")
    ax.axhline(1.0, color=chart_style.BASELINE, linestyle="--", linewidth=1)
    ax.set_title("SPI / CPI Trend")
    ax.set_ylabel("Index (1.0 = on plan)")
    ax.legend(fontsize=8)
    ax.grid(color=chart_style.GRID, linewidth=0.6)
    chart_style.apply_chrome(fig, ax)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(os.path.join(ASSETS_DIR, "spi_cpi_trend.png"), dpi=140)
    plt.close(fig)


def _charted_milestones(milestones):
    """All milestones up to CHART_TOP_N; beyond that the CHART_TOP_N that
    slipped most, kept in their usual order."""
    if len(milestones) <= CHART_TOP_N:
        return milestones
    keep = milestones["slip_days"].sort_values(ascending=False, kind="stable", na_position="last").index[:CHART_TOP_N]
    return milestones.loc[milestones.index.isin(keep)]


def chart_milestones(milestones) -> None:
    total = len(milestones)
    milestones = _charted_milestones(milestones)
    # On Track / At Risk / Delayed grade unfinished work, so they take the status
    # scale. A completed milestone isn't graded and gets its own two colors.
    colors = {"Completed": chart_style.SERIES_1, "Completed Late": chart_style.BASELINE,
              "On Track": chart_style.STATUS_GOOD, "At Risk": chart_style.STATUS_WARNING,
              "Delayed": chart_style.STATUS_CRITICAL}
    labels = [_milestone_label(row) for _, row in milestones.iterrows()]
    fig, ax = plt.subplots(figsize=(9, 5))
    for i, (row, label) in enumerate(zip(milestones.itertuples(), labels)):
        xs = pd.to_datetime([row.planned_date, row.current_date]).to_numpy()
        # .get() with a neutral fallback: a "Date Missing" row (see
        # metrics.load_milestones) has no entry in this status scale, since it
        # isn't a severity reading at all, it's a data-quality gap.
        ax.plot(xs, [i, i], color=colors.get(label, chart_style.INK), linewidth=3,
                solid_capstyle="round")
        ax.scatter(row.planned_date, i, color=chart_style.INK, marker="|", s=100, zorder=3)
    ax.set_yticks(range(len(milestones)))
    ax.set_yticklabels(milestones["milestone"], fontsize=8)
    ax.invert_yaxis()
    title = "Milestones: Planned vs Actual/Forecast (ink tick = planned date)"
    if len(milestones) < total:
        title += f" ({len(milestones)} most slipped of {total})"
    ax.set_title(title)
    handles = [plt.Line2D([0], [0], color=c, linewidth=3, label=s) for s, c in colors.items() if s in labels]
    ax.legend(handles=handles, loc="upper left", bbox_to_anchor=(1.01, 1), fontsize=8)
    ax.grid(color=chart_style.GRID, linewidth=0.6, axis="x")
    chart_style.apply_chrome(fig, ax)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(os.path.join(ASSETS_DIR, "milestones.png"), dpi=140)
    plt.close(fig)


def _spread_overlapping_points(risks):
    """Nudge risks that share the same (probability, impact) cell so labels don't overlap.

    Each risk in a shared cell moves 0.22 along its own angle around the cell
    centre (j-th of n risks at 2*pi*j/n), computed in one pass over the rows.
    """
    risks = risks.copy()
    risks["plot_probability"] = risks["probability"].astype(float)
    risks["plot_impact"] = risks["impact"].astype(float)
    cells = risks.groupby(["probability", "impact"])
    position = cells.cumcount().to_numpy()
    cell_size = cells["probability"].transform("size").to_numpy()
    dx, dy = [], []
    for j, n in zip(position, cell_size):
        if n <= 1:
            dx.append(0.0)
            dy.append(0.0)
            continue
        angle = 2 * math.pi * j / n
        dx.append(0.22 * math.cos(angle))
        dy.append(0.22 * math.sin(angle))
    shared = cell_size > 1
    risks.loc[shared, "plot_probability"] += [d for d, s in zip(dx, shared) if s]
    risks.loc[shared, "plot_impact"] += [d for d, s in zip(dy, shared) if s]
    return risks


def chart_risk_matrix(risks) -> None:
    risks = _spread_overlapping_points(risks)
    fig, ax = plt.subplots(figsize=(6.5, 6))
    open_mask = risks["status"] != "Closed"
    overdue_risks = risks[open_mask & risks["overdue"]]
    active_risks = risks[open_mask & ~risks["overdue"]]
    closed_risks = risks[~open_mask]
    ax.scatter(active_risks["plot_probability"].to_numpy(), active_risks["plot_impact"].to_numpy(),
               s=(active_risks["exposure"] * 60).to_numpy(), color=chart_style.STATUS_WARNING, alpha=0.7,
               edgecolor="white", label="Open / Mitigating")
    ax.scatter(overdue_risks["plot_probability"].to_numpy(), overdue_risks["plot_impact"].to_numpy(),
               s=(overdue_risks["exposure"] * 60).to_numpy(), color=chart_style.STATUS_CRITICAL, alpha=0.7,
               edgecolor="white", label="Open / Mitigation Overdue")
    ax.scatter(closed_risks["plot_probability"].to_numpy(), closed_risks["plot_impact"].to_numpy(),
               s=(closed_risks["exposure"] * 60).to_numpy(), color=chart_style.STATUS_GOOD, alpha=0.5,
               edgecolor="white", label="Closed")
    labelled = _labelled_risks(risks)
    for risk_id, x, y in zip(labelled["risk_id"], labelled["plot_probability"], labelled["plot_impact"]):
        ax.annotate(risk_id, (x, y), fontsize=7, ha="center", va="center", color="white", weight="bold")
    ax.set_xlim(0.5, 5.5)
    ax.set_ylim(0.5, 5.5)
    ax.set_xlabel("Probability (1-5)")
    ax.set_ylabel("Impact (1-5)")
    title = "Risk Matrix (bubble size = exposure)"
    if len(labelled) < len(risks):
        title += f" (labels: {len(labelled)} highest exposure of {len(risks)})"
    ax.set_title(title)
    # Plain markers: the bubbles' own sizes would spill out of the legend box.
    handles = [plt.Line2D([0], [0], marker="o", linestyle="none", color=points.get_facecolor()[0],
                          label=points.get_label())
               for points in ax.collections if len(points.get_offsets())]
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.1), ncol=3, fontsize=8)
    ax.grid(color=chart_style.GRID, linewidth=0.6)
    chart_style.apply_chrome(fig, ax)
    fig.tight_layout()
    fig.savefig(os.path.join(ASSETS_DIR, "risk_matrix.png"), dpi=140)
    plt.close(fig)


def main() -> None:
    os.makedirs(ASSETS_DIR, exist_ok=True)

    ts = metrics.load_timeseries(os.path.join(DATA_DIR, "cost_schedule_timeseries.csv"))
    milestones = metrics.load_milestones(os.path.join(DATA_DIR, "milestones.csv"))
    risks = metrics.load_risk_register(os.path.join(DATA_DIR, "risk_register.csv"), STATUS_DATE)
    changes = metrics.load_change_register(os.path.join(DATA_DIR, "change_register.csv"))

    summary = metrics.project_summary(ts, BAC)
    forecast_finish = metrics.forecast_completion_date(summary["spi"], PROJECT_START, PLANNED_FINISH)
    change_summary = metrics.change_impact_summary(changes, BAC)

    print_summary(summary, forecast_finish)
    print_milestones(milestones)
    print_risks(risks)
    print_changes(changes, change_summary)

    chart_s_curve(ts, summary, forecast_finish)
    chart_spi_cpi_trend(ts)
    chart_milestones(milestones)
    chart_risk_matrix(risks)
    chart_change_register(changes)
    write_report_markdown(summary, forecast_finish, milestones, risks, changes, change_summary)

    print()
    print("-" * 60)
    print(f"Charts and report.md saved to {ASSETS_DIR}")


if __name__ == "__main__":
    main()
