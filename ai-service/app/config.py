import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
DEEPSEEK_MODEL = "deepseek-flash"


@dataclass(frozen=True)
class Settings:
    api_key: str = field(default="", repr=False)
    model: str | None = None
    emotion_mode: str = "auto"
    timeout_seconds: float = 20.0
    max_audio_bytes: int = 20 * 1024 * 1024
    max_audio_seconds: float = 120.0
    models_dir: str = str(ROOT.parent / ".local/ml/models")
    asr_base_url: str = "http://asr:8080"
    asr_model: str = "auto"
    asr_models_dir: str = str(ROOT.parent / ".local/asr")
    review_audio_dir: str = ""
    ranking_mode: str = "formula"

    def __post_init__(self):
        if self.emotion_mode not in {"auto", "demo", "openai", "deepseek", "local"}:
            raise ValueError("EMOTION_MODE must be auto, demo, openai or deepseek")
        if self.emotion_mode == "openai" and not self.api_key:
            raise ValueError("OPENAI_API_KEY is required for openai mode")
        if self.emotion_mode == "deepseek" and not self.api_key:
            raise ValueError("DEEPSEEK_API_KEY is required for deepseek mode")
        if self.max_audio_bytes <= 0 or self.max_audio_seconds <= 0 or self.timeout_seconds <= 0:
            raise ValueError("Audio limits and timeout must be positive")

    @property
    def provider(self) -> str:
        if self.emotion_mode != "auto":
            return self.emotion_mode
        return "openai" if self.api_key else "demo"

    @property
    def provider_model(self) -> str:
        return self.model or (DEEPSEEK_MODEL if self.provider == "deepseek" else "gpt-4o-mini")


def load_settings(*, emotion_mode: str | None = None) -> Settings:
    load_dotenv(ROOT / ".env", override=False)
    mode = emotion_mode or os.getenv("EMOTION_MODE", "auto").lower()
    provider = "DEEPSEEK" if mode == "deepseek" else "OPENAI"
    return Settings(
        api_key=os.getenv(f"{provider}_API_KEY", "").strip(),
        model=os.getenv(f"{provider}_MODEL"),
        emotion_mode=mode,
        timeout_seconds=float(os.getenv(f"{provider}_TIMEOUT_SECONDS", "20")),
        max_audio_bytes=int(os.getenv("MAX_AUDIO_BYTES", str(20 * 1024 * 1024))),
        max_audio_seconds=float(os.getenv("MAX_AUDIO_SECONDS", "120")),
        models_dir=os.getenv("MODELS_DIR", str(ROOT.parent / ".local/ml/models")),
        asr_base_url=os.getenv("ASR_BASE_URL", "http://asr:8080"),
        asr_model=os.getenv("ASR_MODEL", "auto"),
        asr_models_dir=os.getenv("ASR_MODELS_DIR", str(ROOT.parent / ".local/asr")),
        review_audio_dir=os.getenv("REVIEW_AUDIO_DIR", ""),
        ranking_mode=os.getenv("RANKING_MODE", "formula"),
    )
