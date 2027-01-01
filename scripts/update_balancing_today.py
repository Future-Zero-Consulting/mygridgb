#!/usr/bin/env python3
"""Fetch a rolling trailing-24-hour window of Balancing Mechanism settlement
data (spanning midnight into yesterday when needed) and write a snapshot to
data/balancing-costs-today.json. Run every 30 minutes by
.github/workflows/balancing-today.yml. This file is overwritten on every run,
not appended to history — the nightly history job finalises each full day.
"""
import json
import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from balancing_common import (
    fetch_period, load_bmu_maps, new_accumulators, accumulate,
    finalize_site_dict, finalize_bucket_dict, finalize_fine_dict, fetch_generation_by_period,
)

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

    fuel_raw, site_group, solar_ids = load_bmu_maps()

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

    acc = new_accumulators()
    by_period = []

    for date, period, rows in combined:
        period_acc = new_accumulators()
        start_time = None
        for r in rows:
            accumulate(acc, r, fuel_raw, site_group, solar_ids)
            accumulate(period_acc, r, fuel_raw, site_group, solar_ids)
            if start_time is None:
                start_time = r['startTime']
        by_period.append({'date': date, 'period': period, 'startTime': start_time,
                           **finalize_bucket_dict(period_acc['fuel_totals'])})

    # Generation (MWh) for the same window, for the energy-volume comparison.
    wind_mwh, gas_mwh, total_mwh = 0.0, 0.0, 0.0
    for date in {yesterday.isoformat(), today.isoformat()}:
        gen_by_period = fetch_generation_by_period(date)
        for p, rows in (yesterday_periods.items() if date == yesterday.isoformat() else today_periods.items()):
            if not rows or p not in gen_by_period:
                continue
            wind_mwh += gen_by_period[p]['Wind']
            gas_mwh += gen_by_period[p]['Gas']
            total_mwh += gen_by_period[p]['Total']

    out = {
        'generated': now.isoformat(),
        'windowStart': by_period[0]['startTime'] if by_period else None,
        'windowEnd': by_period[-1]['startTime'] if by_period else None,
        'periodsCovered': len(combined),
        'source': 'Elexon Insights BMRS API — balancing/settlement/stack (ISPSTACK), rolling trailing 24 hours',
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

    with open(OUT_PATH, 'w') as f:
        json.dump(out, f, separators=(',', ':'))

    print(f'{len(combined)} periods covered ({out["windowStart"]} to {out["windowEnd"]}), totals:', out['totals'])


if __name__ == '__main__':
    main()
