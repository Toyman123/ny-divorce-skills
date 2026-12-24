#!/usr/bin/env python3
"""
Fill the NYS Uncontested Joint Divorce (No Children) forms.

    python fill_divorce_forms.py --packet <blank-packet.pdf> --case case.json --out <dir>

Produces four separate PDFs: JD-5, JD-6, Note of Issue (UD-9), DOH-2168.

Coordinates are baked in. Text-layer forms (JD-5, JD-6) use PDF points measured
top-down from the top of the page. The two scanned forms (Note of Issue, DOH-2168)
use pixel coordinates from a 200 dpi render; SCALE converts them to points.

Never put Social Security numbers in the case file - those are handwritten.
"""
import argparse
import os
import sys
from io import BytesIO

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import casefile  # noqa: E402
casefile.check_pypdf()

from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas
from reportlab.lib.colors import Color
from reportlab.pdfbase.pdfmetrics import stringWidth

INK = Color(0, 0, 0)
FONT = 'Helvetica'
BOLD = 'Helvetica-Bold'
SCALE = 0.36          # 200 dpi pixels -> PDF points

# 0-based page indices in the official packet PDF
PAGES = {'jd2': (2, 4), 'jd5': (4, 13), 'jd6': (13, 21), 'noi': (21, 22), 'rji': (22, 23),
         'doh': (23, 24), 'notify': (24, 25), 'entry': (25, 26), 'aff_judgment': (26, 27),
         'aff_mail': (27, 28), 'aff_personal': (28, 29)}

LINE = 12.0           # body line height on the text-layer forms
CB = 11.5             # checkbox side on JD-6


class Sheet:
    """Collects placements for one extracted form, then renders them."""

    def __init__(self):
        self.warnings = []       # printed when the form is written
        self.items = []          # (page_1based, x, top, bottom, text, size, mode)

    def _place(self, page, x, top, bottom, s, size, mode, width=None, rows=1, drop=0.0,
               smallest=casefile.MIN_SIZE, wrap_size=9):
        """Queue text, fitted to `width` (and to `rows` lines stacked up from the rule). If it cannot fit
        legibly the blank stays empty and the run prints a warning, rather than overprinting the form."""
        field, s = getattr(s, 'path', ''), str(s)
        fitted = casefile.fit(s, FONT, size, width, rows, smallest, wrap_size) if width else ([s], size)
        if fitted is None:
            self.warn(page, field or f'the entry starting "{s[:12]}"',
                      'too long for its blank, so it was left empty. Shorten it in the case file or write it by hand.')
            return
        lines, size = fitted
        if len(lines) == 1:
            drop = 0.0
        for up, line in enumerate(reversed(lines)):
            lift = up * size * 1.05 - drop
            self.items.append((page, x, top - lift, None if bottom is None else bottom - lift, line, size, mode))

    def warn(self, page, field, why):
        self.warnings.append(f'page {page}, {field}: {why}')

    def text(self, page, x, top, s, size=10, height=LINE, width=None, rows=1):
        if s not in (None, ''):
            self._place(page, x, top, top + height, s, size, 'left', width, rows)

    def mark(self, page, x0, top, x1=None, bot=None, size=9):
        x1 = x0 + CB if x1 is None else x1
        bot = top + CB if bot is None else bot
        self.items.append((page, (x0 + x1) / 2, top, bot, 'X', size, 'cbox'))

    def img_text(self, page, box, s, size=8, rows=1, drop=0.0, wrap_size=9):
        """box = [x0, top, x1, bottom] in 200 dpi pixels"""
        if s in (None, ''):
            return
        x0, t, x1, b = [v * SCALE for v in box]
        self._place(page, x0 + 1, t, b, s, size, 'left', x1 - x0 - 1, rows, drop, wrap_size=wrap_size)

    def img_mark(self, page, box, size=6):
        x0, t, x1, b = [v * SCALE for v in box]
        self.items.append((page, (x0 + x1) / 2, t, b, 'X', size, 'cbox'))

    def render(self, reader_pages, out_path):
        writer = PdfWriter()
        by_page = {}
        for it in self.items:
            by_page.setdefault(it[0], []).append(it)
        for i, page in enumerate(reader_pages, start=1):
            page = writer.add_page(page)     # attach first: pypdf 7 refuses to merge into a reader's page
            if i in by_page:
                w, h = float(page.mediabox.width), float(page.mediabox.height)
                buf = BytesIO()
                c = canvas.Canvas(buf, pagesize=(w, h))
                c.translate(float(page.mediabox.left), float(page.mediabox.bottom))   # DOH-2168 mediabox is offset
                c.setFillColor(INK)
                for (_, x, top, bottom, s, size, mode) in by_page[i]:
                    c.setFont(BOLD if s == 'X' else FONT, size)
                    if mode == 'cbox':
                        c.drawCentredString(x, h - ((top + bottom) / 2 + 0.35 * size), s)
                    else:
                        c.drawString(x, h - (bottom - 0.25 * size), s)
                c.save()
                buf.seek(0)
                page.merge_page(PdfReader(buf).pages[0])
        with open(out_path, 'wb') as fh:
            writer.write(fh)
        for w in dict.fromkeys(self.warnings):
            print(f'WARNING - {casefile.form_name(out_path)}, {w}')


def extract(src, key):
    a, b = PAGES[key]
    return [PdfReader(src).pages[i] for i in range(a, b)]


def wrap(text, font, size, width):
    out, cur = [], ''
    for w in text.split():
        t = (cur + ' ' + w).strip()
        if stringWidth(t, font, size) <= width:
            cur = t
        else:
            out.append(cur)
            cur = w
    out.append(cur)
    return out


def full_name(p):
    name = ' '.join(x for x in (p['first'], p.get('middle', ''), p['last']) if x)
    return casefile.tag(name.upper(), p.get('last'), 'full name')


def address_lines(p, width, size=9):
    """Two mailing lines: the attorney's if represented, else the spouse's own address."""
    if p['represented']:
        return p['attorney_address_line1'], p['attorney_address_line2']
    return casefile.mailing_lines(p['address'], size, width)


def military(s, page, d):
    """None if neither spouse serves, else the spouses named. `true` does not say which one, so warn."""
    v = d['military']
    if v is False or v == []:
        return None
    names = [v] if v in ('spouse1', 'spouse2') else v
    if v is not True and not (isinstance(names, list) and set(names) <= {'spouse1', 'spouse2'}):
        raise SystemExit('military must be false, true, or a list such as ["spouse2"]')
    if v is True:
        s.warn(page, 'military', 'the case file does not say which spouse is in the military, so the Spouse 1 / Spouse 2 '
                                 'boxes were left empty. Use ["spouse1"], ["spouse2"] or both.')
        names = []
    s.warn(page, 'military', 'this paragraph also gives up rights under the Servicemembers (Soldiers\' and Sailors\') '
                             'Civil Relief Act. The spouse who serves should read it, with an attorney, before signing.')
    return names


def barriers(s, page, d):
    """Religious ceremony: 'taken' or 'waived'. The two are different sworn statements, so never assume one."""
    v = d.get('barriers', '')
    if v not in ('taken', 'waived'):
        s.warn(page, 'barriers', 'a religious ceremony needs "taken" (steps taken to remove barriers to remarriage) or '
                                 '"waived". Both boxes were left empty; the spouses must choose.')
        return None
    return v


# --------------------------------------------------------------------------- JD-6
def build_jd6(d):
    s = Sheet()
    s1, s2 = d['spouse1'], d['spouse2']

    s.text(1, 395, 87.6, d['county'], 11, width=98)
    s.text(1, 426, 178.7, d['index_no'], 10, width=104)
    s.text(1, 92, 560.7, d['date_summons_filed'], 10, width=145)
    s.text(1, 74, 198.4, full_name(s1), 11, width=231, rows=2)
    s.text(1, 74, 283.5, full_name(s2), 11, width=231, rows=2)
    for pg_row, sp in ((373.2, s1), (393.9, s2)):
        s.mark(1, 191.2 if sp['represented'] else 383.1, pg_row)

    s.text(2, 213, 115.2, s1['address'], 9, width=304)
    s.text(2, 213, 156.6, s2['address'], 9, width=304)
    s.mark(2, 91.1, {'two_years': 218.1, 'one_year_married_ny': 259.5, 'one_year_lived_ny': 259.5,
                     'one_year_resident': 259.5, 'one_year_breakdown_ny': 321.7, 'both_in_ny': 363.0}[d['residency']])
    serving = military(s, 2, d)
    if serving is None:
        s.mark(2, 91.1, 466.5)
    else:
        s.mark(2, 91.1, 507.9)
        for sp, x in (('spouse1', 346.6), ('spouse2', 468.6)):
            if sp in serving:
                s.mark(2, x, 507.9)
    s.text(2, 225, 549.9, d['marriage_date'], 10, width=98)
    s.text(2, 341, 549.9, d['marriage_place'], 10, width=191)
    s.mark(2, 109.1, 601.1 if d['ceremony'] == 'civil' else 621.8)
    if d['ceremony'] != 'civil':
        choice = barriers(s, 2, d)
        if choice == 'taken':
            s.mark(2, 145.1, 663.2)
        elif choice == 'waived':
            s.mark(3, 145.1, 73.2)

    s.mark(3, 91.1, 232.5)
    for base, sp in ((274.5, s1), (353.7, s2)):
        s.text(3, 289, base, sp['health_plan'], 9, width=211)
        s.text(3, 161, base + 19.8, sp['health_plan_address'], 9, width=338)
        s.text(3, 268, base + 39.6, sp['health_plan_id'], 9, width=231)
        s.text(3, 215, base + 59.4, sp['health_plan_admin'], 9, width=284)
    if d['maintenance'] == 'none':
        s.mark(3, 91.1, 677.8)
        s.mark(3, 127.1, 698.5)

    if d['property'] == 'already_divided':
        s.mark(4, 91.1, 518.5)
    else:
        s.mark(4, 91.1, 539.1)
        s.mark(4, 305.9 if not d['settlement_agreement'] else 191.8,
               539.1 if not d['settlement_agreement'] else 559.9)

    if d['maintenance'] == 'none':
        s.mark(6, 91.1, 213.3)
    if d['marital_home'] == 'not_applicable':
        s.text(6, 110, 464.7, 'NOT APPLICABLE', 10, width=425)
    if d['real_estate'] == 'not_applicable':
        s.text(6, 165, 651.1, 'NOT APPLICABLE', 10, width=365)

    s.mark(7, 91.1, 176.7 if d['settlement_agreement'] else 135.3)

    s.mark(8, 91.1 if d['serves_judgment'] == 'spouse1' else 176.3, 197.4)
    if s1.get('former_last_name'):
        s.mark(8, 91.1, 259.5)
        s.text(8, 385, 260.1, s1['former_last_name'], 10, width=151)
    if s2.get('former_last_name'):
        s.mark(8, 91.1, 280.2)
        s.text(8, 385, 280.8, s2['former_last_name'], 10, width=151)
    return s


# --------------------------------------------------------------------------- JD-5
def build_jd5(d):
    s = Sheet()
    s1, s2 = d['spouse1'], d['spouse2']

    s.text(1, 150, 89.6, d['county'], 11, width=199)
    s.text(1, 427, 109.5, d['index_no'], 10, width=105)
    s.text(1, 90, 122, full_name(s1), 11, width=216, rows=2)
    s.text(1, 90, 184, full_name(s2), 11, width=216, rows=2)
    s.text(1, 145, 229.9, s1['residence_state'], 10, width=115)
    s.text(1, 145, 255.1, s1['residence_county'], 10, width=114)
    s.text(1, 145, 288.5, s2['residence_county'], 10, width=114)

    res = d['residency']
    top = {'two_years': 140.0, 'one_year_married_ny': 179.6, 'one_year_lived_ny': 179.6, 'one_year_resident': 179.6,
           'one_year_breakdown_ny': 272.8, 'both_in_ny': 326.1}[res]
    s.mark(2, 126, top, x1=137, bot=top + 12.1)
    if res in ('one_year_married_ny', 'one_year_lived_ny'):
        top = 213.2 if res == 'one_year_married_ny' else 233.1
        s.mark(2, 171, top, x1=182, bot=top + 12.1)
    elif res == 'one_year_resident':
        s.warn(2, 'residency', 'the form also asks whether you were married in New York or lived here while married. '
                               'Both boxes were left empty; use one_year_married_ny or one_year_lived_ny.')
    s.text(2, 180, 379.6, full_name(s1), 10, width=340)
    s.text(2, 152, 399.2, s1['address'], 10, width=385)
    s.mark(2, 122 if s1['on_public_assistance'] else 159, 450.3, x1=129 if s1['on_public_assistance'] else 166,
           bot=462.6, size=8)
    s.text(2, 176, 491.1, full_name(s2), 10, width=337)
    s.text(2, 152, 510.7, s2['address'], 10, width=384)
    s.mark(2, 121 if s2['on_public_assistance'] else 158, 561.9, x1=128 if s2['on_public_assistance'] else 166,
           bot=574.2, size=8)
    serving = military(s, 2, d)
    if serving is None:
        s.mark(2, 90, 636.4, x1=101, bot=648.5)
    else:
        s.mark(2, 90, 656.2, x1=101, bot=668.3)
        for sp, x in (('spouse1', 300.3), ('spouse2', 415.7)):
            if sp in serving:
                s.mark(2, x, 655.9, x1=x + 7, bot=668.2, size=8)

    s.text(3, 224, 126.0, d['marriage_date'], 10, width=112)
    s.text(3, 352, 126.0, d['marriage_place'], 10, width=184)
    top = 171.4 if d['ceremony'] == 'civil' else 191.2
    s.mark(3, 126, top, x1=137, bot=top + 12.1)
    if d['ceremony'] != 'civil':
        top = {'taken': 238.6, 'waived': 286.1}.get(barriers(s, 3, d))
        if top:
            s.mark(3, 162, top, x1=173, bot=top + 12.1)
    s.text(3, 290, 609.9, s1['health_plan'], 10, width=212)
    s.text(3, 162, 629.8, s1['health_plan_address'], 10, width=340)
    s.text(3, 270, 649.6, s1['health_plan_id'], 10, width=232)
    s.text(3, 216, 669.4, s1['health_plan_admin'], 10, width=287)

    s.text(4, 290, 73.0, s2['health_plan'], 10, width=212)
    s.text(4, 162, 92.7, s2['health_plan_address'], 10, width=340)
    s.text(4, 270, 112.4, s2['health_plan_id'], 10, width=232)
    s.text(4, 216, 132.2, s2['health_plan_admin'], 10, width=287)
    rows = {'A': 232.9, 'B': 258.6, 'C': 284.4, 'D': 310.1, 'E': 335.9, 'F': 373.2, 'G': 410.7, 'H': 436.5}
    for key, top in rows.items():
        s.text(4, 362, top, d['income']['spouse1'].get(key, ''), 10, width=80)
        s.text(4, 456, top, d['income']['spouse2'].get(key, ''), 10, width=82)
    if d['maintenance'] == 'none':
        s.mark(4, 72, 634.1, x1=83, bot=646.2)

    if d['marital_home'] == 'not_applicable':
        s.mark(5, 81, 662.9, x1=92, bot=675.0)

    prop_top = {'already_divided': 263.9, 'separate_agreement': 297.5, 'no_separate_agreement': 317.3}
    s.mark(6, 90, prop_top[d['property']], x1=101, bot=prop_top[d['property']] + 12)
    if d['property'] == 'no_separate_agreement' and d.get('property_text'):
        size, lead, x0, x1, start = 5.6, 9.9, 109.0, 534.0, 340.4
        lines = wrap(d['property_text'], FONT, size, x1 - x0)
        if len(lines) > 5:       # the write-in space ends at the third rule
            s.warn(6, 'property_text', 'too long for the write-in space, so it was left empty. Shorten it, or attach '
                                       'it as a separate agreement.')
            lines = []
        for n, line in enumerate(lines):
            s.items.append((6, x0, start + lead * n - 6, start + lead * n, line, size, 'left'))
    if d['real_estate'] == 'not_applicable':
        s.mark(6, 90, 437.6, x1=101, bot=449.7)
    if d['pensions'] == 'waive':
        s.mark(6, 90, 678.9, x1=101, bot=691.0)

    debt_top = {'not_applicable': 92.6, 'separate_agreement': 112.4, 'agree_that': 132.2}
    if d.get('debt') in debt_top:
        s.mark(7, 90, debt_top[d['debt']], x1=101, bot=debt_top[d['debt']] + 12)
    if s1.get('former_last_name'):
        s.mark(7, 90, 267.8, x1=101, bot=279.9)
        s.text(7, 212, 287.7, s1['former_last_name'], 10, width=320)
    if s2.get('former_last_name'):
        s.mark(7, 90, 307.4, x1=101, bot=319.5)
        s.text(7, 212, 327.3, s2['former_last_name'], 10, width=320)
    if d['fees'] == 'each_own':
        s.mark(7, 90, 437.4, x1=101, bot=449.5)

    s.text(8, 222, 197.9, full_name(s1), 10, width=242)
    s.text(8, 389, 434.7, full_name(s1), 10, width=147, rows=2)
    s.text(9, 222, 108.5, full_name(s2), 10, width=242, rows=2)      # page 9 is laid out differently from page 8
    s.text(9, 385, 362.1, full_name(s2), 10, width=151, rows=2)
    return s


# --------------------------------------------------------------------------- Note of Issue
def build_noi(d):
    s = Sheet()
    s1, s2 = d['spouse1'], d['spouse2']
    s.img_text(1, [560, 566, 765, 592], d['county'], 11)
    s.img_text(1, [360, 655, 950, 686], full_name(s1), 11, rows=2)
    s.img_text(1, [360, 855, 950, 886], full_name(s2), 11, rows=2)
    s.img_text(1, [1292, 663, 1700, 694], d['index_no'], 11)
    filed = {'plaintiff': [550, 1065, 570, 1086], 'plaintiff_attorney': [803, 1065, 820, 1086],
             'defendant': [1173, 1065, 1193, 1086], 'defendant_attorney': [550, 1101, 570, 1122]}
    s.img_mark(1, filed[d['note_of_issue_filed_by']], 6.5)
    s.img_text(1, [752, 1166, 1095, 1196], d['date_summons_filed'], 10)
    s.img_text(1, [790, 1233, 1100, 1263], d['date_summons_served'], 10)
    joined = {'waiver': [1000, 1298, 1018, 1319], 'default': [1229, 1298, 1248, 1319]}
    s.img_mark(1, joined[d['issue_joined']], 6.5)
    # line 12 - plaintiff side, line 13 - defendant side: (own box, attorney box, bottom y of name, address 1, address 2, phone, fax)
    for sp, party, atty, ys in ((s1, [356, 1529, 374, 1551], [615, 1529, 634, 1551], (1590, 1620, 1648, 1690, 1718)),
                                (s2, [356, 1790, 374, 1812], [641, 1790, 660, 1812], (1850, 1879, 1907, 1950, 1978))):
        s.img_mark(1, atty if sp['represented'] else party, 6.5)
        if sp['represented']:
            who, phone = casefile.tag(sp['attorney_name'] + ', ESQ.', sp['attorney_name']), sp['attorney_phone']
            line1, line2, fax = sp['attorney_address_line1'], sp['attorney_address_line2'], sp.get('attorney_fax', '')
        else:
            who, phone, fax = full_name(sp), sp['phone'], ''
            line1, line2 = (sp['address'].split(', ', 1) + [''])[:2]
        for x0, x1, y, value in zip((700, 358, 358, 538, 538), (1500, 1200, 1200, 1000, 1000), ys,
                                    (who, line1, line2, phone, fax)):
            s.img_text(1, [x0, y - 28, x1, y], value, 10)
    return s


# --------------------------------------------------------------------------- DOH-2168
DOH_EDU = {13: 1467, 14: 1498, 15: 1532, 16: 1563, 17: 1595}


def build_doh(d):
    s = Sheet()
    for sp, dy in ((d['spouse1'], 0), (d['spouse2'], 296)):
        for x0, x1, name in ((380, 592, sp['first']), (600, 812, sp.get('middle', '')), (820, 982, sp['last']),
                             (995, 1250, sp.get('birth_name', ''))):
            s.img_text(1, [x0, 352 + dy, x1, 378 + dy], name, 9, rows=2, drop=4.5 if dy else 3.6, wrap_size=6.5)
        s.img_text(1, [212, 438 + dy, 252, 470 + dy], sp['dob_month'], 9)
        s.img_text(1, [260, 438 + dy, 306, 470 + dy], sp['dob_day'], 9)
        s.img_text(1, [316, 438 + dy, 406, 470 + dy], sp['dob_year'], 9)
        s.img_text(1, [424, 436 + dy, 636, 470 + dy], sp['birth_state'], 9)
        s.img_text(1, [652, 436 + dy, 752, 470 + dy], sp.get('sex', ''), 9)
        s.img_text(1, [768, 436 + dy, 982, 470 + dy], sp['residence_state'], 9)
        s.img_text(1, [1000, 436 + dy, 1222, 470 + dy], sp['residence_county'], 9)
        loc_y = {'CITY': 419, 'TOWN': 439, 'VILLAGE': 460}[sp['locality_type']]
        loc_y += 5 if dy else 0               # the lower block's boxes sit slightly lower on the scan
        s.img_mark(1, [1250, loc_y + dy, 1267, loc_y + 14 + dy])
        s.img_text(1, [1346 if sp['locality_type'] == 'VILLAGE' else 1332, loc_y + 1 + dy, 1670, loc_y + 19 + dy], sp['locality_name'], 8)
        s.img_text(1, [214, 506 + dy, 982, 542 + dy], sp['address_short'], 9)
        yn = (1032, 1055) if sp['within_limits'] == 'YES' else (1110, 1133)
        yn = [yn[0], 526 + dy + (7 if dy else 0), yn[1], 547 + dy + (7 if dy else 0)]
        s.img_mark(1, yn)
        s.img_text(1, [1358, 524 + dy, 1670, 546 + dy], sp.get('if_no_town', ''), 8)
        s.img_text(1, [240, 574 + dy + (10 if dy else 0), 940, 606 + dy + (10 if dy else 0)],
                   sp['attorney_name'] or 'NONE - UNREPRESENTED', 9)
        s.img_text(1, [995, 580 + dy + (4 if dy else 0), 1670, 612 + dy + (4 if dy else 0)],
                   sp['attorney_address_short'] or sp['address_short'], 8)

    s.img_text(1, [214, 950, 706, 988], d['marriage_city'], 9)
    s.img_text(1, [722, 950, 1196, 988], d['marriage_county'], 9)
    s.img_text(1, [1212, 950, 1670, 988], d['marriage_state'], 9)
    s.img_text(1, [328, 1030, 388, 1068], d['marriage_date_month'], 9)
    s.img_text(1, [398, 1030, 450, 1068], d['marriage_date_day'], 9)
    s.img_text(1, [460, 1030, 524, 1068], d['marriage_date_year'], 9)
    s.img_text(1, [716, 1030, 776, 1068], d['separated_month'], 9)
    s.img_text(1, [786, 1030, 864, 1068], d['separated_year'], 9)
    s.img_text(1, [882, 1040, 1246, 1076], d['children_born'], 10)
    s.img_text(1, [1262, 1040, 1670, 1076], d['children_under_18'], 10)

    for sp, dy in ((d['spouse1'], 0), (d['spouse2'], 162)):
        s.img_text(1, [218, 1512 + dy, 412, 1540 + dy], sp['race'], 9)
        s.img_text(1, [424, 1512 + dy, 634, 1540 + dy], sp['marriage_number'], 9)
        if sp['prior_ended_death'] == 'NONE':
            s.img_mark(1, [722, 1562 + dy + (5 if dy else 0), 743, 1581 + dy + (5 if dy else 0)])
        if sp['prior_ended_divorce'] == 'NONE':
            s.img_mark(1, [876, 1562 + dy + (5 if dy else 0), 898, 1581 + dy + (5 if dy else 0)])
        ex = DOH_EDU[sp['education_box']]
        s.img_mark(1, [ex, 1508 + dy + (2 if dy else 0), ex + 23, 1531 + dy + (2 if dy else 0)])

    s.img_text(1, [178, 1782, 642, 1810], full_name(d['spouse1']), 9, rows=2, drop=7.0)
    s.img_text(1, [656, 1782, 1146, 1810], d['decree_granted_to'], 9)
    s.img_text(1, [1162, 1782, 1666, 1810], d['legal_grounds'], 8)
    s.img_text(1, [250, 1872, 1150, 1902], d.get('preparer_name', ''), 10)
    return s



# --------------------------------------------------------------------------- JD-2 Summons
JD2_RELIEF = {
    'none': 89.6, 'maintenance_waived': 137.2, 'property_waived': 153.1,
    'property': 184.9, 'maintenance': 200.7, 'retirement': 216.6, 'child_support': 232.4,
    'custody': 264.2, 'visitation': 280.1, 'fees': 295.9, 'former_name': 311.9,
    'order_of_protection': 327.7, 'marital_home': 343.5, 'court_orders': 359.4, 'other': 375.3,
}


def build_jd2(d):
    s = Sheet()
    s1, s2 = d['spouse1'], d['spouse2']
    s.text(1, 428, 76.7, d['index_no'], 10, width=103)
    s.text(1, 150, 90.5, d['county'], 11, width=196)
    s.text(1, 472, 96.5, d['date_summons_filed'], 9, width=57)
    s.text(1, 368, 130.1, d['county'], 9, width=71)
    s.text(1, 74, 135.2, full_name(s1), 11, width=231, rows=2)
    s.text(1, 74, 197.2, full_name(s2), 11, width=231, rows=2)
    s.text(1, 76, 556.5, d['county'], 10, width=129)
    # venue: whichever spouse actually lives in the filing county
    for top, sp in ((584.1, s1), (597.9, s2)):
        if sp['residence_county'].strip().upper() == d['county'].strip().upper():
            s.mark(1, 90, top, x1=101, bot=top + 12)
            s.text(1, 279, top, sp['address'], 9, width=257)
    if d.get('venue_other_reason'):
        s.mark(1, 90, 611.7, x1=101, bot=623.7)
        s.text(1, 188, 611.7, d['venue_other_reason'], 9, width=344)

    for key in d.get('ancillary_relief', []):
        top = JD2_RELIEF[key]
        s.mark(2, 90, top, x1=101, bot=top + 12)
    s.mark(2, 360, 458.9 if s1['represented'] else 444.0, x1=367, bot=(458.9 if s1['represented'] else 444.0) + 12,
           size=8)
    s.text(2, 432, 476.1, s1['attorney_phone'] if s1['represented'] else s1['phone'], 9, width=106)
    s.text(2, 362, 503.7, s1['attorney_name'] if s1['represented'] else full_name(s1), 9, width=171)
    for top, line in zip((519.7, 535.5), address_lines(s1, 171)):
        s.text(2, 362, top, line, 9, width=171)
    s.mark(2, 360, 619.2 if s2['represented'] else 604.3, x1=367, bot=(619.2 if s2['represented'] else 604.3) + 12,
           size=8)
    s.text(2, 432, 636.4, s2['attorney_phone'] if s2['represented'] else s2['phone'], 9, width=106)
    s.text(2, 362, 664.0, s2['attorney_name'] if s2['represented'] else full_name(s2), 9, width=171)
    for top, line in zip((679.8, 695.6), address_lines(s2, 171)):
        s.text(2, 362, top, line, 9, width=171)
    return s


# --------------------------------------------------------------------------- RJI (UD-13)
def rji_date(s, top, text):
    """Month, day and year between the printed slashes: ____/____/________"""
    if not text:
        return
    parts = casefile.split_date(text)
    if parts:
        for x, part in zip((394, 417, 440), parts):
            s.text(1, x, top, part, 7, height=9)
    else:
        s.warn(1, getattr(text, 'path', 'date'), 'not a MM/DD/YYYY date, so the date blank was left empty.')


def rji_address(s, base, line1, line2=''):
    """Street / City / State / Zip boxes, from one address line or an attorney's two lines."""
    parts = casefile.split_address(line2 or line1)
    if parts and not line2 and not parts[0]:
        parts = None                      # no comma between street and city: do not guess where one ends
    if not parts:
        if line1 or line2:
            s.warn(1, getattr(line2 or line1, 'path', 'address'), 'could not be split into Street / City / State / Zip '
                   '(expected "Street, City, State 12345"). Finish the address boxes by hand.')
        s.text(1, 181, 436.1 + base, line1, 8, height=7.5, width=171)
        return
    street, city, state, zip_code = parts
    if line2:
        street = casefile.tag(', '.join(x for x in (line1, street) if x), line1)
    for x, width, value in ((181, 171, street), (359, 97, city), (464, 45, state), (517, 46, zip_code)):
        s.text(1, x, 436.1 + base, value, 8, height=7.5, width=width)


def build_rji(d):
    s = Sheet()
    s1, s2 = d['spouse1'], d['spouse2']
    s.text(1, 176, 66.2, 'SUPREME', 8, height=10, width=71)
    s.text(1, 336, 66.2, d['county'], 8, height=10, width=72)
    s.text(1, 180, 85.2, d['index_no'], 8, height=10, width=72)
    s.text(1, 25, 128, full_name(s1), 9, height=10, width=420, rows=2)
    s.text(1, 25, 178, full_name(s2), 9, height=10, width=420, rows=2)

    yes_no = lambda flag, top: s.mark(1, 263 if flag else 292, top, x1=271 if flag else 300, bot=top + 8, size=6)
    yes_no(bool(d['date_summons_filed']), 228.3)
    rji_date(s, 228.3, d['date_summons_filed'])
    yes_no(bool(d['date_summons_served']), 240.7)
    rji_date(s, 241.6, d['date_summons_served'])
    yes_no(False, 253.2)                                  # children under 18
    s.mark(1, 18, 282.2, x1=27, bot=292.2, size=6)        # Note of Issue

    for base, sp in ((0.0, s1), (93.0, s2)):
        if not sp['represented']:
            s.mark(1, 19, 423.1 + base, x1=29, bot=435.1 + base, size=6)
        s.text(1, 41, 413.0 + base, sp['last'], 8, height=7.5, width=129)
        s.text(1, 41, 436.1 + base, sp['first'], 8, height=7.5, width=129)
        s.text(1, 41, 459.4 + base, sp.get('middle', ''), 8, height=7.5, width=85)
        if sp['represented']:
            a = sp['attorney_name'].split()
            s.text(1, 181, 389.7 + base, casefile.tag(' '.join(a[:-1]), sp['attorney_name']), 8, height=7.5, width=185)
            s.text(1, 376, 389.7 + base, a[-1] if a else '', 8, height=7.5, width=186)
            rji_address(s, base, sp['attorney_address_line1'], sp['attorney_address_line2'])
            s.text(1, 181, 459.4 + base, sp['attorney_phone'], 8, height=7.5, width=169)
        else:
            rji_address(s, base, sp['address'])
            s.text(1, 181, 459.4 + base, sp['phone'], 8, height=7.5, width=169)
    s.mark(1, 567, 523.8, x1=577, bot=534.9, size=6)      # issue joined: NO
    s.text(1, 320, 731.0, d.get('preparer_name', ''), 9, height=10, width=270)
    return s


# --------------------------------------------------------------------------- Notification letter
def build_notify(d):
    s = Sheet()
    s.text(1, 260, 106.0, d['county'], 10, width=223)
    s.text(1, 110, 170.4, full_name(d['spouse1']), 10, width=198, rows=2)
    s.text(1, 337, 170.4, full_name(d['spouse2']), 10, width=198, rows=2)
    s.text(1, 133, 207.2, d['index_no'], 10, width=151)
    return s


# --------------------------------------------------------------------------- Notice of Entry
def build_entry(d):
    s = Sheet()
    s1, s2 = d['spouse1'], d['spouse2']
    s.text(1, 150, 90.5, d['county'], 11, width=196)
    s.text(1, 427, 111.1, d['index_no'], 10, width=104)
    s.text(1, 74, 124.9, full_name(s1), 11, width=232, rows=2)
    s.text(1, 74, 187.0, full_name(s2), 11, width=232, rows=2)
    s.text(1, 391, 271.4, d['county'], 10, width=144)
    server, other = ('spouse1', 'spouse2') if d['serves_judgment'] == 'spouse1' else ('spouse2', 'spouse1')
    srv, oth = d[server], d[other]
    # FROM block
    t = 423.2 if server == 'spouse1' else 438.1
    x0 = 420 if srv['represented'] else 324
    s.mark(1, x0, t - 3.3, x1=x0 + 7, bot=t + 3.7, size=6.5)
    s.text(1, 326, 465.4, srv['attorney_name'] if srv['represented'] else full_name(srv), 9, width=212)
    for top, line in zip((481.2, 497.0), address_lines(srv, 212)):
        s.text(1, 326, top, line, 9, width=212)
    # TO block
    t = 530.3 if other == 'spouse1' else 545.2
    x0 = 168 if oth['represented'] else 72
    s.mark(1, x0, t - 3.3, x1=x0 + 7, bot=t + 3.7, size=6.5)
    s.text(1, 74, 577.2, oth['attorney_name'] if oth['represented'] else full_name(oth), 9, width=212)
    for top, line in zip((593.0, 608.9), address_lines(oth, 212)):
        s.text(1, 74, top, line, 9, width=212)
    return s


# --------------------------------------------------------------------------- Affirmation of service of judgment
def build_aff_judgment(d):
    s = Sheet()
    s.text(1, 148, 64.3, d['county'], 11, width=164)
    s.text(1, 412, 77.7, d['index_no'], 10, width=128)
    s.text(1, 108, 105.3, full_name(d['spouse1']), 10, width=142, rows=2)
    s.text(1, 108, 215.5, full_name(d['spouse2']), 10, width=142, rows=2)
    s.text(1, 145, 298.4, d['county'], 10, width=109)
    return s


def build_passthrough(d):
    return Sheet()


def main():
    ap = argparse.ArgumentParser()
    default_packet = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                  '..', 'assets', 'blank-packet.pdf')
    ap.add_argument('--packet', default=os.path.normpath(default_packet),
                    help='blank official packet PDF (defaults to the copy bundled in assets/)')
    ap.add_argument('--case', required=True, help='case JSON')
    ap.add_argument('--out', required=True, help='output directory')
    ap.add_argument('--forms', default='jd2,jd5,jd6,noi,doh',
                    help='comma-separated form keys to fill. Default is the five core filing forms. '
                         'Choices: jd2, jd5, jd6, noi, rji, doh, notify, entry, aff_judgment, '
                         'aff_mail, aff_personal. Use "all" for the whole packet.')
    a = ap.parse_args()

    d = casefile.load_case(a.case)
    os.makedirs(a.out, exist_ok=True)
    jobs = [('jd2', build_jd2, '1-JD-2-Summons-FILLED.pdf'),
            ('jd5', build_jd5, '2-JD-5-Joint-Affirmation-FILLED.pdf'),
            ('jd6', build_jd6, '3-JD-6-Findings-Judgment-FILLED.pdf'),
            ('noi', build_noi, '4-Note-of-Issue-UD-9-FILLED.pdf'),
            ('rji', build_rji, '5-RJI-UD-13-FILLED.pdf'),
            ('doh', build_doh, '6-DOH-2168-Certificate-of-Dissolution-FILLED.pdf'),
            ('notify', build_notify, '7-Notification-Letter-FILLED.pdf'),
            ('entry', build_entry, '8-Notice-of-Entry-FILLED.pdf'),
            ('aff_judgment', build_aff_judgment, '9-Affirmation-of-Service-of-Judgment-FILLED.pdf'),
            ('aff_mail', build_passthrough, '10-Affirmation-of-Service-by-Mail-BLANK.pdf'),
            ('aff_personal', build_passthrough, '11-Affirmation-of-Personal-Delivery-BLANK.pdf')]
    wanted = [k.strip() for k in a.forms.split(',')] if a.forms != 'all' else [j[0] for j in jobs]
    unknown = [k for k in wanted if k not in {j[0] for j in jobs}]
    if unknown:
        raise SystemExit('unknown form key(s): ' + ', '.join(unknown))
    for key, builder, name in jobs:
        if key not in wanted:
            continue
        builder(d).render(extract(a.packet, key), os.path.join(a.out, name))
        print('wrote', name)


if __name__ == '__main__':
    main()
