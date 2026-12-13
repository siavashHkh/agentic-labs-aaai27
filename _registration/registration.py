import csv
from contextlib import closing
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sqlite3
import sys

ORIGIN = 'https://siavashhkh.github.io'
API_PATH = '/api/tour-registration'
DB_PATH = Path(os.environ.get('REGISTRATION_DB', '/data/registrations.sqlite3'))
SEATS_PER_GROUP = 15
CAPACITY = 2 * SEATS_PER_GROUP
CLOSES_AT = datetime.fromisoformat('2027-02-23T18:30:00-05:00')
EMAIL_PATTERN = re.compile(r'[^\s@]+@[^\s@]+\.[^\s@]+')
CONTROL = re.compile(r'[\x00-\x1f\x7f]')


def connect():
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


def initialize():
    with closing(connect()) as db, db:
        db.execute('PRAGMA journal_mode = WAL')
        db.execute('''
            CREATE TABLE IF NOT EXISTS registrations (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT COLLATE NOCASE NOT NULL UNIQUE,
                optional_visit INTEGER NOT NULL CHECK (optional_visit IN (0, 1)),
                group_number INTEGER NOT NULL CHECK (group_number IN (1, 2)),
                registered_at TEXT NOT NULL
            )
        ''')


def availability():
    with closing(connect()) as db:
        count = db.execute('SELECT COUNT(*) FROM registrations').fetchone()[0]
    return {
        'state': 'closed' if datetime.now(timezone.utc) >= CLOSES_AT else ('full' if count >= CAPACITY else 'open'),
        'remaining': max(0, CAPACITY - count),
    }


def register(details):
    name = details.get('name')
    email = details.get('email')
    optional_visit = details.get('optionalVisit')
    if not isinstance(name, str) or not isinstance(email, str) or not isinstance(optional_visit, bool):
        return HTTPStatus.BAD_REQUEST, {'status': 'invalid'}
    name, email = name.strip(), email.strip().lower()
    if not (2 <= len(name) <= 120 and len(email) <= 254 and EMAIL_PATTERN.fullmatch(email)):
        return HTTPStatus.BAD_REQUEST, {'status': 'invalid'}
    if CONTROL.search(name) or CONTROL.search(email) or not name.isprintable() or not email.isprintable():
        return HTTPStatus.BAD_REQUEST, {'status': 'invalid'}

    with closing(connect()) as db, db:
        # Serialize seat selection and insertion so concurrent requests cannot exceed either cap.
        db.execute('BEGIN IMMEDIATE')
        now = datetime.now(timezone.utc)
        if now >= CLOSES_AT:
            return HTTPStatus.CONFLICT, {'status': 'closed'}

        existing = db.execute(
            'SELECT name, group_number FROM registrations WHERE email = ?', (email,)
        ).fetchone()
        if existing:
            response = {'status': 'duplicate'}
            if existing['name'].casefold() == name.casefold():
                response['group'] = existing['group_number']
            return HTTPStatus.OK, response

        counts = dict(db.execute('SELECT group_number, COUNT(*) FROM registrations GROUP BY group_number'))
        group_number = 1 if counts.get(1, 0) < SEATS_PER_GROUP else 2
        if counts.get(group_number, 0) >= SEATS_PER_GROUP:
            return HTTPStatus.CONFLICT, {'status': 'full'}
        db.execute(
            'INSERT INTO registrations (name, email, optional_visit, group_number, registered_at) VALUES (?, ?, ?, ?, ?)',
            (name, email, int(optional_visit), group_number, now.isoformat(timespec='seconds')),
        )
        return HTTPStatus.CREATED, {'status': 'registered', 'group': group_number}


def spreadsheet_value(value):
    return "'" + value if value.startswith(('=', '+', '-', '@')) else value


def export_csv(names_only):
    writer = csv.writer(sys.stdout)
    writer.writerow(['Full name', 'Group'] if names_only else [
        'Full name', 'Group', 'Email', 'Optional bioprocessing visit', 'Registered at (UTC)'
    ])
    with closing(connect()) as db:
        rows = db.execute('SELECT * FROM registrations ORDER BY group_number, id')
        for row in rows:
            values = [spreadsheet_value(row['name']), row['group_number']]
            if not names_only:
                values.extend([
                    spreadsheet_value(row['email']),
                    'Yes' if row['optional_visit'] else 'No',
                    row['registered_at'],
                ])
            writer.writerow(values)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(8)

    def log_message(self, *_):
        # Keep contact details and request URLs out of access logs.
        return

    def send_json(self, status, result=None):
        data = b'' if result is None else json.dumps(result).encode()
        self.send_response(status)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Vary', 'Origin')
        if self.headers.get('Origin') == ORIGIN:
            self.send_header('Access-Control-Allow-Origin', ORIGIN)
            self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
            self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        if data:
            self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        if data:
            self.wfile.write(data)

    def do_GET(self):
        if self.path not in ('/healthz', API_PATH):
            return self.send_json(HTTPStatus.NOT_FOUND, {'status': 'not_found'})
        try:
            state = availability()
        except sqlite3.Error:
            return self.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {'status': 'unavailable'})
        return self.send_json(HTTPStatus.OK, {'status': 'ok'} if self.path == '/healthz' else state)

    def do_OPTIONS(self):
        if self.path != API_PATH or self.headers.get('Origin') != ORIGIN:
            return self.send_json(HTTPStatus.FORBIDDEN, {'status': 'forbidden'})
        return self.send_json(HTTPStatus.NO_CONTENT)

    def do_POST(self):
        if self.path != API_PATH:
            return self.send_json(HTTPStatus.NOT_FOUND, {'status': 'not_found'})
        if self.headers.get('Origin') != ORIGIN:
            return self.send_json(HTTPStatus.FORBIDDEN, {'status': 'forbidden'})
        if self.headers.get_content_type() != 'application/json':
            return self.send_json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {'status': 'invalid'})

        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not (0 < length <= 2048):
                return self.send_json(HTTPStatus.BAD_REQUEST, {'status': 'invalid'})
            details = json.loads(self.rfile.read(length))
            if not isinstance(details, dict):
                return self.send_json(HTTPStatus.BAD_REQUEST, {'status': 'invalid'})
        except (ValueError, UnicodeError, TimeoutError):
            return self.send_json(HTTPStatus.BAD_REQUEST, {'status': 'invalid'})

        try:
            status, result = register(details)
        except sqlite3.Error:
            return self.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {'status': 'unavailable'})
        return self.send_json(status, result)


if __name__ == '__main__':
    os.umask(0o077)
    if sys.argv[1:] in (['export'], ['export-names']):
        export_csv(sys.argv[1] == 'export-names')
    else:
        initialize()
        port = int(os.environ.get('REGISTRATION_PORT', '8080'))
        ThreadingHTTPServer(('0.0.0.0', port), Handler).serve_forever()
