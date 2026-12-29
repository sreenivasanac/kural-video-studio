"""Run `api` or `worker` with a scripted Gemini and no other provider: the browser tests go through the
real pipeline, and cost nothing. It hears a film that says one thing at 0:00 and another at 0:30."""

import json
import sys

import httpx

from lucid_api.main import run
from lucid_core import http
from lucid_worker.__main__ import main

OPENING = "This is where the film opens, and it takes its time to say so. " * 8
LATER = "And this is said at thirty seconds."
POINT = {"text": "It [[opens slowly]] and then [[says more]].", "start": 0, "question": "How does it open?"}
OVERVIEW = {
    "native_language": "none",
    "tldr": "A short film.",
    "summary": [{"start": 0, "text": "The film opens."}, {"start": 30, "text": LATER}],
    "chapters": [{"start": 0, "title": "Opening"}, {"start": 30, "title": "Later"}],
    "groups": [{"heading": "The film", "points": [POINT]}],
}
SPEECH = {"language": "en", "segments": [{"start": "00:00", "text": OPENING}, {"start": "00:30", "text": LATER}]}


def gemini(request: httpx.Request) -> httpx.Response:
    if not (request.url.host.startswith("generativelanguage.") and request.url.path.endswith(":generateContent")):
        raise httpx.ConnectError("The browser tests have no network", request=request)
    asked = json.loads(request.content)["generationConfig"]["responseJsonSchema"]["properties"]
    answer = SPEECH if "segments" in asked else {field: OVERVIEW[field] for field in asked}
    return httpx.Response(200, json={
        "candidates": [{"content": {"parts": [{"text": json.dumps(answer)}]}, "finishReason": "STOP"}],
        "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 200},
    })  # fmt: skip


http.transport = httpx.MockTransport(gemini)
{"api": run, "worker": main}[sys.argv[1]]()
