"""Helpers shared by the form fillers: pypdf check, reading the case file, fitting text to its blank.

The same file ships in both skills, so each folder works when copied on its own.
Change both copies together (tests/test_case_input.py compares them).
"""
import json
import re
import unicodedata

from reportlab.pdfbase.pdfmetrics import stringWidth

UPGRADE = 'python -m pip install --upgrade "pypdf>=4.2" "reportlab>=4"'
INVISIBLE = re.compile('[\u00ad\u200b-\u200f\u202a-\u202e\u2060\ufeff]')


def check_pypdf():
    """pypdf 4.0 and 4.1 run without an error but leave the Note of Issue with no visible text."""
    try:
        import pypdf
    except ImportError:
        raise SystemExit(f'pypdf is not installed. Run:  {UPGRADE}')
    if tuple(int(n) for n in re.findall(r'\d+', pypdf.__version__)[:2]) < (4, 2):
        raise SystemExit(f'pypdf {pypdf.__version__} is too old: it can produce a Note of Issue with no answers on it. '
                         f'No forms were written. Run:  {UPGRADE}')


class Value(str):
    """A string from the case file that remembers its key, so a message can name the field."""
    path = ''

    def upper(self):
        return tag(super().upper(), self)

    def strip(self, *a):
        return tag(super().strip(*a), self)

    def split(self, *a, **k):
        return [tag(part, self) for part in super().split(*a, **k)]


def tag(text, source, label=None):
    """text, named after the case value it came from; label replaces the last part of the name."""
    v = Value(text)
    v.path = getattr(source, 'path', '')
    if label:
        v.path = '.'.join(v.path.split('.')[:-1] + [label])
    return v


def unprintable(text):
    """Characters the forms' built-in Helvetica cannot draw (it covers Western European letters only)."""
    out = []
    for ch in text + text.upper():          # names are printed in capitals
        try:
            ch.encode('cp1252')
            ok = ord(ch) >= 32 and ord(ch) != 127
        except UnicodeEncodeError:
            ok = False
        if not ok and ch not in out and ch.lower() not in out:
            out.append(ch)
    return out


def load_case(path):
    """Read the case JSON as UTF-8 and stop, before any form is written, on text that would print wrongly."""
    try:
        with open(path, encoding='utf-8-sig') as fh:
            data = json.load(fh)
    except UnicodeDecodeError:
        raise SystemExit(f'{path} is not saved as UTF-8, so accented letters would print wrongly. Open it in a text '
                         'editor, choose Save As with encoding UTF-8, and run this again. No forms were written.')
    bad = []

    def walk(o, where):
        if isinstance(o, dict):
            return {k: v if k.startswith('_') else walk(v, f'{where}.{k}' if where else k) for k, v in o.items()}
        if isinstance(o, list):
            return [walk(v, f'{where} #{i}') for i, v in enumerate(o, 1)]
        if not isinstance(o, str):
            return o
        s = INVISIBLE.sub('', unicodedata.normalize('NFC', o))
        s = re.sub(r'\s', ' ', s).replace('\u2010', '-').replace('\u2011', '-')
        wrong = unprintable(s)
        if wrong:
            names = ', '.join(f'{ascii(c)[1:-1]} ({unicodedata.name(c, "control character")})' for c in wrong)
            bad.append(f'  {where}: {names}')
        v = Value(s)
        v.path = where
        return v
    case = walk(data, '')
    if bad:
        raise SystemExit('These fields contain characters the form font cannot print:\n' + '\n'.join(bad)
                         + '\nNo forms were written. Use the spelling in Western European letters that appears on the '
                           "person's legal documents, or leave the field as \"\" and write it on the form by hand.")
    return case


MIN_SIZE = 6.0            # smallest type used to make an answer fit its blank


def fit(text, font, size, width, rows=1, smallest=MIN_SIZE, wrap_size=9):
    """(lines, size) that fit a blank `width` points wide, or None.

    Text that fits is returned unchanged. Otherwise it is shrunk; where the form has
    room for a second row it wraps rather than going below 7 pt on one line.
    """
    z = size
    while z > (max(smallest, 7) if rows > 1 else smallest) and stringWidth(text, font, z) > width:
        z -= 0.5
    if stringWidth(text, font, z) <= width:
        return [text], z
    z = min(size, wrap_size)
    while rows > 1 and z >= smallest:
        lines = ['']
        for piece in re.findall(r'[^\s-]*-+|[^\s-]+|\s+', text):       # may break after a space or hyphen
            if stringWidth((lines[-1] + piece).rstrip(), font, z) <= width:
                lines[-1] += piece
            else:
                lines.append(piece.lstrip())
        lines = [ln.strip() for ln in lines if ln.strip()]
        if len(lines) <= rows and all(stringWidth(ln, font, z) <= width for ln in lines):
            return lines, z
        z -= 0.5
    return None


def mailing_lines(address, size, width):
    """One address over two ruled lines: all on the first if it fits, else street / city, state, ZIP."""
    if stringWidth(address, 'Helvetica', size) <= width or ', ' not in address:
        return address, ''
    parts = address.split(', ')
    street = max(1, len(parts) - 2)
    return tag(', '.join(parts[:street]), address), tag(', '.join(parts[street:]), address)


def form_name(out_path):
    """'2-JD-5-Joint-Affirmation-FILLED.pdf' -> 'JD-5 Joint Affirmation'"""
    name = re.sub(r'^\d+-|-(FILLED|BLANK)\.pdf$', '', re.split(r'[\\/]', str(out_path))[-1])
    return re.sub(r'(?<=[A-Za-z])-(?=[A-Za-z])|(?<=\d)-(?=[A-Za-z]{2})', ' ', name)
