"""Country and region lists from pycountry (ISO 3166-1 / 3166-2, works offline).

Countries: all of `pycountry.countries`, sorted by name, Uzbekistan first.
Regions: a country's top-level subdivisions only (parent_code is None). When two regions
share a name, the subdivision type is added in brackets, e.g. "Toshkent (City)".
"""
from functools import lru_cache

import pycountry

DEFAULT_COUNTRY = 'UZ'


def _country_label(c):
    return getattr(c, 'common_name', None) or c.name


@lru_cache(maxsize=1)
def countries():
    """[(alpha_2, name)], Uzbekistan first, the rest sorted by name."""
    items = sorted(((c.alpha_2, _country_label(c)) for c in pycountry.countries), key=lambda x: x[1])
    first = [x for x in items if x[0] == DEFAULT_COUNTRY]
    return tuple(first + [x for x in items if x[0] != DEFAULT_COUNTRY])


@lru_cache(maxsize=1)
def _country_map():
    return dict(countries())


@lru_cache(maxsize=None)
def regions(country_code):
    """[(code, name)] of a country's top-level subdivisions, sorted by name. Empty for unknown codes."""
    code = (country_code or '').upper()
    if code not in _country_map():
        return ()
    subs = [s for s in (pycountry.subdivisions.get(country_code=code) or []) if s.parent_code is None]
    counts = {}
    for s in subs:
        counts[s.name] = counts.get(s.name, 0) + 1
    items = [(s.code, f'{s.name} ({s.type})' if counts[s.name] > 1 else s.name) for s in subs]
    return tuple(sorted(items, key=lambda x: x[1]))


def country_name(code):
    return _country_map().get((code or '').upper(), '')


def region_name(country_code, region_code):
    return dict(regions(country_code)).get(region_code, '')


def is_valid_country(code):
    return (code or '').upper() in _country_map()


def is_valid_region(country_code, region_code):
    return region_code in dict(regions(country_code))
