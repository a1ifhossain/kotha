"""The three speech models: is someone talking, what did they say, and the voice that answers.

All of them run on the CPU. None of them needs the internet after `python -m kotha.download`.
"""

import os
from collections.abc import Iterator, Sequence
from pathlib import Path

import numpy as np
import onnxruntime
import sherpa_onnx
from piper_tts import PiperVoice, SynthesisConfig

MODEL_DIR = Path(os.environ.get("KOTHA_MODELS", Path(__file__).parents[1] / ".models"))
HINT_STRENGTH = 3.0  # chosen with eval/answers.py; 0 switches hints off

RATE = 16000  # samples per second going in
FRAME = 512  # samples the voice detector looks at, 32 ms

VOICES = {"bn": ("tts-bn/bn_BD-google-medium.onnx", 9), "en": ("tts-en/en_US-amy-medium.onnx", 0)}


class VoiceDetector:
    """Silero VAD: how likely is it that this frame holds speech?"""

    _CONTEXT = 64  # the model also wants the last samples of the frame before

    def __init__(self, path: Path = MODEL_DIR / "vad/silero.onnx"):
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        self._model = onnxruntime.InferenceSession(str(path), options)
        self.reset()

    def reset(self) -> None:
        self._state = np.zeros((2, 1, 128), np.float32)
        self._before = np.zeros(self._CONTEXT, np.float32)

    def __call__(self, frame: np.ndarray) -> float:
        samples = np.concatenate([self._before, frame])[None]
        self._before = frame[-self._CONTEXT :]
        inputs = {"input": samples, "state": self._state, "sr": np.array(RATE, np.int64)}
        chance, self._state = self._model.run(None, inputs)
        return float(chance[0, 0])


class Recognizer:
    """Speech to text for one language, a whole sentence at a time."""

    def __init__(self, language: str, threads: int = 4):
        folder = MODEL_DIR / f"asr-{language}"
        self._bangla = language == "bn"
        if self._bangla:
            self._model = sherpa_onnx.OnlineRecognizer.from_transducer(
                encoder=str(folder / "encoder.onnx"),
                decoder=str(folder / "decoder.onnx"),
                joiner=str(folder / "joiner.onnx"),
                tokens=str(folder / "tokens.txt"),
                bpe_vocab=str(folder / "vocab.txt"),
                modeling_unit="bpe",
                num_threads=threads,
                decoding_method="modified_beam_search",
                max_active_paths=8,
                hotwords_score=HINT_STRENGTH,
            )
        else:
            self._model = sherpa_onnx.OfflineRecognizer.from_moonshine_v2(
                encoder=str(folder / "encoder_model.ort"),
                decoder=str(folder / "decoder_model_merged.ort"),
                tokens=str(folder / "tokens.txt"),
                num_threads=threads,
            )

    def __call__(self, audio: np.ndarray, hints: Sequence[str] = ()) -> str:
        """`hints` are words that are likely here. Only the Bangla model can use them."""
        if not self._bangla:
            stream = self._model.create_stream()
            stream.accept_waveform(RATE, audio)
            self._model.decode_stream(stream)
            return stream.result.text.strip()
        stream = self._model.create_stream(hotwords=_one_letter_each("/".join(hints)))
        stream.accept_waveform(RATE, audio)
        # The model answers late, so this pushes the last word out. Half a second was not enough
        # for the last digit of some phone numbers.
        stream.accept_waveform(RATE, np.zeros(int(RATE * 0.8), np.float32))
        stream.input_finished()
        while self._model.is_ready(stream):
            self._model.decode_stream(stream)
        return self._model.get_result(stream).strip()


def _one_letter_each(text: str) -> str:
    """The model writes য়, ড় and ঢ় as one character and not as a letter with a dot."""
    for two, one in (
        ("\u09af\u09bc", "\u09df"),
        ("\u09a1\u09bc", "\u09dc"),
        ("\u09a2\u09bc", "\u09dd"),
    ):
        text = text.replace(two, one)
    return text


class Voice:
    """Text to speech for one language."""

    def __init__(self, language: str):
        path, self.speaker = VOICES[language]
        self._voice = PiperVoice.load(str(MODEL_DIR / path))
        self.rate: int = self._voice.config.sample_rate
        self.speakers: int = self._voice.config.num_speakers

    def __call__(
        self, text: str, speaker: int | None = None, pace: float = 1.0, steady: bool = False
    ) -> Iterator[np.ndarray]:
        """Give the audio sentence by sentence, so the first one can already be played.

        A voice says the same words a little differently each time, unless it is `steady`.
        """
        chosen = self.speaker if speaker is None else speaker
        settings = SynthesisConfig(speaker_id=chosen, length_scale=pace)
        if steady:
            settings.noise_scale = settings.noise_w_scale = 0.0
        for chunk in self._voice.synthesize(text, settings):
            yield chunk.audio_float_array


def resample(audio: np.ndarray, rate: int, target: int = RATE) -> np.ndarray:
    """Straight lines between samples; good enough for speech that a model will read."""
    count = int(len(audio) * target / rate)
    return np.interp(np.linspace(0, len(audio) - 1, count), np.arange(len(audio)), audio).astype(
        np.float32
    )
