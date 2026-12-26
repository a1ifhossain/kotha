"""Compare Bangla speech recognition on read sentences: python -m eval.asr <kotha|ctc> [clips]

"kotha" is the streaming zipformer that the assistant uses, "ctc" a NeMo FastConformer.
"""

import sys
import time

import numpy as np
import sherpa_onnx

from kotha.speech import MODEL_DIR, RATE, Recognizer

from .speech_data import clips, errors, plain


def ctc_recognizer(threads: int):
    folder = MODEL_DIR / "asr-bn-offline"
    model = sherpa_onnx.OfflineRecognizer.from_nemo_ctc(
        model=str(folder / "model.int8.onnx"),
        tokens=str(folder / "tokens.txt"),
        num_threads=threads,
    )

    def run(audio: np.ndarray) -> str:
        stream = model.create_stream()
        stream.accept_waveform(RATE, audio)
        model.decode_stream(stream)
        return stream.result.text

    return run


if __name__ == "__main__":
    kind, count = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 100
    run = Recognizer("bn", threads=2) if kind == "kotha" else ctc_recognizer(threads=2)
    wrong = total = 0
    spent = length = 0.0
    for audio, text in clips(count):
        start = time.perf_counter()
        heard = run(audio)
        spent += time.perf_counter() - start
        length += len(audio) / RATE
        wrong += errors(plain(text), plain(heard))
        total += len(plain(text))
    print(
        f"{kind}: WER {wrong / total:.3f} on {total} words, {count} clips, "
        f"{length:.0f} s of speech, {spent / length:.3f} s of work per second"
    )
