# Lucid

Lucid turns a long YouTube or X video into key ideas, a summary you can click through, what viewers said, and a transcript in Tamil, Hindi, Sanskrit or English, all beside the playing video. It is a web app you run yourself with your own model keys.

Version 2 is not deployed yet. The previous version (tag `v1-archive`) is still live at [kural.pragnyalabs.com](https://kural.pragnyalabs.com).

![A talk open in Lucid: the YouTube player with a map of its speech, the original and faster versions with their lengths, and the summary beside it](docs/screenshots/video-light.webp)

| Homepage, dark | Transcript |
| --- | --- |
| ![Homepage with a real talk playing beside its insights](docs/screenshots/home-dark.webp) | ![Transcript with buttons for Codemix, Native, Translit and English](docs/screenshots/transcript-dark.webp) |

![Homepage, a video and library search on a phone](docs/screenshots/phone.webp)

<img src="docs/screenshots/car-phone.webp" width="300" alt="Car Listen on a phone: the current line in large Tamil letters above big play and skip buttons">

## Why

An hour-long discourse in mixed Tamil and English is hard to skim. YouTube's captions garble the Sanskrit, and most summarizers assume the talk is in English and hide which model they used and what it cost. Lucid keeps the languages as spoken, links each point to its moment in the video, and shows the price before it spends.

## What it does

- Insights, summary, viewer comments and transcript sit in four tabs beside the player. Clicking a time jumps the video there.
- For talks in Indian languages the transcript has four views: as spoken, in the original script, in Latin letters, and in English.
- You can ask a question about a talk. The answer cites the moments it came from.
- Library search covers titles and everything said.
- Natural Pace shortens the pauses while you watch and plays the words a little faster, in the speaker's own voice. Chanting and music keep their speed.
- One button makes a faster MP4, or an audio file for the car at an even volume. You can switch between the original and the faster file at the same moment of the talk.
- Car Listen is a phone player with large buttons. Saved episodes play without a connection, and pinned ones appear in a private podcast feed.
- You choose the model for each video: Gemini, Claude, GPT, or a local model through Ollama or LM Studio.
- Steps over $0.25 ask first, and spending stops at $15 a month. You can change both limits.
- Files upload in pieces and carry on after a dropped connection.
- Presets remember the speed, the model and the instructions for a channel. A change made on one video stays with that video.
- Dark and light themes, keyboard control, and passkey sign-in.

## How it works

```mermaid
flowchart LR
    A[Video address] --> B[Title, chapters, comments]
    U[Your own file] --> D
    A --> C{Transcript}
    C --> E[Captions]
    C --> G[Gemini reads the video address]
    C --> D[Sarvam listens to the audio]
    B --> M[The model you picked]
    E --> M
    G --> M
    D --> M
    M --> R[Insights, summary, answers]
```

Gemini can read a public YouTube video from its address, so most videos need no download. When audio is needed, yt-dlp fetches it without cookies or an account. YouTube refuses that from most server addresses, and then you can set a proxy or upload the file. [deploy/README.md](deploy/README.md) has the measurements.

## Quick start

You need Node 22 or newer, [pnpm](https://pnpm.io), [uv](https://docs.astral.sh/uv/), ffmpeg and yt-dlp.

```sh
git clone https://github.com/sreenivasanac/lucid.git && cd lucid
pnpm install && pnpm build
cp .env.example .env
(cd backend && uv run lucid-hash-password)
```

Put your email and the printed line in `.env`, along with at least one model key. `GEMINI_API_KEY` alone covers public YouTube videos. Then start the two processes, each in its own terminal:

```sh
cd backend && uv run lucid-api
cd backend && uv run lucid-worker
```

Open http://localhost:8085 in Chrome and sign in. Safari can refuse the sign-in cookie on a plain `http://localhost` address.

## Status

Working: everything listed above, on a computer you own.

Planned: dubbing with Fish Audio and Sarvam voices, playlists, and a Chrome extension. The dubbed audio sample on the homepage was made for it; the app cannot make one yet.

Known gaps:

- X videos have no comments tab, because X offers no free way to read replies.
- Private, members-only and age-restricted videos cannot be read from their address. Upload the file instead.
- Unlisted videos are refused. Lucid only opens public links.
- Finding the pauses needs the talk's audio. For a video Gemini read from its address, Lucid downloads the audio when you ask for the pauses, and YouTube may refuse that download on a server.
- Beside YouTube's own player Natural Pace can only use YouTube's speeds and jump over pauses of 1.5 seconds or more. An X video shown in X's player keeps its own pace. The faster MP4 works for both.
- One person chanting without instruments sounds like speech to Lucid, so it is sped up too. Turn the speed down for those talks.
- Podcast apps can only read the feed from an address they can reach, so on your own computer use Car Listen.
- One person per installation.

## Your data

Videos, transcripts and answers stay in a SQLite database and a media folder on your machine. Lucid sends transcripts only to the provider whose model you picked. Audio goes to Gemini or Sarvam to be written down, whichever you have a key for, even when you picked another model. Video addresses go to YouTube, X and Gemini. Keys you save in Settings are encrypted, and the page never gets them back. Anyone with the podcast link can play the pinned episodes until you replace the link in Settings. Fetched and rendered files share 4 GB, and the oldest go first; your uploads and pinned episodes stay. YouTube comments are refreshed or deleted after 30 days.

## Development

```sh
pnpm test:web && pnpm typecheck && pnpm deadcode
pnpm test:backend && (cd backend && uv run ruff check .)
pnpm e2e      # starts Lucid on test data, without any keys
```

[PRODUCT.md](PRODUCT.md) says who it is for, [DESIGN.md](DESIGN.md) holds the visual rules, and [docs/DESIGN_PLAN.md](docs/DESIGN_PLAN.md) the full plan.

## Credits

Speech detection is [pysilero-vad](https://github.com/rhasspy/pysilero-vad), PO tokens come from [bgutil-ytdlp-pot-provider](https://github.com/Brainicism/bgutil-ytdlp-pot-provider), and downloads from [yt-dlp](https://github.com/yt-dlp/yt-dlp). The talks on the homepage belong to Dushyanth Sridhar, Swami Sarvapriyananda and Andrej Karpathy, and play from YouTube.

MIT licence.
