"""Web page and the socket a call runs over."""

import asyncio
import contextlib
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

import httpx
import numpy as np
from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from .clinic import Clinic
from .session import Models, Session
from .speech import Recognizer, Voice, VoiceDetector, resample
from .understand import LanguageModel

LANGUAGES = ("bn", "en")
_SAMPLES = json.loads((Path(__file__).parent / "sample_calls.json").read_text(encoding="utf-8"))


class Loader:
    """Loads a language when the first call needs it; two at once would double the memory."""

    def __init__(self):
        self._loaded: dict[str, Models] = {}
        self._lock = asyncio.Lock()

    async def __call__(self, language: str) -> Models:
        async with self._lock:
            if language not in self._loaded:
                self._loaded[language] = await asyncio.to_thread(
                    lambda: Models(Recognizer(language), Voice(language))
                )
            return self._loaded[language]


def create_app(
    clinic: Clinic | None = None, load=None, detector=VoiceDetector, now=datetime.now
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.clinic = clinic or Clinic(os.environ.get("KOTHA_DB", "data/kotha.db"))
        app.state.load = load or Loader()
        app.state.model = LanguageModel.from_environment()
        if app.state.model:
            with contextlib.suppress(httpx.HTTPError):  # calls work without it too
                await asyncio.to_thread(app.state.model.warm_up)
        yield

    app = FastAPI(title="Kotha", lifespan=lifespan)

    @app.get("/api/clinic")
    def clinic_info(request: Request):
        settings = request.app.state.clinic.settings
        return {"name": settings["name"], "departments": settings["departments"]}

    @app.get("/api/appointments")
    def appointments(request: Request):
        return [
            {
                "id": a.id,
                "department": a.department,
                "starts_at": a.starts_at.isoformat(),
                "phone": f"{a.phone[:3]}******{a.phone[-2:]}",
            }
            for a in request.app.state.clinic.upcoming(now())
        ]

    @app.get("/api/sample/{language}")
    def sample(language: str):
        if language not in LANGUAGES:
            raise HTTPException(404)
        return _SAMPLES[language]["lines"]

    @app.get("/api/sample/{language}/{number}")
    async def sample_sound(request: Request, language: str, number: int):
        """A line of the sample caller, spoken by a different voice than the assistant's."""
        if language not in LANGUAGES or not 0 <= number < len(_SAMPLES[language]["lines"]):
            raise HTTPException(404)
        voice = (await request.app.state.load(language)).voice
        caller = _SAMPLES[language]
        chunks = await asyncio.to_thread(
            lambda: list(voice(caller["lines"][number], caller["speaker"], caller["pace"], True))
        )
        sound = resample(np.concatenate(chunks), voice.rate)
        return Response(
            (np.clip(sound, -1, 1) * 32767).astype("<i2").tobytes(), media_type="audio/L16"
        )

    @app.websocket("/api/call/{language}")
    async def call(socket: WebSocket, language: str):
        origin = socket.headers.get("origin", "")
        if language not in LANGUAGES or origin.split("//")[-1] != socket.headers.get("host"):
            await socket.close(1008)  # other web pages must not use this one's microphone line
            return
        await socket.accept()
        state = socket.app.state
        models = await state.load(language)

        async def send(message: dict | bytes) -> None:
            if isinstance(message, bytes):
                await socket.send_bytes(message)
            else:
                await socket.send_json(message)

        await send({"type": "ready", "rate": models.voice.rate})
        session = Session(state.clinic, models, detector(), send, language, state.model, now)
        await session.start()
        try:
            while True:
                message = await socket.receive()
                if message["type"] == "websocket.disconnect":
                    break
                if sound := message.get("bytes"):
                    samples = np.frombuffer(sound[: len(sound) // 2 * 2], "<i2")
                    await session.listen(samples.astype(np.float32) / 32768)
                elif message.get("text"):
                    event = json.loads(message["text"])
                    if event.get("type") == "played":
                        session.played()
                    elif event.get("type") == "text" and not session.ended:
                        await session.hear(str(event.get("text", ""))[:300].strip())
        except (WebSocketDisconnect, ValueError):
            pass
        finally:
            await session.close()

    app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True))
    return app


app = create_app()
