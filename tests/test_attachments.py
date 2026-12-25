"""Sheets added when there are more children than a form has room for. Run: python -m pytest tests/"""
from pypdf import PdfReader
from reportlab.pdfbase.pdfmetrics import stringWidth

from helpers import example, fill, runs


def many(under_18, over_18, **changes):
    d = example('with')
    kid = d['children'][0]
    d['as_of'] = '06/01/2026'
    d['children'] = [dict(kid, first=f'KID{i}', dob=f'0{i + 1}/01/2012', **changes) for i in range(under_18)] + \
                    [dict(kid, first=f'TEEN{i}', dob=f'0{i + 1}/01/2007', **changes) for i in range(over_18)]
    return d


def test_attached_sheet_holds_every_answer_inside_the_margin(tmp_path):
    address = '1450 GRAND CONCOURSE, APARTMENT 12B, REAR BUILDING, THIRD FLOOR, RIVERDALE, BRONX, NEW YORK 10456-1234'
    p, out = fill('with', many(4, 4, address=address, public_assistance=True, legal_custody='joint',
                               physical_custody='spouse2'), tmp_path)
    assert p.returncode == 0, p.stderr
    for page, name, custody in ((18, 'KID3 DOE', True), (19, 'TEEN3 DOE', False)):
        rows = runs(out, 'JD-3', page)
        text = ' '.join(r[0] for r in rows)
        for want in (f'Name: {name}', address, 'Relationship to child: MOTHER', 'public assistance: Yes', 'Lives with: SPOUSE'):
            assert want in text
        assert ('Joint legal custody' in text and 'Physical custody: To Spouse 2' in text) == custody
        assert all(r[1] + stringWidth(r[0], 'Helvetica', r[3]) <= 540 for r in rows if 'Attachment' not in r[0])


def test_missing_answers_warn(tmp_path):
    d = many(4, 0)
    d['children'][3]['address'] = ''
    del d['children'][3]['relationship']
    p, _ = fill('with', d, tmp_path)
    assert 'children #4.address: missing' in p.stdout and 'children #4.relationship: missing' in p.stdout


def test_many_children_continue_on_another_sheet(tmp_path):
    p, out = fill('with', many(9, 0), tmp_path)
    name = next(f for f in out.iterdir() if 'JD-3' in f.name)
    pages = PdfReader(name).pages
    assert len(pages) == 19
    text = pages[17].extract_text() + pages[18].extract_text()
    assert all(f'KID{i} DOE' in text for i in range(3, 9))
