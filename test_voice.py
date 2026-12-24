import json
import os
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

from fastapi.testclient import TestClient

with patch.dict(os.environ, VOICE_ORIGIN="https://example.com",
                TWILIO_AUTH_TOKEN="test", SPEECHMATICS_API_KEY="test"):
    import voice


class Speech:
    def __init__(self, text):
        self.text = text
        self.sent = []

    async def __aenter__(self):
        self.events = iter([{"message": "RecognitionStarted"},
                            {"message": "AddTranscript", "metadata": {"transcript": self.text}},
                            {"message": "EndOfTranscript"}])
        return self

    async def __aexit__(self, *args):
        pass

    async def send(self, data):
        self.sent.append(data)

    async def recv(self):
        return json.dumps(next(self.events))


class TestVoice(unittest.TestCase):
    def test_rules(self):
        self.assertEqual(voice.reply(0, "four units.")[1], 4)
        self.assertEqual(voice.reply(4, "no")[1], 0)
        self.assertEqual(voice.reply(4, "cancel")[1], None)
        self.assertEqual(voice.reply(0, "2 or 3")[1], 0)
        self.assertNotIn("approval", voice.reply(250, "yes")[0])
        self.assertIn("approval", voice.reply(251, "yes")[0])

    def test_call(self):
        with TestClient(voice.app) as client:
            self.assertEqual(client.post("/voice").status_code, 403)
            url = voice.origin + "/voice"
            form = {"CallSid": "CA123"}
            for text in ["four", "yes", None]:
                signature = voice.validator.compute_signature(url, form)
                result = client.post(url, data=form, headers={"X-Twilio-Signature": signature})
                xml = ElementTree.fromstring(result.text)
                if text is None:
                    self.assertIn("400 US dollars", xml.findtext("Say"))
                    self.assertIsNotNone(xml.find("Hangup"))
                    break
                token = xml.find(".//Parameter").get("value")
                url = xml.findtext("Redirect")
                speech = Speech(text)
                signature = voice.validator.compute_signature(voice.stream_url, {})
                with patch.object(voice, "connect", return_value=speech):
                    with client.websocket_connect("/media", headers={"X-Twilio-Signature": signature}) as ws:
                        ws.send_json({"event": "connected"})
                        ws.send_json({"event": "start", "start": {
                            "callSid": "CA123", "customParameters": {"turn": token}}})
                        for _ in range(300):
                            ws.send_json({"event": "media", "media": {"payload": "/wAA"*53+"AA=="}})
                        self.assertEqual(ws.receive()["type"], "websocket.close")
                self.assertEqual(json.loads(speech.sent[-1])["last_seq_no"], 300)
