# noted!

Local-first video notes. Paste a YouTube link (or drop an audio/video/caption file) and get a timestamped transcript, an AI summary and chat from your own local model, plus one-click Markdown export into your Obsidian inbox.

No accounts, no telemetry, no cloud. Everything runs on `127.0.0.1`.

## Download (Windows)

**[Download Latest Release](https://github.com/blightedodyssey/noted/releases/latest)**

1. Download `noted-windows-x64.zip` and extract it anywhere.
2. Run `noted\noted.exe`. Your browser opens the app at `http://127.0.0.1:<port>`.

No Python, Node or build step needed. Tiers 1 and 2 work out of the box. Data lives next to the exe: `noted\data\` (database) and `noted\exports\` (Markdown). Close the console window or press Ctrl+C to stop the server. Starting `noted.exe` again while it is running just reopens the browser tab.

The packaged app does not include Tier 3 (WhisperX). See [Optional: Tier 3 speech-to-text](#optional-tier-3-speech-to-text) for the source setup.

## How it works

| Tier | Source | Cost |
| --- | --- | --- |
| 1 | `youtube-transcript-api` (official/auto captions) | seconds, no GPU |
| 2 | `yt-dlp` subtitles/auto-captions (works for many non-YouTube sites) | seconds, no GPU |
| 3 | `yt-dlp` audio download + **WhisperX** speech-to-text | minutes, GPU recommended |

- **Background tasks** run in a worker thread and are stored in SQLite, so closing the browser tab doesn't stop them. Reopening the page picks the task back up.
- **Cancel** stops the active tier cooperatively: it aborts in-flight yt-dlp downloads and stops between WhisperX chunks.
- **Checkpoints**: Tier 3 transcribes in 10-minute windows and saves progress after each one. A cancelled task, a crash or a restart resumes from the last checkpoint instead of starting over.
- **WhisperX** loads lazily on the first Tier 3 job (`medium`, `float16` on CUDA, `int8` on CPU). It unloads after 5 idle minutes (`torch.cuda.empty_cache()`). If it runs out of VRAM, it retries automatically with `medium → small → base`.

## Setup

Requirements: **Python 3.12** (recommended), Node 20+. Tier 3 additionally needs `ffmpeg` on `PATH`.

Use Python 3.12: WhisperX and torch don't yet publish wheels for the newest Python releases. Tiers 1–2 run on 3.11+, but a 3.12 venv covers all three tiers.

```bash
# backend
py -3.12 -m venv .venv         # macOS/Linux: python3.12 -m venv .venv
.venv/Scripts/activate         # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt

# optional: Tier 3 speech-to-text
pip install -r requirements-whisper.txt
# WhisperX installs a CPU-only torch; for an NVIDIA GPU, swap in the matching CUDA build:
pip install --force-reinstall torch==2.8.0 torchaudio==2.8.0 torchvision==0.23.0 \
    --index-url https://download.pytorch.org/whl/cu128
python -c "import torch; print(torch.cuda.is_available())"   # expect True

# frontend
cd frontend
npm install
npm run build                  # the backend serves frontend/dist at http://127.0.0.1:8000
cd ..

python -m backend.main         # → http://127.0.0.1:8000
```

For frontend development with hot reload, run `npm run dev` in `frontend/` (http://127.0.0.1:5173). It proxies `/api` to the backend.

> The torch versions above match WhisperX 3.8. If `pip` reports a different torch requirement, use that version with the same `cu128` index.

### Optional: Tier 3 speech-to-text

Tier 3 needs WhisperX, which is not in the packaged `noted.exe` (torch is several GB). Use the source setup above, then run `python -m backend.launcher` instead of `backend.main`. That starts the same server and opens the browser, like the exe does. Without WhisperX, a video with no captions fails with a message saying so; Tiers 1 and 2 are unaffected.

### Build the Windows exe yourself

```powershell
py -3.12 -m venv build-venv
build-venv\Scripts\activate
pip install -r requirements.txt pyinstaller==6.22.3
cd frontend; npm ci; npm run build; cd ..
pyinstaller --noconfirm noted.spec      # → dist\noted\noted.exe
```

Releases are built the same way by [`.github/workflows/release.yml`](.github/workflows/release.yml) when a `v*` tag is pushed.

## Configuration

Everything is set through environment variables. All of them are optional; see [`.env.example`](.env.example) for the full list with defaults.

| Variable | Default | Purpose |
| --- | --- | --- |
| `NOTED_API_KEY` | *(unset)* | When set, all `/api` routes except `/api/health` require the `X-API-Key` header (or `Authorization: Bearer …`). Enter it in the UI under **API key**. |
| `NOTED_OBSIDIAN_INBOX` | `./exports` | Folder that Markdown exports are written to, e.g. your vault's inbox. |
| `NOTED_LLM_BASE_URL` | `http://127.0.0.1:18434/v1` | Any OpenAI-compatible server (llama.cpp, Ollama, LM Studio, vLLM, a local router…). |
| `NOTED_LLM_MODEL` / `NOTED_LLM_API_KEY` | `local` / *(unset)* | Model name and bearer key sent to that server. |
| `NOTED_WHISPER_MODEL` | `medium` | Starting WhisperX model; downgrades on OOM. |
| `NOTED_WHISPER_IDLE_SECONDS` | `300` | Idle time before WhisperX is unloaded from VRAM. |
| `NOTED_CHECKPOINT_SECONDS` | `600` | Tier 3 chunk / checkpoint size. |
| `NOTED_HOST` / `NOTED_PORT` | `127.0.0.1` / `8000` | Bind address. |
| `NOTED_DATA_DIR` / `NOTED_DB_PATH` | `./data` / `./data/noted.sqlite` | SQLite database, uploads and temporary audio. |

## Security notes

- Binds to `127.0.0.1` by default. Zero-auth is intended for a single local user.
- A `TrustedHost` check (`NOTED_ALLOWED_HOSTS`) blocks DNS-rebinding attacks from web pages.
- If you bind to another interface, **set `NOTED_API_KEY`** and add the host name to `NOTED_ALLOWED_HOSTS`.
- Only `http(s)` URLs are accepted. Uploads are size-capped (`NOTED_MAX_UPLOAD_MB`), extension-checked and stored under random names. Exports can't escape the export folder.
- Deleting a task is a soft delete (`deleted = 1`); the row stays in SQLite.

## API

| Method | Path | |
| --- | --- | --- |
| `GET` | `/api/health` | status (always open) |
| `GET/POST` | `/api/tasks` | list / ingest `{ "url": "…" }` |
| `POST` | `/api/tasks/upload` | multipart `file` (audio/video or `.vtt`/`.srt`) |
| `GET/DELETE` | `/api/tasks/{id}` | fetch / soft-delete |
| `POST` | `/api/tasks/{id}/cancel` · `/retry` | cancel / resume from checkpoint |
| `POST` | `/api/tasks/{id}/summary` | generate summary |
| `GET/POST` | `/api/tasks/{id}/chat` | history / ask `{ "question": "…" }` |
| `POST` | `/api/tasks/{id}/export` | write Markdown to `NOTED_OBSIDIAN_INBOX` |

## Development

```bash
python -m pytest                 # backend tests (no network, no GPU needed)
cd frontend && npm run lint && npm run build
```

Theming: every colour is a CSS custom property (`--noted-surface`, `--noted-accent`, …) in `frontend/src/index.css`. Override them under a `[data-theme="…"]` selector to add a theme.

## License

[MIT](LICENSE)
