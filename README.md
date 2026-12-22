# Project Controls Dashboard

![CI](https://github.com/alexc-hue/project-controls-dashboard/actions/workflows/tests.yml/badge.svg) [![codecov](https://codecov.io/gh/alexc-hue/project-controls-dashboard/graph/badge.svg)](https://codecov.io/gh/alexc-hue/project-controls-dashboard) [![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE) ![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)

Operationalizes the standard project controls status cycle, earned value
performance, schedule slippage, risk exposure, and change impact, as software
instead of a spreadsheet rebuilt every reporting period. Feed it a
cost/schedule timeseries, a milestone log, a risk register, and a change
register, and it produces the same status report and charts a project
controls function would hand to a steering committee.

The project-controls toolkit is six tools:
**project-controls-dashboard** (this repo),
[schedule-health-analyzer](https://github.com/alexc-hue/schedule-health-analyzer),
[change-control-register](https://github.com/alexc-hue/change-control-register),
[risk-trend-tracker](https://github.com/alexc-hue/risk-trend-tracker),
[project-controls-reporting-engine](https://github.com/alexc-hue/project-controls-reporting-engine),
[recovery-scenario-planner](https://github.com/alexc-hue/recovery-scenario-planner).
A separate practice model applies the same methods to data center
delivery, on synthetic data:
[commissioning-readiness-gate](https://github.com/alexc-hue/commissioning-readiness-gate).

![S-curve](assets/s_curve.png)

## Problem

On most projects, "are we on track?" gets answered from a gut feeling or a stale
Gantt chart, because pulling together EVM metrics (SPI, CPI, EAC), milestone
slippage, and a ranked risk view usually means a manual spreadsheet exercise
redone every reporting cycle. This project automates that exercise: point it at
four CSVs and it produces the same status report a project controls function
would hand to a steering committee.

## Approach

- Model the project as four inputs a controls function already tracks: a
  cumulative PV/EV/AC timeseries, a milestone log (planned vs. actual/forecast
  dates), a risk register (probability × impact, mitigation owners and due
  dates), and a change register (cost/schedule impact, approval status).
- Compute standard EVM metrics (SV, CV, SPI, CPI, EAC, ETC, VAC, TCPI) as of the
  latest reporting period, plus an SPI-adjusted forecast completion date.
  These are the standard earned value formulas used in EVM systems built to
  ANSI/EIA-748, not a custom scoring scheme.
- Classify each unfinished milestone as On Track / At Risk / Delayed from its
  slip in days, mark finished ones Completed or Completed Late, flag a forecast
  date that has already passed, and flag open risks whose mitigation is overdue.
- Treat the milestone log as the forecast. The SPI-adjusted date is printed as a
  cross-check on it, because it assumes the pace to date continues whatever work
  is left.
- Sum approved changes into a revised budget (BAC plus approved cost impact),
  reported separately from CPI/EAC rather than folded into them, so
  performance variance (how the work is going) stays distinguishable from
  scope-change variance (how much the baseline itself moved).
- Render five charts (S-curve, SPI/CPI trend, milestone timeline, risk matrix,
  change register) and print a console status report in the same shape a
  weekly report would use.

The sample data is a fictional 12-month infrastructure project (substation
upgrade) that starts on plan and slips from month five onward, chosen
deliberately so the dashboard has something to actually flag, rather than a
project with nothing to report.

## Implementation

Built in Python so the methodology runs as reproducible code rather than a
spreadsheet that drifts from version to version: pandas for the EVM/date
calculations, matplotlib for the charts. No external services or APIs,
everything runs from local CSVs.

## Result

```
============================================================
PROJECT STATUS REPORT, as of 2026-10
============================================================
Percent complete (earned):  77.5%

Planned Value (PV):         $1,050,000
Earned Value (EV):          $930,000
Actual Cost (AC):           $1,080,000

Schedule Variance (SV):     -$120,000  (-11.4%)
Cost Variance (CV):         -$150,000  (-16.1%)
SPI (schedule performance): 0.89
CPI (cost performance):     0.86

Original scope, before approved changes:
Estimate at Completion (EAC):  $1,393,548
Estimate to Complete (ETC):    $313,548
Variance at Completion (VAC):  -$193,548  (over budget)
To-Complete Perf. Index (TCPI): 2.25

Forecast completion (SPI-adjusted): 2027-03-19 (planned: 2027-01-31)
```

This block is checked in CI against what the script actually prints (see `tests/test_readme_result.py`), so it can't quietly fall out of date.

Plus a milestone list with slip-in-days, and the top open risks ranked by
exposure with overdue mitigations flagged.

A saved copy of this report is generated alongside the charts: see
[assets/report.md](assets/report.md).

## Screenshots

**Cost & schedule performance (S-curve):** planned vs. earned vs. actual at each
month end. The dashed line is the budget; the cross is the forecast cost (EAC)
at the SPI-adjusted finish.

![S-curve](assets/s_curve.png)

**SPI/CPI trend:** cost and schedule performance index by reporting period.

![SPI/CPI trend](assets/spi_cpi_trend.png)

**Milestones:** planned date (ink tick) vs. actual/forecast, colored by
status.

![Milestones](assets/milestones.png)

**Risk matrix:** probability × impact, bubble size = exposure.

![Risk matrix](assets/risk_matrix.png)

**Change register:** cost impact by change, approved vs. pending.

![Change register](assets/change_register.png)

## What I learned

Framing this as "what would I actually hand to a steering committee" rather
than "what's a cool chart to build" is what kept the scope in check: five
charts and one status report cover the questions a sponsor actually asks
(are we late, are we over budget, what's driving it, what's still open), and
anything past that would have been decoration rather than signal. The other
useful constraint was picking sample data that tells a story: a project that's
perfectly on plan doesn't exercise the variance/forecast/risk-ranking logic at
all, so the dashboard is only as convincing as the scenario behind it.

## Limitations

- Reads from local CSVs. On a real programme this would sit alongside the
  client's existing scheduling and cost tools (Primavera P6, MS Project, an
  ERP cost module), exporting the fields it needs, not replacing them as the
  system of record.
- Risk probability/impact scores and change approval decisions are taken as
  given inputs, not generated by the tool. Deciding what a risk scores or
  whether a change gets approved stays a PMO judgment call; this reports
  the consequences of those decisions, it doesn't make them.
- In the sample data, actual cost covers the original scope only. Approved
  change costs are not in it, so CPI, EAC and VAC are all measured against the
  original budget. If your cost report books change work into actual cost, add
  the approved changes to `BAC` and to the planned and earned values first, or
  the overrun will be overstated.
- The schedule impact of changes is a plain sum of the days estimated on each
  one. It is not a time impact analysis, which would run each change through
  the schedule network.
- No workflow/approval-chain modeling beyond a final status field, and no
  multi-currency or multi-contract-type handling.
- Size-tested with `benchmarks/size_test.py` on a 2018 laptop (Intel
  i7-8750H, Python 3.14), single runs, so treat the numbers as a guide: risk
  and change registers of 1,000 entries each run end to end in about 4
  seconds, 10,000 each in about 7 and 100,000 each in under 40. The change
  and milestone charts show at most 30 items and the risk matrix labels the
  30 highest-exposure risks; the console report and report.md list
  everything.

## Run it

```bash
pip install -r requirements.txt
python dashboard.py
```

Swap in your own `data/cost_schedule_timeseries.csv`, `data/milestones.csv`,
`data/risk_register.csv`, and `data/change_register.csv` (same columns) to
point it at a real project. The `BAC`/`PROJECT_START`/`PLANNED_FINISH`/
`STATUS_DATE` constants near the top of `dashboard.py` are this fictional
project's assumptions too, not read from the CSVs, so update those by hand
as well.

To see how it copes with bigger generated risk and change registers, run
`python benchmarks/size_test.py`. It prints run time and peak memory at each
size. It's a hand-run check, not part of the test suite; measured numbers
are under Limitations.
