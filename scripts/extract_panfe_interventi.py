#!/usr/bin/env python
"""Estrae tutti gli interventi PANFE da ticket DB + report PDF giornalieri."""
import json
import os
import re
from pathlib import Path

import pymysql
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIRS = [
    ROOT / "uploads" / "docs" / "altro" / "report_ticket",
    ROOT / "uploads" / "attachments",
]
KEYWORDS = [
    r"panfe",
    r"pan\s*fe",
    r"pan\-fe",
]
KEYWORD_RE = re.compile("|".join(KEYWORDS), re.IGNORECASE)


def db_connect():
    return pymysql.connect(
        host="localhost",
        user="root",
        password="root",
        database="dbdesk",
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
    )


def find_clients(cur):
    cur.execute(
        """
        SELECT id, ragione_sociale, indirizzo, citta, provincia, note
        FROM clienti
        WHERE ragione_sociale LIKE %s
           OR ragione_sociale LIKE %s
           OR note LIKE %s
           OR note LIKE %s
        ORDER BY ragione_sociale
        """,
        ("%PANFE%", "%panfe%", "%PANFE%", "%panfe%"),
    )
    clients = cur.fetchall()
    if clients:
        return clients
    # fallback: cerca pan / panificio / simili
    cur.execute(
        """
        SELECT id, ragione_sociale, indirizzo, citta, provincia, note
        FROM clienti
        WHERE ragione_sociale LIKE %s
           OR ragione_sociale LIKE %s
           OR ragione_sociale LIKE %s
        ORDER BY ragione_sociale
        """,
        ("%pan%", "%PAN%", "%Panificio%"),
    )
    return cur.fetchall()


def fetch_tickets_by_client(cur, client_ids):
    if not client_ids:
        return []
    placeholders = ",".join(["%s"] * len(client_ids))
    cur.execute(
        f"""
        SELECT t.id, t.numero_ticket, t.titolo, t.descrizione, t.stato, t.categoria,
               t.tipo_operazione, t.priorita, t.note_interne, t.criticita_rilevate,
               t.attivita_non_concluse, t.tags,
               t.created_at, t.updated_at, t.ora_inizio_lavoro, t.ora_fine_lavoro,
               t.data_ora_intervento_stimato, t.resolved_at, t.closed_at,
               t.tempo_impiegato, c.ragione_sociale AS cliente,
               c.indirizzo, c.citta, c.provincia,
               u.username AS assegnato, u2.username AS creato_da
        FROM tickets t
        JOIN clienti c ON c.id = t.cliente_id
        LEFT JOIN users u ON u.id = t.assigned_to_id
        LEFT JOIN users u2 ON u2.id = t.created_by_id
        WHERE t.cliente_id IN ({placeholders})
        ORDER BY COALESCE(t.ora_inizio_lavoro, t.created_at)
        """,
        client_ids,
    )
    return cur.fetchall()


def fetch_tickets_by_text(cur, exclude_ids=None):
    exclude_ids = exclude_ids or []
    cur.execute(
        """
        SELECT t.id, t.numero_ticket, t.titolo, t.descrizione, t.stato, t.categoria,
               t.tipo_operazione, t.priorita, t.note_interne, t.criticita_rilevate,
               t.attivita_non_concluse, t.tags,
               t.created_at, t.updated_at, t.ora_inizio_lavoro, t.ora_fine_lavoro,
               t.data_ora_intervento_stimato, t.resolved_at, t.closed_at,
               t.tempo_impiegato, c.ragione_sociale AS cliente,
               c.indirizzo, c.citta, c.provincia,
               u.username AS assegnato, u2.username AS creato_da
        FROM tickets t
        JOIN clienti c ON c.id = t.cliente_id
        LEFT JOIN users u ON u.id = t.assigned_to_id
        LEFT JOIN users u2 ON u2.id = t.created_by_id
        WHERE LOWER(CONCAT_WS(' ',
            t.titolo, t.descrizione, IFNULL(t.note_interne,''),
            IFNULL(t.criticita_rilevate,''), IFNULL(t.attivita_non_concluse,''),
            IFNULL(t.tags,''), c.ragione_sociale
        )) LIKE %s
        ORDER BY COALESCE(t.ora_inizio_lavoro, t.created_at)
        """,
        ("%panfe%",),
    )
    rows = cur.fetchall()
    if exclude_ids:
        rows = [r for r in rows if r["id"] not in exclude_ids]
    return rows


def fetch_comments(cur, ticket_ids):
    if not ticket_ids:
        return {}
    placeholders = ",".join(["%s"] * len(ticket_ids))
    cur.execute(
        f"""
        SELECT ticket_id, body AS content, created_at
        FROM ticket_comments
        WHERE ticket_id IN ({placeholders})
        ORDER BY created_at
        """,
        ticket_ids,
    )
    out = {}
    for r in cur.fetchall():
        out.setdefault(r["ticket_id"], []).append(r)
    return out


def serialize_dt(v):
    if v is None:
        return None
    return v.isoformat(sep=" ", timespec="minutes")


def normalize_ticket(t, source="ticket_cliente"):
    luogo_parts = [p for p in [t.get("indirizzo"), t.get("citta"), t.get("provincia")] if p]
    return {
        "fonte": source,
        "numero_ticket": t.get("numero_ticket"),
        "titolo": t.get("titolo"),
        "descrizione": t.get("descrizione"),
        "note_interne": t.get("note_interne"),
        "criticita": t.get("criticita_rilevate"),
        "attivita_non_concluse": t.get("attivita_non_concluse"),
        "stato": t.get("stato"),
        "categoria": t.get("categoria"),
        "tipo_operazione": t.get("tipo_operazione"),
        "cliente_ticket": t.get("cliente"),
        "luogo": ", ".join(luogo_parts) if luogo_parts else None,
        "assegnato": t.get("assegnato"),
        "creato_da": t.get("creato_da"),
        "data_creazione": serialize_dt(t.get("created_at")),
        "ora_inizio": serialize_dt(t.get("ora_inizio_lavoro")),
        "ora_fine": serialize_dt(t.get("ora_fine_lavoro")),
        "intervento_stimato": serialize_dt(t.get("data_ora_intervento_stimato")),
        "tempo_impiegato_min": t.get("tempo_impiegato"),
        "resolved_at": serialize_dt(t.get("resolved_at")),
    }


def extract_pdf_text(path: Path) -> str:
    try:
        reader = PdfReader(str(path))
        parts = []
        for page in reader.pages:
            txt = page.extract_text() or ""
            parts.append(txt)
        return "\n".join(parts)
    except Exception as e:
        return f"[ERRORE LETTURA PDF: {e}]"


def split_interventions(text: str):
    """Tenta di spezzare il testo report in blocchi intervento."""
    # pattern tipici nei report
    blocks = re.split(
        r"(?=\n?\s*(?:Ticket|TK\d+|Intervento|Cliente)\s*[:#]?\s*)",
        text,
        flags=re.IGNORECASE,
    )
    return [b.strip() for b in blocks if b.strip()]


def find_panfe_in_pdfs():
    results = []
    seen = set()
    for d in REPORT_DIRS:
        if not d.exists():
            continue
        for path in sorted(d.rglob("*.pdf")):
            # salta duplicati per nome base se stesso contenuto path
            key = str(path.resolve())
            if key in seen:
                continue
            seen.add(key)
            text = extract_pdf_text(path)
            if not KEYWORD_RE.search(text):
                continue
            # estrai contesto intorno a ogni match
            matches = []
            for m in KEYWORD_RE.finditer(text):
                start = max(0, m.start() - 400)
                end = min(len(text), m.end() + 800)
                ctx = text[start:end]
                matches.append(ctx)
            # anche blocchi che contengono panfe
            panfe_blocks = [b for b in split_interventions(text) if KEYWORD_RE.search(b)]
            results.append(
                {
                    "file": str(path.relative_to(ROOT)),
                    "nome": path.name,
                    "match_count": len(list(KEYWORD_RE.finditer(text))),
                    "contexts": matches[:10],
                    "blocks": panfe_blocks[:20],
                    "full_text_len": len(text),
                }
            )
    return results


def main():
    conn = db_connect()
    cur = conn.cursor()

    clients = find_clients(cur)
    print(f"=== CLIENTI TROVATI: {len(clients)} ===")
    for c in clients:
        print(f"  [{c['id']}] {c['ragione_sociale']} | {c.get('citta')} | {c.get('indirizzo')}")

    # anche lista completa clienti con "pan" per verifica
    cur.execute(
        "SELECT id, ragione_sociale FROM clienti WHERE LOWER(ragione_sociale) LIKE %s ORDER BY ragione_sociale",
        ("%pan%",),
    )
    print("\n=== CLIENTI CON 'pan' NEL NOME ===")
    for c in cur.fetchall():
        print(f"  [{c['id']}] {c['ragione_sociale']}")

    client_ids = [c["id"] for c in clients if KEYWORD_RE.search(c["ragione_sociale"] or "") or KEYWORD_RE.search(c.get("note") or "")]
    # se nessun match stretto, usa tutti quelli trovati da find_clients se ragione contiene panfe
    if not client_ids:
        client_ids = [c["id"] for c in clients if "panfe" in (c["ragione_sociale"] or "").lower()]

    tickets_client = fetch_tickets_by_client(cur, client_ids)
    tickets_text = fetch_tickets_by_text(cur, exclude_ids={t["id"] for t in tickets_client})

    print(f"\n=== TICKET CLIENTE PANFE: {len(tickets_client)} ===")
    print(f"=== TICKET CON PANFE IN TESTO (altro cliente): {len(tickets_text)} ===")

    all_ticket_ids = [t["id"] for t in tickets_client + tickets_text]
    comments = fetch_comments(cur, all_ticket_ids)

    # cerca panfe anche nei commenti di TUTTI i ticket
    cur.execute(
        """
        SELECT tc.ticket_id, tc.body AS content, tc.created_at,
               t.numero_ticket, t.titolo, t.descrizione, t.stato,
               t.ora_inizio_lavoro, t.ora_fine_lavoro, t.created_at AS t_created,
               c.ragione_sociale AS cliente, c.indirizzo, c.citta, c.provincia,
               u.username AS assegnato
        FROM ticket_comments tc
        JOIN tickets t ON t.id = tc.ticket_id
        JOIN clienti c ON c.id = t.cliente_id
        LEFT JOIN users u ON u.id = t.assigned_to_id
        WHERE LOWER(tc.body) LIKE %s
        ORDER BY tc.created_at
        """,
        ("%panfe%",),
    )
    comment_hits = cur.fetchall()
    print(f"=== COMMENTI CON PANFE: {len(comment_hits)} ===")

    # fogli tecnici su clienti PANFE o testo con panfe
    cur.execute(
        """
        SELECT f.id, f.numero_foglio, f.titolo, f.descrizione, f.stato, f.categoria,
               f.indirizzo_intervento, f.data_intervento, f.durata_intervento,
               f.note_aggiuntive, f.macchina_manuale, f.ricambio_manuale,
               f.tipo_operazione_macchine, f.created_at, f.completed_at,
               c.ragione_sociale AS cliente, u.username AS tecnico
        FROM fogli_tecnici f
        JOIN clienti c ON c.id = f.cliente_id
        LEFT JOIN users u ON u.id = f.tecnico_id
        WHERE c.ragione_sociale COLLATE utf8mb4_unicode_ci LIKE %s
        OR CONCAT_WS(' ',
            f.titolo, f.descrizione, IFNULL(f.note_aggiuntive,''),
            IFNULL(f.indirizzo_intervento,''), IFNULL(f.macchina_manuale,''),
            IFNULL(f.ricambio_manuale,''), c.ragione_sociale
        ) COLLATE utf8mb4_unicode_ci LIKE %s
        ORDER BY COALESCE(f.data_intervento, f.created_at)
        """,
        ("%panfe%", "%panfe%"),
    )
    fogli = cur.fetchall()
    print(f"=== FOGLI TECNICI PANFE: {len(fogli)} ===")

    conn.close()

    print("\n=== SCANSIONE PDF REPORT ===")
    pdf_hits = find_panfe_in_pdfs()
    print(f"PDF con menzione PANFE: {len(pdf_hits)}")
    for p in pdf_hits:
        print(f"  - {p['nome']} ({p['match_count']} match)")

    # serialize
    def dt_fix(obj):
        if hasattr(obj, "isoformat"):
            return obj.isoformat(sep=" ", timespec="minutes")
        raise TypeError

    payload = {
        "clienti": clients,
        "tickets_cliente": [normalize_ticket(t, "ticket_cliente_panfe") for t in tickets_client],
        "tickets_testo": [normalize_ticket(t, "ticket_testo_panfe") for t in tickets_text],
        "comments_by_ticket": {
            str(k): [{"content": c["content"], "created_at": serialize_dt(c["created_at"])} for c in v]
            for k, v in comments.items()
        },
        "comment_hits": [
            {
                "numero_ticket": h["numero_ticket"],
                "titolo": h["titolo"],
                "cliente": h["cliente"],
                "luogo": ", ".join([p for p in [h.get("indirizzo"), h.get("citta"), h.get("provincia")] if p]),
                "commento": h["content"],
                "commento_at": serialize_dt(h["created_at"]),
                "ora_inizio": serialize_dt(h.get("ora_inizio_lavoro")),
                "ora_fine": serialize_dt(h.get("ora_fine_lavoro")),
                "assegnato": h.get("assegnato"),
                "stato": h.get("stato"),
            }
            for h in comment_hits
        ],
        "fogli_tecnici": [{k: (v.isoformat(sep=" ", timespec="minutes") if hasattr(v, "isoformat") else v) for k, v in f.items()} for f in fogli],
        "pdf_hits": pdf_hits,
    }

    out = ROOT / "uploads" / "docs" / "altro" / "report_ticket" / "panfe_interventi_raw.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2, default=dt_fix)
    print(f"\nSalvato raw: {out}")


if __name__ == "__main__":
    main()
