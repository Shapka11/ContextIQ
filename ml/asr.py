"""Pinned multilingual Whisper artifacts, shared by download, restore and serving."""
from pathlib import Path

DEFAULT_MODEL = "small-q5_1"
MODELS = {
    "base": {"file": "ggml-base.bin", "sha256": "60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe"},
    "small-q5_1": {"file": "ggml-small-q5_1.bin", "sha256": "ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb"},
}


def select_model(directory, requested="auto"):
    if requested not in {*MODELS, "auto"}:
        raise ValueError("ASR_MODEL must be auto, base or small-q5_1")
    choices = [DEFAULT_MODEL, "base"] if requested == "auto" else [requested]
    for name in choices:
        if (Path(directory) / MODELS[name]["file"]).is_file():
            return name
    raise FileNotFoundError(f"Whisper weights missing in {directory}; restore the weight bundle or run make asr-model")
