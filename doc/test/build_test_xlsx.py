"""test-items.yaml 로 시험자용 엑셀(시험서 + 결과지)을 만든다.

    uv run --no-project --with openpyxl --with pyyaml python doc/test/build_test_xlsx.py

출력: doc/test/WIZnet-S2E-Tool-시험서.xlsx (같은 이름이 있으면 덮어쓴다)
"""
import re
from pathlib import Path

import yaml
from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

HERE = Path(__file__).resolve().parent
SRC = HERE / 'test-items.yaml'
OUT = HERE / 'WIZnet-S2E-Tool-시험서.xlsx'

FONT = '맑은 고딕'
# 안 한 항목은 결과를 비워 둔다 (요약 시트의 '빈칸' 이 남은 항목 수)
RESULTS = ['Pass', 'Fail', 'N/A']
RESULT_FILL = {'Pass': 'C6EFCE', 'Fail': 'FFC7CE', 'N/A': 'E7E6E6'}
WARN_NOTE = '⚠ 장치를 못 찾게 될 수 있음 (안전 수칙 4)'

THIN = Side(style='thin', color='A6A6A6')
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP = Alignment(wrap_text=True, vertical='top')
CENTER = Alignment(wrap_text=True, horizontal='center', vertical='center')


def fill(color):
    return PatternFill('solid', start_color=color, end_color=color)


HEAD_FILL = fill('1F4E78')
SECTION_FILL = fill('DDEBF7')
NOTE_FILL = fill('F2F2F2')
WARN_FILL = fill('FCE4D6')
INPUT_FILL = fill('FFF2CC')
BOX_FILL = fill('DEEAF6')


def font(size=10, bold=False, color='000000'):
    return Font(name=FONT, size=size, bold=bold, color=color)


def put(ws, row, col, value, *, bold=False, size=10, color='000000',
        bg=None, align=WRAP, border=True):
    if isinstance(value, str) and not value.startswith('='):
        # YAML 은 화면 문구를 `...` 로 감싼다. 엑셀에서는 따옴표로 보인다
        value = re.sub(r'`([^`]*)`', '“\\1”', value)
    c = ws.cell(row=row, column=col, value=value)
    c.font = font(size, bold, color)
    c.alignment = align
    if bg:
        c.fill = bg
    if border:
        c.border = BORDER
    return c


def band(ws, row, col1, col2, value, *, bg, bold=True, size=10,
         color='000000', height=None):
    """여러 칸을 합쳐 한 줄 글을 쓴다 (절 제목, 설명 줄)."""
    ws.merge_cells(start_row=row, start_column=col1,
                   end_row=row, end_column=col2)
    put(ws, row, col1, value, bold=bold, size=size, color=color, bg=bg,
        align=Alignment(wrap_text=True, vertical='center'))
    for col in range(col1 + 1, col2 + 1):
        ws.cell(row=row, column=col).border = BORDER
    if height:
        ws.row_dimensions[row].height = height


def numbered(lines):
    return '\n'.join('%d. %s' % (i, s) for i, s in enumerate(lines, 1))


def line_height(texts_and_widths):
    """칸 내용이 다 보이도록 행 높이를 어림한다 (한글은 영문 2자 폭)."""
    lines = 1
    for text, width in texts_and_widths:
        if not text:
            continue
        n = 0
        for part in str(text).split('\n'):
            units = sum(2 if ord(ch) > 0x2E80 else 1 for ch in part)
            n += max(1, -(-units // max(1, int(width * 1.1))))
        lines = max(lines, n)
    return max(18, lines * 15 + 4)


def add_result_rules(ws, ref):
    dv = DataValidation(type='list', formula1='"%s"' % ','.join(RESULTS),
                        allow_blank=True, showErrorMessage=True,
                        errorTitle='결과',
                        error='Pass, Fail, N/A 중에서 고른다. 안 했으면 비워 둔다.')
    dv.add(ref)
    ws.add_data_validation(dv)
    for r in RESULTS:
        ws.conditional_formatting.add(
            ref, CellIsRule(operator='equal', formula=['"%s"' % r],
                            fill=fill(RESULT_FILL[r]),
                            font=font(10, True)))


# ---------------------------------------------------------------- 시작 전에

def flow_box(ws, row, col, text, bg=BOX_FILL, bold=True):
    put(ws, row, col, text, bold=bold, bg=bg, align=CENTER)
    ws.row_dimensions[row].height = 30


def arrow(ws, row, col, text='↓'):
    put(ws, row, col, text, align=CENTER, border=False, color='595959')
    ws.row_dimensions[row].height = 16


def sheet_start(wb, d):
    ws = wb.active
    ws.title = '1 시작 전에'
    ws.sheet_view.showGridLines = False
    for col, w in zip('ABCDEF', (2, 4, 40, 6, 40, 30)):
        ws.column_dimensions[col].width = w
    st = d['start']
    r = 1
    put(ws, r, 2, d['meta']['title'], bold=True, size=16, border=False,
        align=Alignment(vertical='center'))
    ws.row_dimensions[r].height = 30
    r += 1
    put(ws, r, 2, '대상 빌드: ' + d['meta']['build'], border=False,
        align=Alignment(vertical='center'), color='595959')
    r += 2
    for line in d['meta']['intro']:
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=6)
        put(ws, r, 2, '· ' + line, border=False)
        ws.row_dimensions[r].height = line_height([(line, 110)])
        r += 1

    def heading(text):
        nonlocal r
        r += 1
        band(ws, r, 2, 6, text, bg=HEAD_FILL, color='FFFFFF', size=11,
             height=22)
        r += 1

    heading('시험 정보 — 시험 전에 노란 칸을 채운다')
    for label in st['record']:
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=3)
        put(ws, r, 2, label, bold=True)
        ws.cell(row=r, column=3).border = BORDER
        ws.merge_cells(start_row=r, start_column=4, end_row=r, end_column=6)
        put(ws, r, 4, None, bg=INPUT_FILL)
        for col in (5, 6):
            ws.cell(row=r, column=col).border = BORDER
        r += 1

    heading('준비물')
    for line in st['prepare']:
        put(ws, r, 2, '·', border=False, align=CENTER)
        ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=6)
        put(ws, r, 3, line, border=False)
        r += 1

    heading('시험 순서')
    ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=6)
    put(ws, r, 2, st['order']['why'], border=False)
    r += 2
    for i, step in enumerate(st['order']['steps']):
        last = i == len(st['order']['steps']) - 1
        flow_box(ws, r, 3, step, bg=fill('E2EFDA') if last else BOX_FILL)
        if i == 4:
            put(ws, r, 5, 'C1 ~ C5 에서 Fail 이 나오면 여기서 멈춘다. 나머지는 비워 두고 바로 보고',
                bg=WARN_FILL, align=CENTER)
            arrow(ws, r, 4, '→')
            ws.row_dimensions[r].height = 30
        r += 1
        if not last:
            arrow(ws, r, 3)
            r += 1
    r += 1
    for line in st['order']['after']:
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=6)
        put(ws, r, 2, '· ' + line, border=False)
        ws.row_dimensions[r].height = line_height([(line, 110)])
        r += 1

    heading('F4 를 누른 뒤 판정하는 법')
    ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=6)
    put(ws, r, 2, st['judge']['why'], bold=True, border=False)
    r += 2
    red, green, grey = fill('FFC7CE'), fill('C6EFCE'), fill('E7E6E6')
    flow_box(ws, r, 3, 'F4 를 누른다')
    r += 1
    arrow(ws, r, 3)
    r += 1
    flow_box(ws, r, 3, '어떤 팝업이 뜨나?')
    arrow(ws, r, 4, '→')
    flow_box(ws, r, 5, '오류 팝업  ▶  Fail', bg=red)
    r += 1
    arrow(ws, r, 3, '↓ 완료 팝업')
    r += 1
    flow_box(ws, r, 3, 'Search 를 누른다')
    r += 1
    arrow(ws, r, 3)
    r += 1
    flow_box(ws, r, 3, '목록에 장치가 있나?')
    arrow(ws, r, 4, '→')
    flow_box(ws, r, 5, '없다  ▶  재부팅 중이다. 위의 Search 로 돌아가 다시 누른다',
             bg=grey, bold=False)
    r += 1
    arrow(ws, r, 3, '↓ 있다')
    arrow(ws, r, 5, '↓ 여러 번 눌러도 끝내 없다')
    r += 1
    flow_box(ws, r, 3, '바꾼 값이 그대로인가?')
    flow_box(ws, r, 5, '결과는 비워 둔다 (Fail 이 아니다)\n장치 상태(표시등 등)를 비고에',
             bg=grey)
    ws.row_dimensions[r].height = 36
    r += 1
    arrow(ws, r, 3, '↓')
    r += 1
    flow_box(ws, r, 3, '그대로다  ▶  Pass', bg=green)
    put(ws, r, 5, '다르다  ▶  Fail', bold=True, bg=red, align=CENTER)
    r += 1

    heading('안전 수칙')
    for i, line in enumerate(st['safety'], 1):
        put(ws, r, 2, str(i), bold=True, border=False, align=CENTER)
        ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=6)
        put(ws, r, 3, line, border=False)
        ws.row_dimensions[r].height = line_height([(line, 105)])
        r += 1
    r += 1
    ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=6)
    put(ws, r, 3, '4CH 는 — 안전 수칙 4', bold=True, bg=WARN_FILL)
    r += 1
    for line in st['safety_4ch']:
        ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=6)
        put(ws, r, 3, line, bg=WARN_FILL)
        ws.row_dimensions[r].height = line_height([(line, 105)])
        r += 1

    heading('결과 — 시험 시트의 결과 칸에서 고른다')
    for sym, meaning in st['symbols']:
        bg = fill(RESULT_FILL[sym]) if sym in RESULT_FILL else None
        put(ws, r, 2, sym or None, bold=True, bg=bg, align=CENTER)
        ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=6)
        put(ws, r, 3, meaning)
        for col in range(4, 7):
            ws.cell(row=r, column=col).border = BORDER
        ws.row_dimensions[r].height = line_height([(meaning, 105)])
        r += 1

    heading('Fail 로 적을 때 보낼 것')
    for i, line in enumerate(st['f_report'], 1):
        put(ws, r, 2, str(i), bold=True, border=False, align=CENTER)
        ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=6)
        put(ws, r, 3, line, border=False)
        ws.row_dimensions[r].height = line_height([(line, 105)])
        r += 1

    ws.page_setup.orientation = 'portrait'
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


# ---------------------------------------------------------------- 제품

def sheet_products(wb, d):
    ws = wb.create_sheet('2 제품')
    ws.sheet_view.showGridLines = False
    widths = (8, 36, 56, 16)
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for i, h in enumerate(('ID', '제품', '화면에서 다른 점', '결과 열 이름'), 1):
        put(ws, 1, i, h, bold=True, color='FFFFFF', bg=HEAD_FILL, align=CENTER)
    for r, p in enumerate(d['products'], 2):
        put(ws, r, 1, p['id'], bold=True, align=CENTER)
        put(ws, r, 2, p['name'])
        put(ws, r, 3, p['diff'])
        put(ws, r, 4, p['short'], align=CENTER)
    r = len(d['products']) + 3
    for line in d['products_note']:
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=4)
        put(ws, r, 1, '· ' + line, border=False)
        ws.row_dimensions[r].height = line_height([(line, 110)])
        r += 1
    ws.freeze_panes = 'A2'


# ---------------------------------------------------------------- 시험 시트

ITEM_COLS = [
    ('ID', 8), ('핵심', 6), ('확인 내용', 28), ('준비', 24),
    ('할 일', 46), ('기대', 42), ('정상으로 보는 경우', 30), ('고치기 전 증상', 28),
]
NORMAL_COL = 7


def warn_title(title):
    """제목의 ⚠ 를 떼고, 무엇을 조심하는지 한 줄 덧붙인다."""
    if '⚠' not in title:
        return title
    return title.replace('⚠', '').strip() + '\n' + WARN_NOTE


def write_item(ws, r, it):
    values = [
        it['id'], '★' if it.get('star') else '', warn_title(it['title']),
        it.get('prep', ''), numbered(it['steps']), it['expect'],
        it.get('not_f', ''), it.get('old', ''),
    ]
    for col, v in enumerate(values, 1):
        put(ws, r, col, v or None,
            bold=col in (1, 3),
            align=CENTER if col in (1, 2) else WRAP,
            bg=WARN_FILL if col == NORMAL_COL and v else None)
    ws.row_dimensions[r].height = line_height(
        [(v, ITEM_COLS[i][1]) for i, v in enumerate(values)])


def section_title(sec):
    title = '%s. %s' % (sec['id'], sec['title'])
    if '⚠' not in title:
        return title
    return '%s — %s' % (title.replace('⚠', '').strip(), WARN_NOTE)


def header_row(ws, cols):
    for i, (name, width) in enumerate(cols, 1):
        put(ws, 1, i, name, bold=True, color='FFFFFF', bg=HEAD_FILL,
            align=CENTER)
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.row_dimensions[1].height = 34


def sheet_common(wb, d):
    ws = wb.create_sheet('3 공통 시험(C)')
    prods = d['products']
    cols = ITEM_COLS + [(p['id'] + '\n' + p['short'], 14) for p in prods] \
        + [('비고', 30)]
    header_row(ws, cols)
    last = len(cols)
    first_res = len(ITEM_COLS) + 1
    r = 2
    item_rows = []
    for sec in d['common']:
        band(ws, r, 1, last, section_title(sec), bg=SECTION_FILL, size=11,
             height=22)
        r += 1
        if sec.get('note'):
            band(ws, r, 1, last, sec['note'], bg=NOTE_FILL, bold=False,
                 height=line_height([(sec['note'], 200)]))
            r += 1
        for it in sec['items']:
            write_item(ws, r, it)
            na = set(it.get('na', []))
            for col in range(first_res, last + 1):
                pid = prods[col - first_res]['id'] if col < last else None
                put(ws, r, col, 'N/A' if pid in na else None,
                    align=CENTER if col < last else WRAP)
            item_rows.append(r)
            r += 1
    ref = '%s2:%s%d' % (get_column_letter(first_res),
                        get_column_letter(last - 1), r)
    add_result_rules(ws, ref)
    ws.freeze_panes = 'D2'
    ws.auto_filter.ref = 'A1:%s%d' % (get_column_letter(last), r - 1)
    landscape(ws)
    return first_res, r


def sheet_product_items(wb, d):
    ws = wb.create_sheet('4 제품별 시험(P)')
    cols = ITEM_COLS + [('결과', 8), ('비고', 30)]
    header_row(ws, cols)
    last = len(cols)
    res_col = len(ITEM_COLS) + 1
    names = {p['id']: p for p in d['products']}
    r = 2
    band(ws, r, 1, last, '공통 시험(C)을 먼저 한 뒤 한다. 시험하는 제품의 절만 한다. '
         '이 시트에는 그 제품에서만 다른 것이 있다.', bg=NOTE_FILL, bold=False,
         height=22)
    r += 1
    for sec in d['product_sections']:
        p = names[sec['id']]
        band(ws, r, 1, last, '%s. %s — %s' % (p['id'], p['name'], p['diff']),
             bg=SECTION_FILL, size=11, height=22)
        r += 1
        if sec.get('note'):
            band(ws, r, 1, last, sec['note'], bg=NOTE_FILL, bold=False,
                 height=line_height([(sec['note'], 200)]))
            r += 1
        for it in sec['items']:
            write_item(ws, r, it)
            put(ws, r, res_col, None, align=CENTER)
            put(ws, r, last, None)
            r += 1
    add_result_rules(ws, '%s2:%s%d' % (get_column_letter(res_col),
                                       get_column_letter(res_col), r))
    ws.freeze_panes = 'D2'
    ws.auto_filter.ref = 'A1:%s%d' % (get_column_letter(last), r - 1)
    landscape(ws)
    return res_col, r


def landscape(ws):
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = '1:1'


# ---------------------------------------------------------------- 알려진 동작·제한

def sheet_known(wb, d):
    ws = wb.create_sheet('5 알려진 동작·제한')
    ws.sheet_view.showGridLines = False
    for col, w in zip('ABC', (8, 90, 16)):
        ws.column_dimensions[col].width = w
    r = 1
    band(ws, r, 1, 3, '알려진 동작·제한 — 설계대로인 동작은 Pass, 조사 중인 결함은 Fail. '
         '비고에 K 번호를 적는다',
         bg=HEAD_FILL, color='FFFFFF', size=11, height=22)
    r += 1
    for i, h in enumerate(('번호', '내용', '제품'), 1):
        put(ws, r, i, h, bold=True, bg=SECTION_FILL, align=CENTER)
    r += 1
    for k, text, prod in d['known']:
        put(ws, r, 1, k, bold=True, align=CENTER)
        put(ws, r, 2, text)
        put(ws, r, 3, prod, align=CENTER)
        ws.row_dimensions[r].height = line_height([(text, 90)])
        r += 1
    r += 1
    band(ws, r, 1, 3, 'TCP timeout 상자', bg=HEAD_FILL, color='FFFFFF',
         size=11, height=22)
    r += 1
    for label, text in (('있는 제품', d['tcp_timeout']['has']),
                        ('없는 제품', d['tcp_timeout']['hasnt'])):
        put(ws, r, 1, label, bold=True, align=CENTER)
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=3)
        put(ws, r, 2, text)
        ws.cell(row=r, column=3).border = BORDER
        ws.row_dimensions[r].height = line_height([(text, 100)])
        r += 1
    r += 1
    band(ws, r, 1, 3, '글자 수 한도 — ' + d['limits']['note'], bg=HEAD_FILL,
         color='FFFFFF', size=11, height=22)
    r += 1
    for field, limit in d['limits']['rows']:
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
        put(ws, r, 1, field, bold=True)
        ws.cell(row=r, column=2).border = BORDER
        put(ws, r, 3, limit)
        ws.row_dimensions[r].height = line_height([(limit, 16)])
        r += 1


# ---------------------------------------------------------------- 요약

def sheet_summary(wb, d, c_first, c_end, p_col, p_end):
    ws = wb.create_sheet('6 요약')
    ws.sheet_view.showGridLines = False
    c_sheet, p_sheet = "'3 공통 시험(C)'", "'4 제품별 시험(P)'"
    group = [*RESULTS, '빈칸']
    n = len(group)
    c0, p0 = 4, 4 + n  # 공통·제품별 묶음의 첫 열
    last = p0 + n - 1
    heads = ['ID', '제품', '장치 FW 버전', '공통 시험(C)'] + [''] * (n - 1) \
        + ['제품별 시험(P)'] + [''] * (n - 1)
    sub = ['', '', ''] + group + group
    widths = [7, 30, 16] + [8] * (2 * n)
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    band(ws, 1, 1, last, '결과 요약 — 결과 칸을 채우면 자동으로 센다. 장치 FW 버전만 직접 적는다. '
         '빈칸 = 아직 하지 않은 항목',
         bg=HEAD_FILL, color='FFFFFF', size=11, height=22)
    for i, (h, s) in enumerate(zip(heads, sub), 1):
        put(ws, 2, i, h or None, bold=True, bg=SECTION_FILL, align=CENTER)
        put(ws, 3, i, s or None, bold=True, bg=SECTION_FILL, align=CENTER)
    ws.merge_cells(start_row=2, start_column=c0, end_row=2, end_column=p0 - 1)
    ws.merge_cells(start_row=2, start_column=p0, end_row=2, end_column=last)
    for col in 'ABC':
        ws.merge_cells('%s2:%s3' % (col, col))
    c_rng = '%s!$A$2:$A$%d' % (c_sheet, c_end)
    p_ids = '%s!$A$2:$A$%d' % (p_sheet, p_end)
    p_res = '%s!$%s$2:$%s$%d' % (p_sheet, get_column_letter(p_col),
                                 get_column_letter(p_col), p_end)
    for i, p in enumerate(d['products']):
        r = 4 + i
        put(ws, r, 1, p['id'], bold=True, align=CENTER)
        put(ws, r, 2, p['name'])
        put(ws, r, 3, None, bg=INPUT_FILL, align=CENTER)
        col = get_column_letter(c_first + i)
        c_res = '%s!$%s$2:$%s$%d' % (c_sheet, col, col, c_end)
        for j, sym in enumerate(RESULTS):
            put(ws, r, c0 + j, '=COUNTIF(%s,"%s")' % (c_res, sym), align=CENTER)
            put(ws, r, p0 + j, '=COUNTIFS(%s,"%s-*",%s,"%s")'
                % (p_ids, p['id'], p_res, sym), align=CENTER)
        put(ws, r, p0 - 1, '=COUNTIFS(%s,"C*-*",%s,"")' % (c_rng, c_res),
            align=CENTER, color='808080')
        put(ws, r, last, '=COUNTIFS(%s,"%s-*",%s,"")' % (p_ids, p['id'], p_res),
            align=CENTER, color='808080')
    r = 4 + len(d['products']) + 1
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=last)
    put(ws, r, 1, '· Fail 이 1개라도 있으면 Fail 보고 시트에 적어 보낸다. 시험하지 않은 제품은 FW 버전 칸을 비워 둔다.',
        border=False)


# ---------------------------------------------------------------- Fail 보고

def sheet_f_report(wb):
    ws = wb.create_sheet('7 Fail 보고')
    cols = [('항목 ID', 10), ('제품 / FW', 18), ('증상', 36), ('기대와 다른 점', 36),
            ('캡처 파일', 18), ('로그 첨부', 10), ('누른 순서', 40),
            ('같은 증상 ID', 16)]
    header_row(ws, cols)
    for r in range(2, 42):
        for c in range(1, len(cols) + 1):
            put(ws, r, c, None)
        ws.row_dimensions[r].height = 36
    ws.freeze_panes = 'A2'
    landscape(ws)


# ---------------------------------------------------------------- 변경 색인

def sheet_changes(wb, d):
    ws = wb.create_sheet('8 변경 색인')
    ws.sheet_view.showGridLines = False
    for col, w in zip('ABC', (6, 80, 40)):
        ws.column_dimensions[col].width = w
    band(ws, 1, 1, 3, 'v1.6.2.15 이후 변경 → 확인하는 항목 (변경 내역 영문 정본: CHANGELOG.md [1.6.3])',
         bg=HEAD_FILL, color='FFFFFF', size=11, height=22)
    r = 2
    for g in d['changes']:
        r += 1
        band(ws, r, 1, 3, g['group'], bg=SECTION_FILL, height=20)
        r += 1
        for i, h in enumerate(('ID', '변경', '시험 항목'), 1):
            put(ws, r, i, h, bold=True, bg=NOTE_FILL, align=CENTER)
        r += 1
        for cid, text, items in g['rows']:
            put(ws, r, 1, cid, bold=True, align=CENTER)
            put(ws, r, 2, text)
            put(ws, r, 3, items)
            ws.row_dimensions[r].height = line_height([(text, 80), (items, 40)])
            r += 1


def check(d):
    """ID 중복, 필수 필드, 색인이 가리키는 ID 가 있는지 본다."""
    ids = []
    prods = {p['id'] for p in d['products']}
    for sec in d['common'] + d['product_sections']:
        for it in sec['items']:
            for key in ('id', 'cat', 'title', 'steps', 'expect'):
                assert it.get(key), '%s: %s 없음' % (it.get('id'), key)
            assert it['id'].startswith(sec['id'] + '-'), it['id']
            bad = set(it.get('na', [])) - prods
            assert not bad, '%s: na 에 없는 제품 %s' % (it['id'], sorted(bad))
            ids.append(it['id'])
    dup = {i for i in ids if ids.count(i) > 1}
    assert not dup, '중복 ID: %s' % sorted(dup)
    known = set(ids)
    for g in d['changes']:
        for cid, _, items in g['rows']:
            for a, b in re.findall(r'\b([CP]\d+-\d+)(?:\s*~\s*([CP]\d+-\d+))?',
                                   items):
                for x in (a, b):
                    assert not x or x in known, '%s 의 %s 가 없다' % (cid, x)
    return ids


def main():
    d = yaml.safe_load(SRC.read_text(encoding='utf-8'))
    ids = check(d)
    wb = Workbook()
    sheet_start(wb, d)
    sheet_products(wb, d)
    c_first, c_end = sheet_common(wb, d)
    p_col, p_end = sheet_product_items(wb, d)
    sheet_known(wb, d)
    sheet_summary(wb, d, c_first, c_end, p_col, p_end)
    sheet_f_report(wb)
    sheet_changes(wb, d)
    wb.save(OUT)
    n_c = sum(len(s['items']) for s in d['common'])
    print('%s: 항목 %d (공통 %d, 제품 %d)' % (OUT.name, len(ids), n_c,
                                          len(ids) - n_c))


if __name__ == '__main__':
    main()
