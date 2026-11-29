from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from .flow import replay, run_search, sample_case, sample_run
from .settings import TITLE, ROLE, FORM, SCENARIO, case_records, source_records
from .succession_ruling.book import RulingBook
from .succession_ruling.labels import LabelBook
from .succession_ruling.service import DEFAULT_CANDIDATE, default_labels_path, default_rulings_path, run_succession
from .valuation_request.contracts import RequestError
from .valuation_request.service import FIELD_RULES, describe_request, parse
from .weighted_estimate.service import DEFAULT_RANKER, RANKER_PROFILES


class SearchBody(BaseModel):
    model_config=ConfigDict(extra='forbid')
    text: str=Field(default='',max_length=640)
    as_of: str=Field(description='带时区的业务查询时点')
    comparable_profile: dict[str,Any]=Field(alias="criteria")
    top_k: int=Field(default=8,ge=1,le=30,strict=True)


class SuccessionBody(BaseModel):
    model_config=ConfigDict(extra='forbid')
    evaluation_id: str|None=None
    cutoff: int=Field(default=5,ge=1,le=30)
    budget: int=Field(default=4,ge=0,le=600)
    incumbent: str=DEFAULT_RANKER
    candidate: str=DEFAULT_CANDIDATE
    cases: list[str]|None=None
    labels: dict[str,dict[str,int]]=Field(default_factory=dict)
    inherit: bool=True


app=FastAPI(title=TITLE,description=f'{ROLE}依据{FORM}开展检索和候选复核。{SCENARIO}。',version='1.0.0',redoc_url=None)
Stage=Literal['request','snapshot','recall','eligibility','ranking','audit']

RULINGS=RulingBook(default_rulings_path())
LABELS=LabelBook.load(default_labels_path())


def active_ranker():
    return RULINGS.active_ranker(DEFAULT_RANKER)


@app.exception_handler(RequestError)
async def invalid_query(request:Request,error:RequestError):
    return JSONResponse(status_code=422,content={'code':'REQUEST_INVALID','fields':error.errors})


@app.get('/healthz')
def ready():
    return {'status':'ok','service':TITLE,'records_loaded':len(source_records())}


@app.get('/api/v1/schema')
def query_schema():
    return {'title':TITLE,'form':FORM,'fields':[{'name':name,'type':kind,'label':label} for name,(kind,label) in FIELD_RULES.items()]}


@app.get('/api/v1/cases')
def cases():
    return [{'key':row['key'],'label':row['label'],'request':row['request']} for row in case_records()]


@app.get('/api/v1/cases/{key}/result')
def case_result(key:str,stage:Stage='audit'):
    try:
        return sample_run(key,active_ranker()).stage(stage)
    except KeyError as error:
        raise HTTPException(404,detail='查询样例不存在') from error


@app.post('/api/v1/valuation_request')
def understand(body:SearchBody):
    return describe_request(parse(body.model_dump(by_alias=True)))


@app.post('/api/v1/hammer_register')
def catalog_preview(body:SearchBody):
    from .hammer_register.service import snapshot,snapshot_receipt
    request=parse(body.model_dump(by_alias=True))
    return snapshot_receipt(snapshot(source_records(),request.as_of))


@app.post('/api/v1/terroir_similarity')
def candidates(body:SearchBody):
    return run_search(body.model_dump(by_alias=True),source_records(),active_ranker()).stage('recall')


@app.post('/api/v1/comparable_gate')
def eligibility(body:SearchBody):
    return run_search(body.model_dump(by_alias=True),source_records(),active_ranker()).stage('eligibility')


@app.post('/api/v1/weighted_estimate')
def ranking(body:SearchBody):
    return run_search(body.model_dump(by_alias=True),source_records(),active_ranker()).stage('ranking')


@app.post('/api/v1/valuation_review')
@app.post('/api/v1/search')
def search(body:SearchBody):
    return run_search(body.model_dump(by_alias=True),source_records(),active_ranker()).receipt()


@app.get('/api/v1/evaluate')
def evaluate(cutoff:int=Query(5,ge=1,le=30)):
    return replay(case_records(),source_records(),cutoff)


@app.post('/api/v1/succession')
def succession(body:SuccessionBody):
    if body.incumbent not in RANKER_PROFILES or body.candidate not in RANKER_PROFILES:
        raise HTTPException(422,detail='未知排序版本')
    pool={row['key']:row for row in case_records()}
    if body.cases is None:
        chosen=list(pool.values())
    else:
        missing=[key for key in body.cases if key not in pool]
        if missing:
            raise HTTPException(404,detail=f'查询样例不存在 {missing}')
        chosen=[pool[key] for key in body.cases]
    try:
        receipt=run_succession(source_records(),chosen,LABELS,RULINGS,cutoff=body.cutoff,budget=body.budget,
                               incumbent=body.incumbent,candidate=body.candidate,new_labels=body.labels,
                               inherit=body.inherit,evaluation_id=body.evaluation_id)
    except ValueError as error:
        raise HTTPException(422,detail=str(error)) from error
    LABELS.dump()
    return receipt


@app.get('/api/v1/succession/rulings')
def succession_rulings():
    return {'rulings':RULINGS.as_receipt(),'active_ranker':active_ranker()}
