from fastapi import APIRouter, HTTPException, Request
from app.schemas.blueprint import TaskState
from app.schemas.project import ProjectDetail
from app.services.lyric_editor import project_detail

router = APIRouter(tags=["tasks"])


@router.get("/tasks/{task_id}", response_model=TaskState)
def get_task(task_id: str, request: Request):
    try: task = request.app.state.store.get_task(task_id)
    except KeyError: raise HTTPException(404, "未找到任务")
    return {key: task.get(key) for key in TaskState.model_fields}


@router.get("/projects/{project_id}", response_model=ProjectDetail)
def get_project(project_id: str, request: Request):
    try: project = request.app.state.store.get_project(project_id)
    except KeyError: raise HTTPException(404, "未找到项目")
    return project_detail(project)
