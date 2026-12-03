from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import FastAPI, File, HTTPException, Response, UploadFile
from starlette.concurrency import run_in_threadpool
import httpx

from app.config import Settings, load_settings
from app.physics.audio_features import InvalidAudio, analyze_signal, read_wav
from app.schemas import AnalyzeRequest, AudioFeatures, MoodAnalysis, RankedItem, RankRequest, DiscoveryRequest, DiscoveryResponse
from app.services.catalog import CatalogDiscovery
from app.services.emotion import EmotionAnalyzer, EmotionUnavailable
from app.services.recommender import rank_candidates


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or load_settings()
    analyzer = EmotionAnalyzer(config)
    discovery = CatalogDiscovery()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        yield
        await analyzer.close()

    application = FastAPI(title="ContextIQ AI service", version="1.0.0", lifespan=lifespan)
    application.state.analyzer = analyzer

    @application.get("/health")
    def health():
        return {"status": "ok", "textAnalysisMode": analyzer.provider, "version": "1.0.0"}

    @application.post("/internal/analyze", response_model=MoodAnalysis)
    async def analyze(request: AnalyzeRequest, response: Response):
        response.headers["X-Analysis-Mode"] = analyzer.provider
        try:
            return await analyzer.analyze(request)
        except EmotionUnavailable as exc:
            raise HTTPException(status_code=502, detail="Text analysis provider unavailable or invalid response") from exc

    @application.post("/internal/audio-features", response_model=AudioFeatures)
    async def audio_features(file: Annotated[UploadFile, File(description="PCM WAV mono/stereo")]):
        try:
            data = await file.read(config.max_audio_bytes + 1)
        finally:
            await file.close()
        if len(data) > config.max_audio_bytes:
            raise HTTPException(status_code=413, detail="Audio upload size limit exceeded")

        def compute():
            audio = read_wav(data, max_bytes=config.max_audio_bytes, max_seconds=config.max_audio_seconds)
            return analyze_signal(audio.samples, audio.sample_rate)

        try:
            return await run_in_threadpool(compute)
        except InvalidAudio as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @application.post("/internal/rank", response_model=list[RankedItem])
    def rank(request: RankRequest):
        return analyzer.local.rank(request) if analyzer.local else rank_candidates(request)

    @application.post("/internal/catalog", response_model=DiscoveryResponse)
    async def catalog(request: DiscoveryRequest):
        return await discovery.discover(request)

    @application.post("/internal/voice")
    async def voice(file: Annotated[UploadFile, File()]):
        try:
            data = await file.read(config.max_audio_bytes + 1)
        finally:
            await file.close()
        if len(data) > config.max_audio_bytes:
            raise HTTPException(status_code=413, detail="Audio upload size limit exceeded")
        if analyzer.local is None:
            raise HTTPException(status_code=503, detail="Voice emotion models require local mode")
        try:
            audio = await run_in_threadpool(read_wav, data, max_bytes=config.max_audio_bytes, max_seconds=config.max_audio_seconds)
            features = await run_in_threadpool(analyze_signal, audio.samples, audio.sample_rate)
            return await analyzer.local.voice(audio.samples, audio.sample_rate, features)
        except InvalidAudio as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            raise HTTPException(status_code=503, detail="Local speech recognition unavailable") from exc

    return application


app = create_app()
