"""Send normalized speech to the local whisper.cpp service."""
import io
import wave

import httpx
import numpy as np

from ml.features import RATE


async def transcribe(normalized, base_url, asr_version):
    speech = normalized - normalized.mean()
    rms = float(np.sqrt(np.mean(speech * speech)))
    peak = float(np.max(np.abs(speech)))
    gain = min(10., max(1., .08 / max(rms, 1e-8)), .95 / max(peak, 1e-8))
    raw = io.BytesIO()
    with wave.open(raw, "wb") as stream:
        stream.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        stream.writeframes((np.clip(speech * gain, -1, 1) * 32767).astype("<i2").tobytes())
    async with httpx.AsyncClient(timeout=180, trust_env=False) as client:
        decoding = {"beam_size": "5", "best_of": "5", "temperature_inc": "0"} if asr_version == "whisper-small-q5_1" else {}
        response = await client.post(base_url.rstrip("/") + "/inference",
                                     files={"file": ("voice.wav", raw.getvalue(), "audio/wav")},
                                     data={"language": "ru", "response_format": "json", "temperature": "0",
                                           "no_context": "true", "suppress_nst": "true", **decoding})
        response.raise_for_status()
        transcript = response.json().get("text", "").strip()
    return transcript
