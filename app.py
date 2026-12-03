import csv
import io
import os
import zipfile
from pathlib import Path
from threading import BoundedSemaphore
import pandas as pd
from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import RequestEntityTooLarge, BadRequest
from routing import RoutingError
from optimizer import DEFAULTS, FIELDS, InputError, example, validate_rows, optimize

app = Flask(__name__, static_folder='static')
app.config['MAX_CONTENT_LENGTH'] = 2 * 1024 * 1024
slots = BoundedSemaphore(1)

@app.errorhandler(RoutingError)
def routing_error(e): return jsonify(error=str(e)), 503

@app.errorhandler(InputError)
def invalid(e): return jsonify(error=str(e)), 400
@app.errorhandler(RequestEntityTooLarge)
def too_large(e): return jsonify(error='Fichier ou requête trop volumineux (2 Mo maximum).'), 413
@app.errorhandler(BadRequest)
def bad_request(e): return jsonify(error='Requête invalide.'), 400
@app.get('/')
def index(): return send_from_directory(app.static_folder,'index.html')
@app.get('/health')
def health(): return jsonify(status='ok')
@app.get('/api/example')
def get_example(): return jsonify(rows=example(), **DEFAULTS)
@app.post('/api/import')
def import_file():
    file = request.files.get('file')
    if not file or not file.filename: raise InputError('Choisissez un fichier CSV, XLSX ou XLS.')
    ext = Path(file.filename).suffix.lower()
    raw = file.read()
    try:
        if ext == '.csv':
            try: txt = raw.decode('utf-8-sig')
            except UnicodeDecodeError: txt = raw.decode('cp1252')
            df = pd.read_csv(io.StringIO(txt), sep=None, engine='python', dtype=str, keep_default_na=False)
        elif ext in ('.xlsx','.xls'):
            if ext == '.xlsx':
                with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                    if sum(item.file_size for item in archive.infolist()) > 25 * 1024 * 1024:
                        raise InputError('Classeur décompressé trop volumineux.')
            df = pd.read_excel(io.BytesIO(raw), dtype=str, keep_default_na=False, engine='openpyxl' if ext=='.xlsx' else 'xlrd')
        else: raise InputError('Format non pris en charge.')
    except InputError: raise
    except Exception: raise InputError('Impossible de lire le fichier. Vérifiez son format.') from None
    df.columns = [str(c).strip().lower() for c in df.columns]
    if not set(FIELDS).issubset(df.columns) or df.columns.duplicated().any(): raise InputError('Colonnes attendues : nom, tonnage, priorite, lat, lon.')
    df = df[list(FIELDS)].replace(r'^\s*$', '', regex=True).fillna('')
    df = df.loc[(df != '').any(axis=1)]
    return jsonify(rows=validate_rows(df.to_dict(orient='records')))
@app.post('/api/optimize')
def calculate():
    if not request.is_json: raise InputError('Requête JSON attendue.')
    if not slots.acquire(blocking=False): return jsonify(error='Calcul en cours sur le serveur. Réessayez dans quelques secondes.'),429
    try: return jsonify(optimize(request.get_json()))
    finally: slots.release()

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT','8000')), debug=False)
