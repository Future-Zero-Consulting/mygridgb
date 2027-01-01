#!/usr/bin/env python3
"""Fetch today's settled Balancing Mechanism periods so far and write a
same-day snapshot to data/balancing-costs-today.json. Run every 30 minutes
by .github/workflows/balancing-today.yml. Unlike update_balancing_history.py,
this is a partial-day snapshot that gets overwritten on every run, not
appended to history — the nightly history job finalises the completed day.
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


def main():
    target_date = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    fuel_raw, site_group = load_bmu_maps()

    fuel_totals = collections.defaultdict(float)
    fuel_volumes = collections.defaultdict(float)
    site_cost = collections.defaultdict(float)
    by_period = {}
    periods_covered = 0

    for period in range(1, 49):
        rows = []
        for side in ('offer', 'bid'):
            rows.extend(fetch_period(target_date, side, period))
        if not rows:
            break  # no more settled periods yet today

        periods_covered = period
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

        by_period[period] = {'period': period, 'startTime': start_time,
                              **{b: round(period_totals.get(b, 0.0)) for b in BUCKETS}}

    site_cost = {k: round(v) for k, v in site_cost.items() if abs(v) > 1000}

    out = {
        'date': target_date,
        'generated': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'periodsCovered': periods_covered,
        'source': 'Elexon Insights BMRS API — balancing/settlement/stack (ISPSTACK), settled periods so far today',
        'totals': {b: round(fuel_totals.get(b, 0.0)) for b in BUCKETS},
        'volumes': {b: round(fuel_volumes.get(b, 0.0)) for b in BUCKETS},
        'grandTotal': round(sum(fuel_totals.values())),
        'byPeriod': [by_period[p] for p in sorted(by_period)],
        'bySite': site_cost,
    }

    with open(OUT_PATH, 'w') as f:
        json.dump(out, f, separators=(',', ':'))

    print(f'{target_date}: {periods_covered} periods covered, totals:', out['totals'])


if __name__ == '__main__':
    main()
