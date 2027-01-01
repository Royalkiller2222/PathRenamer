"""Downloads Whisper's model (57 MB) into src/model, to run PathRenamer from
source with it and for the release build: python src/get_model.py"""
import hashlib
import sys
import urllib.request
from pathlib import Path

from transcribe import MODEL, MODEL_SHA256

URL = f"https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/{MODEL}"


def main():
    target = Path(__file__).resolve().parent / "model" / MODEL
    if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == MODEL_SHA256:
        print(f"{target} is there already.")
        return 0
    with urllib.request.urlopen(URL, timeout=60) as answer:
        data = answer.read()
    if hashlib.sha256(data).hexdigest() != MODEL_SHA256:
        print("The download is not the file it should be.", file=sys.stderr)
        return 1
    target.write_bytes(data)
    print(f"{target}: {len(data) / 1e6:.0f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
