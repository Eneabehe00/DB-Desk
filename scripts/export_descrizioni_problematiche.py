import csv
import re
from pathlib import Path

import pymysql

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "exports" / "descrizioni_problematiche.csv"

# Diari giornalieri di assistenza, non segnalazioni di una problematica.
DIARY_RE = re.compile(
    r"^(assistenza|assistenza tecnica|assistenza e\b|assistenza ed\b|"
    r"assistenza,|assistenza software|learning,)",
    re.IGNORECASE,
)


def is_diary(titolo):
    t = (titolo or "").strip()
    return bool(DIARY_RE.match(t))


def main():
    conn = pymysql.connect(
        host="localhost",
        user="root",
        password="root",
        database="dbdesk",
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
    )
    cur = conn.cursor()
    cur.execute(
        """
        SELECT t.numero_ticket, t.titolo, t.descrizione, t.note_interne,
               t.stato, t.categoria, t.created_at,
               c.ragione_sociale AS cliente
        FROM tickets t
        JOIN clienti c ON c.id = t.cliente_id
        ORDER BY t.created_at, t.id
        """
    )
    rows = [r for r in cur.fetchall() if not is_diary(r["titolo"])]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "numero_ticket",
        "data",
        "cliente",
        "titolo",
        "descrizione_problematica",
        "risoluzione_problematica",
        "stato",
        "categoria",
    ]
    with OUT.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, delimiter=";")
        w.writeheader()
        for r in rows:
            created = r["created_at"]
            w.writerow({
                "numero_ticket": r["numero_ticket"],
                "data": created.strftime("%Y-%m-%d %H:%M") if created else "",
                "cliente": r["cliente"] or "",
                "titolo": (r["titolo"] or "").replace("\r\n", "\n").replace("\r", "\n"),
                "descrizione_problematica": (r["descrizione"] or "").replace("\r\n", "\n").replace("\r", "\n"),
                "risoluzione_problematica": (r["note_interne"] or "").replace("\r\n", "\n").replace("\r", "\n"),
                "stato": r["stato"] or "",
                "categoria": r["categoria"] or "",
            })
    with_res = sum(1 for r in rows if (r["note_interne"] or "").strip())
    print(f"scritti {len(rows)} ticket, con risoluzione {with_res}")
    print(OUT)


if __name__ == "__main__":
    main()
