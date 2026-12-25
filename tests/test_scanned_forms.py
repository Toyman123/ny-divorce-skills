"""Marks and dates on the Note of Issue, DOH-2168 and JD-5 page 9. Run: python -m pytest tests/

Box positions below were measured on the blank packet, not copied from the scripts.
"""
import pytest

from helpers import example, fill, runs

PX = 0.36      # 200 dpi pixels -> points
FILED = {'plaintiff': (550, 1065, 570, 1088), 'plaintiff_attorney': (801, 1065, 820, 1088),
         'defendant': (1173, 1065, 1193, 1088), 'defendant_attorney': (550, 1101, 570, 1124)}
JOINED = {'waiver': (997, 1298, 1016, 1321), 'default': (1229, 1298, 1249, 1321)}


def ticked(rows, box):
    left, top, right, bottom = (v * PX for v in box)
    return any(t == 'X' and left <= x + s / 3 <= right and top <= y - 0.35 * s <= bottom for t, x, y, s in rows)


@pytest.mark.parametrize('kind', ['no', 'with'])
@pytest.mark.parametrize('filed, joined', [('plaintiff', 'default'), ('plaintiff_attorney', 'waiver'),
                                           ('defendant', 'default'), ('defendant_attorney', 'waiver')])
def test_note_of_issue_marks_and_dates(tmp_path, kind, filed, joined):
    d = dict(example(kind), note_of_issue_filed_by=filed, issue_joined=joined, index_no='123456/2026',
             date_summons_filed='05/04/2026', date_summons_served='05/06/2026')
    d['spouse2'].update(represented=True, attorney_name='B. COUNSEL', attorney_address_line1='200 SAMPLE PLAZA',
                        attorney_address_line2='OTHERTOWN, NEW YORK 12399', attorney_phone='555-0199')
    p, out = fill(kind, d, tmp_path, '--forms', 'noi')
    assert p.returncode == 0, p.stderr
    rows = runs(out, 'Note-of-Issue', 1)
    assert [k for k, b in FILED.items() if ticked(rows, b)] == [filed]
    assert [k for k, b in JOINED.items() if ticked(rows, b)] == [joined]
    assert ticked(rows, (641, 1790, 661, 1813))                    # Attorney(s) for Defendant
    where = {r[0]: r for r in rows}
    for text, left, right, rule in (('05/04/2026', 748, 1095, 1192), ('05/06/2026', 786, 1100, 1259)):
        assert left * PX <= where[text][1] <= right * PX and 0 < rule * PX - where[text][2] < 4
    assert where['123456/2026'][1] > 1283 * PX                     # clear of the printed "Index No.:"


@pytest.mark.parametrize('kind', ['no', 'with'])
@pytest.mark.parametrize('place, y', [('CITY', 715), ('TOWN', 737), ('VILLAGE', 760)])
def test_doh_spouse_2_locality(tmp_path, kind, place, y):
    d = example(kind)
    d['spouse2'].update(locality_type=place, within_limits='YES')
    _, out = fill(kind, d, tmp_path, '--forms', 'doh')
    rows = runs(out, 'DOH-2168', 1)
    assert ticked(rows, (1246, y + 2, 1272, y + 20)) and ticked(rows, (1032, 822, 1056, 856))


def test_jd5_page_9_name_sits_on_its_blanks(tmp_path):
    _, out = fill('no', example('no'), tmp_path, '--forms', 'jd5')
    rows = [r for r in runs(out, 'JD-5', 9) if r[0] == 'JOHN Q DOE']
    assert len(rows) == 2 and 218 <= rows[0][1] <= 464 and 382 <= rows[1][1] <= 536
    assert all(0 < rule - r[2] < 4 for rule, r in zip((119.9, 373.6), rows))


@pytest.mark.parametrize('kind', ['no', 'with'])
def test_race_is_never_printed(tmp_path, kind):
    d = example(kind)
    d['spouse1']['race'] = d['spouse2']['race'] = 'EXAMPLE RACE'          # an older case file may still have it
    p, out = fill(kind, d, tmp_path, '--forms', 'doh')
    assert p.returncode == 0, p.stderr
    assert not [r for r in runs(out, 'DOH-2168', 1) if 'EXAMPLE RACE' in r[0]]
