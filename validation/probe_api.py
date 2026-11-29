"""真实FastAPI/Pydantic/TestClient接口探针，仅验证小型内存实现的HTTP契约。
不包含认证系统、持久队列、数据库、外部模型，不能当作正式后端。
"""
from typing import Literal
from uuid import UUID,uuid4
from fastapi import FastAPI,Header,HTTPException
from pydantic import BaseModel,ConfigDict,Field,model_validator
from validation.reference import IdempotencyStore

class Capture(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    input_text: str=Field(min_length=1,max_length=2*1024*1024)
    source_kind: Literal['manual','api']='api'

class Search(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    query: str=Field(min_length=1,max_length=2000)
    limit: int=Field(default=10,ge=1,le=100)

def make_app():
    app=FastAPI(title='TechVault OFFLINE CONTRACT PROBE — not production')
    store=IdempotencyStore();receipts={}
    tokens={'capture-test':{'ingest:write'},'read-test':{'search:read'}}
    def require(auth,scope):
        token=(auth or '').removeprefix('Bearer ')
        if token not in tokens: raise HTTPException(401,'UNAUTHENTICATED')
        if scope not in tokens[token]: raise HTTPException(403,'FORBIDDEN')
    @app.post('/api/v1/ingestions',status_code=202)
    def ingest(body:Capture,idempotency_key:str=Header(min_length=1,max_length=128),authorization:str|None=Header(default=None)):
        require(authorization,'ingest:write')
        try: rid,_=store.accept('probe-workspace',idempotency_key,body.model_dump())
        except ValueError: raise HTTPException(409,'IDEMPOTENCY_CONFLICT')
        if rid not in receipts:
            i,j=str(uuid4()),str(uuid4())
            receipts[rid]={'ingestion_id':i,'job_id':j,'status':'accepted','status_url':f'/api/v1/ingestions/{i}'}
        return receipts[rid]
    @app.post('/api/v1/search')
    def search(body:Search,authorization:str|None=Header(default=None)):
        require(authorization,'search:read')
        # 不声称进行了真实全文/向量搜索，只验证没有provider时HTTP路径可独立运行。
        return {'results':[],'answer':None,'degraded_reasons':['PROBE_HAS_NO_DATABASE_OR_PROVIDER']}
    return app
