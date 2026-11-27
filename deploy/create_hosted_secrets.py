"""Run privately on your computer, not in a shared terminal or CI log."""
import base64, getpass, hashlib, re, secrets
email=input('Account email: ').strip().lower()
if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email) or len(email)>254: raise SystemExit('Invalid email')
p=getpass.getpass('Password (12–128 characters): ')
if not 12<=len(p)<=128 or p!=getpass.getpass('Repeat password: '): raise SystemExit('Invalid or mismatching password')
salt=secrets.token_bytes(16)
h=hashlib.scrypt(p.encode(),salt=salt,n=32768,r=8,p=1,maxmem=64*1024*1024).hex()
print('Copy these into your private Render environment configuration. Never commit them.')
print('BOOTSTRAP_EMAIL='+email)
print('BOOTSTRAP_SALT='+salt.hex())
print('BOOTSTRAP_HASH='+h)
print('VAULT_KEY='+base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())
print('Keep the original VAULT_KEY securely backed up. Generating a new one cannot decrypt prior snapshots.')
