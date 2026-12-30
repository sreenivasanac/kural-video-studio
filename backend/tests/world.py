"""Scripted providers for pipeline tests: YouTube, Gemini, Sarvam and yt-dlp."""

import json
import shutil

import httpx
from fakes import GEMINI, gemini_reply

from lucid_core import ytdlp
from lucid_core.errors import LucidError

SARVAM = "https://api.sarvam.ai/speech-to-text"
COUNT = f"{GEMINI}v1beta/models/gemini-3.5-flash-lite:countTokens"
YT_URL = "https://www.youtube.com/watch?v=R3No-fFeiKs"
YT_API = "https://www.googleapis.com/youtube/v3"

OVERVIEW = {
    "native_language": "none",
    "tldr": "Share before you take. 🎉",
    "summary": [
        {"start": 6, "text": "Cows feed their calves first."},
        {"start": 0, "text": "Opening."},
    ],
    "chapters": [{"start": 0, "title": "Opening"}],
    "groups": [
        {
            "heading": "Generosity",
            "points": [
                {
                    "text": "The herd [[feeds others first]], {{பசு}}.",
                    "start": 7,
                    "question": "Who eats first?",
                }
            ],
        }
    ],
}


def video_item(title="Machine learning talk", duration="PT15M11S", **changes):
    item = {
        "snippet": {
            "title": title,
            "channelTitle": "Channel",
            "description": "",
            "liveBroadcastContent": "none",
        },
        "contentDetails": {"duration": duration, "contentRating": {}},
        "status": {"privacyStatus": "public", "embeddable": True},
    }
    for path, value in changes.items():
        section, field = path.split("__")
        item[section][field] = value
    return {"items": [item]}


COMMENTS = {
    "items": [
        {
            "snippet": {
                "topLevelComment": {
                    "snippet": {
                        "authorDisplayName": "@viewer", "authorProfileImageUrl": "https://yt3.ggpht.com/a",
                        "likeCount": 42, "textDisplay": "Loved it", "publishedAt": "2026-01-01T00:00:00Z",
                    }
                }
            }
        }
    ]
}  # fmt: skip


def gemini(request):
    """Answer each kind of prompt with the shape it asked for."""
    body = json.loads(request.content)
    fields = body["generationConfig"]["responseJsonSchema"]["properties"]
    prompt = body["contents"][0]["parts"][-1]["text"]
    if "segments" in fields:
        segments = [
            {"start": "00:00", "text": "Welcome."},
            {"start": "00:06", "text": "Cows feed calves."},
        ]
        return gemini_reply({"language": "en", "segments": segments})
    if "chapters" in fields:
        return gemini_reply(OVERVIEW)
    if "groups" in fields:
        return gemini_reply({"groups": OVERVIEW["groups"]})
    if "tldr" in fields:
        return gemini_reply({"tldr": "Viewers loved it."})
    if "answered" in fields:
        return gemini_reply({"answered": True, "answer": "The calves eat first [7]."})
    count = int(prompt.split("these ")[1].split(" ")[0])
    return gemini_reply({"lines": [f"வரி {n}" for n in range(count)]})


def sarvam_words(count=30, code="en-IN", text="katru karavai pasuram Andal"):
    words = text.split()
    return {
        "language_code": code,
        "transcript": "",
        "words": [
            {"text": words[i % len(words)], "start": i * 0.5, "end": i * 0.5 + 0.4}
            for i in range(count)
        ],
    }


def open_world(web, video=None):
    web.on("GET", f"{YT_API}/videos", video or video_item())
    web.on("GET", f"{YT_API}/commentThreads", COMMENTS)
    web.on(
        "GET",
        "https://www.youtube.com/oembed",
        {"title": "oEmbed title", "author_name": "oEmbed channel"},
    )
    web.on("POST", GEMINI, gemini)
    web.on("POST", COUNT, {"promptTokensDetails": [{"modality": "AUDIO", "tokenCount": 911 * 32}]})
    web.on("POST", f"{SARVAM}", sarvam_words())
    return web


class SarvamBatch:
    """Sarvam's five-step batch API, counting what would be billed."""

    def __init__(self, web, result=None):
        self.created, self.started, self.state = 0, 0, "Accepted"
        self.result = result or sarvam_words()
        self.on_status = lambda: None
        web.on("POST", f"{SARVAM}/job/v1", self.create)
        web.on(
            "POST",
            f"{SARVAM}/job/v1/upload-files",
            self.links("upload_urls", "https://storage.test/in"),
        )
        web.on(
            "POST",
            f"{SARVAM}/job/v1/download-files",
            self.links("download_urls", "https://storage.test/out"),
        )
        web.on("POST", f"{SARVAM}/job/v1/job-", self.start)
        web.on("GET", f"{SARVAM}/job/v1/job-", self.status)
        web.on("PUT", "https://storage.test/in", httpx.Response(201))
        web.on("GET", "https://storage.test/out", lambda _r: self.result)

    def create(self, _request):
        self.created += 1
        return {"job_id": f"job-{self.created}"}

    def links(self, field, url):
        return lambda request: {
            field: {name: {"file_url": url} for name in json.loads(request.content)["files"]}
        }

    def start(self, _request):
        self.started += 1
        self.state = "Completed"
        return {}

    def status(self, _request):
        self.on_status()
        return {"job_state": self.state, "job_details": [{"outputs": [{"file_name": "0.json"}]}]}


def fake_downloads(monkeypatch, clips, blocked=False, metadata=None):
    """yt-dlp without the network: metadata and downloads come from local files."""
    asked = []

    def fail():
        raise LucidError(422, "blocked", "YouTube blocked this server from downloading the video.")

    def download(kind):
        def run(url, folder, tick=None):
            asked.append((kind, url))
            if blocked:
                fail()
            folder.mkdir(parents=True, exist_ok=True)
            source = clips["video" if kind == "video" else "talk"]
            return shutil.copy(source, folder / source.name) and folder / source.name

        return run

    def captions(url, _folder):
        asked.append(("captions", url))
        return fail() if blocked else None

    monkeypatch.setattr(ytdlp, "download_audio", download("audio"))
    monkeypatch.setattr(ytdlp, "download_video", download("video"))
    monkeypatch.setattr(ytdlp, "captions", captions)
    monkeypatch.setattr(ytdlp, "metadata", lambda url: metadata if metadata else fail())
    return asked
