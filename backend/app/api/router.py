from fastapi import APIRouter

from app.api.routes.auth import router as auth_router
from app.api.routes.health import router as health_router
from app.api.routes.subtasks import router as subtasks_router
from app.api.routes.tags import router as tags_router
from app.api.routes.task_tags import router as task_tags_router
from app.api.routes.tasks import router as tasks_router
from app.api.routes.ws import router as ws_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(tasks_router)
api_router.include_router(subtasks_router)
api_router.include_router(tags_router)
api_router.include_router(task_tags_router)
api_router.include_router(ws_router)
