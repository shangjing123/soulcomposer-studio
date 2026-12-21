from typing import Literal
from fastapi import APIRouter, HTTPException, Request, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi import Response
from pydantic import Field, StrictBool, BaseModel, ConfigDict
from uuid import uuid4
from starlette.concurrency import run_in_threadpool
from app.schemas.blueprint import Model
from app.services.local_finish import MAX_FRAMES
from app.services.vocal_lyrics import DraftInput, Lyrics
from app.services.vocal_studio import VocalRequest
from app.services.reference_research import ResearchQuery, Credits, Ideas

router=APIRouter(prefix='/api/v1/inspiration')

class StudyResponse(ResearchQuery):
    id: str
    credits: Credits
    ideas: Ideas
    sources: list[str]
    created: int
    production_prompt: str
    character_count: int


def research_user(request):
    state=request.app.state
    state.arranger.authorize(request)
    return state.finish.archive.session(request)["id"] if state.finish.archive else 0


def research_result(future):
    if not future.done():
        return JSONResponse({"pending":True}, status_code=202, headers={"Retry-After":"2"})
    return future.result().public_study()


@router.post('/vocal-research',response_model=StudyResponse)
def research(body:ResearchQuery,request:Request,receipt:str|None=Query(None,pattern="^[a-f0-9]{32}$")):
    uid=research_user(request)
    library=request.app.state.research
    if receipt is None:
        # Already-open tabs still expect the full response on their first request.
        return library.lookup(body).public_study()
    return research_result(library.task(uid,receipt,body))


@router.get('/vocal-research',response_model=StudyResponse)
def research_status(request:Request,receipt:str=Query(pattern="^[a-f0-9]{32}$")):
    uid=research_user(request)
    return research_result(request.app.state.research.task(uid,receipt))


def _profile(state, body):
    return state.research.resolve(body.reference.expression_artist or body.reference.timbre_artist,body.focus,body.research_id)


def lyric_result(job):
    if not job.future.done():
        return JSONResponse({"pending": True, "stage": job.stage}, status_code=202,
                            headers={"Retry-After": "2"})
    result = job.future.result()
    if job.checkpoint.get("from_draft"):
        return JSONResponse(result, headers={"X-Lyric-Version":"draft"})
    return result


@router.post('/vocal-lyrics',response_model=Lyrics)
def lyrics(body:DraftInput, request:Request, receipt:str|None=Query(None,pattern="^[a-f0-9]{32}$")):
    uid = research_user(request)
    state = request.app.state
    job = state.lyrics.task(uid, receipt or uuid4().hex, body, _profile(state, body))
    if receipt is None:
        return job.future.result()
    return lyric_result(job)


@router.get('/vocal-lyrics',response_model=Lyrics)
def lyric_status(request:Request, receipt:str=Query(pattern="^[a-f0-9]{32}$")):
    uid = research_user(request)
    return lyric_result(request.app.state.lyrics.task(uid, receipt))


@router.post('/vocal-song')
def sing(body:VocalRequest,request:Request,receipt:str|None=Query(None,pattern='^[a-f0-9]{64}$'),
         project:str|None=Query(None,pattern='^[a-f0-9]{32}$'),
         generation:str|None=Query(None,pattern='^[a-f0-9]{32}$')):
    state=request.app.state
    state.arranger.authorize(request)
    archive=state.finish.archive
    if archive:
        uid=archive.session(request)['id']
        job=archive.record(uid,project or uuid4().hex,generation or uuid4().hex,body,
            lambda:state.songs.start(body,state.settings,receipt,_profile(state,body),uid=uid))
    else:
        job=state.songs.start(body,state.settings,receipt,_profile(state,body))
    return state.songs.with_request(job)


@router.get('/vocal-song')
def listen(request:Request,id:str=Query(pattern='^[a-f0-9]{64}$'),audio:Literal['preview','full','bed']|None=None):
    state=request.app.state
    local=state.finish.authorize(request)
    job=state.songs.get(id)
    state.finish.guard(request,job['id'])
    if audio is None:
        return job if local and not state.finish.archive else state.songs.with_request(job)
    if job['phase']!='ready':
        raise HTTPException(409,'这版还在准备。')
    return FileResponse(state.songs.root/job['id']/(audio+'.m4a'),media_type='audio/mp4')


class Pick(Model):
    clip:str=Field(pattern='^[a-f0-9]{64}$')
    tuned:StrictBool


class Selection(Model):
    song:str=Field(pattern='^[a-f0-9]{64}$')
    picks:list[Pick]=Field(min_length=1,max_length=128)


def local_service(request):
    service=request.app.state.finish
    service.authorize(request)
    return service


@router.get('/vocal-library')
def library(request:Request):
    service=local_service(request)
    return service.archive.library(request.state.uid) if service.archive else service.library()


@router.post('/vocal-line')
async def prepare_line(request:Request,song:str=Query(pattern='^[a-f0-9]{64}$'),index:int=Query(ge=0),start:int=Query(ge=0)):
    service=local_service(request)
    service.guard(request,song)
    body=bytearray()
    async for block in request.stream():
        if len(body)+len(block)>4*MAX_FRAMES:
            raise HTTPException(413,'录音过长。')
        body.extend(block)
    return await run_in_threadpool(service.add,song,index,start,bytes(body))


@router.get('/vocal-line')
def preview_line(request:Request,clip:str=Query(pattern='^[a-f0-9]{64}$'),tuned:bool=False):
    service=local_service(request)
    with service._clip(clip) as data:
        service.guard(request,str(data['song']))
    return Response(service.listen(clip,tuned),media_type='audio/wav')


@router.post('/vocal-master')
def master(request:Request,body:Selection):
    service=local_service(request)
    service.guard(request,body.song)
    return FileResponse(service.render(body.song,body.picks),media_type='audio/wav',filename='master.wav')


class Entry(BaseModel):
    model_config=ConfigDict(extra="forbid")
    action:Literal['register','login','logout']
    username:str=Field(default='',max_length=64)
    password:str=Field(default='',max_length=128)


class Manuscript(Model):
    generation:str=Field(pattern='^[a-f0-9]{32}$')
    title:str=Field(min_length=1,max_length=50)
    words:str=Field(max_length=3400)
    idea:str=Field(default='',max_length=1500)
    artist:str=Field(default='',max_length=60)
    work:str=Field(default='',max_length=80)
    genre:str=Field(default='',max_length=100)


def account_store(request):
    archive=request.app.state.finish.archive
    if not archive:raise HTTPException(404,'账号服务未开启。')
    if request.method=='POST' and request.headers.get('X-Soul-Client')!='studio':
        raise HTTPException(403,'请从工作台操作。')
    return archive


@router.get('/vocal-account')
def account(request:Request):
    archive=account_store(request)
    user=archive.session(request,required=False)
    return dict(user=user['name'] if user else None,uid=user['id'] if user else None,
                claim=archive.claim_available(request))


@router.post('/vocal-account')
def login(entry:Entry,request:Request,response:Response):
    return account_store(request).login(request,response,entry)


@router.post('/vocal-draft')
def save(draft:Manuscript,request:Request):
    archive=account_store(request)
    return archive.save(archive.session(request)['id'],draft)
