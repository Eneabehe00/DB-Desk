from datetime import datetime
from app import db


class Cliente(db.Model):
    __tablename__ = 'clienti'
    
    id = db.Column(db.Integer, primary_key=True)
    ragione_sociale = db.Column(db.String(200), nullable=False, index=True)
    codice_fiscale = db.Column(db.String(16), unique=True)
    partita_iva = db.Column(db.String(11), unique=True)
    
    # Dati di contatto
    email = db.Column(db.String(120), nullable=False)
    pec = db.Column(db.String(120))
    telefono = db.Column(db.String(20))
    cellulare = db.Column(db.String(20))
    cellulare_2 = db.Column(db.String(20))
    cellulare_3 = db.Column(db.String(20))
    telefono_2 = db.Column(db.String(20))
    referente = db.Column(db.String(120))
    
    # Indirizzo / punto vendita
    codice_punto_vendita = db.Column(db.String(50), index=True)
    indirizzo = db.Column(db.String(200))
    citta = db.Column(db.String(100))
    cap = db.Column(db.String(10))
    provincia = db.Column(db.String(2))
    paese = db.Column(db.String(100), default='Italia')
    
    # Contratto assistenza
    tipo_contratto = db.Column(db.String(40), default='Nessun contratto', nullable=False)
    fascia_oraria_inizio = db.Column(db.Time)
    fascia_oraria_fine = db.Column(db.Time)

    # Informazioni aggiuntive
    settore = db.Column(db.String(100))  # Settore di attività
    note = db.Column(db.Text)
    
    # Reparto di appartenenza
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=False, index=True)
    
    # Status e meta info
    is_active = db.Column(db.Boolean, default=True, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Indice composto per performance query
    __table_args__ = (
        db.Index('idx_clienti_active_ragione', 'is_active', 'ragione_sociale'),
    )
    
    # Relazione con i ticket (un cliente può avere molti ticket)
    tickets = db.relationship('Ticket', backref='cliente', lazy='dynamic', cascade='all, delete-orphan')
    
    def __init__(self, ragione_sociale, email, department_id, **kwargs):
        self.ragione_sociale = ragione_sociale
        self.email = email
        self.department_id = department_id
        for key, value in kwargs.items():
            if hasattr(self, key):
                setattr(self, key, value)
    
    @property
    def indirizzo_completo(self):
        """Restituisce l'indirizzo completo formattato"""
        parts = []
        if self.indirizzo:
            parts.append(self.indirizzo)
        if self.cap and self.citta:
            parts.append(f"{self.cap} {self.citta}")
        if self.provincia:
            parts.append(f"({self.provincia})")
        if self.paese and self.paese != 'Italia':
            parts.append(self.paese)
        return ', '.join(parts) if parts else ''
    
    @property
    def ticket_count(self):
        """Numero totale di ticket del cliente"""
        return self.tickets.count()
    
    @property
    def ticket_aperti(self):
        """Numero di ticket ancora aperti del cliente"""
        from app.models.ticket import Ticket
        return self.tickets.filter(
            Ticket.stato.in_(['Aperto', 'In Lavorazione', 'In Attesa Cliente'])
        ).count()

    @property
    def cellulari(self):
        """Fino a 3 numeri di cellulare compilati"""
        return [n for n in (self.cellulare, self.cellulare_2, self.cellulare_3) if n]

    @property
    def telefono_principale(self):
        """Primo recapito telefonico disponibile"""
        if self.cellulari:
            return self.cellulari[0]
        return self.telefono or self.telefono_2 or ''

    @property
    def ha_contratto(self):
        return bool(self.tipo_contratto) and self.tipo_contratto != 'Nessun contratto'

    @property
    def fascia_oraria_label(self):
        """Fascia oraria coperta dal contratto, es. 08:00 - 18:00"""
        inizio = self.fascia_oraria_inizio.strftime('%H:%M') if self.fascia_oraria_inizio else ''
        fine = self.fascia_oraria_fine.strftime('%H:%M') if self.fascia_oraria_fine else ''
        if inizio and fine:
            return f"{inizio} - {fine}"
        return inizio or fine or ''
    
    def __repr__(self):
        return f'<Cliente {self.ragione_sociale}>'
    
    def to_dict(self):
        """Serializzazione per JSON"""
        return {
            'id': self.id,
            'ragione_sociale': self.ragione_sociale,
            'codice_fiscale': self.codice_fiscale,
            'partita_iva': self.partita_iva,
            'email': self.email,
            'pec': self.pec,
            'telefono': self.telefono,
            'cellulare': self.cellulare,
            'cellulare_2': self.cellulare_2,
            'cellulare_3': self.cellulare_3,
            'telefono_2': self.telefono_2,
            'referente': self.referente,
            'codice_punto_vendita': self.codice_punto_vendita,
            'indirizzo_completo': self.indirizzo_completo,
            'tipo_contratto': self.tipo_contratto,
            'fascia_oraria': self.fascia_oraria_label,
            'settore': self.settore,
            'note': self.note,
            'is_active': self.is_active,
            'ticket_count': self.ticket_count,
            'ticket_aperti': self.ticket_aperti,
            'created_at': self.created_at.isoformat() if hasattr(self.created_at, 'isoformat') else self.created_at,
            'updated_at': self.updated_at.isoformat() if hasattr(self.updated_at, 'isoformat') else self.updated_at
        }