"""A live call with stand-ins for the models: loud is speech, and the "text" is scripted."""

import asyncio
import json
from datetime import datetime

import numpy as np
import pytest
from fastapi.testclient import TestClient

from kotha.api import create_app
from kotha.clinic import Clinic
from kotha.session import SILENCE, Models, Session, sentences
from kotha.speech import RATE

NOW = datetime(2026, 12, 26, 9, 0)


class Voice:
    rate = RATE

    def __call__(self, text, speaker=None, pace=1.0, steady=False):
        yield np.full(160, 0.5, np.float32)


def detector(frame):
    return float(np.abs(frame).max())


def session(heard, clinic=None):
    sent, lines = [], iter(heard)

    async def send(message):
        sent.append(message)

    models = Models(lambda audio, hints: next(lines), Voice())
    return Session(clinic or Clinic(), models, detector, send, now=lambda: NOW), sent


def sound(seconds, level):
    return np.full(int(seconds * RATE), level, np.float32)


def kinds(sent):
    return [m["type"] for m in sent if isinstance(m, dict)]


async def settle():
    for _ in range(20):
        await asyncio.sleep(0.005)


async def turn(live, seconds=1.0):
    await live.listen(sound(seconds, 0.9))
    await live.listen(sound(1.3, 0.0))
    await settle()


def test_a_spoken_turn():
    async def run():
        live, sent = session(["আমার জ্বর"])
        await live.start()
        await settle()
        live.played()
        await turn(live)
        return live, sent

    live, sent = asyncio.run(run())
    assert kinds(sent) == [
        "reply", "said", "listening", "heard", "reply", "timing", "said",
    ]  # fmt: skip
    assert live.state()["department"] == "medicine"
    assert sum(isinstance(m, bytes) for m in sent) == 4  # two sentences each time


def test_talking_over_the_assistant_stops_it():
    async def run():
        live, sent = session(["আমার জ্বর"])
        await live.start()
        await settle()  # not played to the end yet
        await turn(live)
        return sent

    assert kinds(asyncio.run(run()))[:4] == ["reply", "said", "stop", "listening"]


def test_a_noise_does_not_lose_the_question():
    async def run():
        live, sent = session([""])
        await live.start()
        await settle()
        await turn(live)
        return sent

    replies = [m["text"] for m in asyncio.run(run()) if isinstance(m, dict) and "text" in m]
    assert len(replies) == 2 and replies[0] == replies[1]


def test_a_long_silence_is_noticed():
    async def run():
        live, sent = session([])
        await live.start()
        await settle()
        live.played()
        await live.listen(sound(SILENCE + 1, 0.0))
        await settle()
        return sent

    assert "শুনতে পাচ্ছেন" in asyncio.run(run())[-3]["text"]


def test_sentences():
    assert sentences("It is at 10 a.m. on Monday. Shall I book it?") == [
        "It is at 10 a.m. on Monday.",
        "Shall I book it?",
    ]
    assert sentences("বুক হয়ে গেছে। আর কিছু লাগবে?") == ["বুক হয়ে গেছে।", "আর কিছু লাগবে?"]


@pytest.fixture
def client():
    async def load(language):
        return Models(lambda audio, hints: "আমার জ্বর", Voice())

    app = create_app(Clinic(), load, lambda: detector, lambda: NOW)
    with TestClient(app) as client:
        yield client


def test_a_typed_call_over_the_socket(client):
    here = {"origin": "http://testserver"}
    with client.websocket_connect("/api/call/bn", headers=here) as socket:
        assert socket.receive_json() == {"type": "ready", "rate": RATE}
        for line in ("জ্বর", "কালকে সকাল দশটায়", "শূন্য এক সাত এক দুই তিন চার পাঁচ ছয় সাত আট", "হ্যাঁ"):
            socket.send_text(json.dumps({"type": "text", "text": line}))
        while "বুক হয়ে গেছে" not in _next_text(socket):
            pass
    rows = client.get("/api/appointments").json()
    assert [(r["starts_at"], r["phone"]) for r in rows] == [("2026-12-27T10:00:00", "017******78")]


def _next_text(socket) -> str:
    message = socket.receive()
    return json.loads(message["text"]).get("text", "") if message.get("text") else ""


@pytest.mark.parametrize("origin", ["https://evil.example", ""])
def test_other_web_pages_cannot_call(client, origin):
    from starlette.websockets import WebSocketDisconnect

    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("/api/call/bn", headers={"origin": origin}) as socket,
    ):
        socket.receive_json()


def test_sample_lines(client):
    assert len(client.get("/api/sample/bn").json()) == 8
    assert client.get("/api/sample/bn/0").status_code == 200
    assert client.get("/api/sample/bn/99").status_code == 404
    assert client.get("/api/sample/fr").status_code == 404
