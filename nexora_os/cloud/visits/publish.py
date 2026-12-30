"""Create an owner-only local report key. Only its verification hash goes to Cloudflare."""
import hashlib, os, secrets, subprocess
from pathlib import Path
import win32crypt
folder=Path(os.environ["LOCALAPPDATA"])/"Aeris"
folder.mkdir(exist_ok=True)
key=folder/"portfolio-report.dpapi"
if not key.exists():
    with key.open("xb") as out:
        out.write(win32crypt.CryptProtectData(secrets.token_hex(32).encode(),"Aeris visit report",None,None,None,1))
digest=hashlib.sha256(win32crypt.CryptUnprotectData(key.read_bytes(),None,None,None,1)[1]).hexdigest()
cloud=Path(__file__).resolve().parent.parent
subprocess.run(["node","node_modules/wrangler/bin/wrangler.js","deploy","--config","visits/wrangler.jsonc","--var","REPORT_HASH:"+digest],cwd=cloud,check=True)
