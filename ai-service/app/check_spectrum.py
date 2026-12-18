"""Smoke test the running review endpoint after Compose startup."""
import json
from urllib.request import Request, urlopen


def check(base="http://127.0.0.1:8000"):
    request = Request(
        base + "/internal/reviews/text",
        data=json.dumps({"text": "Спасибо за быструю доставку"}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=30) as response:
        result = json.load(response)
    spectrum = result.get("spectrum")
    if not isinstance(spectrum, dict) or len(spectrum) != 12:
        raise SystemExit(f"Нет 12 эмоций в ответе модели {result.get('modelVersion')}")
    print("Проверено 12 эмоций в ответе модели", result.get("modelVersion"))


if __name__ == "__main__":
    check()
