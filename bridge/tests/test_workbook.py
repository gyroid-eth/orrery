import io
import zipfile
import pytest
from conversation_preview import ReferenceStore
from test_conversation_show_files_pdf import chips, codex, work


def example(n=2, result='', change=('', '')):
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('xl/workbook.xml', '<workbook xmlns:r="rel"><sheets><sheet name="Test" r:id="s"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', '<Relationships><Relationship Id="s" Target="/xl/worksheets/sheet1.xml"/></Relationships>')
        z.writestr('xl/styles.xml', '<styleSheet><fills><fill><patternFill patternType="solid"><fgColor rgb="FF334455"/></patternFill></fill></fills><cellXfs><xf fillId="0"/></cellXfs></styleSheet>')
        rows = ''.join(f'<row r="{i}"><c r="B{i}" s="0"><v>{i}</v></c></row>' for i in range(2, n+1))
        z.writestr('xl/worksheets/sheet1.xml', f'<worksheet><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>Price</t></is></c><c r="C1"><f>B2*2</f><v>{result}</v></c></row>{rows}</sheetData></worksheet>')
    out = io.BytesIO()
    with zipfile.ZipFile(data) as src, zipfile.ZipFile(out, 'w') as dest:
        for name in src.namelist():
            dest.writestr(name, src.read(name).decode().replace(*change))
    return out.getvalue()


@pytest.mark.parametrize('mobile', [False, True])
def test_sheet_cap(work, mobile):
    path = work / 'table.xlsx'
    path.write_bytes(example(10000, '4'))
    store, bound = ReferenceStore(), codex(work, path)
    ref, = chips(bound, store, local=not mobile)
    value = store.read(ref['id'], bound, mobile=mobile, local_recorded_pdf=not mobile)
    assert value['document_path'] == str(path) and value['kind'] == 'workbook'
    sheet, = value['sheets']
    assert sheet['cut'] and len(sheet['rows']) == 200
    assert sheet['rows'][0][0][0] == 'Price'
    assert sheet['rows'][1][1] == ['2', '', '334455']
    assert sheet['rows'][0][2][:2] == ['4', 'B2*2']
    assert not value['pending']


@pytest.mark.parametrize('old,new', [('fillId="0"', 'fillId="bad"'), ('s="0"', 's="wrong"'), ('</styleSheet>', '')])
def test_invalid_style_keeps_values(old, new):
    import workbook
    rows = workbook.sheets(example(change=(old,new)))[0]['rows']
    assert rows[1][1] == ['2', '', '']


@pytest.mark.parametrize('change,formula', [
    (('', ''), 'B2*2'),
    (('<f>B2*2</f>', '<f t="shared" si="0"/>'), '…'),
    (('<c r="C1">', '<c r="C1" t="b">'), 'B2*2'),
])
def test_recalculate_only_missing_values_on_a_copy(work, monkeypatch, change, formula):
    import office_preview
    from threading import Event
    path = work / 'price.xlsx'
    original = example(change=change)
    path.write_bytes(original)
    store, bound = ReferenceStore(), codex(work, path)
    ref, = chips(bound, store)
    release = Event()
    def calc(data, suffix):
        assert data == original and suffix == '.xlsx'
        assert release.wait(timeout=4)
        return example(result='4')
    monkeypatch.setattr(office_preview, 'convert', calc)
    read = lambda: store.read(ref['id'], bound, local_recorded_pdf=True)
    try:
        value = read()
        assert value['pending'] and value['sheets'][0]['rows'][1][1][0] == '2'
        pending = next(reversed(office_preview._jobs.values()))
    finally:
        release.set()
    pending.result(timeout=5)
    value = read()
    assert not value['pending']
    assert value['sheets'][0]['rows'][0][2] == ['4',formula,'334455','calculated']
    assert path.read_bytes() == original


def test_without_calc_keeps_the_formula(work, monkeypatch):
    import office_preview
    path = work / 'price.xlsx'
    path.write_bytes(example())
    store, bound = ReferenceStore(), codex(work, path)
    ref, = chips(bound, store)
    def unavailable(*args):
        raise ValueError('office_missing')
    monkeypatch.setattr(office_preview, 'convert', unavailable)
    store.read(ref['id'], bound, local_recorded_pdf=True)
    next(reversed(office_preview._jobs.values())).result(timeout=5)
    value = store.read(ref['id'], bound, local_recorded_pdf=True)
    assert not value['pending']
    assert value['sheets'][0]['rows'][0][2] == ['','B2*2','334455']
