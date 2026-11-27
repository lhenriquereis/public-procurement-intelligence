"""CRM and Excel exports for filtered, qualified opportunities."""
from decimal import Decimal
from io import BytesIO
import re

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

from src.procurement import safe_cell

CRM_FIELDS = ['pncp_id', 'cnpj', 'agency', 'city', 'state', 'description',
              'estimated_brl', 'deadline', 'keyword_match', 'score', 'source_url']


def compact_brl(cents):
    amount = Decimal(int(cents)) / 100
    for scale, suffix in ((10**12, 'T'), (10**9, 'B'), (10**6, 'M'), (1000, 'K')):
        if abs(amount) >= scale:
            return f'{amount / scale:,.1f}{suffix}'
    return f'{amount:,.2f}'


def export_frame(frame):
    result = frame[CRM_FIELDS].copy()
    for col in result.columns:
        result[col] = result[col].map(lambda value: re.sub(r'\s+', ' ', value).strip() if isinstance(value, str) else value)
    return result


def crm_csv(frame):
    result = export_frame(frame)
    for col in result.columns:
        result[col] = result[col].map(safe_cell)
    return result.to_csv(index=False, lineterminator='\r\n').encode('utf-8-sig')


def excel_xlsx(frame):
    import pandas as pd
    wb = Workbook()
    ws = wb.active
    ws.title = 'Qualified opportunities'
    ws.append(CRM_FIELDS)
    for cell in ws[1]:
        cell.fill = PatternFill('solid', fgColor='17365D')
        cell.font = Font(bold=True, color='FFFFFF')
        cell.alignment = Alignment(vertical='center')
    for row_number, row in enumerate(export_frame(frame).itertuples(index=False, name=None), 2):
        # Explicit cell typing preserves identifiers and prevents formula execution.
        for index, value in enumerate(row, 1):
            cell = ws.cell(row_number, index)
            if pd.isna(value):
                continue
            if isinstance(value, str):
                cell.value = ILLEGAL_CHARACTERS_RE.sub('', value)[:32767]
                cell.data_type = 's'
            else:
                cell.value = value
            if index in (1, 2):
                cell.number_format = '@'
            if index == 7:
                cell.number_format = '#,##0.00'
            if index == 6:
                cell.alignment = Alignment(wrap_text=True, vertical='top')
        ws.row_dimensions[row_number].height = 42
    for index, width in enumerate((31, 18, 38, 22, 9, 65, 20, 24, 27, 10, 45), 1):
        ws.column_dimensions[get_column_letter(index)].width = width
    ws.freeze_panes = 'C2'
    ws.auto_filter.ref = ws.dimensions
    ws.row_dimensions[1].height = 24
    out = BytesIO()
    wb.save(out)
    return out.getvalue()
