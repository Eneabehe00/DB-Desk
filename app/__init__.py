from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect
from flask_mail import Mail
from sqlalchemy import inspect, text
from config import config
import os

# Inizializzazione delle estensioni
db = SQLAlchemy()
login_manager = LoginManager()
csrf = CSRFProtect()
mail = Mail()


def create_app(config_name='default'):
    """Factory pattern per creare l'applicazione Flask"""
    
    app = Flask(__name__)
    
    # Carica la configurazione
    app.config.from_object(config[config_name])
    
    # Disabilita cache template per development
    app.config['TEMPLATES_AUTO_RELOAD'] = True
    app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0
    
    # Inizializza le estensioni
    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)
    mail.init_app(app)
    
    # Configura Flask-Login
    login_manager.login_view = 'auth.login'
    login_manager.login_message = 'Devi effettuare il login per accedere a questa pagina.'
    login_manager.login_message_category = 'info'
    
    @login_manager.user_loader
    def load_user(user_id):
        from app.models.user import User
        return User.query.get(int(user_id))
    
    # Context processor per CSRF token
    @app.context_processor
    def inject_csrf_token():
        from flask_wtf.csrf import generate_csrf
        return dict(csrf_token=generate_csrf)

    # Context processor per la data/ora corrente
    @app.context_processor
    def inject_now():
        from datetime import datetime
        return dict(now=datetime.utcnow())
    
    # Registra i blueprint
    from app.routes.auth import auth_bp
    from app.routes.main import main_bp
    from app.routes.tickets import tickets_bp
    from app.routes.clients import clients_bp
    from app.routes.reports import reports_bp
    from app.routes.settings import settings_bp
    from app.routes.docs import docs_bp
    from app.routes.magazzino import magazzino_bp
    from app.routes.macchine import macchine_bp
    from app.routes.fogli_tecnici import fogli_tecnici_bp

    app.register_blueprint(auth_bp, url_prefix='/auth')
    app.register_blueprint(main_bp)
    app.register_blueprint(tickets_bp, url_prefix='/tickets')
    app.register_blueprint(clients_bp, url_prefix='/clients')
    app.register_blueprint(reports_bp, url_prefix='/reports')
    app.register_blueprint(settings_bp, url_prefix='/settings')
    app.register_blueprint(docs_bp, url_prefix='/docs')
    app.register_blueprint(magazzino_bp, url_prefix='/magazzino')
    app.register_blueprint(macchine_bp, url_prefix='/macchine')
    app.register_blueprint(fogli_tecnici_bp, url_prefix='/fogli-tecnici')

    # 413 viene sollevato prima del routing: serve handler a livello app
    from werkzeug.exceptions import RequestEntityTooLarge
    from flask import request, flash, redirect, url_for, jsonify

    @app.errorhandler(RequestEntityTooLarge)
    def handle_request_entity_too_large(e):
        max_mb = int(app.config.get('MAX_CONTENT_LENGTH', 0) / (1024 * 1024)) or 100
        msg = (
            f'Caricamento troppo grande (limite {max_mb} MB per richiesta). '
            'Prova a caricare meno file alla volta o file più piccoli.'
        )
        wants_json = (
            request.headers.get('X-Requested-With') == 'XMLHttpRequest'
            or request.accept_mimetypes.best_match(['application/json', 'text/html']) == 'application/json'
        )
        if wants_json:
            return jsonify({'success': False, 'error': msg}), 413
        flash(msg, 'error')
        category = request.form.get('category') or request.args.get('category') or 'manuali'
        dest_path = request.form.get('dest_path') or ''
        return redirect(url_for('docs.index', category=category, path=dest_path)), 413

    # Crea le tabelle del database
    with app.app_context():
        # Assicurati che le cartelle di upload esistano
        os.makedirs(app.config['ATTACHMENTS_FOLDER'], exist_ok=True)
        os.makedirs(app.config['DOCS_FOLDER'], exist_ok=True)
        
        # Crea cartelle per fogli tecnici
        fogli_tecnici_base = os.path.join(app.config['UPLOAD_FOLDER'], 'fogli_tecnici_pdf')
        signatures_folder = os.path.join(app.config['UPLOAD_FOLDER'], 'signatures')
        os.makedirs(fogli_tecnici_base, exist_ok=True)
        os.makedirs(signatures_folder, exist_ok=True)
        
        db.create_all()
        _ensure_ticket_report_columns()
        _ensure_fogli_tecnici_columns()
        _ensure_cliente_anagrafica_columns()
        
        # Avvia lo scheduler per l'import email automatico
        from app.services.scheduler import email_scheduler
        email_scheduler.app = app
        email_scheduler.start()
    
    return app


def _ensure_ticket_report_columns():
    """Aggiunge colonne mancanti per i report ticket senza migrazioni."""
    inspector = inspect(db.engine)
    if 'tickets' not in inspector.get_table_names():
        return

    existing_columns = {col['name'] for col in inspector.get_columns('tickets')}
    alter_statements = []

    if 'ora_inizio_lavoro' not in existing_columns:
        alter_statements.append("ALTER TABLE tickets ADD COLUMN ora_inizio_lavoro DATETIME NULL")
    if 'ora_fine_lavoro' not in existing_columns:
        alter_statements.append("ALTER TABLE tickets ADD COLUMN ora_fine_lavoro DATETIME NULL")
    if 'tipo_operazione' not in existing_columns:
        alter_statements.append("ALTER TABLE tickets ADD COLUMN tipo_operazione VARCHAR(80) NULL")
    if 'criticita_rilevate' not in existing_columns:
        alter_statements.append("ALTER TABLE tickets ADD COLUMN criticita_rilevate TEXT NULL")
    if 'attivita_non_concluse' not in existing_columns:
        alter_statements.append("ALTER TABLE tickets ADD COLUMN attivita_non_concluse TEXT NULL")
    if 'data_ora_intervento_stimato' not in existing_columns:
        alter_statements.append("ALTER TABLE tickets ADD COLUMN data_ora_intervento_stimato DATETIME NULL")
    if 'escluso_da_report_giornaliero' not in existing_columns:
        alter_statements.append(
            "ALTER TABLE tickets ADD COLUMN escluso_da_report_giornaliero TINYINT(1) NOT NULL DEFAULT 0"
        )

    if not alter_statements:
        return

    with db.engine.begin() as connection:
        for statement in alter_statements:
            connection.execute(text(statement))


def _ensure_fogli_tecnici_columns():
    """Corregge tipi/colonne dei fogli tecnici senza migrazioni manuali."""
    inspector = inspect(db.engine)
    if 'fogli_tecnici' not in inspector.get_table_names():
        return

    columns = {col['name']: col for col in inspector.get_columns('fogli_tecnici')}
    alter_statements = []

    if 'intervento_in_garanzia' not in columns:
        alter_statements.append(
            "ALTER TABLE fogli_tecnici "
            "ADD COLUMN intervento_in_garanzia TINYINT(1) NOT NULL DEFAULT 0"
        )

    pagamento_col = columns.get('pagamento_immediato')
    if pagamento_col:
        col_type = str(pagamento_col['type']).lower()
        if 'varchar' in col_type or 'char' in col_type:
            alter_statements.extend([
                "UPDATE fogli_tecnici SET pagamento_immediato = CASE "
                "WHEN pagamento_immediato IN ('1', 'true', 'True', 'yes', 'y', 't') THEN 1 "
                "ELSE 0 END",
                "ALTER TABLE fogli_tecnici "
                "MODIFY COLUMN pagamento_immediato TINYINT(1) NOT NULL DEFAULT 0 "
                "COMMENT 'Intervento già pagato (0=No, 1=Sì)'",
            ])

    if not alter_statements:
        return

    with db.engine.begin() as connection:
        for statement in alter_statements:
            connection.execute(text(statement))

def _ensure_cliente_anagrafica_columns():
    """Aggiunge campi anagrafica punto vendita senza migrazioni."""
    inspector = inspect(db.engine)
    if 'clienti' not in inspector.get_table_names():
        return

    existing_columns = {col['name'] for col in inspector.get_columns('clienti')}
    alter_statements = []

    if 'pec' not in existing_columns:
        alter_statements.append("ALTER TABLE clienti ADD COLUMN pec VARCHAR(120) NULL")
    if 'telefono_2' not in existing_columns:
        alter_statements.append("ALTER TABLE clienti ADD COLUMN telefono_2 VARCHAR(20) NULL")
    if 'cellulare_2' not in existing_columns:
        alter_statements.append("ALTER TABLE clienti ADD COLUMN cellulare_2 VARCHAR(20) NULL")
    if 'cellulare_3' not in existing_columns:
        alter_statements.append("ALTER TABLE clienti ADD COLUMN cellulare_3 VARCHAR(20) NULL")
    if 'referente' not in existing_columns:
        alter_statements.append("ALTER TABLE clienti ADD COLUMN referente VARCHAR(120) NULL")
    if 'codice_punto_vendita' not in existing_columns:
        alter_statements.append("ALTER TABLE clienti ADD COLUMN codice_punto_vendita VARCHAR(50) NULL")
    if 'tipo_contratto' not in existing_columns:
        alter_statements.append(
            "ALTER TABLE clienti ADD COLUMN tipo_contratto VARCHAR(40) NOT NULL DEFAULT 'Nessun contratto'"
        )
    if 'fascia_oraria_inizio' not in existing_columns:
        alter_statements.append("ALTER TABLE clienti ADD COLUMN fascia_oraria_inizio TIME NULL")
    if 'fascia_oraria_fine' not in existing_columns:
        alter_statements.append("ALTER TABLE clienti ADD COLUMN fascia_oraria_fine TIME NULL")

    if not alter_statements:
        return

    with db.engine.begin() as connection:
        for statement in alter_statements:
            connection.execute(text(statement))

