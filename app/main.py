from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.db import Base, engine
from app.routes import auth, submissions

STATIC = Path(__file__).parent / "static"

Base.metadata.create_all(engine)

app = FastAPI(
    title="Text Analyzer API",
    version="1.0.0",
    description=(
        "Submit 10 texts and get one AI analysis of at most 100 words.\n\n"
        "**Try it here:** call `POST /auth/signup` or `POST /auth/login`. The browser cookie "
        "it sets authenticates the other calls; or click **Authorize** and paste the "
        "`access_token` from the response."
    ),
    swagger_ui_parameters={"persistAuthorization": True},
)
app.include_router(auth.router)
app.include_router(submissions.router)


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok"}


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")
