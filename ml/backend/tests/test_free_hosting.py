import sqlite3, threading
from contextlib import contextmanager
from datetime import datetime,timezone
from cryptography.fernet import Fernet
import pytest
from backend.app import durable
from backend.app.accounts import Accounts,password_hash
from backend.app.portfolio import Portfolio
from backend.app.settings import Vault
from backend.app.intelligence import Store

@pytest.fixture
def remote(tmp_path,monkeypatch):
    data={}; lock=threading.RLock()
    @contextmanager
    def snapshot(key):
        with lock:
            pending=[]
            yield data.get(key),pending.append
            if pending: data[key]=pending[-1]
    monkeypatch.setattr(durable,'postgres_snapshot',snapshot)
    monkeypatch.setenv('DURABLE_SQLITE','true'); monkeypatch.setenv('DATA_DIR',str(tmp_path)); monkeypatch.setenv('VAULT_KEY',Fernet.generate_key().decode())
    return tmp_path,data

def test_recreated_services_and_isolation(remote):
    root,data=remote; a=root/'users'/('a'*32); b=root/'users'/('b'*32)
    v=Vault(a); v.save({'TEST':'secret-value'}); p=Portfolio(a); p.watch('INFY.NS','test')
    assert Vault(a).get('TEST')=='secret-value' and Vault(b,env_fallback=False).get('TEST')==''
    assert not list(root.rglob('*.sqlite3')); assert all(b'secret-value' not in value for value in data.values())
    assert len(Portfolio(a).watchlist({}))==1 and Portfolio(b).watchlist({})==[]

def test_snapshot_rollback_and_identity(remote):
    root,data=remote; a=root/'users'/('a'*32)/'portfolio.sqlite3'; b=root/'users'/('b'*32)/'portfolio.sqlite3'
    with durable.connect(a) as c: c.execute('create table t (n integer)'); c.execute('insert into t values (1)')
    with pytest.raises(RuntimeError):
        with durable.connect(a) as c: c.execute('insert into t values (2)'); raise RuntimeError('abort')
    with durable.connect(a) as c: assert c.execute('select n from t').fetchall()==[(1,)]
    data[durable.identity(b)]=data[durable.identity(a)]
    with pytest.raises(ValueError,match='identity mismatch'):
        with durable.connect(b): pass

def test_concurrent_updates(remote):
    root,_=remote; p=root/'portfolio.sqlite3'
    with durable.connect(p) as c:c.execute('create table t (n integer)');c.execute('insert into t values(0)')
    def inc():
        for _ in range(8):
            with durable.connect(p) as c:c.execute('update t set n=n+1')
    threads=[threading.Thread(target=inc) for _ in range(4)]
    for t in threads:t.start()
    for t in threads:t.join()
    with durable.connect(p) as c:assert c.execute('select n from t').fetchone()==(32,)

def test_bootstrap_is_idempotent(tmp_path,monkeypatch):
    monkeypatch.delenv('DATABASE_URL',raising=False); monkeypatch.delenv('REDIS_URL',raising=False)
    monkeypatch.setenv('BOOTSTRAP_EMAIL','test@example.org'); monkeypatch.setenv('BOOTSTRAP_SALT','a'*32); monkeypatch.setenv('BOOTSTRAP_HASH',password_hash('a-valid-test-password','a'*32))
    a=Accounts(tmp_path); a.bootstrap(); user=a.find_user('test@example.org'); assert a.authenticate('test@example.org','a-valid-test-password')
    monkeypatch.setenv('BOOTSTRAP_HASH',password_hash('a-different-password','a'*32));a.bootstrap();assert a.find_user('test@example.org')==user and a.authenticate('test@example.org','a-different-password') is None
