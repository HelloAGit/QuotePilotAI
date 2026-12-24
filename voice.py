"""Single-worker QuotePilot telephone estimates. Python 3.11+."""
import asyncio
import base64
import json
import logging
import os
import re
import secrets
import time
from dataclasses import dataclass

from fastapi import FastAPI, HTTPException, Request, Response, WebSocket
from twilio.request_validator import RequestValidator
from twilio.twiml.voice_response import VoiceResponse
from websockets.asyncio.client import connect

from tools import calculate_pricing_and_policy

app = FastAPI()
origin = os.environ["VOICE_ORIGIN"].rstrip("/")
if not re.fullmatch(r"https://[a-zA-Z0-9.-]+", origin):
    raise ValueError("VOICE_ORIGIN must be an HTTPS origin without a path")
validator = RequestValidator(os.environ["TWILIO_AUTH_TOKEN"])
key = os.environ["SPEECHMATICS_API_KEY"]
if not key or not os.environ["TWILIO_AUTH_TOKEN"]:
    raise ValueError("Missing provider credentials")
stream_url = origin.replace("https:", "wss:") + "/media"
ask = "Say a quantity from one to 999, for example, four units."
words = "zero one two three four five six seven eight nine ten eleven twelve".split()


@dataclass
class Turn:
    sid: str
    count: int
    quantity: int
    expires: float
    started: bool = False
    transcript: str | None = None


turns: dict[str, Turn] = {}


def reply(quantity, transcript):
    text = transcript.lower().strip().strip(".,!? ")
    if text in {"cancel", "stop", "goodbye"}:
        return "Cancelled. Goodbye.", None
    if quantity:
        if text in {"yes", "yes please", "confirm"}:
            result = calculate_pricing_and_policy({"quantity": quantity})
            policy = ("Human approval is required." if result["requires_approval"]
                      else "This is an indicative estimate only.")
            return (f"For {quantity} units, the estimate before tax is "
                    f"{result['net_value']:.0f} US dollars. {policy} No order was placed.", None)
        if text in {"no", "change", "start over"}:
            return ask, 0
        return f"Did you mean {quantity} units? Say yes or no.", quantity
    match = re.fullmatch(r"(?:i (?:need|want) )?([a-z]+|[1-9][0-9]{0,2})(?: units?)?(?: please)?", text)
    if match:
        value = match[1]
        number = words.index(value) if value in words else int(value) if value.isdigit() else 0
        if number:
            return f"I heard {number} units. Say yes to confirm or no to change.", number
    return "I missed that. " + ask, 0


@app.post("/voice")
async def voice(request: Request):
    form = await request.form()
    url = origin + "/voice" + ("?" + request.url.query if request.url.query else "")
    if not validator.validate(url, form, request.headers.get("x-twilio-signature", "")):
        raise HTTPException(403)
    sid = form["CallSid"]
    now = time.monotonic()
    for token in list(turns):
        if turns[token].expires <= now:
            del turns[token]
    token = request.query_params.get("turn")
    count = 0
    if token is None:
        message = ("Welcome to Quote Pilot. Speechmatics transcribes your answers for this estimate. "
                   "Hang up now to opt out. " + ask)
        quantity = 0
    else:
        turn = turns.get(token)
        if not turn or turn.sid != sid or turn.transcript is None:
            message, quantity = "Voice service unavailable. Please call again later.", None
        else:
            del turns[token]
            count = turn.count
            message, quantity = reply(turn.quantity, turn.transcript)
    response = VoiceResponse()
    if quantity is not None and count >= 5:
        message, quantity = "Please call again to retry. Goodbye.", None
    response.say(message, language="en-US")
    if quantity is None:
        response.hangup()
    else:
        token = secrets.token_hex(20)
        turns[token] = Turn(sid, count + 1, quantity, now + 90)
        response.connect().stream(url=stream_url).parameter(name="turn", value=token)
        response.redirect(origin + "/voice?turn=" + token, method="POST")
    return Response(str(response), media_type="application/xml")


async def transcribe(ws):
    async with connect("wss://eu.rt.speechmatics.com/v2",
                       additional_headers={"Authorization": "Bearer " + key},
                       open_timeout=4, close_timeout=1) as sm:
        await sm.send(json.dumps({
            "message": "StartRecognition",
            "audio_format": {"type": "raw", "encoding": "mulaw", "sample_rate": 8000},
            "transcription_config": {"language": "en"}
        }))
        if json.loads(await sm.recv())["message"] != "RecognitionStarted":
            raise RuntimeError("Recognition unavailable")

        async def forward():
            size = seq = 0
            while size < 48000:  # six seconds at 8 kHz
                event = await ws.receive_json()
                if event["event"] == "stop":
                    break
                if event["event"] == "media":
                    data = base64.b64decode(event["media"]["payload"], validate=True)
                    await sm.send(data)
                    size += len(data)
                    seq += 1
            await sm.send(json.dumps({"message": "EndOfStream", "last_seq_no": seq}))

        parts = []
        async with asyncio.TaskGroup() as group:
            group.create_task(forward())
            while True:
                event = json.loads(await sm.recv())
                if event["message"] == "Error":
                    raise RuntimeError("Recognition failed")
                if event["message"] == "AddTranscript":
                    parts.append(event["metadata"]["transcript"])
                if event["message"] == "EndOfTranscript":
                    break
        return " ".join(parts)


@app.websocket("/media")
async def media(ws: WebSocket):
    signature = ws.headers.get("x-twilio-signature", "")
    if not any(validator.validate(url + suffix, {}, signature)
               for url in (stream_url, origin + "/media") for suffix in ("", "/")):
        await ws.close()
        return
    await ws.accept()
    try:
        async with asyncio.timeout(16):
            if (await ws.receive_json())["event"] != "connected":
                return
            start = (await ws.receive_json())["start"]
            turn = turns.get(start["customParameters"]["turn"])
            if (not turn or turn.sid != start["callSid"] or turn.started
                    or turn.expires <= time.monotonic()):
                return
            turn.started = True
            turn.transcript = await transcribe(ws)
    except Exception as exc:
        logging.warning("Voice stream failed: %s", type(exc).__name__)
    finally:
        if ws.client_state.name != "DISCONNECTED":
            await ws.close()
