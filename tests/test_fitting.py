"""Answers must stay inside their blanks. Run: python -m pytest tests/"""
import pytest
from reportlab.pdfbase.pdfmetrics import stringWidth

from helpers import example, fill, runs

NAME = dict(first='CHRISTOPHER', middle='ALEXANDER', last='MONTGOMERY-RICHARDSON',
            address='1450 GRAND CONCOURSE, APT 12B, BRONX, NEW YORK 10456')
FULL = 'CHRISTOPHER ALEXANDER MONTGOMERY-RICHARDSON'


def right_edge(run):
    return run[1] + stringWidth(run[0], 'Helvetica', run[3])


@pytest.mark.parametrize('kind', ['no', 'with'])
def test_ordinary_long_name_and_address_fit_everywhere(tmp_path, kind):
    d = example(kind)
    for sp in ('spouse1', 'spouse2'):
        d[sp].update(NAME, represented=False)
        d[sp].pop('address_parts', None)
    p, out = fill(kind, d, tmp_path)
    assert p.returncode == 0 and 'too long' not in p.stdout, p.stdout + p.stderr
    caption = [r for r in runs(out, 'JD-2', 1) if r[0] == FULL]
    assert len(caption) == 2 and all(right_edge(r) <= 305.5 for r in caption)
    venue = [r for r in runs(out, 'JD-2', 1) if r[0].endswith('10456')]
    assert len(venue) == 2 and all(right_edge(r) <= 536.5 for r in venue)
    assert max(right_edge(r) for r in runs(out, 'JD-2', 2) if '10456' in r[0]) <= 533.5
    last = [r for r in runs(out, 'DOH-2168', 1) if r[0] in ('MONTGOMERY-', 'RICHARDSON')]
    assert len(last) == 4 and all(right_edge(r) <= 990 * 0.36 for r in last)       # box 1B starts at 990 px


@pytest.mark.parametrize('kind', ['no', 'with'])
def test_text_that_cannot_fit_is_left_blank_with_a_warning(tmp_path, kind):
    d = example(kind)
    d['spouse2']['last'] = 'WOLFESCHLEGELSTEINHAUSEN-FEATHERSTONEHAUGH'
    p, out = fill(kind, d, tmp_path)
    assert p.returncode == 0, p.stderr
    assert 'WARNING - DOH-2168 Certificate of Dissolution, page 1, spouse2.last: too long' in p.stdout
    assert not [r for r in runs(out, 'DOH-2168', 1) if 'WOLFE' in r[0]]


@pytest.mark.parametrize('kind', ['no', 'with'])
def test_short_answers_keep_their_size_and_print_no_warning(tmp_path, kind):
    p, out = fill(kind, example(kind), tmp_path)
    assert 'WARNING' not in p.stdout
    assert [round(r[3], 2) for r in runs(out, 'JD-2', 1) if r[0] == 'JANE Q DOE'] == [11]


def test_property_text_stops_at_the_last_rule(tmp_path):
    d = example('no')
    d['property_text'] = d['property_text'] * 2
    p, out = fill('no', d, tmp_path)
    assert 'WARNING - JD-5 Joint Affirmation, page 6, property_text' in p.stdout
    assert not [r for r in runs(out, 'JD-5', 6) if 'hereafter own' in r[0]]
