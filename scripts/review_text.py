"""Analyze a text review offline using the model shipped with the application."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ai-service"))
from app.services.reviews import analyze_review_text


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("text")
    text = parser.parse_args().text.strip()
    if not 1 <= len(text) <= 8000:
        parser.error("Provide 1 to 8000 characters")
    root = Path(__file__).resolve().parents[1]
    bundle = root / ".local/ml/models/review-neural.pt"
    if not bundle.is_file():
        bundle = root / "models/review-neural.pt"
    if bundle.is_file():
        sys.path.insert(0, str(root))
        from ml.review_network import ReviewNetwork
        from app.services.neural_analysis import analyze_network
        network = ReviewNetwork(bundle)
        result = analyze_network(network, text)
    else:
        result = analyze_review_text(text)
    print(json.dumps(result, ensure_ascii=False, indent=2))
