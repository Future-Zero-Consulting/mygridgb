#!/usr/bin/env python3
"""Fetch a rolling trailing-24-hour window of Balancing Mechanism settlement
data (spanning midnight into yesterday when needed) and write a snapshot to
data/balancing-costs-today.json. Run every 30 minutes by
.github/workflows/balancing-today.yml. This file is overwritten on every run,
not appended to history — the nightly history job finalises each full day.
"""
import json
import collections
import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from balancing_common import BUCKETS, bucket, fetch_period, load_bmu_maps

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_PATH = os.path.join(REPO_ROOT, 'data', 'balancing-costs-today.json')


def fetch_periods(date, period_range):
    """Returns {period: rows} for the given date and period numbers."""
    out = {}
    for period in period_range:
        rows = []
        for side in ('offer', 'bid'):
            rows.extend(fetch_period(date, side, period))
        out[period] = rows
    return out


def main():
    now = datetime.datetime.now(datetime.timezone.utc)
    today = now.date()
    yesterday = today - datetime.timedelta(days=1)

    fuel_raw, site_group = load_bmu_maps()

    # How many of today's periods have settled so far (stop at first empty —
    # periods beyond "now" genuinely don't exist yet).
    today_periods = {}
    covered_today = 0
    for period in range(1, 49):
        rows = []
        for side in ('offer', 'bid'):
            rows.extend(fetch_period(today.isoformat(), side, period))
        if not rows:
            break
        today_periods[period] = rows
        covered_today = period

    # Fill the rest of the rolling 24h window from yesterday's tail end.
    # A full day has 48 periods; today contributed `covered_today` of them,
    # so yesterday's last (48 - covered_today) periods complete the window.
    yesterday_periods = fetch_periods(yesterday.isoformat(), range(covered_today + 1, 49))

    combined = [(yesterday.isoformat(), p, rows) for p, rows in sorted(yesterday_periods.items())]
    combined += [(today.isoformat(), p, rows) for p, rows in sorted(today_periods.items())]
    # Drop periods that came back empty (e.g. the last minute or two of
    # yesterday may not have settled yet right after midnight) rather than
    # treating them as real zero-cost periods.
    combined = [(d, p, rows) for d, p, rows in combined if rows]

    fuel_totals = collections.defaultdict(float)
    fuel_volumes = collections.defaultdict(float)
    site_cost = collections.defaultdict(float)
    by_period = []

    for date, period, rows in combined:
        period_totals = collections.defaultdict(float)
        start_time = None
        for r in rows:
            raw_fuel = fuel_raw.get(r['id'])
            b = bucket(raw_fuel)
            cashflow = r['volume'] * r['finalPrice']
            fuel_totals[b] += cashflow
            fuel_volumes[b] += r['volume']
            period_totals[b] += cashflow
            if b in ('Gas', 'Wind'):
                key = site_group.get(r['id']) or r['id']
                site_cost[key] += cashflow
            if start_time is None:
                start_time = r['startTime']
        by_period.append({'date': date, 'period': period, 'startTime': start_time,
                           **{b: round(period_totals.get(b, 0.0)) for b in BUCKETS}})

    site_cost = {k: round(v) for k, v in site_cost.items() if abs(v) > 1000}

    out = {
        'generated': now.isoformat(),
        'windowStart': by_period[0]['startTime'] if by_period else None,
        'windowEnd': by_period[-1]['startTime'] if by_period else None,
        'periodsCovered': len(combined),
        'source': 'Elexon Insights BMRS API — balancing/settlement/stack (ISPSTACK), rolling trailing 24 hours',
        'totals': {b: round(fuel_totals.get(b, 0.0)) for b in BUCKETS},
        'volumes': {b: round(fuel_volumes.get(b, 0.0)) for b in BUCKETS},
        'grandTotal': round(sum(fuel_totals.values())),
        'byPeriod': by_period,
        'bySite': site_cost,
    }

    with open(OUT_PATH, 'w') as f:
        json.dump(out, f, separators=(',', ':'))

    print(f'{len(combined)} periods covered ({out["windowStart"]} to {out["windowEnd"]}), totals:', out['totals'])


if __name__ == '__main__':
    main()
