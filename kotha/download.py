"""Fetch the speech models (about 390 MB): python -m kotha.download [--benchmark]

--benchmark also fetches FLEURS recordings (279 MB, CC BY 4.0) and a second Bangla
recogniser for comparison (138 MB).
"""

import sys
from pathlib import Path

import httpx

from .speech import MODEL_DIR

HUB = "https://huggingface.co"
BANGLA = f"{HUB}/csukuangfj2/sherpa-onnx-streaming-zipformer-bn-vosk-2026-02-09/resolve/main"
ENGLISH = f"{HUB}/csukuangfj2/sherpa-onnx-moonshine-base-en-quantized-2026-02-27/resolve/main"
PIPER = f"{HUB}/rhasspy/piper-voices/resolve/main"
BN_VOICE, EN_VOICE = "bn_BD-google-medium.onnx", "en_US-amy-medium.onnx"
CTC = f"{HUB}/Sporer/sherpa-onnx-nemo-fastconformer-ctc-bn-int8/resolve/main"
FLEURS = f"{HUB}/datasets/google/fleurs/resolve/main/data/bn_in"

MODELS = {
    "vad/silero.onnx": f"{HUB}/onnx-community/silero-vad/resolve/main/onnx/model.onnx",
    "asr-bn/unigram_500.vocab": f"{BANGLA}/unigram_500.vocab",
    **{
        f"asr-bn/{name}": f"{BANGLA}/{name}"
        for name in ("encoder.onnx", "decoder.onnx", "joiner.onnx", "tokens.txt")
    },
    **{
        f"asr-en/{name}": f"{ENGLISH}/{name}"
        for name in ("encoder_model.ort", "decoder_model_merged.ort", "tokens.txt")
    },
    f"tts-bn/{BN_VOICE}": f"{PIPER}/bn/bn_BD/google/medium/{BN_VOICE}",
    f"tts-bn/{BN_VOICE}.json": f"{PIPER}/bn/bn_BD/google/medium/{BN_VOICE}.json",
    f"tts-en/{EN_VOICE}": f"{PIPER}/en/en_US/amy/medium/{EN_VOICE}",
    f"tts-en/{EN_VOICE}.json": f"{PIPER}/en/en_US/amy/medium/{EN_VOICE}.json",
}
BENCHMARK = {
    "asr-bn-offline/model.int8.onnx": f"{CTC}/model.int8.onnx",
    "asr-bn-offline/tokens.txt": f"{CTC}/tokens.txt",
    "fleurs-bn/dev.tar.gz": f"{FLEURS}/audio/dev.tar.gz",
    "fleurs-bn/dev.tsv": f"{FLEURS}/dev.tsv",
}


def fetch(url: str, target: Path) -> None:
    """Download to a side file first, so an interrupted run never leaves half a model."""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    with httpx.stream("GET", url, follow_redirects=True, timeout=60) as response:
        response.raise_for_status()
        with partial.open("wb") as file:
            for block in response.iter_bytes(1 << 20):
                file.write(block)
    partial.replace(target)


def clean_vocabulary(folder: Path) -> None:
    """sherpa-onnx refuses the file as published, because one entry in it is only a space."""
    lines = (folder / "unigram_500.vocab").read_text(encoding="utf-8").split("\n")
    kept = [line for line in lines if len(line.split()) == 2]
    (folder / "vocab.txt").write_text("\n".join(kept) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    for name, url in (MODELS | (BENCHMARK if "--benchmark" in sys.argv else {})).items():
        target = MODEL_DIR / name
        if target.exists():
            print(f"have {name}")
            continue
        print(f"get  {name}", flush=True)
        fetch(url, target)
    clean_vocabulary(MODEL_DIR / "asr-bn")
    print(f"Models are in {MODEL_DIR}")
