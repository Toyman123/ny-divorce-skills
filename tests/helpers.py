"""Run either filler on a made-up case and read back where the text landed."""
import copy
import json
import os
import subprocess
import sys

from pypdf import PdfReader

SKILLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'skills')
ROOT = {'no': os.path.join(SKILLS, 'ny-joint-divorce-no-children'),
        'with': os.path.join(SKILLS, 'ny-joint-divorce-with-children')}


def example(kind, name='case-template.json'):
    with open(os.path.join(ROOT[kind], 'assets', name), encoding='utf-8') as fh:
        return copy.deepcopy(json.load(fh))


def fill(kind, case, tmp_path, *extra, encoding='utf-8'):
    """Write the case, run the filler on every form; returns (process, output folder)."""
    path, out = tmp_path / 'c.json', tmp_path / 'out'
    path.write_bytes(json.dumps(case, ensure_ascii=False).encode(encoding))
    script = os.path.join(ROOT[kind], 'scripts', 'fill_divorce_forms.py')
    p = subprocess.run([sys.executable, script, '--case', str(path), '--out', str(out), *(extra or ('--forms', 'all'))],
                       capture_output=True, text=True, env={**os.environ, 'PYTHONIOENCODING': 'utf-8'}, encoding='utf-8')
    return p, out


def runs(out, form, page):
    """[(text, x, top, size)] for every piece of text on a page of the form whose file name contains `form`."""
    name = next(n for n in os.listdir(out) if form in n)
    pg, found = PdfReader(out / name).pages[page - 1], []
    height = float(pg.mediabox.height)

    def visit(text, cm, tm, font, size):
        if text.strip():
            found.append((text.strip(), tm[4] * cm[0] + tm[5] * cm[2] + cm[4],
                          height - (tm[4] * cm[1] + tm[5] * cm[3] + cm[5]), size))
    pg.extract_text(visitor_text=visit)
    return found
