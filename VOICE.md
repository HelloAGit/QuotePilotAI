# QuotePilot Voice pilot

Run separately from the email app, from the repository root with Python 3.11+.
Use a virtual environment.

    python -m pip install -r requirements-voice.txt
    python -m pip install 'httpx>=0.27,<1'
    python -m unittest test_voice

Set secrets in the host environment, never in source control.

* VOICE_ORIGIN — public HTTPS origin, e.g. https://voice.example.org
* TWILIO_AUTH_TOKEN — auth token of the Twilio account receiving calls
* SPEECHMATICS_API_KEY — key with real-time EU transcription access

    uvicorn voice:app --host 0.0.0.0 --port 8000 --workers 1 --no-access-log

Use one persistent instance behind HTTPS on port 443 with WebSocket upgrades.
Forward /voice including query strings and /media including X-Twilio-Signature.
Configure the Twilio number's incoming voice webhook to POST to
https://voice.example.org/voice using your real domain. Do not add a trailing slash.

Call and say “four units”, then “yes” after the readback. Expect 400 US dollars
before tax. Try “no” to correct, “cancel” to quit or 251 units for the approval warning.
Each prompt opens a six-second listening window. Speak after the prompt.
Twilio streams 8 kHz mu-law audio to the app, which forwards it to Speechmatics EU.
Closing the stream resumes TwiML and Twilio speaks the next response.
Use a test number and synthetic data. Calls and transcription can incur charges.
Review provider retention and caller disclosure before external use.

This pilot accepts English digit transcripts from 1 to 999 and spelled numbers
one through twelve. It uses tools.py standard pricing without discounts.
It does not store quotes, submit approvals, create orders or send emails.
Pending turns are in process memory, expire after 90 seconds and are purged
on subsequent webhook traffic. Restarting interrupts calls. Use shared expiring
state with atomic consumption before scaling. Tests mock Speechmatics and Twilio
traffic. Verify live audio, timing and signature forwarding before launch.
