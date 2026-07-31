from fastapi import FastAPI
from .routes import router

app = FastAPI(
    title="TruthLens API",
    version="1.0.1",
    description="Fake News Detection API"
)

app.include_router(router)
