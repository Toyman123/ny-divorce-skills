"""Answers the no-children filler must print or warn about. Run: python -m pytest tests/"""
import pytest

from helpers import example, fill, runs


def marks(out, form, page):
    """Centre (x, y) of every X on the page."""
    return [(x + size / 3, top - 0.35 * size) for text, x, top, size in runs(out, form, page) if text == 'X']


def ticked(out, form, page, box):
    """box = (left, top, right, bottom) of a printed checkbox, in points from the top left."""
    return any(box[0] <= x <= box[2] and box[1] <= y <= box[3] for x, y in marks(out, form, page))


JD5 = {'neither': (2, (90, 636, 101, 649)), 'serving': (2, (90, 656, 101, 669)), 'serving1': (2, (299, 656, 308, 669)),
       'serving2': (2, (414, 656, 423, 669)), 'taken': (3, (162, 238, 173, 251)), 'waived': (3, (162, 286, 173, 299)),
       'one_year': (2, (126, 179, 137, 192)), 'married_ny': (2, (171, 213, 182, 226)), 'lived_ny': (2, (171, 233, 182, 246))}
JD6 = {'neither': (2, (91, 466, 103, 478)), 'serving': (2, (91, 507, 103, 520)), 'serving1': (2, (346, 507, 358, 520)),
       'serving2': (2, (468, 507, 480, 520)), 'taken': (2, (145, 663, 157, 675)), 'waived': (3, (145, 73, 157, 85)),
       'one_year': (2, (91, 259, 103, 271))}


def state(out):
    return ({k for k, (pg, box) in JD5.items() if ticked(out, 'JD-5', pg, box)},
            {k for k, (pg, box) in JD6.items() if ticked(out, 'JD-6', pg, box)})


@pytest.mark.parametrize('changes, jd5, jd6, warnings', [
    ({}, {'neither'}, {'neither'}, []),
    ({'military': ['spouse2'], 'ceremony': 'religious', 'barriers': 'taken', 'residency': 'one_year_married_ny'},
     {'serving', 'serving2', 'taken', 'one_year', 'married_ny'}, {'serving', 'serving2', 'taken', 'one_year'},
     ['gives up rights']),
    ({'military': True, 'ceremony': 'religious', 'barriers': 'waived', 'residency': 'one_year_lived_ny'},
     {'serving', 'waived', 'one_year', 'lived_ny'}, {'serving', 'waived', 'one_year'}, ['does not say which spouse']),
    ({'ceremony': 'religious', 'barriers': '', 'residency': 'one_year_resident'},
     {'neither', 'one_year'}, {'neither', 'one_year'}, ['the spouses must choose', 'married in New York or lived here']),
])
def test_boxes_follow_the_case_file(tmp_path, changes, jd5, jd6, warnings):
    p, out = fill('no', dict(example('no'), **changes), tmp_path)
    assert p.returncode == 0, p.stderr
    assert state(out) == (jd5, jd6)
    assert all(w in p.stdout for w in warnings) and bool(warnings) == ('WARNING' in p.stdout)


def test_military_value_is_checked(tmp_path):
    p, _ = fill('no', dict(example('no'), military='false'), tmp_path)
    assert p.returncode != 0 and 'military must be' in p.stderr


def test_index_number_filing_date_and_venue_reason(tmp_path):
    p, out = fill('no', dict(example('no'), index_no='123456/2026', date_summons_filed='05/04/2026',
                             venue_other_reason='Example reason'), tmp_path)
    assert p.returncode == 0, p.stderr
    for form in ('JD-5', 'JD-6'):
        assert '123456/2026' in [r[0] for r in runs(out, form, 1)]
    assert [r for r in runs(out, 'JD-6', 1) if r[0] == '05/04/2026' and abs(r[2] - 570.2) < 3]
    assert 'Example reason' in [r[0] for r in runs(out, 'JD-2', 1)]


def test_note_of_issue_uses_the_right_address_for_each_side(tmp_path):
    d = example('no')
    d['spouse1'].update(represented=False, address='1 ELM STREET, ANYTOWN, NEW YORK 12345')
    d['spouse2'].update(represented=True, address='2 OAK STREET, ANYTOWN, NEW YORK 12345', attorney_name='B. COUNSEL',
                        attorney_address_line1='200 SAMPLE PLAZA', attorney_address_line2='OTHERTOWN, NEW YORK 12399')
    p, out = fill('no', d, tmp_path)
    text = [r[0] for r in runs(out, 'Note-of-Issue', 1)]
    assert '1 ELM STREET' in text and '200 SAMPLE PLAZA' in text and '2 OAK STREET' not in text


def test_with_children_never_assumes_a_waiver(tmp_path):
    p, _ = fill('with', dict(example('with'), ceremony='religious', barriers=''), tmp_path)
    assert 'JD-3 Joint Affirmation, page 3, barriers' in p.stdout and 'JD-4 Findings Judgment, page 3, barriers' in p.stdout
