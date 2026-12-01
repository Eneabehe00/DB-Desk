#!/usr/bin/env python
"""Foglio interventi BORELLO dal 01/01/2026: ticket + report, descrizioni solo Borello."""
from __future__ import annotations

import csv
import re
import unicodedata
from collections import OrderedDict, Counter
from datetime import datetime
from html import unescape
from pathlib import Path

import pymysql

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "uploads" / "docs" / "altro" / "report_ticket"
OUT_CSV = OUT_DIR / "BORELLO_interventi.csv"
OUT_MD = OUT_DIR / "BORELLO_interventi.md"
OUT_XLSX = OUT_DIR / "BORELLO_interventi.xlsx"
REPORT_DIR = OUT_DIR
CUTOFF = datetime(2026, 1, 1)
GIORNI = ["Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato", "Domenica"]
FIELDS = [
    "giorno", "data", "ora_inizio", "ora_fine", "sede_cliente", "luogo",
    "lavoro_svolto", "numero_ticket", "tecnico", "esito", "fonte", "report",
]
TARGET = "borello"


def norm(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).lower().strip()


def strip_html(s: str | None) -> str:
    if not s:
        return ""
    s = unescape(s).replace("\u200b", "")
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"</(p|div|li|h\d)\s*>", "\n", s, flags=re.I)
    s = re.sub(r"<li[^>]*>", "\n- ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def clean(s: str) -> str:
    return re.sub(r"\s+", " ", strip_html(s)).strip()


def has_borello(s: str | None) -> bool:
    return TARGET in norm(s)


def is_borello_client(s: str | None) -> bool:
    return TARGET in norm(s)


def parse_dt(s):
    if not s:
        return None
    if isinstance(s, datetime):
        return s
    s = str(s).strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%d/%m/%Y %H:%M", "%d/%m/%Y"):
        try:
            return datetime.strptime(s[:19], fmt)
        except Exception:
            continue
    return None


def time_on(base: datetime | None, hhmm: str | None):
    if not base or not hhmm:
        return None
    m = re.match(r"(\d{1,2})[:\.](\d{2})", hhmm.strip())
    if not m:
        return None
    try:
        return base.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
    except Exception:
        return None


def fmt_date(dt):
    return dt.strftime("%d/%m/%Y") if dt else ""


def fmt_time(dt):
    return dt.strftime("%H:%M") if dt else ""


def giorno(dt):
    return GIORNI[dt.weekday()] if dt else ""


def in_range(dt: datetime | None) -> bool:
    return bool(dt) and dt >= CUTOFF


SEDE_RE = re.compile(
    r"borello\s*(?:"
    r"sede|aldo\s*moro|andezeno\s*[12]?|"
    r"balangero|baldissero|cafasse|castelnuovo|castiglione\s*[12]|cavagnolo|"
    r"chieri\s*[12]|chivasso|corso\s*moncalieri|corso\s*racconigi|corso\s*regina|"
    r"corso\s*rosselli|giaveno|lanzo|matteotti|montalto(?:\s*dora)?|monte\s*rosa|"
    r"pianezza|riva\s*presso\s*chieri|rivara|robassomero|rosta|saluggia|"
    r"san\s*benigno|san\s*gillio|san\s*maurizio|san\s*mauro|san\s*raffaele(?:\s*cimena)?|"
    r"settimo|torrazza|venaria\s*[12]|verolengo|via\s*asti|via\s*avigliana|"
    r"via\s*capellina|via\s*chiesa|via\s*farinelli|via\s*giolitti|via\s*goito|"
    r"via\s*nizza|via\s*pastrengo|via\s*pilo|villanova\s*[12]|villardora"
    r")?",
    re.I,
)


def guess_sede(text: str) -> str:
    m = SEDE_RE.search(text)
    if m:
        sede = clean(m.group(0))
        if norm(sede) in ("borello",):
            return "Borello"
        return sede
    return "Borello"


# Clienti/brand NON Borello da tagliare dalle descrizioni.
# Unes/U2 restano: sono il progetto di migrazione Borello.
OTHER_CLIENT_RE = re.compile(
    r"\b(panf[eéè]|carrefour|sogegross|marel|spoto(?:\s+bakery)?|barvero|"
    r"de\s*ruvo|pawp|memphis|coalvi|"
    r"banco\s*fresco|pam\b|guttadauro|gutta\s*d['’]?auro|"
    r"che\s*pan|sigma|macellaio)\b",
    re.I,
)
OTHER_SECTION_RE = re.compile(
    r"(?:\n+\s*|\s*---+\s*|\s+\d+\.\s+|\" )"
    r"(?:#{1,3}\s*)?"
    r"(?:Panf[eéè]|Carrefour|Sogegross|Marel|Spoto|Barvero|"
    r"SOGEGROSS|PAM|Guttadauro|Il Macellaio|Che Pan|Sigma|Panetteria)\b",
    re.I,
)
STOP_FOLLOW_RE = re.compile(
    r"\b(volantino|sito web|e-mail|email|viaggio|briefing|learning|"
    r"pawp|palette|social|rientro in azienda)\b",
    re.I,
)


def only_borello_text(text: str, borello_ticket: bool = False) -> str:
    """Tieni solo il testo Borello. Se è misto e non isolabile, vuoto."""
    if not text:
        return ""
    text = text.replace("\u200b", "").strip()
    text = OTHER_SECTION_RE.split(text, maxsplit=1)[0].strip()
    text = re.sub(r"\s*---+\s*$", "", text).strip()

    mixed = bool(OTHER_CLIENT_RE.search(text))
    if borello_ticket and not mixed:
        return clean(text)

    chunks = re.split(r"(?<=[\.\!\?])\s+|\n+", text)
    keep = []
    follow = False
    for chunk in chunks:
        chunk = chunk.strip(" |")
        if not chunk:
            continue
        n = norm(chunk)
        other = bool(OTHER_CLIENT_RE.search(chunk))
        here = TARGET in n

        if here and other:
            m_other = OTHER_CLIENT_RE.search(chunk)
            before = chunk[: m_other.start()].strip(" ,;.-–—") if m_other else chunk
            m_b = re.search(r"borello.*", before, re.I)
            piece = (m_b.group(0) if m_b else before).strip(" ,;.-–—")
            if TARGET in norm(piece) and len(piece) >= 30 and not OTHER_CLIENT_RE.search(piece):
                keep.append(piece)
            follow = False
            continue

        if here and not other:
            pos = n.find(TARGET)
            if pos > 80 and len(chunk) > 180:
                m = re.search(r"borello[^.]*", chunk, re.I)
                tail = (m.group(0) if m else "").strip()
                if tail and len(tail) >= 40:
                    keep.append(tail)
                follow = False
                continue
            keep.append(chunk)
            follow = True
            continue

        if follow and not other:
            if STOP_FOLLOW_RE.search(chunk) and TARGET not in n:
                follow = False
                continue
            keep.append(chunk)
            continue
        follow = False

    result = clean(" ".join(keep))
    result = re.sub(r"^\s*\d{1,2}[:\.]\d{2}\s*[|–—-]?\s*", "", result)
    result = re.sub(r"\s*[-–—]?\s*C\)\s*Tempi stimati.*$", "", result, flags=re.I | re.S)
    result = re.sub(r"\s*Trasmissione:.*$", "", result, flags=re.I | re.S)
    result = re.sub(r"\s*Nessun ticket nel periodo.*$", "", result, flags=re.I | re.S)
    result = re.sub(r'\s*["“]?Il Macellaio["”]?.*$', "", result, flags=re.I)
    result = re.sub(r"\s*---+\s*\d+\.\s*.*$", "", result)
    if len(result) < 50 and not re.search(
        r"install|configur|stampa|bilanc|intervent|chiamat|verific|"
        r"sostitu|ripar|assist|test|plu|scontrin|etichett|layout|variaz|"
        r"call|migraz|database|unes|sipos",
        result,
        re.I,
    ):
        return ""
    if not result:
        return ""
    if OTHER_CLIENT_RE.search(result):
        return ""
    if TARGET not in norm(result) and not borello_ticket:
        return ""
    return result


def row(data_ref=None, **kw):
    r = {k: "" for k in FIELDS}
    r.update(kw)
    r["_sort"] = data_ref or datetime.min
    if data_ref:
        r["giorno"] = r.get("giorno") or giorno(data_ref)
        r["data"] = r.get("data") or fmt_date(data_ref)
    return r


def extract_sections(text: str, base: datetime | None) -> list[dict]:
    text = strip_html(text)
    if not has_borello(text):
        return []
    found = []

    for m in re.finditer(
        r"(?P<h1>\d{1,2}[:\.]\d{2})\s*[-–—]\s*(?P<h2>\d{1,2}[:\.]\d{2})?\s*"
        r"(?:\|\s*)?(?P<body>(?:(?!\n\d{1,2}[:\.]\d{2}\s*[-–—]).){0,1200}?borello.{0,800}?)"
        r"(?=\n\d{1,2}[:\.]\d{2}\s*[-–—]|\n#{1,3}|\n##|\Z)",
        text,
        flags=re.I | re.S,
    ):
        body = clean(m.group("body"))
        if not has_borello(body):
            continue
        found.append({
            "h1": time_on(base, m.group("h1")),
            "h2": time_on(base, m.group("h2")),
            "lavoro": body[:900],
            "sede": guess_sede(body),
        })

    for m in re.finditer(
        r"(?P<h1>\d{1,2}[:\.]\d{2})\s*[-–—]\s*(?:Cliente:\s*)?(?P<head>[^\n]*borello[^\n]*)\n+"
        r"(?P<body>(?:(?!\d{1,2}[:\.]\d{2}\s*[-–—]).|\n){20,1000})",
        text,
        flags=re.I,
    ):
        lavoro = clean(m.group("head") + ". " + m.group("body"))
        if any(norm(lavoro)[:80] == norm(x["lavoro"])[:80] for x in found):
            continue
        found.append({
            "h1": time_on(base, m.group("h1")),
            "h2": None,
            "lavoro": lavoro[:900],
            "sede": guess_sede(m.group("head") + " " + m.group("body")),
        })

    for m in re.finditer(
        r"(?:^|\n)\s*(?:#{1,3}\s*|\d+\.\s*)?(?P<head>borello[^\n]{0,100})\n+"
        r"(?P<body>(?:(?!\n\s*(?:#{1,3}\s*|\d+\.\s*)?(?:borello|\d{1,2}[:\.]\d{2}\s*[-–—]|## )).){10,1200})",
        text,
        flags=re.I | re.S,
    ):
        head = clean(m.group("head"))
        body = clean(m.group("body"))
        if "Ora inizio" in body or "N. Ora" in body:
            body = clean(body.split("N.")[0].split("##")[0])
        lavoro = clean(f"{head}. {body}") if body else head
        if len(lavoro) < 12:
            continue
        if any(norm(lavoro)[:70] in norm(x["lavoro"]) or norm(x["lavoro"])[:70] in norm(lavoro) for x in found):
            for i, x in enumerate(found):
                if norm(lavoro)[:70] in norm(x["lavoro"]) or norm(x["lavoro"])[:70] in norm(lavoro):
                    if len(lavoro) > len(x["lavoro"]):
                        found[i] = {"h1": x["h1"], "h2": x["h2"], "lavoro": lavoro[:900], "sede": guess_sede(lavoro)}
                    break
            continue
        found.append({"h1": None, "h2": None, "lavoro": lavoro[:900], "sede": guess_sede(lavoro)})

    if not found:
        for p in re.split(r"\n\s*\n", text):
            if has_borello(p) and len(clean(p)) > 20:
                p = clean(p)
                tm = re.search(r"(\d{1,2}[:\.]\d{2})\s*[-–—]\s*(\d{1,2}[:\.]\d{2})?", p)
                found.append({
                    "h1": time_on(base, tm.group(1)) if tm else None,
                    "h2": time_on(base, tm.group(2)) if tm and tm.group(2) else None,
                    "lavoro": p[:900],
                    "sede": guess_sede(p),
                })

    uniq = []
    for s in found:
        key = norm(s["lavoro"])[:100]
        dup = None
        for i, u in enumerate(uniq):
            uk = norm(u["lavoro"])[:100]
            if key == uk or key in norm(u["lavoro"]) or uk in norm(s["lavoro"]):
                dup = i
                break
        if dup is None:
            uniq.append(s)
        else:
            if len(s["lavoro"]) > len(uniq[dup]["lavoro"]):
                if not s["h1"] and uniq[dup]["h1"]:
                    s["h1"] = uniq[dup]["h1"]
                    s["h2"] = uniq[dup]["h2"]
                uniq[dup] = s
            elif not uniq[dup]["h1"] and s["h1"]:
                uniq[dup]["h1"] = s["h1"]
                uniq[dup]["h2"] = s["h2"]
    return uniq


def ticket_date(t) -> datetime | None:
    return parse_dt(t.get("ora_inizio_lavoro")) or parse_dt(t.get("created_at"))


def fetch_all():
    conn = pymysql.connect(
        host="localhost", user="root", password="root", database="dbdesk",
        charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor,
    )
    cur = conn.cursor()
    cur.execute(
        """
        SELECT t.*, c.ragione_sociale AS cliente, c.indirizzo, c.citta, c.provincia,
               u.username AS assegnato
        FROM tickets t
        JOIN clienti c ON c.id = t.cliente_id
        LEFT JOIN users u ON u.id = t.assigned_to_id
        WHERE COALESCE(t.ora_inizio_lavoro, t.created_at) >= %s
        ORDER BY COALESCE(t.ora_inizio_lavoro, t.created_at)
        """,
        (CUTOFF,),
    )
    all_tickets = cur.fetchall()

    fogli = []
    try:
        cur.execute(
            """
            SELECT f.id, f.numero_foglio, f.titolo, f.descrizione, f.stato,
                   f.indirizzo_intervento, f.data_intervento, f.durata_intervento,
                   f.note_aggiuntive, f.tipo_operazione_macchine, f.created_at,
                   c.ragione_sociale AS cliente, u.username AS tecnico
            FROM fogli_tecnici f
            JOIN clienti c ON c.id = f.cliente_id
            LEFT JOIN users u ON u.id = f.tecnico_id
            WHERE COALESCE(f.data_intervento, f.created_at) >= %s
            """,
            (CUTOFF,),
        )
        for f in cur.fetchall():
            blob = " ".join([f.get("cliente") or "", f.get("titolo") or "", f.get("descrizione") or "", f.get("note_aggiuntive") or ""])
            if is_borello_client(f.get("cliente")) or has_borello(blob):
                fogli.append(f)
    except Exception as e:
        print("fogli skip:", e)

    conn.close()

    tickets_client, tickets_generic = [], []
    for t in all_tickets:
        blob = " ".join(
            [
                t.get("cliente") or "",
                t.get("titolo") or "",
                t.get("descrizione") or "",
                t.get("note_interne") or "",
                t.get("criticita_rilevate") or "",
                t.get("attivita_non_concluse") or "",
            ]
        )
        if is_borello_client(t.get("cliente")):
            tickets_client.append(t)
        elif has_borello(blob):
            tickets_generic.append(t)
    return tickets_client, tickets_generic, fogli


def ticket_to_row(t) -> dict:
    inizio = parse_dt(t.get("ora_inizio_lavoro"))
    fine = parse_dt(t.get("ora_fine_lavoro"))
    data_ref = inizio or parse_dt(t.get("resolved_at")) or parse_dt(t.get("created_at"))
    titolo = clean(t.get("titolo") or "")
    desc = clean(t.get("descrizione") or "")
    note = clean(t.get("note_interne") or "")
    parts = []
    if titolo:
        parts.append(titolo)
    if desc and norm(desc) != norm(titolo):
        parts.append(desc)
    if note:
        parts.append("Note: " + note)
    lavoro = only_borello_text(" | ".join(parts), borello_ticket=True)
    luogo_parts = [p for p in [t.get("indirizzo"), t.get("citta"), t.get("provincia")] if p]
    return row(
        data_ref,
        fonte="ticket_cliente_borello",
        numero_ticket=t.get("numero_ticket") or "",
        ora_inizio=fmt_time(inizio),
        ora_fine=fmt_time(fine),
        sede_cliente=t.get("cliente") or "",
        luogo=", ".join(luogo_parts),
        lavoro_svolto=lavoro[:1000],
        tecnico=t.get("assegnato") or "",
        esito=t.get("stato") or "",
    )


def generic_to_rows(t) -> list[dict]:
    base = parse_dt(t.get("ora_inizio_lavoro")) or parse_dt(t.get("created_at"))
    full = "\n".join(
        [
            strip_html(t.get("titolo") or ""),
            strip_html(t.get("descrizione") or ""),
            strip_html(t.get("note_interne") or ""),
            strip_html(t.get("criticita_rilevate") or ""),
            strip_html(t.get("attivita_non_concluse") or ""),
        ]
    )
    sections = extract_sections(full, base)
    out = []
    for i, s in enumerate(sections, 1):
        data_ref = s["h1"] or base
        if not in_range(data_ref):
            continue
        suffix = f"#{i}" if len(sections) > 1 else ""
        lavoro = only_borello_text(s["lavoro"], borello_ticket=False)
        if not lavoro:
            continue
        out.append(
            row(
                data_ref,
                fonte="report_giornaliero_generico",
                report=t.get("numero_ticket") or "",
                numero_ticket=(t.get("numero_ticket") or "") + suffix,
                ora_inizio=fmt_time(s["h1"]),
                ora_fine=fmt_time(s["h2"]),
                sede_cliente=s["sede"],
                lavoro_svolto=lavoro[:1000],
                tecnico=t.get("assegnato") or "",
                esito=t.get("stato") or "",
            )
        )
    return out


def load_pdf_hits():
    try:
        from pypdf import PdfReader
    except Exception:
        print("pypdf non disponibile, skip PDF")
        return []

    extra = []
    if not REPORT_DIR.exists():
        return extra
    for path in sorted(REPORT_DIR.glob("report_ticket_DAL_2026-*.pdf")):
        try:
            reader = PdfReader(str(path))
            text = "\n".join((p.extract_text() or "") for p in reader.pages)
        except Exception:
            continue
        if not has_borello(text):
            continue
        # spezza in blocchi ticket
        parts = re.split(r"(?=TK\d)", text)
        for chunk in parts:
            flat = re.sub(r"\s+", " ", chunk)
            flat = re.sub(r"(TK\d{4,})\s+(\d{3,})", r"\1\2", flat, flags=re.I)
            flat = re.sub(r"(\d{1,2}/\d{1,2}/\d{3})\s+(\d)\s+(\d{1,2}:\d{2})", r"\1\2 \3", flat)
            if not has_borello(flat):
                continue
            m_tk = re.search(r"(TK\d{6,})", flat, re.I)
            times = re.findall(r"(\d{1,2}/\d{1,2}/\d{4}\s+\d{1,2}:\d{2})", flat)
            inizio = parse_dt(times[0]) if times else None
            fine = parse_dt(times[1]) if len(times) > 1 else None
            m_file = re.search(r"DAL_(\d{4}-\d{2}-\d{2})", path.name)
            data_ref = inizio or (parse_dt(m_file.group(1)) if m_file else None)
            if not in_range(data_ref):
                continue
            desc = flat
            if m_tk:
                desc = desc.replace(m_tk.group(1), " ")
            for t in times:
                desc = desc.replace(t, " ")
            desc = re.sub(r"\b(Generale|Chiuso|Aperto|In Lavorazione|Risolto)\b", " ", desc, flags=re.I)
            desc = only_borello_text(clean(desc), borello_ticket=False)
            if not desc and not m_tk:
                continue
            extra.append(
                row(
                    data_ref,
                    fonte="report_pdf",
                    report=path.name,
                    numero_ticket=m_tk.group(1) if m_tk else "",
                    ora_inizio=fmt_time(inizio),
                    ora_fine=fmt_time(fine),
                    sede_cliente=guess_sede(flat),
                    lavoro_svolto=desc[:500],
                    esito="",
                )
            )
    return extra


def dedupe_key(r):
    tk = (r.get("numero_ticket") or "").upper()
    if "#" in tk:
        return "SUB:" + tk + ":" + norm(r.get("lavoro_svolto"))[:50]
    if tk:
        return "TK:" + re.sub(r"#.*", "", tk)
    return "X:" + "|".join(
        [r.get("data") or "", r.get("ora_inizio") or "", norm(r.get("sede_cliente"))[:30], norm(r.get("lavoro_svolto"))[:60]]
    )


def merge(a, b):
    prefer = {"ticket_cliente_borello": 3, "report_giornaliero_generico": 2, "foglio_tecnico": 2, "report_pdf": 1}
    if prefer.get(b["fonte"], 0) > prefer.get(a["fonte"], 0):
        base, other = dict(b), a
    else:
        base, other = dict(a), b
    for k in ("ora_inizio", "ora_fine", "luogo", "tecnico", "lavoro_svolto", "sede_cliente", "esito", "report", "giorno", "data"):
        if not base.get(k) and other.get(k):
            base[k] = other[k]
    if other.get("fonte") == "report_pdf":
        if not base.get("ora_inizio") and other.get("ora_inizio"):
            base["ora_inizio"] = other["ora_inizio"]
            base["ora_fine"] = other.get("ora_fine") or base.get("ora_fine")
    if other.get("lavoro_svolto") and len(other["lavoro_svolto"]) > len(base.get("lavoro_svolto") or "") + 40:
        if base.get("fonte") == "report_pdf":
            base["lavoro_svolto"] = other["lavoro_svolto"]
    base["_sort"] = base.get("_sort") or other.get("_sort") or datetime.min
    return base


def _collapse_similar(rows: list[dict]) -> list[dict]:
    out = []
    for r in rows:
        tk = re.sub(r"#\d+$", "", r.get("numero_ticket") or "")
        merged = False
        for prev in out:
            ptk = re.sub(r"#\d+$", "", prev.get("numero_ticket") or "")
            if tk and tk == ptk and (prev.get("data") or "") == (r.get("data") or ""):
                same_time = bool(prev.get("ora_inizio")) and prev.get("ora_inizio") == r.get("ora_inizio")
                a, b = norm(prev.get("lavoro_svolto")), norm(r.get("lavoro_svolto"))
                overlap = bool(a and b and len(a) > 50 and len(b) > 50) and (a[:80] in b or b[:80] in a)
                if same_time or overlap:
                    if len(r.get("lavoro_svolto") or "") > len(prev.get("lavoro_svolto") or ""):
                        for k in ("lavoro_svolto", "sede_cliente", "ora_inizio", "ora_fine", "luogo"):
                            if r.get(k):
                                prev[k] = r[k]
                    elif not prev.get("lavoro_svolto") and r.get("lavoro_svolto"):
                        prev["lavoro_svolto"] = r["lavoro_svolto"]
                    if not prev.get("ora_inizio") and r.get("ora_inizio"):
                        prev["ora_inizio"] = r["ora_inizio"]
                        prev["ora_fine"] = r.get("ora_fine") or prev.get("ora_fine")
                    prev["numero_ticket"] = tk
                    merged = True
                    break
        if not merged:
            if r.get("numero_ticket"):
                r["numero_ticket"] = re.sub(r"#\d+$", "", r["numero_ticket"])
            out.append(r)
    return out


def write_outputs(rows):
    with OUT_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: (r.get(k) or "").replace("\u200b", "") for k in FIELDS})

    lines = [
        "# Interventi BORELLO — dal 01/01/2026",
        "",
        f"Generato il {datetime.now().strftime('%d/%m/%Y %H:%M')}",
        "",
        f"Totale interventi: **{len(rows)}**",
        "",
        "Tutti i punti vendita Borello (compresa Sede). Descrizioni ripulite da attività di altri clienti.",
        "",
        "| # | Giorno | Data | Ora | Sede | Lavoro svolto | Ticket | Tecnico | Esito |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(rows, 1):
        def esc(x):
            return (x or "").replace("|", "/").replace("\n", " ").replace("\u200b", "")
        orario = "–".join(x for x in [r.get("ora_inizio"), r.get("ora_fine")] if x)
        lines.append(
            f"| {i} | {esc(r.get('giorno'))} | {esc(r.get('data'))} | {esc(orario)} | "
            f"{esc(r.get('sede_cliente'))} | {esc(r.get('lavoro_svolto'))[:200]} | "
            f"{esc(r.get('numero_ticket'))} | {esc(r.get('tecnico'))} | {esc(r.get('esito'))} |"
        )
    lines += ["", "## Dettaglio cronologico", ""]
    for i, r in enumerate(rows, 1):
        when = " ".join(x for x in [r.get("giorno"), r.get("data")] if x)
        orario = " – ".join(x for x in [r.get("ora_inizio"), r.get("ora_fine")] if x)
        lines.append(f"### {i}. {when}" + (f" | {orario}" if orario else ""))
        lines.append(f"- **Sede/Cliente:** {r.get('sede_cliente') or '—'}")
        if r.get("luogo"):
            lines.append(f"- **Luogo:** {r['luogo']}")
        lines.append(f"- **Lavoro:** {(r.get('lavoro_svolto') or '—').replace(chr(8203), '')}")
        if r.get("numero_ticket"):
            lines.append(f"- **Riferimento:** {r['numero_ticket']}")
        if r.get("tecnico"):
            lines.append(f"- **Tecnico:** {r['tecnico']}")
        if r.get("esito"):
            lines.append(f"- **Esito:** {r['esito']}")
        lines.append("")
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")

    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Interventi Borello"
    headers = [
        "Giorno", "Data", "Ora inizio", "Ora fine", "Sede / Cliente", "Luogo",
        "Lavoro svolto", "Ticket", "Tecnico", "Esito", "Fonte", "Report",
    ]
    ws.append(headers)
    fill = PatternFill("solid", fgColor="1F4E79")
    for col in range(1, len(headers) + 1):
        c = ws.cell(1, col)
        c.fill = fill
        c.font = Font(color="FFFFFF", bold=True)
    for r in rows:
        ws.append([r.get(k) or "" for k in FIELDS])
    thin = Border(
        left=Side(style="thin", color="CCCCCC"),
        right=Side(style="thin", color="CCCCCC"),
        top=Side(style="thin", color="CCCCCC"),
        bottom=Side(style="thin", color="CCCCCC"),
    )
    for row_cells in ws.iter_rows(min_row=2, max_row=ws.max_row, max_col=len(headers)):
        for cell in row_cells:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            cell.border = thin
    widths = [12, 12, 11, 11, 32, 18, 70, 16, 14, 12, 26, 28]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.auto_filter.ref = ws.dimensions
    ws.freeze_panes = "A2"
    wb.save(OUT_XLSX)


def main():
    tickets_client, tickets_generic, fogli = fetch_all()
    print(f"Ticket cliente Borello (dal 2026): {len(tickets_client)}")
    print(f"Ticket generici con Borello: {len(tickets_generic)}")
    print(f"Fogli tecnici: {len(fogli)}")

    bag: OrderedDict[str, dict] = OrderedDict()

    def add(r):
        if r.get("_sort") and r["_sort"] != datetime.min and not in_range(r["_sort"]):
            return
        k = dedupe_key(r)
        bag[k] = merge(bag[k], r) if k in bag else r

    for t in tickets_client:
        add(ticket_to_row(t))
    for t in tickets_generic:
        for r in generic_to_rows(t):
            add(r)
    for f in fogli:
        note = (f.get("note_aggiuntive") or "").lower()
        if note.startswith("test") and "tgdg" in note:
            continue
        data_ref = parse_dt(f.get("data_intervento")) or parse_dt(f.get("created_at"))
        if not in_range(data_ref):
            continue
        parts = [clean(f.get("titolo") or ""), clean(f.get("descrizione") or "")]
        if f.get("tipo_operazione_macchine"):
            parts.append("Tipo: " + f["tipo_operazione_macchine"])
        if f.get("note_aggiuntive"):
            parts.append("Note: " + clean(f.get("note_aggiuntive") or ""))
        lavoro = only_borello_text(" | ".join(p for p in parts if p), borello_ticket=is_borello_client(f.get("cliente")))
        add(row(
            data_ref,
            fonte="foglio_tecnico",
            report=f.get("numero_foglio") or "",
            numero_ticket=f.get("numero_foglio") or "",
            ora_inizio=fmt_time(data_ref),
            sede_cliente=f.get("cliente") or "",
            luogo=f.get("indirizzo_intervento") or "",
            lavoro_svolto=lavoro[:800],
            esito=f.get("stato") or "",
            tecnico=f.get("tecnico") or "",
        ))

    print("Scansione PDF report 2026...")
    pdf_rows = load_pdf_hits()
    print(f"Blocchi PDF Borello: {len(pdf_rows)}")
    for r in pdf_rows:
        add(r)

    rows = sorted(bag.values(), key=lambda r: (r.get("_sort") or datetime.min, r.get("ora_inizio") or ""))
    for r in rows:
        r["lavoro_svolto"] = only_borello_text(
            r.get("lavoro_svolto") or "",
            borello_ticket=r.get("fonte") == "ticket_cliente_borello",
        )
    rows = _collapse_similar(rows)
    rows = [
        r for r in rows
        if (r.get("lavoro_svolto") or "").strip()
        or r.get("fonte") == "ticket_cliente_borello"
    ]
    write_outputs(rows)
    print(f"Totale finale: {len(rows)}")
    print(Counter(r["fonte"] for r in rows))
    print(f"XLSX: {OUT_XLSX}")
    print(f"CSV:  {OUT_CSV}")
    print(f"MD:   {OUT_MD}")


if __name__ == "__main__":
    main()
