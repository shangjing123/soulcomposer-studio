from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from app.services.songwriting import listen_plan
from app.services.phone_arrangement import ArrangeRequest,Change

router = APIRouter()


def owner(request):
    archive = request.app.state.finish.archive
    return archive.session(request)['id'] if archive else None


@router.post('/api/v1/inspiration/arrangement')
def start(body: ArrangeRequest,request: Request):
    service = request.app.state.arranger
    service.authorize(request)
    uid = owner(request)
    plan = listen_plan(body,request.app.state.settings)
    return service.start(plan,body,uid=uid)


@router.post('/api/v1/inspiration/arrangement/change')
def revise(body: Change,request: Request):
    service = request.app.state.arranger
    service.authorize(request)
    return service.revise(body,uid=owner(request))


@router.get('/api/v1/inspiration/arrangement')
def result(request: Request,id: str,audio: bool=False,full: bool=False):
    service = request.app.state.arranger
    service.authorize(request)
    job = service.get(id,uid=owner(request))
    if not audio:
        return job
    if job['phase']!='ready':
        raise HTTPException(409,'编曲尚未完成。')
    return FileResponse(service.root/job['id']/('full.m4a' if full else 'chorus.m4a'),media_type='audio/mp4')
