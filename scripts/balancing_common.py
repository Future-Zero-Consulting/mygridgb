"""Shared helpers for the Balancing Costs data pipeline (history + today snapshots)."""
import collections
import datetime
import json
import re
import subprocess
import sys

BASE = 'https://data.elexon.co.uk/bmrs/api/v1/balancing/settlement/stack/all'
BMU_URL = 'https://data.elexon.co.uk/bmrs/api/v1/reference/bmunits/all'
FUELINST_URL = 'https://data.elexon.co.uk/bmrs/api/v1/datasets/FUELINST'
BUCKETS = ['Wind', 'Gas', 'Interconnector', 'Other']

# Finer split used only for the "paid to turn up/down" arithmetic breakdown --
# Wind gets its own key (it dwarfs every other renewable in the BM, and the
# headline quotes it on its own), with hydro and solar stored separately too
# so the frontend can combine them into an "other renewables" line without
# another backfill. Biomass is combustion-based, so it's kept apart from
# "renewable" entirely. Pumped storage gets its own category too.
FINE_BUCKETS = ['Gas', 'Wind', 'Hydro', 'Solar', 'Biomass', 'Storage', 'Interconnector', 'Other']


def bucket(raw):
    if raw == 'WIND':
        return 'Wind'
    if raw in ('CCGT', 'OCGT'):
        return 'Gas'
    if raw and raw.startswith('INT'):
        return 'Interconnector'
    return 'Other'


def bucket_fine(raw, is_solar=False):
    # Elexon's BMU reference list has no distinct fuelType code for solar --
    # solar farms (e.g. Cleve Hill in Kent) show up as 'OTHER' or None, so
    # solar has to be detected by BMU name instead (see `solar_ids` below).
    if is_solar:
        return 'Solar'
    if raw in ('CCGT', 'OCGT'):
        return 'Gas'
    if raw == 'WIND':
        return 'Wind'
    if raw == 'NPSHYD':
        return 'Hydro'
    if raw == 'BIOMASS':
        return 'Biomass'
    if raw == 'PS':
        return 'Storage'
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
    """Fetch via curl (system CA store) rather than urllib, which hits
    CERTIFICATE_VERIFY_FAILED on some local Python installs but works fine
    in GitHub Actions; curl works consistently in both places."""
    result = subprocess.run(
        ['curl', '-s', '--fail', '--max-time', '30', url],
        capture_output=True, text=True, check=True,
    )
    return json.loads(result.stdout)


def fetch_period(date, side, period):
    url = f'{BASE}/{side}/{date}/{period}'
    try:
        return fetch_json(url).get('data', [])
    except Exception as e:
        print(f'warning: failed {side} period {period}: {e}', file=sys.stderr)
        return []


def load_bmu_maps():
    """Returns (fuel_raw, site_group, solar_ids): elexonBmUnit -> fuelType,
    elexonBmUnit -> site group key, and the set of elexonBmUnit ids that are
    solar farms (identified by name, since Elexon gives solar no fuelType of
    its own)."""
    bmunits = fetch_json(BMU_URL)
    fuel_raw = {u['elexonBmUnit']: u.get('fuelType') for u in bmunits if u.get('elexonBmUnit')}
    site_group = {
        u['elexonBmUnit']: site_key(u['elexonBmUnit'], u.get('nationalGridBmUnit'))
        for u in bmunits if u.get('elexonBmUnit')
    }
    solar_ids = {
        u['elexonBmUnit'] for u in bmunits
        if u.get('elexonBmUnit') and 'solar' in (u.get('bmUnitName') or '').lower()
    }
    return fuel_raw, site_group, solar_ids


def new_accumulators():
    """Fresh set of running totals for a day (or rolling window)."""
    return {
        'fuel_totals': {b: 0.0 for b in BUCKETS},
        'fuel_up': {b: 0.0 for b in BUCKETS},
        'fuel_down': {b: 0.0 for b in BUCKETS},
        'fuel_volumes': {b: 0.0 for b in BUCKETS},
        'fuel_volumes_up': {b: 0.0 for b in BUCKETS},
        'fuel_volumes_down': {b: 0.0 for b in BUCKETS},
        'fine_up': {b: 0.0 for b in FINE_BUCKETS},
        'fine_down': {b: 0.0 for b in FINE_BUCKETS},
        'site_total': {},
        'site_up': {},
        'site_down': {},
    }


def accumulate(acc, row, fuel_raw, site_group, solar_ids=()):
    """Folds one ISPSTACK acceptance row into the running totals in `acc`.
    volume > 0 is a generator turning up (offer); volume < 0 is turning down (bid)."""
    raw = fuel_raw.get(row['id'])
    b = bucket(raw)
    fb = bucket_fine(raw, row['id'] in solar_ids)
    cashflow = row['volume'] * row['finalPrice']
    acc['fuel_totals'][b] += cashflow
    acc['fuel_volumes'][b] += row['volume']
    if row['volume'] > 0:
        acc['fuel_up'][b] += cashflow
        acc['fuel_volumes_up'][b] += row['volume']
        acc['fine_up'][fb] += cashflow
    elif row['volume'] < 0:
        acc['fuel_down'][b] += cashflow
        acc['fuel_volumes_down'][b] += row['volume']
        acc['fine_down'][fb] += cashflow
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


def finalize_fine_dict(d):
    return {b: round(d.get(b, 0.0)) for b in FINE_BUCKETS}


def fetch_generation_by_period(date):
    """Returns {period: {'Wind': mwh, 'Gas': mwh}} for every settlement period
    with data on `date`, from Elexon's FUELINST dataset (5-minute
    instantaneous national generation by fuel type, in MW). Average MW per
    settlement period x 0.5h = MWh for that period. Approximation, not
    settlement-grade metered data, but fine for an order-of-magnitude
    energy comparison."""
    day_start = f'{date}T00:00:00Z'
    next_day = (datetime.date.fromisoformat(date) + datetime.timedelta(days=1)).isoformat()
    day_end = f'{next_day}T00:10:00Z'
    url = f'{FUELINST_URL}?publishDateTimeFrom={day_start}&publishDateTimeTo={day_end}'
    try:
        rows = fetch_json(url).get('data', [])
    except Exception as e:
        print(f'warning: failed FUELINST fetch for {date}: {e}', file=sys.stderr)
        return {}

    readings = collections.defaultdict(list)  # (period, fuelType) -> [MW, ...]
    for r in rows:
        if r.get('settlementDate') != date:
            continue
        readings[(r['settlementPeriod'], r['fuelType'])].append(r['generation'])

    by_period = collections.defaultdict(lambda: {'Wind': 0.0, 'Gas': 0.0, 'Total': 0.0})
    for (period, fuel), values in readings.items():
        period_mwh = (sum(values) / len(values)) * 0.5
        if fuel == 'WIND':
            by_period[period]['Wind'] += period_mwh
        elif fuel in ('CCGT', 'OCGT'):
            by_period[period]['Gas'] += period_mwh
        # 'Total' sums every FUELINST fuel type (incl. interconnectors and
        # storage, which can be negative) as a rough proxy for GB demand --
        # not a metered demand figure, but good enough for an order-of-
        # magnitude "share of the electricity bill" comparison.
        by_period[period]['Total'] += period_mwh

    return dict(by_period)


def fetch_generation_mwh(date):
    """Total GB generation (MWh) for Wind, Gas and all fuel types combined,
    across all of `date`."""
    by_period = fetch_generation_by_period(date)
    wind_mwh = sum(p['Wind'] for p in by_period.values())
    gas_mwh = sum(p['Gas'] for p in by_period.values())
    total_mwh = sum(p['Total'] for p in by_period.values())
    return wind_mwh, gas_mwh, total_mwh
