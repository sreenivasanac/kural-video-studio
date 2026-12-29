"""A pretend internet: route table for httpx.MockTransport that records what was asked."""

import json

import httpx


class FakeWeb:
    def __init__(self):
        self.routes, self.requests = [], []

    def on(self, method, prefix, reply):
        """`reply` is a dict (JSON), an httpx.Response, or a function of the request."""
        self.routes.insert(0, (method, prefix, reply))
        return self

    def calls(self, prefix):
        return [r for r in self.requests if str(r.url).startswith(prefix)]

    def body(self, prefix, index=-1):
        return json.loads(self.calls(prefix)[index].content)

    def __call__(self, request):
        request.read()
        self.requests.append(request)
        for method, prefix, reply in self.routes:
            if request.method == method and str(request.url).startswith(prefix):
                reply = reply(request) if callable(reply) else reply
                return (
                    reply if isinstance(reply, httpx.Response) else httpx.Response(200, json=reply)
                )
        return httpx.Response(404, json={"error": f"no fake for {request.method} {request.url}"})


GEMINI = "https://generativelanguage.googleapis.com/"


def gemini_reply(data, tokens_in=1000, tokens_out=100, finish="STOP"):
    return {
        "candidates": [
            {"content": {"parts": [{"text": json.dumps(data)}]}, "finishReason": finish}
        ],
        "usageMetadata": {"promptTokenCount": tokens_in, "candidatesTokenCount": tokens_out},
    }
