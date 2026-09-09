"""Import a contact list and generate one private link per contact.

Usage:
    python -m pdftrack.contacts contacts.csv --base-url https://deck.carved-sa.com

contacts.csv columns (header required): name, phone, company
    phone in international format without "+" or spaces, e.g. 9665xxxxxxxx

Writes out/links.csv with, per contact:
    token, name, phone, company, link, whatsapp   (whatsapp = wa.me link with the message prefilled)

Re-running is safe: a contact keeps the same token if the phone number matches.
"""
from __future__ import annotations

import argparse
import csv
import os
import secrets
import sys
from urllib.parse import quote

from . import db

DEFAULT_MESSAGE = (
    "Hi {first_name}, this is CARVED, a branding agency based in Riyadh.\n\n"
    "We put together our 2026 credentials, with work we think is relevant to {company}:\n"
    "{link}\n\n"
    "Happy to walk you through it whenever suits you."
)


def clean_phone(raw: str) -> str:
    digits = "".join(ch for ch in (raw or "") if ch.isdigit())
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith("05") and len(digits) == 10:  # local Saudi mobile -> intl
        digits = "966" + digits[1:]
    return digits


def import_contacts(csv_path: str, base_url: str, out_path: str, message_template: str) -> list[dict]:
    base_url = base_url.rstrip("/")
    rows_out = []
    with open(csv_path, newline="", encoding="utf-8-sig") as f, db.connect() as conn:
        reader = csv.DictReader(f)
        for row in reader:
            name = (row.get("name") or "").strip()
            if not name:
                continue
            phone = clean_phone(row.get("phone", ""))
            company = (row.get("company") or "").strip()

            token = db.token_for_phone(conn, phone) if phone else None
            if not token:
                token = secrets.token_urlsafe(6)  # 8 chars, e.g. "kX9_2fQa"
            db.upsert_contact(conn, token, name, phone, company)

            link = f"{base_url}/d/{token}"
            msg = message_template.format(
                name=name, first_name=name.split()[0], company=company or "your team", link=link
            )
            wa = f"https://wa.me/{phone}?text={quote(msg)}" if phone else ""
            rows_out.append(
                {"token": token, "name": name, "phone": phone, "company": company, "link": link, "whatsapp": wa}
            )

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["token", "name", "phone", "company", "link", "whatsapp"])
        w.writeheader()
        w.writerows(rows_out)
    return rows_out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv")
    ap.add_argument("--base-url", default=os.environ.get("PDFTRACK_BASE_URL", "http://localhost:8000"))
    ap.add_argument("--out", default=os.path.join("out", "links.csv"))
    ap.add_argument("--message", help="path to a text file with the WhatsApp message template")
    args = ap.parse_args(argv)

    template = DEFAULT_MESSAGE
    if args.message:
        with open(args.message, encoding="utf-8") as f:
            template = f.read()

    rows = import_contacts(args.csv, args.base_url, args.out, template)
    print(f"{len(rows)} contacts -> {args.out}", file=sys.stderr)
    for r in rows[:5]:
        print(f"  {r['name']:<24} {r['link']}")
    if len(rows) > 5:
        print(f"  ... {len(rows) - 5} more in {args.out}")


if __name__ == "__main__":
    main()
