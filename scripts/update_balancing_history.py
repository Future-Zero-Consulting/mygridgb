#!/usr/bin/env python3
"""Fetch one day's Balancing Mechanism cost data from Elexon and append it to
data/balancing-costs-history.json. Run daily by .github/workflows/balancing-history.yml.
"""
import json
import sys
import datetime
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from balancing_common import (
    fetch_period, load_bmu_maps, new_accumulators, accumulate,
    finalize_site_dict, finalize_bucket_dict, finalize_fine_dict, fetch_generation_mwh,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HISTORY_PATH = os.path.join(REPO_ROOT, 'data', 'balancing-costs-history.json')
MAX_DAYS_KEPT = 400


def build_day(date, fuel_raw, site_group, solar_ids):
    acc = new_accumulators()
    by_period = []
    for period in range(1, 49):
        period_acc = new_accumulators()
        start_time = None
        for side in ('offer', 'bid'):
            for r in fetch_period(date, side, period):
                accumulate(acc, r, fuel_raw, site_group, solar_ids)
                accumulate(period_acc, r, fuel_raw, site_group, solar_ids)
                if start_time is None:
                    start_time = r['startTime']
        if start_time is not None:
            by_period.append({'period': period, 'startTime': start_time,
                               **finalize_bucket_dict(period_acc['fuel_totals'])})

    wind_mwh, gas_mwh, total_mwh = fetch_generation_mwh(date)

    return {
        'date': date,
        'totals': finalize_bucket_dict(acc['fuel_totals']),
        'totalsUp': finalize_bucket_dict(acc['fuel_up']),
        'totalsDown': finalize_bucket_dict(acc['fuel_down']),
        'totalsUpFine': finalize_fine_dict(acc['fine_up']),
        'totalsDownFine': finalize_fine_dict(acc['fine_down']),
        'volumes': finalize_bucket_dict(acc['fuel_volumes']),
        'volumesUp': finalize_bucket_dict(acc['fuel_volumes_up']),
        'volumesDown': finalize_bucket_dict(acc['fuel_volumes_down']),
        'grandTotal': round(sum(acc['fuel_totals'].values())),
        'byPeriod': by_period,
        'bySite': finalize_site_dict(acc['site_total']),
        'bySiteUp': finalize_site_dict(acc['site_up']),
        'bySiteDown': finalize_site_dict(acc['site_down']),
        'generationWindMWh': round(wind_mwh),
        'generationGasMWh': round(gas_mwh),
        'generationTotalMWh': round(total_mwh),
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

    fuel_raw, site_group, solar_ids = load_bmu_maps()

    day = build_day(target_date, fuel_raw, site_group, solar_ids)
    history['days'].append(day)
    history['days'].sort(key=lambda d: d['date'])
    history['days'] = history['days'][-MAX_DAYS_KEPT:]

    with open(HISTORY_PATH, 'w') as f:
        json.dump(history, f, separators=(',', ':'))

    print(f'added {target_date}:', day['totals'])


if __name__ == '__main__':
    main()
