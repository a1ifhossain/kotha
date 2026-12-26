"""Bangla recordings from FLEURS (read sentences, CC BY 4.0) and word error rate."""

import csv
import io
import os
import re
import tarfile
import unicodedata
from pathlib import Path

import numpy as np
import soundfile

from kotha.speech import MODEL_DIR

DATA = Path(os.environ.get("KOTHA_FLEURS", MODEL_DIR / "fleurs-bn"))


def clips(count: int):
    """The first recordings of the dev set: (samples at 16 kHz, transcript)."""
    with (DATA / "dev.tsv").open(encoding="utf-8", newline="") as file:
        rows = csv.reader(file, delimiter="\t", quoting=csv.QUOTE_NONE)
        texts = {r[1]: r[3] for r in rows}
    result = []
    with tarfile.open(DATA / "dev.tar.gz") as archive:
        for member in archive:
            name = Path(member.name).name
            if member.isfile() and name in texts:
                audio, rate = soundfile.read(
                    io.BytesIO(archive.extractfile(member).read()), dtype="float32"
                )
                assert rate == 16000
                result.append((audio, texts[name]))
                if len(result) == count:
                    break
    return result


def plain(text: str) -> list[str]:
    """Words without punctuation; spelling differences still count as errors."""
    text = unicodedata.normalize("NFC", text.lower())
    text = re.sub("[\u200b-\u200d]", "", text)
    return re.sub(r"[^\w\u0980-\u09ff ]", " ", text).split()


def errors(said: list[str], heard: list[str]) -> int:
    """Fewest words to change, add or remove to turn one into the other."""
    row = np.arange(len(heard) + 1)
    for i, word in enumerate(said, 1):
        previous, row = row, np.empty_like(row)
        row[0] = i
        for j, other in enumerate(heard, 1):
            row[j] = min(previous[j] + 1, row[j - 1] + 1, previous[j - 1] + (word != other))
    return int(row[-1])
