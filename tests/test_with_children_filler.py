"""End-to-end runs of the with-children filler. Run: python -m pytest tests/

These check structure (every form written, right page counts, guard rails).
They do NOT replace looking at the rendered pages - see references/measuring.md.
"""
import copy
import datetime as dt
import json
import os
import subprocess
import sys

import pytest
from pypdf import PdfReader

SKILL = os.path.join(os.path.dirname(__file__), '..', 'skills', 'ny-joint-divorce-with-children')
FILLER = os.path.join(SKILL, 'scripts', 'fill_divorce_forms.py')
PAGES = {'1-JD-2-Summons-FILLED.pdf': 2, '2-JD-3-Joint-Affirmation-FILLED.pdf': 17,
         '3-JD-4-Findings-Judgment-FILLED.pdf': 18, '4-Note-of-Issue-UD-9-FILLED.pdf': 1,
         '5-RJI-UD-13-FILLED.pdf': 1, '6-RJI-Addendum-UCS-840M-FILLED.pdf': 1,
         '7-DOH-2168-Certificate-of-Dissolution-FILLED.pdf': 1,
         '8-UCS-111-Child-Support-Summary-FILLED.pdf': 1, '9-Notification-Letter-FILLED.pdf': 1,
         '10-Notice-of-Entry-FILLED.pdf': 1, '11-Affirmation-of-Service-of-Judgment-FILLED.pdf': 1,
         '12-Affirmation-of-Service-by-Mail-BLANK.pdf': 1, '13-Affirmation-of-Personal-Delivery-BLANK.pdf': 1}


def run(case, out, *extra):
    return subprocess.run([sys.executable, FILLER, '--case', case, '--out', str(out), *extra],
                          capture_output=True, text=True)


def load(name):
    return json.load(open(os.path.join(SKILL, 'assets', name)))


@pytest.mark.parametrize('example', ['case-template.json', 'case-example-complex.json'])
def test_every_form_written(tmp_path, example):
    p = run(os.path.join(SKILL, 'assets', example), tmp_path, '--forms', 'all')
    assert p.returncode == 0, p.stderr
    assert 'CSSA WORKSHEET' in p.stdout
    for name, n in PAGES.items():
        assert len(PdfReader(tmp_path / name).pages) == n, name


def test_default_is_the_eight_filing_forms(tmp_path):
    p = run(os.path.join(SKILL, 'assets', 'case-template.json'), tmp_path)
    assert p.returncode == 0, p.stderr
    assert sorted(os.listdir(tmp_path)) == sorted(list(PAGES)[:8])


def test_extra_children_get_attachment_pages(tmp_path):
    d = load('case-template.json')
    kid = d['children'][0]
    d['children'] = [dict(kid, first=f'KID{i}', dob=f'0{i + 1}/01/{2010 + i}') for i in range(7)]
    case = tmp_path / 'c.json'
    case.write_text(json.dumps(d))
    p = run(str(case), tmp_path / 'out', '--forms', 'jd3,jd4,rji_addendum')
    assert p.returncode == 0, p.stderr
    assert len(PdfReader(tmp_path / 'out' / '2-JD-3-Joint-Affirmation-FILLED.pdf').pages) == 18
    assert len(PdfReader(tmp_path / 'out' / '3-JD-4-Findings-Judgment-FILLED.pdf').pages) == 19
    assert len(PdfReader(tmp_path / 'out' / '6-RJI-Addendum-UCS-840M-FILLED.pdf').pages) == 2


def test_existing_support_order_skips_cssa(tmp_path):
    d = load('case-template.json')
    d['child_support']['existing_order'] = {'payor': 'spouse2', 'amount': '800', 'frequency': 'month',
                                            'county': 'ANY', 'docket': 'F-1', 'date': '01/02/2025'}
    case = tmp_path / 'c.json'
    case.write_text(json.dumps(d))
    p = run(str(case), tmp_path / 'out')
    assert p.returncode == 0, p.stderr
    assert 'CSSA WORKSHEET' not in p.stdout


@pytest.mark.parametrize('mutate, message', [
    (lambda d: d['children'][0].update(dob='01/01/2004'), 'under 21'),
    (lambda d: d.update(children=[]), 'no-children'),
])
def test_guard_rails_write_nothing(tmp_path, mutate, message):
    d = copy.deepcopy(load('case-template.json'))
    mutate(d)
    case = tmp_path / 'c.json'
    case.write_text(json.dumps(d))
    p = run(str(case), tmp_path / 'out')
    assert p.returncode != 0 and message in p.stderr
    assert not (tmp_path / 'out').exists()


def test_scu_form_key_explains_ud8a(tmp_path):
    p = run(os.path.join(SKILL, 'assets', 'case-template.json'), tmp_path, '--forms', 'scu')
    assert p.returncode != 0 and 'UD-8a' in p.stderr


def test_examples_hold_no_ssn():
    for name in ('case-template.json', 'case-example-complex.json'):
        text = open(os.path.join(SKILL, 'assets', name)).read().lower()
        assert 'ssn' not in text and 'social_security' not in text

# ------------------------------------------------------------------ attorney notices
sys.path.insert(0, os.path.join(SKILL, 'scripts'))
import cssa  # noqa: E402
from fill_divorce_forms import DEFAULT_FORMS, attorney_notices  # noqa: E402

IN_2026 = dt.date(2026, 6, 1)


def notices(payor, other_parent, kids, forms=DEFAULT_FORMS, today=IN_2026, rows=None, **cs):
    """Notices for a made-up case where Spouse 2 pays and row A is the whole income."""
    d = load('case-template.json')
    d['children'] = [dict(d['children'][0]) for _ in range(kids)]
    d['income'] = {'spouse1': {'A': other_parent}, 'spouse2': {'A': payor, **(rows or {})}}
    d['child_support'].update(cs)
    return attorney_notices(d, cssa.compute(d), forms.split(','), today)


@pytest.mark.parametrize('payor, other_parent, kids, cs', [
    (95000, 60000, 2, {}),                                       # ordinary
    (200000, 100000, 2, {'over_cap': 'not_apply'}),              # over the cap, excess not used
    (95000, 98000, 2, {'over_cap': 'apply'}),                    # exactly at the cap
    (95000, 60000, 2, {'deviate': True, 'agreed_amount': 1500, 'deviation_reason': 'a',
                       'court_deviation_reason': 'b'}),          # complete deviation
])
def test_ordinary_cases_have_no_attorney_notice(payor, other_parent, kids, cs):
    assert notices(payor, other_parent, kids, **cs) == []


def test_low_income_notice_names_both_jd4_figures():
    page7, add_ons = notices(24000, 10000, 3)
    assert 'JD-4 page 7' in page7 and '$6,960.00 a year' in page7
    assert '$204.50 every month ($2,454.00 a year)' in page7
    assert 'court has discretion' in add_ons
    assert 'child care (JD-3 page 11, JD-4 page 14, UCS-111 item I)' in add_ons


def test_poverty_notice_quotes_the_worksheet_on_add_ons():
    page7, add_ons = notices(16000, 30000, 1, child_care={}, health={})
    assert '$2,720.00' in page7 and '$25.00 every month ($300.00 a year)' in page7
    assert '"Add on Expenses will not apply"' in add_ons and 'No add-on share is filled in' in add_ons


def test_over_cap_apply_notice():
    text, = notices(200000, 100000, 2, over_cap='apply')
    for figure in ('$32,166.67', '$4,166.67 every month ($50,000.00 a year)', '$17,833.33'):
        assert figure in text
    assert 'JD-4 page 7' in text and 'JD-3 page 10' in text


def test_over_cap_and_low_income_together():
    found = notices(24000, 300000, 3, over_cap='apply')
    assert len(found) == 3 and not any('Low-income test' in n for n in found)
    assert '$2,814.07' in found[2] and 'is the low-income result' in found[2]


def test_low_income_basis_notice_only_when_the_result_changes():
    text = notices(25500, 400000, 1, over_cap='apply')[-1]
    assert text.startswith('Low-income test') and '$3,954.00' in text and '$1,966.29' in text
    assert 'the low-income rule would not apply' in text
    # $300 here, but at least $600 on the form's test
    text = notices(18000, 400000, 1, over_cap='apply')[-1]
    assert '$300.00 a year. Form UD-8(3)' in text and 'would be $600.00 a year' in text
    assert not any('Low-income test' in n for n in notices(25500, 400000, 1))


def test_missing_court_reason_notice():
    text, = notices(95000, 60000, 2, deviate=True, agreed_amount=1500, deviation_reason='a',
                    court_deviation_reason=' ')
    assert 'JD-4 page 8' in text and '$1,500.00 every month' in text and '$1,979.17' in text


def test_ucs111_income_notice():
    text, = notices(95000, 60000, 2, rows={'C': 5890, 'D': 1377.5})
    assert 'UCS-111 item G' in text and 'rows C, D' in text
    assert '$87,732.50' in text and '$60,000.00 and $95,000.00' in text
    assert notices(95000, 60000, 2, rows={'C': 5890}, forms='jd2,jd3,jd4') == []


def test_maintenance_between_spouses_is_not_a_ucs111_mismatch():
    d = load('case-template.json')
    d['income'] = {'spouse1': {'A': 60000}, 'spouse2': {'A': 95000}}
    d['maintenance'] = {'type': 'in_form', 'payor': 'spouse2', 'amount': 500, 'frequency': 'month'}
    assert attorney_notices(d, cssa.compute(d), ['ucs111'], IN_2026) == []


def test_expired_figures_notice():
    assert notices(95000, 60000, 2, today=dt.date(2027, 2, 28)) == []
    reserve, = notices(95000, 60000, 2, today=dt.date(2027, 3, 1))
    assert '$15,960' in reserve and '$21,546' in reserve and '03/01/2027' in reserve
    assert len(notices(95000, 60000, 2, today=dt.date(2028, 2, 29))) == 1
    assert '$193,000' in notices(95000, 60000, 2, today=dt.date(2028, 3, 1))[1]


def test_notices_follow_the_forms_written_and_need_a_calculation():
    assert notices(24000, 10000, 3, forms='jd2,noi') == []
    assert not any('JD-4' in n for n in notices(24000, 10000, 3, forms='jd3'))
    assert attorney_notices(load('case-template.json'), None, ['jd4'], IN_2026) == []


def test_filler_prints_notices_after_the_forms_without_names(tmp_path):
    d = load('case-example-complex.json')
    d['child_support']['court_deviation_reason'] = ''
    case = tmp_path / 'c.json'
    case.write_text(json.dumps(d))
    p = run(str(case), tmp_path / 'out')
    assert p.returncode == 0, p.stderr
    printed = p.stdout[p.stdout.index('NOTE FOR ATTORNEY'):]
    assert 'wrote' not in printed
    text = ' '.join(printed.split())
    for start in ('Income over the $193,000 cap', 'JD-4 page 8, missing reason', 'UCS-111 item G'):
        assert 'NOTE FOR ATTORNEY: ' + start in text
    people = [d['spouse1'], d['spouse2'], *d['children']]
    for name in {p[k] for p in people for k in ('first', 'last') if p.get(k)}:
        assert name.lower() not in text.lower().split(), name
