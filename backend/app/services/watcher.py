import asyncio
import logging
from pathlib import Path
from watchdog.observers import Observer
from watchdog.observers.api import BaseObserver
from watchdog.events import FileSystemEventHandler

from app.core.config import settings

logger = logging.getLogger("watcher")

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}


class InboxHandler(FileSystemEventHandler):
    def __init__(self, loop: asyncio.AbstractEventLoop, on_new_file):
        self.loop = loop
        self.on_new_file = on_new_file

    def on_created(self, event):
        if event.is_directory:
            return
        path = Path(event.src_path)
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            return
        asyncio.run_coroutine_threadsafe(self.on_new_file(str(path)), self.loop)


def start_watcher(loop: asyncio.AbstractEventLoop, on_new_file) -> BaseObserver:
    watch_dir = Path(settings.watched_inbox_dir)
    watch_dir.mkdir(parents=True, exist_ok=True)
    handler = InboxHandler(loop, on_new_file)
    observer = Observer()
    observer.schedule(handler, str(watch_dir), recursive=False)
    observer.start()
    logger.info(f"Watching {watch_dir} for new documents")
    return observer
