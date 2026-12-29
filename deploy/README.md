# Deploy templates

Templates for one Linux server behind nginx. Nothing here has been deployed yet: the paths assume a user called `agent` and a checkout at `/home/agent/apps/lucid`.

| File | What it is | Listens on | Memory limit |
| --- | --- | --- | --- |
| `lucid-api.service` | Web app and API | 127.0.0.1:8085 | 512 MB |
| `lucid-worker.service` | Downloads, transcripts, summaries | nothing | 1280 MB |
| `bgutil-pot.service` | PO token server for yt-dlp | 127.0.0.1:4416 | 384 MB |
| `setup-warp-proxy.sh` | Cloudflare WARP as a local proxy | 127.0.0.1:40000 | |
| `nginx-lucid.conf.example` | HTTPS site | 80, 443 | |

## Order of work

1. `cd backend && uv sync --no-dev`, and `pnpm install && pnpm build` at the root.
2. Create `backend/data`. The services can write there and nowhere else.
3. Copy `.env.example` to `.env`, `chmod 600 .env`, and fill in the sign-in block. In hosted mode the API stops with the names of any missing values.
4. Install the units, then `curl -s http://127.0.0.1:8085/api/health`. Expect `"ok":true` and `"worker_alive":true`.
5. Install the nginx site, run `sudo nginx -t`, reload.

`setup-warp-proxy.sh` is optional. Read its header first: a wrong WARP mode takes over the server's routes and cuts SSH.

## Getting past YouTube's bot check

Measured on 2026-12-28 on a Hetzner CX33 in Helsinki, with yt-dlp using no cookies and no account:

| Route | Videos that downloaded |
| --- | --- |
| Hetzner address | 0 of 10 |
| WARP Helsinki, IPv4 and IPv6 | 0 of 10 |
| Home connection | worked at once |

The server routes stopped at "Sign in to confirm you're not a bot", before a PO token was asked for, so `bgutil-pot` and WARP do not fix it on their own. Lucid therefore gets a YouTube video in this order:

1. Title, channel, description, chapters and comments from oEmbed and the YouTube Data API. Comments are kept for 30 days at most.
2. Transcript and summary from Gemini, which reads the YouTube address itself. Nothing is downloaded.
3. Audio through yt-dlp, using `LUCID_YTDLP_PROXY_URL` when it is set. With a residential or ISP proxy this is the route to use; `socks5h://127.0.0.1:40000` is WARP.
4. A file you upload, sent in pieces that resume after a dropped connection.

Cookies are never used.

## What was installed on that server

- `warp-svc` in proxy mode on 127.0.0.1:40000. Routes and DNS were the same before and after.
- Deno 2.9.10 at `/usr/local/bin/deno`.
- `bgutil-pot.service` v2.0.2, code in `/opt/bgutil-pot`.
- The yt-dlp plugin at `/home/agent/.config/yt-dlp/plugins/bgutil-ytdlp-pot-provider.zip`. Lucid runs yt-dlp with an empty home folder, so `LUCID_YTDLP_PLUGIN_DIR` has to name that folder.
