"""Optional encrypted SQLite snapshots in PostgreSQL, serialized per database.
Single DB transaction per SQLite unit of work; no local private data in this mode.
"""
import os, sqlite3, re
from pathlib import Path
from contextlib import contextmanager
from cryptography.fernet import Fernet

MAX_BYTES=8*1024*1024
NAMES={'portfolio.sqlite3','settings.sqlite3','intelligence.sqlite3'}

def enabled(): return os.getenv('DURABLE_SQLITE','false').lower()=='true'

def identity(path):
    base=Path(os.environ['DATA_DIR']).resolve(); rel=Path(path).resolve().relative_to(base)
    parts=rel.parts
    if len(parts)==1 and parts[0] in NAMES: return str(rel)
    if len(parts)==3 and parts[0]=='users' and re.fullmatch('[a-f0-9]{32}',parts[1]) and parts[2] in NAMES: return rel.as_posix()
    raise ValueError('Invalid durable database path')

def prepare():
    if not enabled(): return
    if not os.getenv('DATABASE_URL') or not os.getenv('VAULT_KEY') or not os.getenv('DATA_DIR'):
        raise RuntimeError('Durable storage requires DATABASE_URL, VAULT_KEY and DATA_DIR')
    Fernet(os.environ['VAULT_KEY'])
    import psycopg
    with psycopg.connect(os.environ['DATABASE_URL'],connect_timeout=10) as pg:
        pg.execute('SELECT pg_advisory_xact_lock(60707001)')
        pg.execute('CREATE TABLE IF NOT EXISTS mc_private_snapshots (id TEXT PRIMARY KEY, payload BYTEA NOT NULL)')

@contextmanager
def postgres_snapshot(key):
    import psycopg
    with psycopg.connect(os.environ['DATABASE_URL'],connect_timeout=10) as pg:
        pg.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))',('market-compass:'+key,))
        row=pg.execute('SELECT payload FROM mc_private_snapshots WHERE id=%s',(key,)).fetchone()
        def save(data):
            pg.execute('INSERT INTO mc_private_snapshots(id,payload) VALUES(%s,%s) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',(key,data))
        yield bytes(row[0]) if row else None,save

@contextmanager
def connect(path, *, row_factory=None):
    if not enabled():
        c=sqlite3.connect(path,timeout=10); c.row_factory=row_factory
        try:
            with c: yield c
        finally: c.close()
        return
    key=identity(path); prefix=key.encode()+b'\0'; f=Fernet(os.environ['VAULT_KEY'])
    if Path(path).exists(): raise RuntimeError('Existing local database requires explicit migration before durable mode')
    with postgres_snapshot(key) as (encrypted,save):
        c=sqlite3.connect(':memory:'); c.row_factory=row_factory
        try:
            original=None
            if encrypted is not None:
                blob=f.decrypt(encrypted)
                if not blob.startswith(prefix): raise ValueError('Snapshot identity mismatch')
                original=blob[len(prefix):]
                if len(original)>MAX_BYTES: raise ValueError('Snapshot exceeds storage limit')
                c.deserialize(original)
            with c: yield c
            # serialize() fails for a totally uninitialized database; all stores initialize schema first.
            current=c.serialize()
            if len(current)>MAX_BYTES: raise ValueError('Storage limit reached; export and archive data before continuing')
            if current!=original: save(f.encrypt(prefix+current))
        finally: c.close()

def protect(path):
    if not enabled(): os.chmod(path,0o600)
