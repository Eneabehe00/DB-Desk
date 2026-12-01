"""Analyze report ticket PDFs and extract Borello migration-related tickets."""
from pypdf import PdfReader
import os
import re
from collections import defaultdict

FOLDER = r"c:\DB-Desk\uploads\docs\altro\report_ticket"
OUTPUT_FILE = os.path.join(FOLDER, "borello_migrazione_tickets.txt")
PREVENTIVO_FILE = os.path.join(FOLDER, "borello_migrazione_preventivo.txt")

# Esclusi: nuovo PV Venaria (installazione/configurazione dedicata)
EXCLUDE_TICKET_IDS = {
    "TK2026060069",  # 10/06 preparazione bilance Venaria
    "TK2026060076",  # 11/06 config bilance Venaria
    "TK2026060079",  # 11/06 variazioni (giornata intera esclusa)
    "TK2026060081",  # 12/06 programmazione bilance Venaria
    "TK2026060082",  # 12/06 installazione Venaria 3
    "TK2026060091",  # 12/06 installazione Venaria
    "TK2026060112",  # 16/06 verifica variazioni Venaria 3
    "TK2026060116",  # 16/06 adattamento DB Venaria
    "TK2026060108",  # 15/06 batch variazioni PV Venaria
    "TK2026060110",  # 15/06 censimento TeamViewer Venaria
    "TK2026060127",  # 18/06 intervento stampante Venaria 3 (post-installazione)
}
EXCLUDE_DATES = {"2026-06-10", "2026-06-11", "2026-06-12"}

# Esclusi: layout ortofrutta, relazione SIPOS, rollout schermata self (non migrazione Unes)
EXCLUDE_ORTOFRTUTTA_SIPOS_IDS = {
    "TK2026060013",  # sviluppo layout ortofrutta
    "TK2026060023",  # variazioni solo ortofrutta
    "TK2026060025",  # variazione prezzo ortofrutta
    "TK2026060026",  # creazione layout ortofrutta
    "TK2026060032",  # R&S schermata self ortofrutta
    "TK2026060052",  # automazione layout ortofrutta
    "TK2026060061",  # layout ortofrutta
    "TK2026060097",  # layout ortofrutta + variazioni
    "TK2026060100",  # layout schermata ortofrutta
    "TK2026060105",  # variazione pesatura ortofrutta
    "TK2026060111",  # configurazione layout ortofrutta
    "TK2026060117",  # schermata ortofrutta self-service
    "TK2026060120",  # doc gestione casse / sipos
    "TK2026060122",  # schermata ortofrutta
    "TK2026060130",  # relazione tecnica SIPOS
    "TK2026060131",  # presentazione layout ortofrutta
    "TK2026060135",  # successo schermata ortofrutta
    "TK2026060138",  # relazione tecnica ecosistema SIPOS
    "TK2026060144",  # software migrazione per schermata ortofrutta
    "TK2026060145",  # migrazione layout ortofrutta Corso Racconigi
}

UNES_MIGRATION_CORE = [
    "borello a unes",
    "borello a u2",
    "borello -->unes",
    "passaggio da borello",
    "progetto di migrazione",
    "progetto della migrazione",
    "progetto di passaggio",
    "migrazione di borello",
    "migrazione massiva",
    "migrazione totale",
    "nuova migrazione",
    "webapp migrazione",
    "web app migrazione",
    "programma di migrazione",
    "software di migrazione",
    "applicativo di migrazione",
    "importazioni di massa",
    "importazione di massa",
    "290 bilance",
    "50 negozi",
    "5000 articoli",
    "anagrafica completa",
    "migrando un nuovo database",
    "aggiornamento borello",
    "invio massivo",
    "presentazione di domani con unes",
    "direttori tecnici",
    "file batch",
    "config centralizzato",
    "checklist dei negozi",
    "domenica 31",
    "python embedded",
    "firmware corrotto",
    "a seguito della migrazione",
    "post-migrazione",
    "nuovo aggiornamento",
    "verificare che la migrazione",
    "migrazione del",
    "bzvarp",
    "bzvate",
    "linedata",
    "line data",
    "lineadata",
    "ricostruito il database",
    "ricostruire il database",
    "nuovo database",
    "unes",
    "u2",
]

ORTOFRTUTTA_SIPOS_MARKERS = [
    "sipos",
    "relazione tecnica",
    "ecosistema attuale tra casse",
    "gestore delle casse",
    "flussi bilance",
    "integrazione cassa per sipos",
    "trasferimento di gestione delle casse",
    "layout ortofrutta",
    "layout di ortofrutta",
    "layout per ortofrutta",
    "layout per la ortofrutta",
    "schermata ortofrutta",
    "schermata self",
    "self-service",
    "selfservice",
    "sviluppo nuovo layout per ortofrutta",
    "automazione e layout ortofrutta",
    "ricerca e sviluppo su nuova schermata",
    "schermata di vendita delle bilance di ortofrutta",
    "nuova schermata della ortofrutta",
    "presentazione della nuova schermata",
    "ultimato schermata ortofrutta",
    "concludere schermata ortofrutta",
    "immagini da excel",
    "100x100",
    "corso racconigi",
]


def normalize_text(text: str) -> str:
    text = re.sub(r"(\d{2}/\d{2}/\d{4})\s+(\d)", r"\1\2", text)
    text = re.sub(r"(\d{2}/\d{2}/)202\s+(\d)", r"\g<1>2026", text)
    text = re.sub(r"(\d{2}/\d{2}/)202(\d)", r"\g<1>202\2", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_duration_minutes(start: str, end: str) -> int | None:
    def to_minutes(t: str) -> int | None:
        m = re.search(r"(\d{1,2}):(\d{2})\s*$", t.strip())
        if not m:
            return None
        return int(m.group(1)) * 60 + int(m.group(2))

    s, e = to_minutes(start), to_minutes(end)
    if s is None or e is None:
        return None
    diff = e - s
    if diff < 0:
        diff += 24 * 60
    return diff


def format_duration(minutes: int | None) -> str:
    if minutes is None:
        return "N/D"
    h, m = divmod(minutes, 60)
    if h and m:
        return f"{h}h {m}m"
    if h:
        return f"{h}h"
    return f"{m}m"


def _iso_from_dmy(d: str, mo: str, y: str) -> str:
    if len(y) == 2:
        y = "20" + y
    return f"{y}-{mo}-{d}"


def extract_date_from_text(text: str) -> str | None:
    cleaned = text.replace("\n", " ")
    cleaned = re.sub(r"(\d{2}/\d{2}/)202\s+(\d)", r"\g<1>2026", cleaned)
    cleaned = re.sub(r"(\d{1,2})/(\d{1,2})/2026", lambda m: f"{int(m.group(1)):02d}/{int(m.group(2)):02d}/2026", cleaned)

    # Prefer explicit "giornata del DD/MM/YYYY" or "report del DD/MM/YYYY"
    for pat in [
        r"giornat[ae]\s+del\s+(\d{1,2})/(\d{1,2})/(\d{4})",
        r"report del\s+(\d{1,2})/(\d{1,2})/(\d{4})",
        r"In data\s+(\d{1,2})/(\d{1,2})/(\d{4})",
        r"del\s+(\d{1,2})/(\d{1,2})/(\d{4})",
        r"(\d{1,2})/(\d{1,2})/(\d{4})",
    ]:
        m = re.search(pat, cleaned, re.IGNORECASE)
        if m:
            d, mo, y = m.groups()
            return _iso_from_dmy(f"{int(d):02d}", f"{int(mo):02d}", y)

    months = {
        "gennaio": "01", "febbraio": "02", "marzo": "03", "aprile": "04",
        "maggio": "05", "giugno": "06", "luglio": "07", "agosto": "08",
        "settembre": "09", "ottobre": "10", "novembre": "11", "dicembre": "12",
    }
    m = re.search(
        r"(\d{1,2})\s+(gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre)(?:\s+(\d{4}))?",
        cleaned,
        re.I,
    )
    if m:
        d, mo_name, y = m.groups()
        y = y or "2026"
        return _iso_from_dmy(f"{int(d):02d}", months[mo_name.lower()], y)
    return None


def extract_date_from_block(block: str, fname: str) -> str | None:
    date = extract_date_from_text(block)
    if date:
        return date

    m = re.search(r"DAL_(\d{4}-\d{2}-\d{2})_AL_(\d{4}-\d{2}-\d{2})", fname)
    if m and m.group(1) == m.group(2):
        return m.group(1)
    return None


def pdf_priority(fname: str) -> int:
    m = re.search(r"DAL_(\d{4}-\d{2}-\d{2})_AL_(\d{4}-\d{2}-\d{2})", fname)
    if not m:
        return 0
    d_from, d_to = m.group(1), m.group(2)
    if d_from == d_to:
        return 100
    days = (datetime_from_iso(d_to) - datetime_from_iso(d_from)).days
    return max(1, 50 - days)


def datetime_from_iso(s: str):
    from datetime import datetime
    return datetime.strptime(s, "%Y-%m-%d")


def extract_tickets_from_pdf(path: str, fname: str) -> list[dict]:
    reader = PdfReader(path)
    text = ""
    for page in reader.pages:
        text += (page.extract_text() or "") + "\n"

    emp_m = re.search(r"Dipendente:\s*(.+)", text)
    employee = emp_m.group(1).strip() if emp_m else "N/D"

    tickets = []
    parts = re.split(r"(TK\d+)", text)
    i = 1
    while i < len(parts) - 1:
        tk_prefix = parts[i]
        block = parts[i + 1] if i + 1 < len(parts) else ""
        ticket_id = re.sub(r"\s+", "", tk_prefix)
        num_cont = re.match(r"(\d+)", block.strip())
        if num_cont and len(ticket_id) < 15:
            ticket_id += num_cont.group(1)
            block = block[num_cont.end() :]

        times = re.findall(r"(\d{1,2}:\d{2})", block[:300])
        start_time = times[0] if len(times) >= 1 else ""
        end_time = times[1] if len(times) >= 2 else ""

        desc_match = re.search(
            r"(?:Generale|Assistenza|Installazione|Migrazione|Manutenzione|Feature|Supporto|Riparazione)\s*(.*?)(?:Chiuso|Aperto|In corso|Risolto|$)",
            block,
            re.DOTALL | re.IGNORECASE,
        )
        description = desc_match.group(1).strip() if desc_match else block.strip()
        description = normalize_text(description)

        client_match = re.search(
            r"\d{1,2}:\d{2}\s*(.*?)\s*(?:Generale|Assistenza|Installazione|Migrazione|Feature|Supporto|Riparazione|Manutenzione)",
            block[:500],
            re.DOTALL | re.IGNORECASE,
        )
        client = client_match.group(1).strip() if client_match else ""
        client = normalize_text(client)
        client = re.sub(r"^\d{2}/\d{2}/\d{4}\s+\d{1,2}:\d{2}\s+", "", client)
        client = re.sub(r"^\d{2}/\d{2}/2026\s+\d{1,2}:\d{2}\s+", "", client)
        client = re.sub(r"^P26\s+\d{1,2}:\d{2}\s+", "", client)

        ticket_date = extract_date_from_block(block, fname)
        if not ticket_date:
            ticket_date = extract_date_from_text(description)

        tickets.append(
            {
                "ticket_id": ticket_id,
                "date": ticket_date,
                "start": start_time,
                "end": end_time,
                "duration_min": parse_duration_minutes(start_time, end_time),
                "client": client,
                "description": description,
                "employee": employee,
                "source_file": fname,
                "priority": pdf_priority(fname),
            }
        )
        i += 2
    return tickets


def is_borello_migration_ticket(t: dict) -> bool:
    text = (t["client"] + " " + t["description"]).lower()

    # SEDE: documentazione ecosistema SIPOS / casse-bilance Borello
    if "sede" in text and any(
        k in text
        for k in [
            "sipos",
            "relazione tecnica",
            "ecosistema",
            "casse e bilance",
            "gestore delle casse",
            "comunicazione bilance casse",
            "flussi bilance",
        ]
    ):
        return True

    if "borello" not in text:
        return False

    migration_signals = [
        "migraz",
        "passaggio da borello",
        "borello a unes",
        "borello a u2",
        "borello -->",
        "borello -->unes",
        "progetto di migrazione",
        "progetto della migrazione",
        "progetto di passaggio",
        "webapp migrazione",
        "programma di migrazione",
        "software di migrazione",
        "applicativo di migrazione",
        "web app migrazione",
        "aggiornamento borello",
        "importazione di massa",
        "importazioni di massa",
        "anagrafica completa",
        "5000 articoli",
        "parser (rgi)",
        "line data",
        "linedata",
        "bzvarp",
        "bzvate",
        "salvatore pergola",
        "salvatore di borello",
        "salvatore,",
        "salvatore ha",
        "salvatore ci ha",
        "slavatore",
        "unes",
        "u2",
        "qr code",
        "qrcode",
        "barcode in cassa",
        "nuovo layout",
        "nuova schermata",
        "schermata ortofrutta",
        "schermata self",
        "layout ortofrutta",
        "layout per ortofrutta",
        "layout per borello",
        "layout per la ortofrutta",
        "ortofrutta self",
        "50 punti vendita",
        "50 negozi",
        "290 bilance",
        "300 bilance",
        "alberatura",
        "database borello",
        "nuovo database",
        "ricostruito il database",
        "ricostruire il database",
        "file batch",
        "webapp",
        "config centralizzato",
        "checklist dei negozi",
        "domenica 31",
        "domenica sera",
        "invio massivo",
        "migrazione di massa",
        "migrazione totale",
        "relazione tecnica",
        "sipos",
        "ecosistema",
        "gestore delle casse",
        "tracciato variazioni",
        "script per parsare",
        "script per decodific",
        "excel a csv",
        "presentazione di domani con unes",
        "direttori tecnici",
        "test programma",
        "test migrazione",
        "test di migrazione",
        "deploy del nuovo layout",
        "automazione",
        "estrazione delle immagini",
        "venaria 3",
        "nuovo punto vendita",
        "nuovo pv",
        "installato nuovo punto vendita borello",
        "configurato 2 bilance in ufficio",
        "python embedded",
        "utente di servizio",
    ]

    support_only = [
        "listello termico",
        "motorino riavvolgitore",
        "riavvolgitore 2",
        "cavo di alimentazione",
        "scalibrazione del touch",
        "colori diversi",
        "monitor che perde",
        "schermo nero",
        "stampa male",
        "testina termica",
        "porta eth",
        "ethernet spanata",
        "cavetto difettoso",
        "fornitura di materiale",
        "smontato da 3 bilance",
        "motorini riavvolgitore",
        "riparazione bilancia",
        "cella di carico",
        "schermo operatore svitato",
        "tara che sballa",
        "cassetto dove non si riesce",
        "gruppo stampa in quanto",
        "touch non funzionante",
        "driver della scheda touch",
    ]

    has_migration = any(k in text for k in migration_signals)
    if not has_migration:
        return False

    if any(k in text for k in support_only):
        strong_migration = any(
            k in text
            for k in [
                "migraz",
                "layout ortofrutta",
                "nuova schermata",
                "webapp",
                "programma di migrazione",
                "salvatore",
                "unes",
                "invio massivo",
                "database",
                "linedata",
                "variazion",
                "ortofrutta self",
            ]
        )
        if not strong_migration:
            return False

    return True


def is_unes_migration_only(t: dict) -> bool:
    """Solo migrazione parco bilance Borello -> Unes/U2 (no layout ortofrutta, no SIPOS)."""
    if t["ticket_id"] in EXCLUDE_TICKET_IDS:
        return False
    if t["ticket_id"] in EXCLUDE_ORTOFRTUTTA_SIPOS_IDS:
        return False
    if t["date"] in EXCLUDE_DATES:
        return False

    text = (t["client"] + " " + t["description"]).lower()

    if any(k in text for k in ORTOFRTUTTA_SIPOS_MARKERS):
        # Ticket misti: mantieni solo se l'attività Unes è centrale (es. migrazione serale DB)
        if not any(k in text for k in ["nuova migrazione", "migrando un nuovo database", "invio massivo", "aggiornamento borello:", "migrazione di massa", "migrazione borello a unes", "290 bilance"]):
            return False

    if "borello" not in text:
        return False

    return any(k in text for k in UNES_MIGRATION_CORE) or any(
        k in text
        for k in [
            "webapp",
            "script per parsare",
            "script per decodific",
            "excel a csv",
            "parser (rgi)",
            "qr code",
            "qrcode",
            "barcode in cassa",
            "alberatura",
            "test programma di migrazione",
            "test migrazione",
            "salvatore pergola",
            "slavatore",
        ]
    )


def dedupe_tickets(tickets: list[dict]) -> list[dict]:
    best: dict[str, dict] = {}
    for t in tickets:
        tid = t["ticket_id"]
        if tid not in best:
            best[tid] = t
            continue
        cur = best[tid]
        score = (
            t["priority"],
            len(t["description"]),
            1 if t["date"] else 0,
            1 if t["duration_min"] else 0,
        )
        cur_score = (
            cur["priority"],
            len(cur["description"]),
            1 if cur["date"] else 0,
            1 if cur["duration_min"] else 0,
        )
        if score > cur_score:
            best[tid] = t
    return list(best.values())


def main():
    all_tickets = []
    for fname in sorted(os.listdir(FOLDER)):
        if not fname.endswith(".pdf"):
            continue
        path = os.path.join(FOLDER, fname)
        try:
            all_tickets.extend(extract_tickets_from_pdf(path, fname))
        except Exception as ex:
            print(f"ERROR {fname}: {ex}")

    filtered = dedupe_tickets([t for t in all_tickets if is_unes_migration_only(t)])
    filtered.sort(key=lambda x: (x["date"] or "9999-99-99", x["start"] or ""))

    by_day = defaultdict(list)
    for t in filtered:
        by_day[t["date"] or "Data N/D"].append(t)

    lines = []
    lines.append("=" * 80)
    lines.append("TICKET BORELLO – MIGRAZIONE A UNES/U2")
    lines.append(f"Estratti da: {FOLDER}")
    lines.append(f"Totale ticket univoci trovati: {len(filtered)}")
    lines.append("=" * 80)
    lines.append("")
    lines.append("NOTA: Inclusi SOLO i ticket relativi alla migrazione del parco bilance")
    lines.append("Borello -> Unes/U2 (webapp, go-live, post-migrazione, migrazioni serali DB/LineData).")
    lines.append("Esclusi: layout ortofrutta, relazione SIPOS, installazione PV Venaria 3,")
    lines.append("assistenza ordinaria non collegata alla migrazione Unes.")
    lines.append("")

    total_minutes = 0

    lines.append("=" * 80)
    lines.append("RIEPILOGO GIORNO PER GIORNO")
    lines.append("=" * 80)
    lines.append("")

    for day in sorted(k for k in by_day.keys() if k != "Data N/D"):
        day_tickets = sorted(by_day[day], key=lambda x: x["start"] or "")
        day_minutes = sum(t["duration_min"] or 0 for t in day_tickets)
        total_minutes += day_minutes

        lines.append("-" * 80)
        lines.append(f"DATA: {day} ({_weekday_it(day)})")
        lines.append(f"Ticket: {len(day_tickets)} | Tempo registrato: {format_duration(day_minutes)}")
        lines.append("-" * 80)

        for t in day_tickets:
            dur = format_duration(t["duration_min"])
            client = t["client"] or "borello sede"
            lines.append(f"  [{t['ticket_id']}] {t['start']}-{t['end']} ({dur}) | {client} | {t['employee']}")
            lines.append(f"    {t['description']}")
            lines.append("")

    if "Data N/D" in by_day:
        lines.append("-" * 80)
        lines.append("TICKET SENZA DATA PARSABILE")
        lines.append("-" * 80)
        for t in by_day["Data N/D"]:
            lines.append(f"  [{t['ticket_id']}] {t['employee']}: {t['description'][:200]}...")
            lines.append("")

    lines.append("")
    lines.append("=" * 80)
    lines.append("DETTAGLIO COMPLETO TICKET (ELENCO UNIVOCO)")
    lines.append("=" * 80)
    lines.append("")

    for t in filtered:
        lines.append("-" * 80)
        lines.append(f"Ticket: {t['ticket_id']}")
        lines.append(
            f"Data: {t['date']} | Orario: {t['start']} - {t['end']} | Durata: {format_duration(t['duration_min'])}"
        )
        lines.append(f"Cliente: {t['client'] or 'borello sede'}")
        lines.append(f"Dipendente: {t['employee']}")
        lines.append(f"Fonte: {t['source_file']}")
        lines.append(f"Descrizione: {t['description']}")
        lines.append("")

    lines.append("")
    lines.append("=" * 80)
    lines.append("RIASSUNTO GENERALE")
    lines.append("=" * 80)
    lines.append("")

    valid_days = sorted(k for k in by_day.keys() if k != "Data N/D")
    lines.append(f"Periodo coperto: {valid_days[0] if valid_days else 'N/D'} -> {valid_days[-1] if valid_days else 'N/D'}")
    lines.append(f"Giorni con attività migrazione Borello: {len(valid_days)}")
    lines.append(f"Totale ticket migrazione Borello (univoci): {len(filtered)}")
    lines.append(f"Tempo totale registrato sui ticket: {format_duration(total_minutes)} ({total_minutes} minuti)")
    lines.append("")

    lines.extend(_build_executive_summary(filtered, by_day, total_minutes))

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    preventivo = build_preventivo_document(filtered, by_day, total_minutes)
    with open(PREVENTIVO_FILE, "w", encoding="utf-8") as f:
        f.write(preventivo)

    print(f"Written: {OUTPUT_FILE}")
    print(f"Written: {PREVENTIVO_FILE}")
    print(f"Unique tickets: {len(filtered)}")
    print(f"Days: {len(valid_days)}")
    print(f"Total minutes: {total_minutes}")


def _weekday_it(day: str) -> str:
    from datetime import datetime
    try:
        d = datetime.strptime(day, "%Y-%m-%d")
        names = ["Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato", "Domenica"]
        return names[d.weekday()]
    except Exception:
        return ""


def _fmt_date_it(iso: str) -> str:
    from datetime import datetime
    try:
        d = datetime.strptime(iso, "%Y-%m-%d")
        return d.strftime("%d/%m/%Y")
    except Exception:
        return iso


def build_preventivo_document(filtered: list[dict], by_day: dict, total_minutes: int) -> str:
    alex_min = sum(t["duration_min"] or 0 for t in filtered if "Mihai" in t["employee"])
    enea_min = sum(t["duration_min"] or 0 for t in filtered if "Beheluli" in t["employee"])
    valid_days = sorted(k for k in by_day.keys() if k != "Data N/D")

    phases = [
        {
            "id": "1",
            "title": "Analisi, pianificazione e preparazione anagrafica",
            "period": "11 – 15 maggio 2026",
            "dates": ("2026-05-11", "2026-05-15"),
            "text": (
                "Avvio del progetto di migrazione del parco bilance Borello verso Unes/U2. "
                "Organizzazione del passaggio programmato per domenica 31 maggio con i direttori "
                "tecnici Borello e U2. Elaborazione anagrafica articoli (oltre 5.000 referenze) "
                "da Excel, script di conversione PLU, tracciato QR code, test importazione e "
                "configurazione database bilancia (alberatura sezioni, utenti, formati etichetta) "
                "con il referente IT Salvatore Pergola. Adeguamenti per presentazione Unes."
            ),
        },
        {
            "id": "2",
            "title": "Sviluppo piattaforma software di migrazione massiva",
            "period": "18 – 29 maggio 2026",
            "dates": ("2026-05-18", "2026-05-29"),
            "text": (
                "Realizzazione web application per migrazione massiva su bilance Dibal "
                "(~290 unità, 50 punti vendita): script batch scansione bilance e alberatura, "
                "interfaccia import selettivo (DB MySQL, LineData, formati etichetta, logo), "
                "monitoraggio ping, log realtime, stop emergenza. Progressione 20%→100%, deploy "
                "su server Borello (Python embedded), test QR/barcode in cassa, gestione "
                "BZVARP/BZVATE, checklist go-live. Progetto pronto il 29/05."
            ),
        },
        {
            "id": "3",
            "title": "Migrazione massiva Borello → Unes (go-live)",
            "period": "31 maggio 2026 (domenica)",
            "dates": ("2026-05-31", "2026-05-31"),
            "text": (
                "Esecuzione migrazione massiva: ricostruzione DB per nuova anagrafica Unes "
                "(~3 ore), migrazione pilota Castiglione, migrazione totale 18:00–21:00 su "
                "290 bilance / 50 negozi, controlli post-migrazione fino alle 22:00."
            ),
        },
        {
            "id": "4",
            "title": "Post-migrazione, stabilizzazione e migrazioni serali",
            "period": "1 – 8 giugno 2026",
            "dates": ("2026-06-01", "2026-06-08"),
            "text": (
                "Assistenza post go-live (~51 chiamate 1/06), remigrazione serale gastronomia/"
                "macelleria per bug chiusura serale. Migrazione serale 5/06 (21:00–23:00): "
                "aggiornamento DB e LineData su tutte le bilanche per integrazione codici "
                "Unes/Borello. Miglioramenti applicativo migrazione (selezione PV per "
                "reparto/IP). Stabilizzazione 6/06: firmware post-migrazione, verifica RGI. "
                "Migrazione massiva LineData su tutti i PV (8/06)."
            ),
        },
    ]

    def phase_minutes(p):
        start, end = p["dates"]
        return sum(
            t["duration_min"] or 0
            for t in filtered
            if t["date"] and start <= t["date"] <= end
        )

    lines = []
    lines.append("=" * 78)
    lines.append("CONSUNTIVO LAVORI – MIGRAZIONE BILANCE BORELLO → UNES/U2")
    lines.append("=" * 78)
    lines.append("")
    lines.append("Committente:            Borello / Supermercati Borello")
    lines.append("Esecutore:              MAREL S.R.L. – Reparto tecnico-informatico")
    lines.append("Periodo di riferimento: 11/05/2026 – 08/06/2026")
    lines.append("Documento:              Consuntivo descrittivo per preventivo / fatturazione")
    lines.append("Data documento:         22/06/2026")
    lines.append("")
    lines.append("-" * 78)
    lines.append("1. OGGETTO DEL SERVIZIO")
    lines.append("-" * 78)
    lines.append("")
    lines.append(
        "Il presente documento riepiloga esclusivamente le attività professionali svolte per "
        "la migrazione del parco bilance Borello verso l'ecosistema Unes/U2: analisi e "
        "preparazione dati, sviluppo strumenti software per migrazione massiva, esecuzione "
        "del go-live su ~290 bilance in ~50 punti vendita, stabilizzazione post-migrazione "
        "e migrazioni serali incrementali (database, LineData, variazioni)."
    )
    lines.append("")
    lines.append("Esclusi dal consuntivo (commesse autonome o fuori perimetro):")
    lines.append("  • Installazione e configurazione nuovo punto vendita Venaria 3 (10–12/06)")
    lines.append("  • Sviluppo e rollout layout ortofrutta self-service")
    lines.append("  • Relazione tecnica ecosistema casse-bilance per SIPOS")
    lines.append("")
    lines.append("-" * 78)
    lines.append("2. DESCRIZIONE DELLE ATTIVITÀ SVOLTE")
    lines.append("-" * 78)

    for p in phases:
        mins = phase_minutes(p)
        lines.append("")
        lines.append(f"2.{p['id']} {p['title']}")
        lines.append(f"    Periodo: {p['period']}")
        lines.append(f"    Tempo registrato: {format_duration(mins)}")
        lines.append("")
        lines.append(f"    {p['text']}")

    lines.append("")
    lines.append("-" * 78)
    lines.append("3. CRONOPROGRAMMA GIORNALIERO (SINTESI)")
    lines.append("-" * 78)
    lines.append("")

    for day in valid_days:
        day_tickets = sorted(by_day[day], key=lambda x: x["start"] or "")
        day_minutes = sum(t["duration_min"] or 0 for t in day_tickets)
        lines.append(f"{_fmt_date_it(day)} ({_weekday_it(day)}) – {format_duration(day_minutes)}")
        for t in day_tickets:
            desc = t["description"]
            if len(desc) > 180:
                desc = desc[:177] + "..."
            tech = "Mihai" if "Mihai" in t["employee"] else "Beheluli"
            lines.append(
                f"  • [{format_duration(t['duration_min'])}] {tech}: {desc}"
            )
        lines.append("")

    lines.append("-" * 78)
    lines.append("4. RIEPILOGO ORE LAVORATE")
    lines.append("-" * 78)
    lines.append("")
    lines.append("Per macro-fase:")
    lines.append("")
    grand = 0
    for p in phases:
        mins = phase_minutes(p)
        grand += mins
        lines.append(f"  Fase {p['id']} – {p['title']}: {format_duration(mins)}")
    lines.append("")
    lines.append(f"  TOTALE ORE REGISTRATE (ticket consuntivati): {format_duration(total_minutes)}")
    lines.append("")
    lines.append("Per tecnico (somma ore ticket; possibile sovrapposizione in lavoro di team):")
    lines.append(f"  • Daniel Mihai:  {format_duration(alex_min)}")
    lines.append(f"  • Enea Beheluli: {format_duration(enea_min)}")
    lines.append("")
    lines.append(f"Giorni lavorativi con attività documentate: {len(valid_days)}")
    lines.append(f"Ticket a consuntivo: {len(filtered)}")
    lines.append("")
    lines.append("-" * 78)
    lines.append("5. DELIVERABLE E RISULTATI")
    lines.append("-" * 78)
    lines.append("")
    lines.append("  • Web application migrazione massiva bilance (deploy server Borello)")
    lines.append("  • Script batch scansione parco bilance e parser anagrafica/PLU")
    lines.append("  • Migrazione completata: 290 bilance / 50 punti vendita (31/05/2026)")
    lines.append("  • Migrazioni serali post go-live (DB, LineData, variazioni BZVARP/BZVATE)")
    lines.append("  • Stabilizzazione e assistenza post-migrazione Unes")
    lines.append("")
    lines.append("-" * 78)
    lines.append("6. NOTE PER LA FATTURAZIONE")
    lines.append("-" * 78)
    lines.append("")
    lines.append(
        "Le ore indicate derivano dai report giornalieri delle attività (ticket) registrati "
        "dai tecnici Daniel Mihai ed Enea Beheluli nel periodo indicato. Il totale per tecnico "
        "può includere periodi di lavoro contemporaneo sullo stesso progetto. Il turno "
        "domenicale del 31/05/2026 (migrazione massiva) e le migrazioni serali sono inclusi "
        "nel consuntivo. Per il dettaglio ticket per ticket fare riferimento all'allegato "
        "tecnico borello_migrazione_tickets.txt."
    )
    lines.append("")
    lines.append("=" * 78)
    lines.append("FINE DOCUMENTO")
    lines.append("=" * 78)
    return "\n".join(lines)


def _build_executive_summary(filtered, by_day, total_minutes) -> list[str]:
    lines = []
    lines.append("SINTESI DEL PROGETTO")
    lines.append("-" * 40)
    lines.append("")
    lines.append(
        "Migrazione parco bilance Borello (~290 unità, ~50 punti vendita) verso Unes/U2: "
        "webapp migrazione massiva, anagrafica 5000+ articoli, go-live 31/05, "
        "stabilizzazione e migrazioni serali fino all'8/06."
    )
    lines.append("")

    phases = [
        ("11-15 maggio 2026", "Pianificazione e preparazione anagrafica", [
            "Organizzazione passaggio 31/05 con direttori tecnici Borello/U2",
            "Import Excel 5000+ articoli, script parser PLU, tracciato QR code",
            "Configurazione DB, alberatura sezioni, test con Salvatore Pergola",
        ]),
        ("18-29 maggio 2026", "Sviluppo webapp migrazione (20% → 100%)", [
            "Script batch scansione bilance, webapp import massivo",
            "Deploy su server Borello, test QR/barcode, BZVARP/BZVATE",
            "Progetto pronto il 29/05",
        ]),
        ("31 maggio 2026", "Go-live migrazione massiva", [
            "290 bilance / 50 negozi, ricostruzione DB anagrafica Unes",
            "Migrazione 18:00-21:00 + controlli post-migrazione",
        ]),
        ("1-8 giugno 2026", "Post-migrazione e migrazioni serali", [
            "Assistenza post go-live, remigrazioni serali DB/LineData",
            "Stabilizzazione firmware, migrazione LineData su tutti i PV",
        ]),
    ]

    lines.append("FASI PRINCIPALI:")
    lines.append("")
    for period, title, items in phases:
        lines.append(f"  {period} - {title}")
        for item in items:
            lines.append(f"    • {item}")
        lines.append("")

    alex_min = sum(t["duration_min"] or 0 for t in filtered if "Mihai" in t["employee"])
    enea_min = sum(t["duration_min"] or 0 for t in filtered if "Beheluli" in t["employee"])
    lines.append("TEMPO PER DIPENDENTE (su ticket filtrati, possibili sovrapposizioni lavoro di team):")
    lines.append(f"  - Daniel Mihai (alex): {format_duration(alex_min)}")
    lines.append(f"  - Enea Beheluli: {format_duration(enea_min)}")
    lines.append(f"  - Totale combinato registrato: {format_duration(total_minutes)}")
    lines.append("")
    lines.append("NOTE:")
    lines.append("  - Il 31/05/2026 è la data del go-live migrazione massiva Borello → Unes.")
    lines.append("  - Stima originale sviluppo webapp: ~40 ore (ticket TK2026050056).")
    lines.append("  - Esclusi layout ortofrutta, relazione SIPOS e installazione PV Venaria 3.")
    return lines


if __name__ == "__main__":
    main()
