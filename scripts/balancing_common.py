"""Shared helpers for the Balancing Costs data pipeline (history + today snapshots)."""
import json
import re
import sys
import urllib.request

BASE = 'https://data.elexon.co.uk/bmrs/api/v1/balancing/settlement/stack/all'
BMU_URL = 'https://data.elexon.co.uk/bmrs/api/v1/reference/bmunits/all'
BUCKETS = ['Wind', 'Gas', 'Interconnector', 'Other']


def bucket(raw):
    if raw == 'WIND':
        return 'Wind'
    if raw in ('CCGT', 'OCGT'):
        return 'Gas'
    if raw and raw.startswith('INT'):
        return 'Interconnector'
    return 'Other'


def site_key(elexon_id, ngc_id):
    """Group BM units belonging to the same physical plant, e.g. "CNQPS-1" and
    "CNQPS-2" both become "CNQPS". Uses the national grid BMU code (shared
    per-site prefix) rather than lead party name, since one company can own
    several separate stations (e.g. Uniper owns Connah's Quay, Grain, etc.)."""
    base = ngc_id or elexon_id
    return re.sub(r'-?\d+[A-Z]?$', '', base)


def fetch_json(url):
    with urllib.request.urlopen(url, timeout=30) as resp:
        return json.load(resp)


def fetch_period(date, side, period):
    url = f'{BASE}/{side}/{date}/{period}'
    try:
        return fetch_json(url).get('data', [])
    except Exception as e:
        print(f'warning: failed {side} period {period}: {e}', file=sys.stderr)
        return []


def load_bmu_maps():
    """Returns (fuel_raw, site_group): elexonBmUnit -> fuelType, elexonBmUnit -> site group key."""
    bmunits = fetch_json(BMU_URL)
    fuel_raw = {u['elexonBmUnit']: u.get('fuelType') for u in bmunits if u.get('elexonBmUnit')}
    site_group = {
        u['elexonBmUnit']: site_key(u['elexonBmUnit'], u.get('nationalGridBmUnit'))
        for u in bmunits if u.get('elexonBmUnit')
    }
    return fuel_raw, site_group


def new_accumulators():
    """Fresh set of running totals for a day (or rolling window)."""
    return {
        'fuel_totals': {b: 0.0 for b in BUCKETS},
        'fuel_up': {b: 0.0 for b in BUCKETS},
        'fuel_down': {b: 0.0 for b in BUCKETS},
        'fuel_volumes': {b: 0.0 for b in BUCKETS},
        'site_total': {},
        'site_up': {},
        'site_down': {},
    }


def accumulate(acc, row, fuel_raw, site_group):
    """Folds one ISPSTACK acceptance row into the running totals in `acc`.
    volume > 0 is a generator turning up (offer); volume < 0 is turning down (bid)."""
    b = bucket(fuel_raw.get(row['id']))
    cashflow = row['volume'] * row['finalPrice']
    acc['fuel_totals'][b] += cashflow
    acc['fuel_volumes'][b] += row['volume']
    if row['volume'] > 0:
        acc['fuel_up'][b] += cashflow
    elif row['volume'] < 0:
        acc['fuel_down'][b] += cashflow
    if b in ('Gas', 'Wind'):
        key = site_group.get(row['id']) or row['id']
        acc['site_total'][key] = acc['site_total'].get(key, 0.0) + cashflow
        if row['volume'] > 0:
            acc['site_up'][key] = acc['site_up'].get(key, 0.0) + cashflow
        elif row['volume'] < 0:
            acc['site_down'][key] = acc['site_down'].get(key, 0.0) + cashflow


def finalize_site_dict(d, threshold=1000):
    return {k: round(v) for k, v in d.items() if abs(v) > threshold}


def finalize_bucket_dict(d):
    return {b: round(d.get(b, 0.0)) for b in BUCKETS}
