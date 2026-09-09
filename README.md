# Telegram GEX Channel Scraper

Scrape, archive, and analyze a Telegram trading channel that posts **Gamma
Exposure (GEX)** strategy content as a mix of **text**, **chart images**, and
**voice notes**. Built for monitoring [t.me/FAHAD_GAMMA1](https://t.me/FAHAD_GAMMA1).

It will:

1. **Scrape** the full channel history (text, images, voice/audio, documents).
2. **Monitor** the channel live for new posts.
3. **Transcribe** voice notes to text (OpenAI Whisper API).
4. **Analyze** each post into structured GEX signals — tickers, call/put walls,
   gamma flip, sentiment, and trade ideas — using Claude.

Everything is stored in a local **SQLite** database (`data/gex.db`) with media
files under `data/media/`.

---

## How it works

| Component | File | Purpose |
|-----------|------|---------|
| Telegram client | `gexscraper/client.py` | MTProto login via Telethon (user account) |
| History backfill | `gexscraper/backfill.py` | Pull all past messages, resumable |
| Live monitor | `gexscraper/monitor.py` | Ingest new messages in real time |
| Media | `gexscraper/media.py` | Classify + download photos / voice / docs |
| Transcription | `gexscraper/transcribe.py` | Voice `.ogg` → text (Whisper) |
| Analysis | `gexscraper/analyzer.py` | Text/transcript → structured GEX JSON (Claude) |
| Storage | `gexscraper/db.py` | SQLite: `messages`, `transcripts`, `analysis` |

> **Why a user account (Telethon) and not a bot?** A Telegram *bot* can only
> read a channel it is an admin of. To read the full history of a public channel
> you don't own, you log in with your own account via MTProto.

---

## Setup

Requires **Python 3.10+** and (for local audio handling) **ffmpeg** installed if
you later switch to local transcription. The hosted Whisper API path used here
does not need ffmpeg.

```bash
pip install -r requirements.txt
cp .env.example .env
```

Fill in `.env`:

- **`TG_API_ID` / `TG_API_HASH`** — create at <https://my.telegram.org> →
  *API development tools*.
- **`TG_PHONE`** — your phone in international format (e.g. `+9665…`).
- **`OPENAI_API_KEY`** — for voice-note transcription.
- **`ANTHROPIC_API_KEY`** — for GEX analysis (`ANTHROPIC_MODEL` defaults to
  `claude-sonnet-4-6`).

---

## Usage

```bash
# 1. One-time login (sends you a code in Telegram; creates data/gex.session)
python main.py auth

# 2. Download the entire channel history + media (resumable; re-run to continue)
python main.py backfill
#    options: --limit N   --no-media

# 3. Transcribe all stored voice notes
python main.py transcribe

# 4. Extract structured GEX signals from text + transcripts
python main.py analyze

# 5. Keep watching the channel live (auto transcribes + analyzes new posts)
python main.py monitor

# Inspect / export
python main.py stats
python main.py export out.json
```

A typical first run: `auth` → `backfill` → `transcribe` → `analyze`, then leave
`monitor` running.

---

## Data model

`messages` — one row per Telegram post (id, date, kind, text, media path, mime).
`transcripts` — Whisper text for each voice/audio message.
`analysis` — per message: `tickers[]`, `sentiment`, `gex_levels{call_wall,
put_wall, gamma_flip, key_support, key_resistance, regime}`, `signals[]`
(ticker, direction, instrument, entry/target/stop, note), `summary`.

Query example:

```sql
SELECT m.date, a.tickers, a.sentiment, a.summary
FROM analysis a JOIN messages m ON m.id = a.message_id
ORDER BY m.date DESC LIMIT 20;
```

---

## Running long-term

The scraper holds a Telegram session and should run somewhere always-on (your
own machine, a VPS, or a small cloud box) — not an ephemeral CI container. Run
`monitor` under a process manager (systemd, `tmux`, `pm2`, Docker) so it stays
connected and keeps enriching the database.

## Notes & etiquette

- This reads a channel you can already view; it does not bypass any access
  controls. Use the collected content for your own analysis.
- Keep `.env` and the `*.session` file private — the session grants access to
  your Telegram account. Both are git-ignored.

---

## pdftrack — credentials deck as a tracked website

A second, independent tool lives in [`pdftrack/`](pdftrack/README.md): it turns
the CARVED credentials PDF into a mobile-friendly web page with one private link
per contact, and a dashboard that shows who opened it, how many times, how long,
and which pages they read. Made for WhatsApp outreach. See `pdftrack/README.md`.
