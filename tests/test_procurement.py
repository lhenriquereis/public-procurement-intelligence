import json
from datetime import datetime
from decimal import Decimal
import pytest
from src.procurement import normalize, collect, save_snapshot, load_snapshot, qualify, safe_cell, TZ


def record(key='demo-1', amount=100000, status=1):
    return {'numeroControlePNCP':key,'orgaoEntidade':{'cnpj':'001','razaoSocial':'Example Agency'},'unidadeOrgao':{'ufSigla':'RJ','municipioNome':'Rio'},'objetoCompra':'Aquisição de informática','situacaoCompraId':status,'situacaoCompraNome':'Divulgada','dataAberturaProposta':'2026-11-18T09:00:00','dataEncerramentoProposta':'2026-12-04T09:00:00','valorTotalEstimado':amount}


class Response:
    status_code=200
    def __init__(self, records,total=2,pages=2):
        self.content=json.dumps({'data':records,'totalRegistros':total,'totalPaginas':pages},ensure_ascii=False).encode('utf-8')
    def raise_for_status(self):
        pass


class Session:
    def __init__(self,responses):
        self.responses=iter(responses)
        self.calls=[]
    def get(self,url,**kwargs):
        self.calls.append(kwargs['params'])
        return next(self.responses)


def test_pagination_utf8():
    session=Session([Response([record()]),Response([record('demo-2')])])
    rows,meta=collect('2026-11-18','2026-11-24',session=session,delay=0)
    assert len(rows)==meta['total']==2
    assert rows[0]['description']=='Aquisição de informática'
    assert [c['pagina'] for c in session.calls]==[1,2]


def test_page_cap():
    with pytest.raises(ValueError,match='narrow dates'):
        collect('2026-11-18','2026-11-24',max_pages=1,session=Session([Response([record()])]))


def test_duplicate_pages():
    with pytest.raises(ValueError,match='unique records'):
        collect('2026-11-18','2026-11-24',session=Session([Response([record()]),Response([record()])]),delay=0)


@pytest.mark.parametrize('amount',[0,None,-1,'invalid'])
def test_unknown_estimate(amount):
    assert normalize(record(amount=amount))['estimated_cents'] is None


def test_money_precision():
    assert normalize(record(amount=Decimal('74016.04')))['estimated_cents']==7401604


def test_sqlite_snapshot(tmp_path):
    path=tmp_path/'db.sqlite'
    save_snapshot([normalize(record())],{'total':1},path)
    rows,meta=load_snapshot(path)
    assert rows[0]['cnpj']=='001' and meta['total']==1
    save_snapshot([],{'total':0},path)
    assert load_snapshot(path)==([],{'total':0})


def test_qualification():
    now=datetime(2026,11,27,9,tzinfo=TZ)
    row=normalize(record())
    result=qualify(row,'informatica',now)
    assert result['eligible'] and result['score']==100
    assert not qualify(row,'pintura',now)['eligible']
    assert not qualify(normalize(record(status=4)),'informatica',now)['eligible']
    assert not qualify(row,'informatica',datetime(2026,12,5,tzinfo=TZ))['eligible']


def test_csv_safety():
    assert safe_cell('=SUM(1,2)')=="'=SUM(1,2)"
    assert safe_cell(123)==123


def test_progress_messages():
    messages = []
    session = Session([Response([record()]), Response([record('demo-2')])])
    collect('2026-11-18','2026-11-24',session=session,delay=0,progress=messages.append)
    assert messages[0] == 'Requesting page 1/? ...'
    assert 'Page 1/2 | 1/2 unique records | 50.0%' in messages[1]
    assert messages[2] == 'Requesting page 2/2 ...'
    assert 'Page 2/2 | 2/2 unique records | 100.0%' in messages[3]


def test_compact_currency():
    from src.exports import compact_brl
    assert compact_brl(78652194000) == '786.5M'
    assert compact_brl(100000000000) == '1.0B'
    assert compact_brl(12345) == '123.45'


def test_dual_export():
    import csv
    from io import BytesIO, StringIO
    import pandas as pd
    from openpyxl import load_workbook
    from src.exports import crm_csv, excel_xlsx
    row = qualify(normalize(record(amount=Decimal('74016.04'))),'informatica',datetime(2026,11,27,9,tzinfo=TZ))
    row['description'] = '=1+1\nDescription, with comma'
    row2 = {**row, 'pncp_id':'demo-2', 'estimated_brl':None}
    frame = pd.DataFrame([row,row2])
    csv_rows = list(csv.DictReader(StringIO(crm_csv(frame).decode('utf-8-sig'))))
    assert len(csv_rows) == 2 and csv_rows[0]['cnpj'] == '001'
    assert csv_rows[0]['description'] == "'=1+1 Description, with comma"
    ws = load_workbook(BytesIO(excel_xlsx(frame))).active
    assert ws.max_row == 3 and ws.max_column == 11
    assert ws['B2'].value == '001' and ws['B2'].data_type == 's'
    assert ws['F2'].value == '=1+1 Description, with comma' and ws['F2'].data_type == 's'
    assert ws['G2'].value == 74016.04 and ws['G3'].value is None
    assert ws.auto_filter.ref == 'A1:K3' and ws.freeze_panes == 'C2'
    assert load_workbook(BytesIO(excel_xlsx(frame.iloc[:0]))).active.max_row == 1
