from datetime import date
import pytest
from app import timing_sources as s
from app import providers as p
D=date(2026,11,29)
def test_quarter_and_identity_and_units():
    spec=('TEST','ITEM','Q')
    r={'STAT_CODE':'TEST','ITEM_CODE1':'ITEM','STAT_NAME':'국내총생산(명목, 원계열)','ITEM_NAME1':'국내총생산','UNIT_NAME':'십억원','TIME':'2026Q3','DATA_VALUE':'600000'}
    assert s.normalize_rows('gdp',spec,[r],D,date(2025,1,1))[0]['date']=='2026-07-01'
    for change in ({'UNIT_NAME':'억원'},{'STAT_NAME':'실질 GDP 원계열'},{'ITEM_CODE2':'OTHER'},{'TIME':'2026Q4'}):
        with pytest.raises(p.DataError):s.normalize_rows('gdp',spec,[dict(r,**change)],D,date(2025,1,1))
def test_metadata_discovery_no_ambiguity(monkeypatch):
    tables=[{'STAT_CODE':'NEW','STAT_NAME':'M2 평잔 원계열','SRCH_YN':'Y'},{'STAT_CODE':'OLD','STAT_NAME':'M2 평잔 원계열 구지표'}]
    rows=[{'CYCLE':'M','ITEM_NAME':'M2','UNIT_NAME':'십억원','ITEM_CODE':'MONEY','END_TIME':'202609'}]
    def fake(client,key,service,tail=''):assert tail=='NEW';return rows
    monkeypatch.setattr(s,'pages',fake)
    assert s.find_spec(None,'mock',D,'m2',tables)==('NEW','MONEY','M')
    rows.append(dict(rows[0],ITEM_CODE='AMBIGUOUS'))
    with pytest.raises(p.DataError):s.find_spec(None,'mock',D,'m2',tables)
def test_no_key_no_external_ecos_requests(monkeypatch):
    from app import kr_market as km,exports_press
    stored=[]
    monkeypatch.setattr(km,'store',lambda key,rows=None,error=None,merge=True:stored.append((key,rows,error)))
    monkeypatch.setattr(s,'pages',lambda *a,**k:pytest.fail('ECOS called without key'))
    seen=[]
    monkeypatch.setattr(exports_press,'collect_exports',lambda *a,**kw:seen.append(kw))
    s.collect_aux(None,{},D,full=False)
    assert len(stored)==4 and all(x[2] for x in stored)
    assert seen==[{'full':False}]
