"""Both fillers against the installed pypdf. Run: python -m pytest tests/

pypdf 7 refuses to merge into a page that is not attached to a writer. pypdf
before 4.2 merges, but typed text on the scanned Note of Issue is scaled off the
page: text extraction still finds it, so the test checks position, not presence.
"""
import os
import subprocess
import sys

import pytest
from pypdf import PdfReader

SKILLS = os.path.join(os.path.dirname(__file__), '..', 'skills')
NOI = '4-Note-of-Issue-UD-9-FILLED.pdf'


def position(page, wanted):
    """(x, y, horizontal scale) in PDF points of the first text run containing wanted."""
    found = []

    def visit(text, cm, tm, font, size):
        if wanted in text:
            found.append((tm[4] * cm[0] + tm[5] * cm[2] + cm[4],
                          tm[4] * cm[1] + tm[5] * cm[3] + cm[5], tm[0] * cm[0]))
    page.extract_text(visitor_text=visit)
    assert found, f'{wanted!r} not on the page'
    return found[0]


@pytest.mark.parametrize('skill, forms', [('ny-joint-divorce-no-children', 11),
                                          ('ny-joint-divorce-with-children', 13)])
def test_overlay_merges_in_place(tmp_path, skill, forms):
    root = os.path.join(SKILLS, skill)
    p = subprocess.run([sys.executable, os.path.join(root, 'scripts', 'fill_divorce_forms.py'), '--case',
                        os.path.join(root, 'assets', 'case-template.json'), '--out', str(tmp_path),
                        '--forms', 'all'], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    assert len(os.listdir(tmp_path)) == forms
    page = PdfReader(tmp_path / NOI).pages[0]
    assert position(page, 'JANE Q DOE') == pytest.approx((130.6, 547.79, 1), abs=0.1)
