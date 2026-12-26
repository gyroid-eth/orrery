"""Bounded, read-only cells. Coordinates, expressions and colours always come from the original."""
import io
import os
import re
import zipfile
from xml.etree import ElementTree as ET

import office_preview

ROWS, COLS = 200, 40


def sheets(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        def part(name):
            if archive.getinfo(name).file_size > 32 * 1024 * 1024:
                raise ValueError('preview_too_large')
            return ET.fromstring(archive.read(name))

        def text(node):
            return ''.join(t.text or '' for t in node.iterfind('.//{*}t'))

        shared, colors = [], []
        if 'xl/sharedStrings.xml' in archive.namelist():
            shared = [text(s) for s in part('xl/sharedStrings.xml')]
        def index(raw):
            return int(raw) if re.fullmatch('[0-9]{1,9}', raw) else -1

        try:
            styles = part('xl/styles.xml')
        except (KeyError, ET.ParseError, ValueError, zipfile.BadZipFile, LookupError):
            pass  # Formatting is optional.
        else:
            fills = []
            for fill in styles.findall('{*}fills/{*}fill'):
                fg = fill.find('{*}patternFill[@patternType="solid"]/{*}fgColor')
                rgb = fg.get('rgb', '')[-6:] if fg is not None else ''
                fills.append(rgb if re.fullmatch('[0-9a-fA-F]{6}', rgb) else '')
            for xf in styles.findall('{*}cellXfs/{*}xf'):
                i = index(xf.get('fillId', '0'))
                colors.append(fills[i] if 0 <= i < len(fills) else '')

        targets = {r.get('Id'): r.get('Target') for r in part('xl/_rels/workbook.xml.rels')}
        result = []
        budget = 8000
        for sheet in part('xl/workbook.xml').findall('{*}sheets/{*}sheet'):
            if sheet.get('state', 'visible') != 'visible':
                continue
            key = next(v for k, v in sheet.items() if k.endswith('}id'))
            target = targets[key]
            target = target[1:] if target.startswith('/') else 'xl/' + target
            if not target.startswith('xl/worksheets/'):
                continue
            if len(result) == 10 or budget <= 0:
                result[-1]['cut'] = True
                break
            rows, cut = [], False
            with archive.open(target) as stream:
                for _, cell in ET.iterparse(stream):
                    if not cell.tag.endswith('}c') and cell.tag != 'c':
                        continue
                    address = re.fullmatch(r'([A-Z]+)([1-9][0-9]*)', cell.get('r', ''))
                    if not address:
                        continue
                    row = int(address[2])
                    if row > ROWS or budget <= 0:
                        cut = True
                        break
                    col = 0
                    for ch in address[1]:
                        col = col * 26 + ord(ch) - 64
                    if col > COLS:
                        cut = True
                        continue
                    while len(rows) < row:
                        rows.append([])
                    line = rows[-1]
                    while len(line) < col:
                        line.append(None)
                    kind, style = cell.get('t'), index(cell.get('s', '0'))
                    value = cell.findtext('{*}v') or ''
                    if kind == 's' and value:
                        value = shared[int(value)]
                    elif kind == 'inlineStr':
                        value = text(cell)
                    elif kind == 'b' and value in ('0', '1'):
                        value = 'TRUE' if value == '1' else 'FALSE'
                    # Shared followers have an empty <f/> but still need a result.
                    formula = cell.findtext('{*}f')
                    formula = '' if formula is None else formula or '…'
                    line[col-1] = [value, formula, colors[style] if 0 <= style < len(colors) else '']
                    budget -= 1 + (len(value) + len(formula)) // 32
                    cell.clear()
            result.append(dict(name=sheet.attrib['name'], rows=rows, cut=cut))
        if not result:
            raise ValueError('office_failed')
        return result


def recalculate(data, suffix):
    try:
        return {s['name']: s['rows'] for s in sheets(office_preview.convert(data, suffix))}
    except Exception:
        # Missing LibreOffice or an incompatible formula must not hide the original.
        return {}


def read(fd, signature):
    data = os.pread(fd, signature[2], 0)
    try:
        book = sheets(data)
    except (zipfile.BadZipFile, ET.ParseError, KeyError, IndexError, StopIteration, RuntimeError, TypeError):
        raise ValueError('preview_unavailable') from None
    missing = [(s['name'], i, j, cell) for s in book for i, row in enumerate(s['rows'])
               for j, cell in enumerate(row) if cell and cell[1] and not cell[0]]
    if missing:
        job = office_preview.job_for(fd, signature, '.xlsx', recalculate)
        if not job.done():
            return dict(kind='workbook', sheets=book, pending=True)
        for name, i, j, cell in missing:
            rows = job.result().get(name, [])
            if i < len(rows) and j < len(rows[i]) and rows[i][j]:
                cell[0] = rows[i][j][0]
                cell.append('calculated')
    return dict(kind='workbook', sheets=book, pending=False)
