from sqlalchemy import or_, func

from app.models.cliente import Cliente


def _digits_only(value):
    return ''.join(ch for ch in (value or '') if ch.isdigit())


def clienti_search_filters(search_term):
    """Filtri OR per ricerca anagrafica (nome, recapiti, fiscale, indirizzo)."""
    term = (search_term or '').strip()
    if not term:
        return None

    pattern = f"%{term}%"
    filters = [
        Cliente.ragione_sociale.ilike(pattern),
        Cliente.email.ilike(pattern),
        Cliente.pec.ilike(pattern),
        Cliente.telefono.ilike(pattern),
        Cliente.cellulare.ilike(pattern),
        Cliente.cellulare_2.ilike(pattern),
        Cliente.cellulare_3.ilike(pattern),
        Cliente.telefono_2.ilike(pattern),
        Cliente.partita_iva.ilike(pattern),
        Cliente.codice_fiscale.ilike(pattern),
        Cliente.citta.ilike(pattern),
        Cliente.indirizzo.ilike(pattern),
        Cliente.referente.ilike(pattern),
        Cliente.codice_punto_vendita.ilike(pattern),
        Cliente.note.ilike(pattern),
    ]

    digits = _digits_only(term)
    if len(digits) >= 4:
        phone_expr = lambda col: func.replace(
            func.replace(func.coalesce(col, ''), ' ', ''),
            '-',
            ''
        )
        filters.extend([
            phone_expr(Cliente.telefono).ilike(f"%{digits}%"),
            phone_expr(Cliente.cellulare).ilike(f"%{digits}%"),
            phone_expr(Cliente.cellulare_2).ilike(f"%{digits}%"),
            phone_expr(Cliente.cellulare_3).ilike(f"%{digits}%"),
            phone_expr(Cliente.telefono_2).ilike(f"%{digits}%"),
            func.replace(func.coalesce(Cliente.partita_iva, ''), ' ', '').ilike(f"%{digits}%"),
        ])

    return or_(*filters)


def apply_clienti_search(query, search_term, active_only=False):
    if active_only:
        query = query.filter(Cliente.is_active.is_(True))
    filters = clienti_search_filters(search_term)
    if filters is not None:
        query = query.filter(filters)
    return query


def search_clienti(search_term, active_only=True, limit=25):
    query = apply_clienti_search(Cliente.query, search_term, active_only=active_only)
    return query.order_by(Cliente.ragione_sociale.asc()).limit(limit).all()


def cliente_search_payload(cliente):
    details = []
    if cliente.codice_punto_vendita:
        details.append(cliente.codice_punto_vendita)
    if cliente.citta:
        details.append(cliente.citta)
    phone = cliente.telefono_principale
    if phone:
        details.append(phone)
    if cliente.partita_iva:
        details.append(f"P.IVA {cliente.partita_iva}")
    elif cliente.email:
        details.append(cliente.email)

    return {
        'id': cliente.id,
        'text': cliente.ragione_sociale,
        'subtitle': ' · '.join(details) if details else (cliente.email or ''),
        'email': cliente.email or '',
        'telefono': cliente.telefono or '',
        'cellulare': cliente.cellulare or '',
        'citta': cliente.citta or '',
        'codice_punto_vendita': cliente.codice_punto_vendita or '',
        'referente': cliente.referente or '',
    }
