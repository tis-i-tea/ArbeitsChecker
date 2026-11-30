"""Prueft taeglich die ITM-Seite auf neue INTERNE Bachelor-/Masterarbeiten
und schickt bei neuen Themen eine E-Mail (Titel + Betreuer + Link)."""

import json
import os
import smtplib
import sys
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

URL = "https://www.itm.kit.edu/cm/5742.php"
SEEN_FILE = Path("seen.json")


def parse_topics(html):
    """Liest die Tabelle 'Interne Bachelor-/Masterarbeiten' aus dem HTML."""
    soup = BeautifulSoup(html, "html.parser")

    table = None
    marker = soup.find(string=lambda t: t and "Interne Bachelor" in t)
    if marker is not None:
        table = marker.find_parent("table") or marker.find_next("table")
    if table is None:
        # Fallback: erste Tabelle der Seite (das ist die der internen Arbeiten)
        table = soup.find("table")
    if table is None:
        return []

    topics = []
    for row in table.find_all("tr"):
        cells = row.find_all(["td", "th"])
        if len(cells) < 3:
            continue
        title = cells[0].get_text(" ", strip=True)
        if not title or title == "Titel":  # Kopfzeile ueberspringen
            continue
        link_tag = cells[0].find("a")
        link = urljoin(URL, link_tag["href"]) if link_tag and link_tag.get("href") else URL
        topics.append(
            {
                "title": title,
                "type": cells[1].get_text(" ", strip=True),
                "supervisor": cells[2].get_text(" ", strip=True),
                "link": link,
            }
        )
    return topics


def fetch_topics():
    response = requests.get(
        URL, timeout=30, headers={"User-Agent": "Mozilla/5.0 (thesis-topic-watcher)"}
    )
    response.raise_for_status()
    return parse_topics(response.text)


def send_mail(subject, body):
    host = os.environ.get("SMTP_HOST") or "smtp.gmail.com"
    port = int(os.environ.get("SMTP_PORT") or 587)
    user = os.environ["SMTP_USER"]
    password = os.environ["SMTP_PASSWORD"]
    to = os.environ["MAIL_TO"]

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = user
    msg["To"] = to
    msg.set_content(body)

    with smtplib.SMTP(host, port, timeout=30) as server:
        server.starttls()
        server.login(user, password)
        server.send_message(msg)


def main():
    topics = fetch_topics()
    if not topics:
        # Seite hat sich vermutlich geaendert -> Lauf als fehlgeschlagen markieren,
        # damit GitHub dich per Mail warnt (und seen.json nicht ueberschrieben wird).
        print("FEHLER: Keine Themen gefunden. Hat sich die Seite geaendert?")
        sys.exit(1)

    first_run = not SEEN_FILE.exists()
    seen = json.loads(SEEN_FILE.read_text(encoding="utf-8")) if not first_run else {}

    new_topics = [t for t in topics if t["title"] not in seen]
    if not new_topics:
        print(f"Nichts Neues ({len(topics)} interne Themen bekannt).")
        return

    lines = []
    for t in new_topics:
        lines.append(f"Titel: {t['title']}")
        lines.append(f"Betreuer: {t['supervisor']}")
        lines.append(f"Typ: {t['type']}")
        lines.append(f"Link: {t['link']}")
        lines.append("")
    lines.append(f"Alle offenen Arbeiten: {URL}")
    body = "\n".join(lines)

    if first_run:
        subject = f"Themen-Check gestartet: {len(new_topics)} aktuelle interne Arbeiten"
        body = "Das ist der erste Lauf. Das sind die aktuell vorhandenen Themen:\n\n" + body
    elif len(new_topics) == 1:
        subject = f"Neue interne Abschlussarbeit: {new_topics[0]['title']}"
    else:
        subject = f"{len(new_topics)} neue interne Abschlussarbeiten am ITM"

    # Erst senden, dann speichern: Schlaegt der Versand fehl, wird morgen erneut versucht.
    send_mail(subject, body)

    for t in new_topics:
        seen[t["title"]] = {"supervisor": t["supervisor"], "link": t["link"]}
    SEEN_FILE.write_text(json.dumps(seen, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(new_topics)} neue Themen gemeldet.")


if __name__ == "__main__":
    main()
