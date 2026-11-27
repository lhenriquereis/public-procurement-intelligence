"""PNCP ingestion, local storage and transparent commercial qualification."""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from zoneinfo import ZoneInfo
import json
import re
import sqlite3
import unicodedata
import time
import requests

URL = 'https://pncp.gov.br/api/consulta/v1/contratacoes/publicacao'
DB = Path(__file__).resolve().parents[1] / 'data' / 'procurement.db'
TZ = ZoneInfo('America/Sao_Paulo')
FIELDS = ('pncp_id','agency','cnpj','city','state','description','modality','status_id','status','publication','opening','deadline','estimated_cents','source_url')


def clean(value):
    return str(value).strip() if value is not None else ''


def normalize(record):
    agency = record.get('orgaoEntidade') or {}
    unit = record.get('unidadeOrgao') or {}
    key = clean(record.get('numeroControlePNCP'))
    if not key:
        raise ValueError('Missing PNCP identifier')
    raw = record.get('valorTotalEstimado')
    cents = None
    try:
        amount = Decimal(str(raw))
        if amount.is_finite() and amount > 0:
            cents = int((amount * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError, OverflowError):
        pass
    return dict(zip(FIELDS, (key, clean(agency.get('razaoSocial')), clean(agency.get('cnpj')),
        clean(unit.get('municipioNome')), clean(unit.get('ufSigla')), clean(record.get('objetoCompra')),
        clean(record.get('modalidadeNome')), record.get('situacaoCompraId'), clean(record.get('situacaoCompraNome')),
        clean(record.get('dataPublicacaoPncp')), clean(record.get('dataAberturaProposta')),
        clean(record.get('dataEncerramentoProposta')), cents, clean(record.get('linkSistemaOrigem')))))


def collect(start, end, state='RJ', max_pages=40, session=None, delay=0.2, progress=None):
    """Collect one bounded query. Fail rather than silently publish partial pages."""
    if date.fromisoformat(start) > date.fromisoformat(end):
        raise ValueError('Start date must not exceed end date')
    if not re.fullmatch(r'[A-Z]{2}', state) or not 1 <= max_pages <= 200:
        raise ValueError('Invalid state or page limit')
    params = dict(dataInicial=start.replace('-',''), dataFinal=end.replace('-',''),
                  codigoModalidadeContratacao=6, uf=state, tamanhoPagina=10)
    def report(message):
        if progress is not None:
            progress(message)

    own = session is None
    session = session or requests.Session()
    rows = {}
    total = pages = None
    try:
        page = 1
        while True:
            report(f'Requesting page {page}/{pages if pages is not None else "?"} ...')
            started = time.monotonic()
            try:
                response = session.get(URL, params={**params, 'pagina':page}, timeout=(10,60), headers={'Accept':'application/json'})
            except requests.RequestException as exc:
                report(f'Page {page}: request failed ({type(exc).__name__}). Previous snapshot unchanged.')
                raise
            response.raise_for_status()
            if response.status_code == 204:
                if page != 1:
                    raise ValueError('Unexpected empty page')
                total = pages = 0
                report("No records returned (HTTP 204).")
                break
            payload = json.loads(response.content.decode('utf-8-sig'), parse_float=Decimal)
            records = payload['data']
            if not isinstance(records, list):
                raise ValueError('Unexpected API data format')
            if page == 1:
                total, pages = int(payload['totalRegistros']), int(payload['totalPaginas'])
                if pages > max_pages:
                    raise ValueError(f'Query has {pages} pages; narrow dates or increase --max-pages (limit {max_pages}).')
            elif (total,pages) != (int(payload['totalRegistros']),int(payload['totalPaginas'])):
                raise ValueError('API totals changed during pagination. Run the query again.')
            if records and pages == 0:
                raise ValueError('Inconsistent page count')
            for record in records:
                row = normalize(record)
                rows[row['pncp_id']] = row
            percent = page / pages * 100 if pages else 100
            elapsed = time.monotonic() - started
            report(f'Page {page}/{pages} | {len(rows)}/{total} unique records | {percent:.1f}% of pages | {elapsed:.1f}s')
            if page >= pages:
                break
            page += 1
            if delay:
                time.sleep(delay)
        if len(rows) != total:
            raise ValueError(f'Expected {total} unique records, received {len(rows)}. Retry the query.')
        meta = dict(start=start,end=end,state=state,modality=6,total=total,pages=pages,
                    collected_at=datetime.now(TZ).isoformat(timespec='seconds'))
        return list(rows.values()), meta
    finally:
        if own:
            session.close()


def save_snapshot(rows, meta, path=DB):
    """Replace the last successful query atomically; no historical market claims."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.execute('CREATE TABLE IF NOT EXISTS opportunities (pncp_id TEXT PRIMARY KEY, agency TEXT, cnpj TEXT, city TEXT, state TEXT, description TEXT, modality TEXT, status_id INTEGER, status TEXT, publication TEXT, opening TEXT, deadline TEXT, estimated_cents INTEGER, source_url TEXT)')
        conn.execute('CREATE TABLE IF NOT EXISTS metadata (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)')
        conn.execute('DELETE FROM opportunities')
        conn.executemany(f'INSERT INTO opportunities ({",".join(FIELDS)}) VALUES ({",".join("?" for _ in FIELDS)})', [tuple(row[k] for k in FIELDS) for row in rows])
        conn.execute('INSERT OR REPLACE INTO metadata VALUES (1, ?)', (json.dumps(meta, ensure_ascii=False),))


def load_snapshot(path=DB):
    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row
        meta = json.loads(conn.execute('SELECT payload FROM metadata WHERE id=1').fetchone()[0])
        rows = [dict(r) for r in conn.execute('SELECT * FROM opportunities ORDER BY pncp_id')]
    return rows, meta


def fold(value):
    return ''.join(c for c in unicodedata.normalize('NFKD', clean(value).lower()) if not unicodedata.combining(c))


def timestamp(value):
    try:
        dt = datetime.fromisoformat(value)
        return dt.replace(tzinfo=TZ) if dt.tzinfo is None else dt.astimezone(TZ)
    except (TypeError, ValueError):
        return None


def qualify(row, keywords='', now=None):
    now = now or datetime.now(TZ)
    opening, deadline = timestamp(row['opening']), timestamp(row['deadline'])
    if row['status_id'] != 1:
        stage = 'Other status / verify'
    elif not opening or not deadline or deadline <= opening:
        stage = 'Missing or invalid dates'
    elif deadline <= now:
        stage = 'Deadline passed'
    elif opening > now:
        stage = 'Not yet open'
    else:
        stage = 'Open candidate'
    terms = [fold(x) for x in keywords.split(',') if x.strip()]
    description = fold(row['description'])
    matches = [term for term in terms if term in description]
    eligible = stage == 'Open candidate' and (not terms or bool(matches))
    # Score is a prioritization heuristic, not probability of winning.
    cents = row['estimated_cents'] or 0
    value_points = 30 if cents >= 100_000_00 else 20 if cents >= 10_000_00 else 10 if cents > 0 else 0
    remaining = (deadline - now).total_seconds()/86400 if deadline else 0
    time_points = 20 if remaining >= 5 else 10 if remaining >= 2 else 5 if remaining > 0 else 0
    score = (50 if matches else 0) + value_points + time_points if eligible else 0
    return {**row,'stage':stage,'keyword_match':', '.join(matches),'eligible':eligible,'score':score,
            'estimated_brl':None if row['estimated_cents'] is None else row['estimated_cents']/100}


def safe_cell(value):
    # Prevent spreadsheet formula execution from externally sourced text.
    if isinstance(value,str) and value.lstrip().startswith(('=','+','-','@')):
        return "'" + value
    return value
