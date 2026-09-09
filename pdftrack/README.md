# pdftrack — the credentials deck as a tracked website

Turns `CARVED_BRANDING_CREDENTIALS_2026.pdf` (154 pages) into a mobile-friendly
web page, gives every contact a **private link**, and shows you who opened it,
how many times, how long they stayed, and **which pages they actually read**.

Built for sending over WhatsApp: the link gets a proper preview card (cover
image + title), the page loads fast on a phone, and WhatsApp's own preview
fetch is filtered out so it is never counted as an open.

## بالعربي باختصار

- كل جهة اتصال تحصل على رابط خاص بها مثل `https://deck.carved-sa.com/d/kX9_2fQa`
- ترسله على واتساب (يوجد رابط `wa.me` جاهز بالرسالة لكل شخص في `out/links.csv`)
- لوحة المتابعة `/dashboard` تعرض: من فتح، كم مرة، كم دقيقة، كم صفحة قرأ، وأي صفحة وصل إليها، ومن ضغط زر واتساب أو الإيميل
- تجاهل تلقائي لمعاينة واتساب حتى لا تُحسب فتحة وهمية

---

## How it works

| Piece | File | What it does |
|---|---|---|
| Render | `render.py` | PDF → one JPEG per page in `static/pages/` + cover for the link preview |
| Contacts | `contacts.py` | CSV of contacts → private link + prefilled WhatsApp message per contact |
| Viewer | `app.py` → `/d/<token>` | The deck, scrolling page by page, with WhatsApp / Email buttons |
| Tracking | `/api/track` | The viewer sends a beacon every 10 s: which page is on screen and for how long |
| Dashboard | `/dashboard` | Table per contact, per-page attention chart, per-contact detail, CSV export |
| Storage | `db.py` | SQLite at `data/pdftrack.db` |

What gets recorded per contact:

- **Opens** (one per browser session; a refresh does not double count)
- **First / last open**, device, IP
- **Seconds per page**, counted only while the tab is visible and the person is not idle
- **Pages read** (≥ 1 s on screen) and the **furthest page reached**
- **Button clicks**: WhatsApp, Email
- **Previews**: WhatsApp / social bots fetching the link (shown as "delivered", not as an open)

## Setup

```bash
pip install -r pdftrack/requirements.txt

# 1. Render the deck (once, ~10 s). Re-run whenever the PDF changes.
python -m pdftrack.render CARVED_BRANDING_CREDENTIALS_2026.pdf

# 2. Import contacts and generate links
#    contacts.csv columns: name, phone, company   (phone: 9665xxxxxxxx, 05xxxxxxxx or +966 ...)
cp pdftrack/contacts.example.csv contacts.csv     # edit it
python -m pdftrack.contacts contacts.csv --base-url https://deck.carved-sa.com
#    -> out/links.csv : token, name, phone, company, link, whatsapp (wa.me link with message prefilled)

# 3. Run
export PDFTRACK_BASE_URL=https://deck.carved-sa.com
export PDFTRACK_DASH_PASSWORD=choose-a-strong-password
gunicorn -w 2 -b 0.0.0.0:8000 pdftrack.app:app
```

Open `https://deck.carved-sa.com/dashboard` (any username, the password above).

### Sending

Open `out/links.csv`, click the `whatsapp` cell for a contact: WhatsApp opens the
chat with the message and their private link already typed. Send. Repeat.
Personal one-to-one messages land far better than broadcasts and keep your
number safe.

To change the message, put your own text in a file and pass `--message my.txt`.
Placeholders: `{name}`, `{first_name}`, `{company}`, `{link}`.

Re-running `contacts.py` is safe: a contact keeps the same link as long as the
phone number is the same, so you can add people to the CSV over time.

There is also a generic link, `/d/public`, for Instagram bio, email signature,
etc. It is tracked under the name "Public link".

### Configuration (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `PDFTRACK_BASE_URL` | `http://localhost:8000` | Public URL, used in links and the preview image |
| `PDFTRACK_DASH_PASSWORD` | *(unset = dashboard disabled)* | Password for `/dashboard` |
| `PDFTRACK_WHATSAPP` | `966537611133` | Number the "Chat on WhatsApp" button opens |
| `PDFTRACK_EMAIL` | `Info@carved-sa.com` | Address the "Email" button opens |
| `PDFTRACK_SITE_URL` | `https://carved-sa.com` | Used on the 404 page |
| `PDFTRACK_TITLE` / `PDFTRACK_DESCRIPTION` | CARVED — Credentials 2026 / … | Text on the WhatsApp preview card |
| `PDFTRACK_DB` | `data/pdftrack.db` | SQLite path |
| `PORT` | `8000` | Port when running `python -m pdftrack.app` |

## Deploying

Any host that runs Python works. Cheapest reliable options:

- **A small VPS** (Hetzner, DigitalOcean, ~$5/month): install Python, run
  gunicorn behind Caddy or nginx with HTTPS, point `deck.carved-sa.com` at it.
  Back up `data/pdftrack.db`; that is the only state.
- **Render / Railway / Fly.io**: build command `pip install -r pdftrack/requirements.txt`,
  start command `gunicorn -b 0.0.0.0:$PORT pdftrack.app:app`, and attach a
  persistent disk for `data/`. Run the render and contacts steps locally and
  commit or upload `pdftrack/static/pages/` (about 14 MB).

HTTPS is required: WhatsApp will not show a preview card for plain `http://`.

## Notes and limits

- Seconds-per-page is measured from what is on screen, so it is honest but not
  perfect: someone who leaves the tab open on their desk stops counting after
  90 s of no scrolling or touching.
- A contact who forwards their link to a colleague shows up as extra opens on
  the same name, with a different device in the detail view.
- The deck is confidential per its own cover; links are unguessable
  (8 random characters) and the pages are `noindex`, but anyone with a link
  can open it. Delete a contact row from the database to kill a link.
- If you later change the PDF, re-run `render.py`; page numbers in old
  statistics refer to the old layout.
