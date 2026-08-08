import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI

from app.core.config import settings
from app.api.upload import router as upload_router
from app.api.runs import router as runs_router
from app.api.deliverable import router as deliverable_router
from app.api.review import router as review_router
from app.services.watcher import start_watcher
from app.services.run_trigger import trigger_run_for_new_file
from watchdog.observers.api import BaseObserver

from fastapi.middleware.cors import CORSMiddleware

_observer: BaseObserver | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _observer
    loop = asyncio.get_event_loop()
    _observer = start_watcher(loop, trigger_run_for_new_file)
    yield
    if _observer:
        _observer.stop()
        _observer.join()


app = FastAPI(title="Vendor Contract Register Agent", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(upload_router, prefix="/api")
app.include_router(runs_router, prefix="/api")
app.include_router(deliverable_router, prefix="/api")
app.include_router(review_router, prefix="/api")


@app.get("/health")
async def health():
    return {"status": "ok", "env": settings.env}
