import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import cors_origins
from app.database import init_db
from app.routers import comment, rating, maps, statistics

from app.services.gtfs import gtfs
from app.services.sptrans import sptrans_client


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    await asyncio.to_thread(gtfs.download_if_missing)
    yield
    await sptrans_client.close()


app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    # "*" also allows X-Client-Id (comment reactions) and
    # ngrok-skip-browser-warning, sent by the front.
    allow_headers=["*"],
)

app.include_router(comment.router)
app.include_router(rating.router)
app.include_router(maps.router)
app.include_router(statistics.router)