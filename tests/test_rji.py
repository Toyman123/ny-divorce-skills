"""UD-13 (RJI) address and date boxes. Run: python -m pytest tests/"""
import os
import sys

import pytest

from helpers import ROOT, example, fill, runs

sys.path.insert(0, os.path.join(ROOT['no'], 'scripts'))
import casefile  # noqa: E402


def at(rows, x, top):
    """Text starting at x on the line whose baseline is near top."""
    return [r[0] for r in rows if abs(r[1] - x) < 1 and abs(r[2] - top) < 3]


@pytest.mark.parametrize('text, expected', [
    ('1450 GRAND CONCOURSE, APT 12B, BRONX, NEW YORK 10456', ('1450 GRAND CONCOURSE, APT 12B', 'BRONX', 'NEW YORK', '10456')),
    ('5 Elm St, New York, NY 10001-1234', ('5 Elm St', 'New York', 'NY', '10001-1234')),
    ('OTHERTOWN NY 12399', ('', 'OTHERTOWN', 'NY', '12399')),
    ('1 Main St, Charleston, West Virginia 25301, USA', ('1 Main St', 'Charleston', 'West Virginia', '25301')),
    ('1 MAIN STREET, ANYTOWN', None), ('NEW YORK 10001', None), ('', None)])
def test_split_address(text, expected):
    assert casefile.split_address(text) == expected


@pytest.mark.parametrize('kind', ['no', 'with'])
def test_addresses_and_dates_go_in_their_own_boxes(tmp_path, kind):
    d = example(kind)
    d.update(date_summons_filed='05/04/2026', date_summons_served='2026-05-06')
    d['spouse1'].update(represented=True, attorney_name='A. ATTORNEY', attorney_address_line1='100 EXAMPLE ROAD',
                        attorney_address_line2='SUITE 4, OTHERTOWN, NEW YORK 12399', attorney_phone='555-0102')
    d['spouse2'].update(represented=False, address='1450 GRAND CONCOURSE, APT 12B, BRONX, NEW YORK 10456')
    d['spouse2'].pop('address_parts', None)
    p, out = fill(kind, d, tmp_path)
    assert p.returncode == 0, p.stderr
    rows = runs(out, 'RJI-UD-13', 1)
    for top, want in ((441, ('100 EXAMPLE ROAD, SUITE 4', 'OTHERTOWN', 'NEW YORK', '12399')),
                      (534, ('1450 GRAND CONCOURSE, APT 12B', 'BRONX', 'NEW YORK', '10456'))):
        assert [at(rows, x, top) for x in (181, 359, 464, 517)] == [[w] for w in want]
    for top, want in ((235.6, ('05', '04', '2026')), (248.9, ('05', '06', '2026'))):
        assert [at(rows, x, top) for x in (394, 417, 440)] == [[w] for w in want]


@pytest.mark.parametrize('kind', ['no', 'with'])
def test_unclear_address_or_date_warns(tmp_path, kind):
    d = example(kind)
    d['date_summons_filed'] = 'early May'
    d['spouse2'].update(represented=False, address='1 MAIN STREET')
    d['spouse2'].pop('address_parts', None)
    p, out = fill(kind, d, tmp_path)
    assert 'RJI UD-13, page 1, date_summons_filed: not a MM/DD/YYYY date' in p.stdout
    assert 'RJI UD-13, page 1, spouse2.address: could not be split' in p.stdout
