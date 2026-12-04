from app.db.database import SessionLocal
from app.db.models import CaptureRun
from conftest import OP_HEADERS
from test_ai_reports import store


def catalog(client):
    response=client.get('/api/v1/dataset/subjects',headers=OP_HEADERS)
    assert response.status_code==200,response.text
    return {g['group_id']:g for g in response.json()['groups']}


def capture(client, first):
    with SessionLocal() as db:
        for second in range(7):store(db,first+second*1000)
        db.commit()
        run=db.query(CaptureRun).filter(CaptureRun.state=='OPEN').one().capture_id
    assert client.post(f'/api/v1/dataset/captures/{run}/close',headers=OP_HEADERS).status_code==200
    return f'/api/v1/dataset/captures/{run}/label'


def test_seed_uses_observed_codes_without_creating_measurements_and_requires_auth(client):
    assert client.get('/api/v1/dataset/subjects').status_code==401
    assert client.post('/api/v1/dataset/subject-groups',json={'name':'THCS A'}).status_code==401
    groups=catalog(client)
    assert groups['individual']['subject_ids']==['REAL_P01','REAL_P02','REAL_P03']
    assert groups['individual']['next_subject_id']=='REAL_P04'
    assert len(groups['THCS_HO_NGHINH']['subject_ids'])==12
    assert groups['THCS_HO_NGHINH']['next_subject_id']=='THCS_HO_NGHINH_013'
    with SessionLocal() as db:assert db.query(CaptureRun).count()==0


def test_school_is_durable_normalized_and_can_reuse_an_existing_school(client):
    url='/api/v1/dataset/subject-groups'
    response=client.post(url,headers=OP_HEADERS,json={'name':'Trường THCS Võ Thị Sáu'})
    assert response.status_code==200,response.text
    school=response.json()
    assert school['group_id']=='THCS_VO_THI_SAU'
    assert school['next_subject_id']=='THCS_VO_THI_SAU_001'
    assert catalog(client)[school['group_id']]['name']=='Trường THCS Võ Thị Sáu'
    assert client.post(url,headers=OP_HEADERS,json={'name':'THCS Võ Thị Sáu'}).json()['group_id']==school['group_id']
    assert client.post(url,headers=OP_HEADERS,json={'name':'   '}).status_code==422


def test_next_person_is_registered_only_with_successful_label_and_retry_is_idempotent(client):
    url=capture(client,60123)
    body={'subject_id':'REAL_P04','subject_group_id':'individual','create_subject':True,'label':0,'context':'rest'}
    bad=body|{'intervals':[{'start_ms':0,'end_ms':1,'label':0,'context':'rest'}]}
    assert client.post(url,headers=OP_HEADERS,json=bad).status_code==422
    assert catalog(client)['individual']['next_subject_id']=='REAL_P04'
    first=client.post(url,headers=OP_HEADERS,json=body)
    assert first.status_code==200,first.text
    assert client.post(url,headers=OP_HEADERS,json=body).json()==first.json()
    group=catalog(client)['individual']
    assert group['next_subject_id']=='REAL_P05'
    assert group['subject_ids'].count('REAL_P04')==1


def test_two_operators_cannot_assign_the_same_new_code_to_different_people(client):
    first=capture(client,60123)
    second=capture(client,70123)
    body={'subject_id':'REAL_P04','subject_group_id':'individual','create_subject':True,'label':0,'context':'rest'}
    assert client.post(first,headers=OP_HEADERS,json=body).status_code==200
    response=client.post(second,headers=OP_HEADERS,json=body)
    assert response.status_code==409
    assert response.json()['detail']=='SUBJECT_CODE_CHANGED_REFRESH'
    body['subject_id']='REAL_P05'
    assert client.post(second,headers=OP_HEADERS,json=body).status_code==200
    assert catalog(client)['individual']['next_subject_id']=='REAL_P06'


def test_remeasuring_an_existing_person_does_not_allocate_another_id(client):
    url=capture(client,60123)
    body={'subject_id':'THCS_HO_NGHINH_002','subject_group_id':'THCS_HO_NGHINH','create_subject':False,'label':1,'context':'stress_mild'}
    assert client.post(url,headers=OP_HEADERS,json=body).status_code==200
    assert catalog(client)['THCS_HO_NGHINH']['next_subject_id']=='THCS_HO_NGHINH_013'
