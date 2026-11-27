"""Create deployable static frontend + same-origin HTTPS API rewrites. No credentials copied."""
import argparse,json,shutil
from pathlib import Path
from urllib.parse import urlparse
p=argparse.ArgumentParser();p.add_argument('backend_url');p.add_argument('--output',default='vercel-site');a=p.parse_args();u=urlparse(a.backend_url)
if u.scheme!='https' or not u.hostname or u.username or u.password or u.path not in ('','/') or u.query or u.fragment: p.error('Supply the HTTPS origin of your deployed backend')
root=Path(__file__).resolve().parents[1];out=Path(a.output);out.mkdir(parents=True,exist_ok=False)
for f in (root/'frontend').iterdir():
    if f.is_file():shutil.copy2(f,out/f.name)
f=out/'index.html';f.write_text(f.read_text().replace('</head>','<meta name="mc-http-only" content="true"></head>'),encoding='utf8')
(out/'vercel.json').write_text(json.dumps({'rewrites':[{'source':'/api/:path*','destination':a.backend_url.rstrip('/')+'/api/:path*'}],'headers':[{'source':'/(.*)','headers':[{'key':'X-Content-Type-Options','value':'nosniff'},{'key':'Referrer-Policy','value':'no-referrer'},{'key':'X-Frame-Options','value':'DENY'},{'key':'Content-Security-Policy','value':"default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"}]}]},indent=2))
print('Prepared static frontend at',out,'; configure backend PUBLIC_ORIGIN to exact Vercel HTTPS URL before sign-in.')
