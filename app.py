import pandas as pd
import streamlit as st
from src.procurement import DB, load_snapshot, qualify, TZ
from src.exports import compact_brl, crm_csv, excel_xlsx
from datetime import datetime

st.set_page_config(page_title='Public Procurement Intelligence', layout='wide')
st.title('Public Procurement Intelligence')
st.caption('PNCP | Public procurement analytics and B2G opportunity discovery')
if not DB.exists():
    st.info('Run python -m src.collect first to collect the live PNCP snapshot.')
    st.stop()
rows, meta = load_snapshot()
st.caption(f"Source: PNCP | {meta['state']} | Published {meta['start']} to {meta['end']} | Collected {meta['collected_at']}")
st.warning('Snapshot, not a live availability check. Verify the official tender, amendments, eligibility and deadlines before acting. Zero or missing estimates are treated as unknown.')
keywords = st.sidebar.text_input('Commercial keywords (comma separated)', value='software, equipamentos, tecnologia, informática, backup')
now = datetime.now(TZ)
qualified = [qualify(row, keywords, now) for row in rows]
if not qualified:
    st.info('No records for this query.')
    st.stop()
df = pd.DataFrame(qualified)
cities = sorted(df.city.unique())
selected = st.sidebar.multiselect('Municipality',cities,default=[])
if selected:
    df = df[df.city.isin(selected)]
status = st.sidebar.multiselect('Opportunity stage',sorted(df.stage.unique()),default=[])
if status:
    df = df[df.stage.isin(status)]
if st.sidebar.checkbox('Only commercial candidates',value=False):
    df = df[df.eligible]
min_value = st.sidebar.number_input('Minimum known estimate (BRL)',min_value=0,value=0,step=10000)
if min_value:
    df = df[df.estimated_brl.ge(min_value)]
open_df = df[df.eligible]
cols = st.columns(4)
cols[0].metric('Published records',len(df))
cols[1].metric('Open candidates',len(open_df))
total_cents = sum(int(value) for value in df.estimated_cents.dropna())
cols[2].metric('Known estimated value (BRL)', compact_brl(total_cents), help=f'Exact known estimate: BRL {total_cents / 100:,.2f}')
cols[3].metric('Government accounts',df.cnpj.replace('',pd.NA).nunique())
st.caption(f"{df.estimated_brl.isna().sum()} unknown estimates excluded from monetary total. Score: keyword match (50), value (up to 30), time to deadline (up to 20); not a win probability.")
a,b = st.columns(2)
with a:
    st.subheader('Records by stage')
    st.bar_chart(df.stage.value_counts())
with b:
    st.subheader('Top agencies by record count')
    st.bar_chart(df.agency.value_counts().head(10))
st.subheader('Opportunity pipeline')
view = df.sort_values(['score','estimated_brl'],ascending=False,na_position='last')
fields = ['pncp_id','agency','city','description','estimated_brl','status','deadline','stage','keyword_match','score','source_url']
st.dataframe(view[fields],hide_index=True,column_config={'source_url':st.column_config.LinkColumn('Official source')})
export = open_df.sort_values('score',ascending=False)
st.caption('CRM CSV uses comma separators. Excel export preserves text identifiers and numeric amounts.')
a, b = st.columns(2)
with a:
    st.download_button('Export qualified candidates (CRM CSV)', crm_csv(export), 'qualified_opportunities.csv', 'text/csv')
with b:
    st.download_button('Export qualified candidates (Excel)', excel_xlsx(export), 'qualified_opportunities.xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
