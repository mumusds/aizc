from fastapi.testclient import TestClient
import pytest
from validation.probe_api import make_app
from validation.test_contracts import api_validator

@pytest.fixture
def client():
    with TestClient(make_app()) as c:yield c

def headers(key='test-key',token='capture-test'):
    return {'Authorization':f'Bearer {token}','Idempotency-Key':key}

def test_probe_ack_is_valid_contract(client):
    response=client.post('/api/v1/ingestions',json={'input_text':'测试收藏'},headers=headers())
    assert response.status_code==202
    api_validator('IngestionReceipt').validate(response.json())

def test_probe_repeat_and_conflict(client):
    a=client.post('/api/v1/ingestions',json={'input_text':'x'},headers=headers())
    b=client.post('/api/v1/ingestions',json={'input_text':'x'},headers=headers())
    c=client.post('/api/v1/ingestions',json={'input_text':'changed'},headers=headers())
    assert a.json()==b.json() and c.status_code==409

@pytest.mark.parametrize('payload',[{'input_text':''},{'input_text':23},{'input_text':'x','stars':123}])
def test_probe_invalid_input(client,payload):
    assert client.post('/api/v1/ingestions',json=payload,headers=headers()).status_code==422

def test_probe_no_auth(client):
    assert client.post('/api/v1/ingestions',json={'input_text':'x'},headers={'Idempotency-Key':'x'}).status_code==401

def test_probe_insufficient_scope(client):
    assert client.post('/api/v1/ingestions',json={'input_text':'x'},headers=headers(token='read-test')).status_code==403

def test_probe_missing_idempotency_header(client):
    assert client.post('/api/v1/ingestions',json={'input_text':'x'},headers={'Authorization':'Bearer capture-test'}).status_code==422

def test_probe_search_does_not_require_llm(client):
    result=client.post('/api/v1/search',json={'query':'记忆'},headers={'Authorization':'Bearer read-test'})
    assert result.status_code==200 and result.json()['answer'] is None
    assert result.json()['degraded_reasons']==['PROBE_HAS_NO_DATABASE_OR_PROVIDER']

@pytest.mark.parametrize('limit',[0,101,'10',1.5,True])
def test_probe_search_limit(client,limit):
    assert client.post('/api/v1/search',json={'query':'x','limit':limit},headers={'Authorization':'Bearer read-test'}).status_code==422
