#!/usr/bin/env python3
"""Fetch one day's Balancing Mechanism cost data from Elexon and append it to
data/balancing-costs-history.json. Run daily by .github/workflows/balancing-history.yml.
"""
import json
import sys
import collections
import datetime
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from balancing_common import BUCKETS, bucket, fetch_period, load_bmu_maps

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HISTORY_PATH = os.path.join(REPO_ROOT, 'data', 'balancing-costs-history.json')
MAX_DAYS_KEPT = 400


def build_day(date, fuel_raw, site_group):
    fuel_totals = collections.defaultdict(float)
    fuel_volumes = collections.defaultdict(float)
    site_cost = collections.defaultdict(float)

    for period in range(1, 49):
        for side in ('offer', 'bid'):
            for r in fetch_period(date, side, period):
                raw_fuel = fuel_raw.get(r['id'])
                b = bucket(raw_fuel)
                cashflow = r['volume'] * r['finalPrice']
                fuel_totals[b] += cashflow
                fuel_volumes[b] += r['volume']
                if b in ('Gas', 'Wind'):
                    key = site_group.get(r['id']) or r['id']
                    site_cost[key] += cashflow

    site_cost = {k: round(v) for k, v in site_cost.items() if abs(v) > 1000}

    return {
        'date': date,
        'totals': {b: round(fuel_totals.get(b, 0.0)) for b in BUCKETS},
        'volumes': {b: round(fuel_volumes.get(b, 0.0)) for b in BUCKETS},
        'grandTotal': round(sum(fuel_totals.values())),
        'bySite': site_cost,
    }


def main():
    target_date = sys.argv[1] if len(sys.argv) > 1 else (
        datetime.date.today() - datetime.timedelta(days=1)
    ).isoformat()

    with open(HISTORY_PATH) as f:
        history = json.load(f)

    if any(d['date'] == target_date for d in history['days']):
        print(f'{target_date} already present, skipping')
        return

    fuel_raw, site_group = load_bmu_maps()

    day = build_day(target_date, fuel_raw, site_group)
    history['days'].append(day)
    history['days'].sort(key=lambda d: d['date'])
    history['days'] = history['days'][-MAX_DAYS_KEPT:]

    with open(HISTORY_PATH, 'w') as f:
        json.dump(history, f, separators=(',', ':'))

    print(f'added {target_date}:', day['totals'])


if __name__ == '__main__':
    main()
