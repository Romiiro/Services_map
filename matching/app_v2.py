
from fastapi import FastAPI
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles

from matching.startup import startup
from matching.pages import router as pages_router
from matching.api import router as api_router
from pathlib import Path
app = FastAPI()

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.on_event("startup")
def on_startup():
    startup()

app.include_router(pages_router)
app.include_router(api_router)
