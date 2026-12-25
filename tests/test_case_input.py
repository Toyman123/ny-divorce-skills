"""Version check and reading the case file. Run: python -m pytest tests/"""
import filecmp
import os
import sys
import types

import pytest

from helpers import ROOT, example, fill, runs

sys.path.insert(0, os.path.join(ROOT['no'], 'scripts'))
import casefile  # noqa: E402


def test_both_skills_ship_the_same_casefile():
    assert filecmp.cmp(*(os.path.join(ROOT[k], 'scripts', 'casefile.py') for k in ROOT), shallow=False)


@pytest.mark.parametrize('version, ok', [('3.17.4', False), ('4.0.0', False), ('4.1.0', False), ('4.2.0', True),
                                         ('4.10.0', True), ('7.4.2', True)])
def test_old_pypdf_is_refused(monkeypatch, version, ok):
    monkeypatch.setitem(sys.modules, 'pypdf', types.SimpleNamespace(__version__=version))
    if ok:
        casefile.check_pypdf()
    else:
        with pytest.raises(SystemExit, match='pip install --upgrade'):
            casefile.check_pypdf()


@pytest.mark.parametrize('kind', ['no', 'with'])
@pytest.mark.parametrize('encoding', ['utf-8', 'utf-8-sig'])
def test_accented_names_print_correctly(tmp_path, kind, encoding):
    d = example(kind)
    d['spouse1'].update(first='José', middle='', last='Muñoz')
    d['spouse2'].update(first='MARÍA', middle='', last='Pen\u0303a')      # second name uses a combining tilde
    p, out = fill(kind, d, tmp_path, encoding=encoding)
    assert p.returncode == 0, p.stderr
    text = [r[0] for r in runs(out, 'Note-of-Issue', 1)]
    assert 'JOSÉ MUÑOZ' in text and 'MARÍA PEÑA' in text


@pytest.mark.parametrize('kind', ['no', 'with'])
def test_file_that_is_not_utf8_is_refused(tmp_path, kind):
    d = example(kind)
    d['spouse1']['last'] = 'MUÑOZ'
    p, out = fill(kind, d, tmp_path, encoding='cp1252')
    assert p.returncode != 0 and 'not saved as UTF-8' in p.stderr and not out.exists()


@pytest.mark.parametrize('kind', ['no', 'with'])
@pytest.mark.parametrize('name', ['Łukasz', 'Dvořák', 'Őry', '明', 'Ωmega'])
def test_letters_the_font_lacks_stop_the_run(tmp_path, kind, name):
    d = example(kind)
    d['spouse2']['first'] = name
    p, out = fill(kind, d, tmp_path)
    assert p.returncode != 0 and 'spouse2.first' in p.stderr and not out.exists()
