from flask import Blueprint, render_template, request, current_app, send_from_directory, redirect, url_for, flash, jsonify
from flask_login import login_required
import os
import zipfile
import tarfile
import shutil
import tempfile
from werkzeug.utils import secure_filename


docs_bp = Blueprint('docs', __name__)

DEFAULT_CATEGORIES = ['manuali', 'contratti', 'preventivi', 'procedure', 'dev', 'altro']


def _allowed_doc(filename, allowed_set):
    if not filename or '.' not in filename:
        return False
    ext = filename.rsplit('.', 1)[1].lower()
    return ext in {e.strip().lower() for e in allowed_set}


def _sanitize_relative_path(path):
    """Sanitizza un percorso relativo per prevenire directory traversal."""
    path = (path or '').replace('\\', '/')
    parts = []
    for part in path.split('/'):
        if part == '' or part == '.':
            continue
        elif part == '..':
            if parts:
                parts.pop()
        else:
            safe = secure_filename(part)
            if safe:
                parts.append(safe)
    return '/'.join(parts)


def _safe_folder_name(name):
    """Sanitizza un nome cartella mantenendo leggibilità."""
    name = (name or '').strip().replace('\\', '/').split('/')[-1]
    safe = secure_filename(name)
    return safe


def _category_dir(category):
    docs_root = current_app.config['DOCS_FOLDER']
    return os.path.join(docs_root, category)


def _resolve_target_dir(category, dest_path=''):
    """Restituisce la directory di destinazione sotto la categoria."""
    category_dir = _category_dir(category)
    dest_path = _sanitize_relative_path(dest_path)
    target = os.path.join(category_dir, dest_path) if dest_path else category_dir
    category_real = os.path.realpath(category_dir)
    target_real = os.path.realpath(target)
    try:
        if os.path.commonpath([category_real, target_real]) != category_real:
            return category_dir, ''
    except ValueError:
        return category_dir, ''
    return target, dest_path


def _list_subfolders(category):
    """Elenca ricorsivamente le sottocartelle relative a una categoria."""
    category_dir = _category_dir(category)
    if not os.path.isdir(category_dir):
        return []
    folders = []
    for root, dirs, _files in os.walk(category_dir):
        dirs[:] = sorted(d for d in dirs if not d.startswith('.'))
        for d in dirs:
            full = os.path.join(root, d)
            rel = os.path.relpath(full, category_dir).replace('\\', '/')
            folders.append(rel)
    return folders


def _extract_archive(archive_path, extract_to):
    """Estrae un archivio in una directory specifica."""
    try:
        lower = archive_path.lower()
        if lower.endswith('.zip'):
            with zipfile.ZipFile(archive_path, 'r') as zip_ref:
                zip_ref.extractall(extract_to)
        elif lower.endswith(('.tar.gz', '.tgz')):
            with tarfile.open(archive_path, 'r:gz') as tar_ref:
                tar_ref.extractall(extract_to)
        elif lower.endswith(('.tar.bz2', '.tbz2')):
            with tarfile.open(archive_path, 'r:bz2') as tar_ref:
                tar_ref.extractall(extract_to)
        elif lower.endswith('.tar'):
            with tarfile.open(archive_path, 'r') as tar_ref:
                tar_ref.extractall(extract_to)
        else:
            return False
        return True
    except Exception as e:
        current_app.logger.error(f"Errore durante l'estrazione dell'archivio {archive_path}: {e}")
        return False


def _get_files_from_directory_with_prefix(directory, prefix):
    """Restituisce una lista di tutti i file in una directory ricorsivamente con prefisso."""
    files = []
    for root, _dirs, filenames in os.walk(directory):
        for filename in filenames:
            full_path = os.path.join(root, filename)
            rel_path = os.path.relpath(full_path, directory).replace('\\', '/')
            files.append(f"{prefix}/{rel_path}")
    return files


def _process_uploaded_files(files, category, dest_path=''):
    """Processa i file caricati, gestendo archivi e cartelle."""
    target_base, dest_path = _resolve_target_dir(category, dest_path)
    os.makedirs(target_base, exist_ok=True)

    uploaded_files = []
    extracted_archives = []
    errors = []
    allowed = current_app.config['ALLOWED_DOC_EXTENSIONS']

    for file in files:
        if not file or not file.filename:
            continue

        original_fname = file.filename.replace('\\', '/')

        # File con percorso relativo (cartella trascinata / webkitdirectory)
        if '/' in original_fname:
            relative_path = _sanitize_relative_path(original_fname)
            if not relative_path:
                errors.append(f'Percorso non valido: {original_fname}')
                continue

            basename = os.path.basename(relative_path)
            if not _allowed_doc(basename, allowed):
                errors.append(f'Estensione file non permessa: {basename}')
                continue

            save_path = os.path.join(target_base, relative_path)
            os.makedirs(os.path.dirname(save_path), exist_ok=True)
            file.save(save_path)
            stored = f"{dest_path}/{relative_path}" if dest_path else relative_path
            uploaded_files.append(stored.replace('\\', '/'))
            continue

        fname = secure_filename(os.path.basename(original_fname))
        if not fname:
            errors.append(f'Nome file non valido: {original_fname}')
            continue

        lower = fname.lower()
        if lower.endswith(('.zip', '.tar', '.gz', '.bz2', '.tar.gz', '.tar.bz2', '.tgz', '.tbz2')):
            # Solo zip/tar sono estraibili; rar/7z restano come file se permessi
            is_extractable = (
                lower.endswith('.zip')
                or lower.endswith('.tar')
                or lower.endswith('.tar.gz')
                or lower.endswith('.tgz')
                or lower.endswith('.tar.bz2')
                or lower.endswith('.tbz2')
            )
            if is_extractable:
                temp_dir = tempfile.mkdtemp()
                try:
                    temp_archive_path = os.path.join(temp_dir, fname)
                    file.save(temp_archive_path)
                    archive_stem = fname.rsplit('.', 1)[0]
                    if lower.endswith(('.tar.gz', '.tgz')):
                        archive_stem = fname[:-7] if lower.endswith('.tar.gz') else fname[:-4]
                    elif lower.endswith(('.tar.bz2', '.tbz2')):
                        archive_stem = fname[:-8] if lower.endswith('.tar.bz2') else fname[:-5]
                    archive_stem = secure_filename(archive_stem) or 'archivio'
                    extract_dir = os.path.join(target_base, archive_stem)
                    os.makedirs(extract_dir, exist_ok=True)
                    if _extract_archive(temp_archive_path, extract_dir):
                        extracted_archives.append(fname)
                        prefix = f"{dest_path}/{archive_stem}" if dest_path else archive_stem
                        uploaded_files.extend(
                            _get_files_from_directory_with_prefix(extract_dir, prefix)
                        )
                    else:
                        errors.append(f"Errore nell'estrazione dell'archivio {fname}.")
                finally:
                    shutil.rmtree(temp_dir, ignore_errors=True)
                continue

        if _allowed_doc(fname, allowed):
            save_path = os.path.join(target_base, fname)
            file.save(save_path)
            stored = f"{dest_path}/{fname}" if dest_path else fname
            uploaded_files.append(stored)
        else:
            errors.append(f'Estensione file non permessa: {fname}')

    return uploaded_files, extracted_archives, errors


def _wants_json():
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return True
    best = request.accept_mimetypes.best_match(['application/json', 'text/html'])
    return best == 'application/json'


@docs_bp.route('/')
@login_required
def index():
    category = request.args.get('category', 'manuali')
    q = (request.args.get('q') or '').strip().lower()
    current_path = _sanitize_relative_path(request.args.get('path', ''))

    docs_root = current_app.config['DOCS_FOLDER']
    os.makedirs(docs_root, exist_ok=True)
    for c in DEFAULT_CATEGORIES:
        os.makedirs(os.path.join(docs_root, c), exist_ok=True)

    categories = sorted([
        d for d in os.listdir(docs_root)
        if os.path.isdir(os.path.join(docs_root, d))
    ])

    if category not in categories:
        category = 'manuali' if 'manuali' in categories else (categories[0] if categories else 'manuali')

    base_dir, current_path = _resolve_target_dir(category, current_path)
    # Non creare cartelle solo navigando: solo se esiste già o path vuoto
    if current_path and not os.path.isdir(base_dir):
        flash('Cartella non trovata.', 'warning')
        return redirect(url_for('docs.index', category=category))

    if not current_path:
        os.makedirs(base_dir, exist_ok=True)

    files = []
    folders = []

    try:
        for fname in sorted(os.listdir(base_dir)):
            full = os.path.join(base_dir, fname)
            if os.path.isdir(full):
                folders.append(fname)
            elif os.path.isfile(full):
                if not q or q in fname.lower():
                    files.append(fname)
    except OSError:
        pass

    allowed_exts = sorted(list(current_app.config['ALLOWED_DOC_EXTENSIONS']))

    breadcrumbs = []
    if current_path:
        parts = current_path.split('/')
        current_breadcrumb_path = ''
        for part in parts:
            current_breadcrumb_path = f"{current_breadcrumb_path}/{part}" if current_breadcrumb_path else part
            breadcrumbs.append({
                'name': part,
                'path': current_breadcrumb_path
            })

    # Albero cartelle per categoria (per selettore destinazione)
    folders_by_category = {c: _list_subfolders(c) for c in categories}
    max_upload_mb = int(current_app.config.get('MAX_CONTENT_LENGTH', 25 * 1024 * 1024) / (1024 * 1024))

    return render_template(
        'docs/index.html',
        categories=categories,
        category=category,
        files=files,
        folders=folders,
        q=q,
        current_path=current_path,
        breadcrumbs=breadcrumbs,
        allowed_exts=allowed_exts,
        folders_by_category=folders_by_category,
        max_upload_mb=max_upload_mb,
    )


@docs_bp.route('/api/folders')
@login_required
def api_folders():
    category = request.args.get('category') or 'manuali'
    docs_root = current_app.config['DOCS_FOLDER']
    if not os.path.isdir(os.path.join(docs_root, category)):
        return jsonify({'folders': []})
    return jsonify({'folders': _list_subfolders(category)})


@docs_bp.route('/create_folder', methods=['POST'])
@login_required
def create_folder():
    category = request.form.get('category') or 'manuali'
    parent_path = request.form.get('parent_path') or request.form.get('dest_path') or ''
    folder_name = _safe_folder_name(request.form.get('folder_name') or '')

    if not folder_name:
        msg = 'Nome cartella non valido.'
        if _wants_json():
            return jsonify({'success': False, 'error': msg}), 400
        flash(msg, 'error')
        return redirect(url_for('docs.index', category=category, path=parent_path))

    parent_dir, parent_path = _resolve_target_dir(category, parent_path)
    if parent_path and not os.path.isdir(parent_dir):
        msg = 'Cartella padre non trovata.'
        if _wants_json():
            return jsonify({'success': False, 'error': msg}), 404
        flash(msg, 'error')
        return redirect(url_for('docs.index', category=category))

    new_dir = os.path.join(parent_dir, folder_name)
    new_rel = f"{parent_path}/{folder_name}" if parent_path else folder_name

    if os.path.exists(new_dir):
        msg = f'La cartella "{folder_name}" esiste già.'
        if _wants_json():
            return jsonify({'success': False, 'error': msg}), 409
        flash(msg, 'warning')
        return redirect(url_for('docs.index', category=category, path=parent_path))

    try:
        os.makedirs(new_dir, exist_ok=False)
        msg = f'Cartella "{folder_name}" creata con successo.'
        if _wants_json():
            return jsonify({
                'success': True,
                'message': msg,
                'folder': new_rel,
                'folders': _list_subfolders(category),
            })
        flash(msg, 'success')
        return redirect(url_for('docs.index', category=category, path=new_rel))
    except OSError as e:
        msg = f'Errore durante la creazione della cartella: {e}'
        if _wants_json():
            return jsonify({'success': False, 'error': msg}), 500
        flash(msg, 'error')
        return redirect(url_for('docs.index', category=category, path=parent_path))


@docs_bp.route('/upload', methods=['POST'])
@login_required
def upload():
    category = request.form.get('category') or 'manuali'
    dest_path = request.form.get('dest_path') or ''

    if 'files' not in request.files and 'file' not in request.files:
        msg = 'Nessun file selezionato.'
        if _wants_json():
            return jsonify({'success': False, 'error': msg}), 400
        flash(msg, 'error')
        return redirect(url_for('docs.index', category=category, path=dest_path))

    files = []
    if 'files' in request.files:
        files = request.files.getlist('files')
    elif 'file' in request.files:
        files = [request.files['file']]

    if not files or all(not f.filename for f in files):
        msg = 'Nessun file selezionato.'
        if _wants_json():
            return jsonify({'success': False, 'error': msg}), 400
        flash(msg, 'error')
        return redirect(url_for('docs.index', category=category, path=dest_path))

    uploaded_files, extracted_archives, errors = _process_uploaded_files(files, category, dest_path)

    if _wants_json():
        success = bool(uploaded_files or extracted_archives)
        return jsonify({
            'success': success,
            'uploaded': uploaded_files,
            'extracted': extracted_archives,
            'errors': errors,
            'redirect': url_for('docs.index', category=category, path=dest_path),
            'message': (
                f'Caricati {len(uploaded_files)} documenti.'
                if len(uploaded_files) > 1
                else ('Documento caricato con successo.' if uploaded_files else None)
            ),
        }), (200 if success else 400)

    for err in errors:
        flash(err, 'error')

    if uploaded_files:
        if len(uploaded_files) == 1:
            flash('Documento caricato con successo.', 'success')
        else:
            flash(f'Caricati {len(uploaded_files)} documenti con successo.', 'success')

    if extracted_archives:
        if len(extracted_archives) == 1:
            flash(f'Archivio {extracted_archives[0]} estratto con successo.', 'success')
        else:
            flash(f'Estratti {len(extracted_archives)} archivi con successo.', 'success')

    if not uploaded_files and not extracted_archives:
        flash('Nessun file valido caricato.', 'warning')

    return redirect(url_for('docs.index', category=category, path=dest_path))


@docs_bp.route('/view/<path:category>/<path:filepath>')
@login_required
def view(category, filepath):
    docs_root = current_app.config['DOCS_FOLDER']
    filepath_parts = filepath.split('/')
    filename = filepath_parts[-1]
    subpath = '/'.join(filepath_parts[:-1]) if len(filepath_parts) > 1 else ''

    directory = os.path.join(docs_root, category, subpath) if subpath else os.path.join(docs_root, category)
    return send_from_directory(directory, filename)


@docs_bp.route('/delete', methods=['POST'])
@login_required
def delete():
    """Elimina un documento dalla categoria indicata."""
    category = request.form.get('category') or ''
    filename = request.form.get('filename') or ''
    current_path = request.form.get('current_path') or ''

    docs_root = current_app.config['DOCS_FOLDER']
    safe_name = secure_filename(filename)
    file_path = os.path.join(docs_root, category, current_path, safe_name) if current_path else os.path.join(docs_root, category, safe_name)

    if not category or not filename:
        flash('Categoria o file mancanti.', 'error')
        return redirect(url_for('docs.index', category=category or 'manuali', path=current_path))

    if not os.path.isfile(file_path):
        flash('File non trovato.', 'error')
        return redirect(url_for('docs.index', category=category, path=current_path))

    try:
        os.remove(file_path)
        flash('Documento eliminato con successo.', 'success')
    except OSError as e:
        flash(f'Errore durante l\'eliminazione: {e}', 'error')

    return redirect(url_for('docs.index', category=category, path=current_path))


@docs_bp.route('/delete_folder', methods=['POST'])
@login_required
def delete_folder():
    """Elimina una cartella dalla categoria indicata."""
    category = request.form.get('category') or ''
    foldername = request.form.get('foldername') or ''
    current_path = request.form.get('current_path') or ''

    docs_root = current_app.config['DOCS_FOLDER']
    safe_name = secure_filename(foldername)
    folder_path = os.path.join(docs_root, category, current_path, safe_name) if current_path else os.path.join(docs_root, category, safe_name)

    if not category or not foldername:
        flash('Categoria o cartella mancanti.', 'error')
        return redirect(url_for('docs.index', category=category or 'manuali', path=current_path))

    if not os.path.isdir(folder_path):
        flash('Cartella non trovata.', 'error')
        return redirect(url_for('docs.index', category=category, path=current_path))

    if foldername in DEFAULT_CATEGORIES and not current_path:
        flash('Non è possibile eliminare le categorie principali del sistema.', 'error')
        return redirect(url_for('docs.index', category=category, path=current_path))

    try:
        shutil.rmtree(folder_path)
        flash('Cartella eliminata con successo.', 'success')
    except OSError as e:
        flash(f'Errore durante l\'eliminazione della cartella: {e}', 'error')

    return redirect(url_for('docs.index', category=category, path=current_path))


@docs_bp.route('/move', methods=['POST'])
@login_required
def move():
    """Sposta un documento da una categoria a un'altra."""
    source_category = request.form.get('source_category') or ''
    target_category = request.form.get('target_category') or ''
    filename = request.form.get('filename') or ''
    current_path = request.form.get('current_path') or ''

    docs_root = current_app.config['DOCS_FOLDER']
    safe_name = secure_filename(filename)
    src_path = os.path.join(docs_root, source_category, current_path, safe_name) if current_path else os.path.join(docs_root, source_category, safe_name)
    dst_dir = os.path.join(docs_root, target_category)
    dst_path = os.path.join(dst_dir, safe_name)

    if not source_category or not target_category or not filename:
        flash('Dati per lo spostamento incompleti.', 'error')
        return redirect(url_for('docs.index', category=source_category or 'manuali', path=current_path))

    if not os.path.isfile(src_path):
        flash('File sorgente non trovato.', 'error')
        return redirect(url_for('docs.index', category=source_category, path=current_path))

    os.makedirs(dst_dir, exist_ok=True)

    if os.path.exists(dst_path):
        flash('Esiste già un file con lo stesso nome nella destinazione.', 'error')
        return redirect(url_for('docs.index', category=source_category, path=current_path))

    try:
        os.rename(src_path, dst_path)
        flash('Documento spostato con successo.', 'success')
    except OSError as e:
        flash(f'Errore durante lo spostamento: {e}', 'error')
        return redirect(url_for('docs.index', category=source_category, path=current_path))

    return redirect(url_for('docs.index', category=target_category))
