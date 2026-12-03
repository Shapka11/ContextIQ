"""The exact same signal processing is used in training and serving."""
import math

import numpy as np
from scipy import signal
from scipy.fft import dct

RATE = 16000
WINDOW = RATE * 6


def resample(samples, rate):
    values = np.asarray(samples, dtype=np.float32)
    if values.ndim == 2:
        values = values.mean(1)
    divisor = math.gcd(int(rate), RATE)
    return signal.resample_poly(values, RATE // divisor, int(rate) // divisor).astype(np.float32)


def windows(samples):
    for start in range(0, len(samples), WINDOW):
        part = samples[start:start + WINDOW]
        if len(part) >= RATE // 4:
            yield part


def logmel(samples):
    x = np.asarray(samples, dtype=np.float32)[:WINDOW]
    x = np.pad(x, (0, max(0, WINDOW - len(x))))
    _, _, z = signal.stft(x, RATE, nperseg=400, noverlap=240, nfft=512, boundary=None)
    hz = np.linspace(0, RATE / 2, 257)
    mel = lambda f: 2595 * np.log10(1 + f / 700)
    edges = 700 * (10 ** (np.linspace(mel(20), mel(7600), 66) / 2595) - 1)
    bank = np.maximum(0, np.minimum((hz[None] - edges[:-2, None]) / (edges[1:-1] - edges[:-2])[:, None],
                                   (edges[2:, None] - hz[None]) / (edges[2:] - edges[1:-1])[:, None]))
    return np.log(np.maximum(bank @ np.abs(z) ** 2, 1e-8)).astype(np.float32)


def mfcc_summary(samples):
    coefficients = dct(logmel(samples), axis=0, norm="ortho")[:20]
    return np.concatenate([coefficients.mean(1), coefficients.std(1)])


def logmel_gain(mel, gain):
    """Apply gain in log-power space without lifting the padded silence floor."""
    floor = np.log(1e-8)
    return np.where(mel > floor + 1e-5, np.maximum(mel + 2 * np.log(gain), floor), floor).astype(np.float32)
