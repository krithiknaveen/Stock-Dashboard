"""Requires a disposable PostgreSQL and Redis instance. Never point at production."""
import os,uuid,pytest
from backend.app.accounts import Accounts
@pytest.mark.skipif(not (os.getenv('TEST_DATABASE_URL') and os.getenv('TEST_REDIS_URL')),reason='PostgreSQL/Redis test services not configured')
def test_postgres_redis_round_trip(tmp_path,monkeypatch):
    monkeypatch.setenv('DATABASE_URL',os.environ['TEST_DATABASE_URL']);monkeypatch.setenv('REDIS_URL',os.environ['TEST_REDIS_URL'])
    a=Accounts(tmp_path);email=f'{uuid.uuid4().hex}@example.invalid';uid=a.create(email,'test-only-password-123');token=a.authenticate(email,'test-only-password-123');assert a.lookup(token)[0]==uid
    a.set_preferences(uid,{'news':True,'prices':False,'external':False});assert a.preferences(uid)['news'];assert a.allow(uid,1);assert not a.allow(uid,1);a.logout(token);assert a.lookup(token) is None
