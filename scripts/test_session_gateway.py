"""Test the real Nginx and API images on an isolated Docker network.

No production credentials, ports, databases or containers are used.
"""
import argparse
import os
from pathlib import Path
import secrets
import subprocess
import sys

PROBE = r'''
import base64, http.client, json, sqlite3, time
ORIGIN="https://portfolio.test"
def req(path,method="GET", *, host="gateway", cookie=None, auth=None, origin=None, body=None, extra=None):
    h={"Host":"portfolio.test",**(extra or {})}
    if cookie: h["Cookie"]=cookie
    if auth: h["Authorization"]="Basic "+base64.b64encode(auth.encode()).decode()
    if origin: h["Origin"]=origin
    if body is not None: h["Content-Type"]="application/json"; body=json.dumps(body)
    con=http.client.HTTPConnection(host,80 if host=="gateway" else 8000,timeout=10)
    try:
        con.request(method,path,body=body,headers=h)
        r=con.getresponse()
        return r.status,{k.lower():v for k,v in r.getheaders()},r.read()
    finally: con.close()

for i in range(45):
    try:
        s,h,b=req("/api/auth/session")
        if s==200: break
    except (OSError,http.client.HTTPException): pass
    time.sleep(2)
else: raise AssertionError("test gateway did not start")
assert json.loads(b)["authenticated"] is False
s,h,b=req("/")
assert s==200 and b"index" in b.lower()
s,h,b=req("/api/holdings")
assert s==401 and "www-authenticate" not in h
s,h,b=req("/api/holdings",auth="test-owner:test-password")
assert s==401
s,h,b=req("/api/holdings",host="api",extra={"X-Portfolio-Login-Proof":"forged","X-Portfolio-Verified-User":"test-owner"})
assert s==401
s,h,b=req("/api/auth/login","POST",host="api",origin=ORIGIN,body={"remember":False},extra={"X-Portfolio-Login-Proof":"forged","X-Portfolio-Verified-User":"test-owner"})
assert s==403
s,h,b=req("/api/auth/login","POST",auth="test-owner:wrong",origin=ORIGIN,body={"remember":False})
assert s==403 and "www-authenticate" not in h, (s,list(h))
s,h,b=req("/api/auth/login","POST",auth="test-owner:test-password",origin="https://other.portfolio.test",body={"remember":False})
assert s==403
s,h,b=req("/api/auth/login","POST",auth="test-owner:test-password",origin=ORIGIN,body={"remember":True})
assert s==200, s
sc=h["set-cookie"]
assert all(value in sc for value in ["Secure","HttpOnly","SameSite=strict","Max-Age=2592000"])
assert "Domain=" not in sc
cookie=sc.split(";",1)[0]
assert req("/api/holdings",cookie=cookie)[0]==200
assert req("/api/holdings","POST",cookie=cookie,origin="https://other.portfolio.test",body={})[0]==403
assert req("/api/holdings","POST",cookie=cookie,origin=ORIGIN,body={})[0]==200
assert req("/api/backups/restore","POST",cookie=cookie,origin=ORIGIN,body={})[0]==200
with sqlite3.connect("/var/lib/portfolio-auth/sessions.sqlite3") as db:
    db.execute("UPDATE sessions SET authenticated_at=0")
s,h,b=req("/api/backups/restore","POST",cookie=cookie,origin=ORIGIN,body={})
assert s==403 and json.loads(b)["detail"]["code"]=="REAUTH_REQUIRED"
assert req("/api/auth/reauthenticate","POST",cookie=cookie,origin=ORIGIN,auth="test-owner:test-password")[0]==200
assert req("/api/backups/restore","POST",cookie=cookie,origin=ORIGIN,body={})[0]==200
# Make room in the production rate limiter before exercising rotation.
time.sleep(21)
s,h,b=req("/api/auth/login","POST",auth="test-owner:test-password",origin=ORIGIN,body={})
assert s==200, s
second=h["set-cookie"].split(";",1)[0]
data={"new_password":"Changed-test-password-123","confirm_password":"Changed-test-password-123"}
assert req("/api/auth/password","POST",cookie=cookie,auth="test-owner:wrong",origin=ORIGIN,body=data)[0]==403
assert req("/api/auth/password","POST",cookie=cookie,auth="test-owner:test-password",origin=ORIGIN,body=data)[0]==204
assert req("/api/holdings",cookie=cookie)[0]==401
assert req("/api/holdings",cookie=second)[0]==401
time.sleep(21)
s,h,b=req("/api/auth/login","POST",auth="test-owner:test-password",origin=ORIGIN,body={})
assert s==403 and "www-authenticate" not in h
s,h,b=req("/api/auth/login","POST",auth="test-owner:Changed-test-password-123",origin=ORIGIN,body={})
assert s==200 and "www-authenticate" not in h, (s,b[:200])
changed=h["set-cookie"].split(";",1)[0]
assert req("/api/holdings",cookie=changed)[0]==200
assert req("/api/auth/reauthenticate","POST",cookie=changed,origin=ORIGIN,auth="test-owner:Changed-test-password-123")[0]==200
assert req("/api/auth/logout","POST",cookie=changed,origin=ORIGIN)[0]==204
assert req("/api/holdings",cookie=changed)[0]==401
print("ISOLATED_GATEWAY_TEST_OK")
'''

MOCK_API = '''
from fastapi import FastAPI
from app.core.auth import AuthConfig, install_auth
from app.core.config import get_settings
import uvicorn
app=FastAPI()
install_auth(app,AuthConfig.from_settings(get_settings()))
@app.get("/api/holdings")
def get_holdings(): return {"synthetic":True}
@app.post("/api/holdings")
def put_holdings(): return {"ok":True}
@app.post("/api/backups/restore")
def restore(): return {"ok":True}
uvicorn.run(app,host="0.0.0.0",port=8000,access_log=False)
'''

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--docker",default="docker")
    parser.add_argument("--api-image",required=True)
    parser.add_argument("--frontend-image",required=True)
    parser.add_argument("--template",type=Path,required=True)
    parser.add_argument("--work-dir",type=Path,required=True)
    args=parser.parse_args()
    folder=args.work_dir.resolve()
    folder.mkdir(mode=0o700,parents=False,exist_ok=False)
    state=folder/"state"
    state.mkdir(mode=0o700)
    key=secrets.token_hex(32)
    (state/"proxy.key").write_text(key,encoding="ascii")
    os.chmod(state/"proxy.key",0o600)
    # Synthetic test password only; the real htpasswd is deliberately not mounted.
    hashed=subprocess.check_output(["openssl","passwd","-apr1","-stdin"],input=b"test-password\n").decode().strip()
    (folder/"htpasswd").write_text("test-owner:"+hashed+"\n",encoding="ascii")
    os.chmod(folder/"htpasswd",0o644)
    rendered=args.template.read_text(encoding="utf-8").replace("__PORTFOLIO_PROXY_KEY__",key).replace("__PORTFOLIO_PUBLIC_ORIGIN__","https://portfolio.test")
    (folder/"nginx.conf").write_text(rendered,encoding="utf-8")
    os.chmod(folder/"nginx.conf",0o600)
    suffix=secrets.token_hex(4)
    network="portfolio-auth-test-"+suffix
    api=network+"-api"
    gateway=network+"-gateway"
    created=[]
    net_created=False
    def docker(*values,**kwargs):
        return subprocess.run([args.docker,*values],check=True,**kwargs)
    try:
        docker("network","create","--internal",network,stdout=subprocess.DEVNULL)
        net_created=True
        docker("run","-d","--name",api,"--network",network,"--network-alias","api",
               "-e","AUTH_ENABLED=true","-e","PUBLIC_URL=https://portfolio.test",
               "-v",f"{state}:/var/lib/portfolio-auth","--entrypoint","python",
               args.api_image,"-c",MOCK_API,stdout=subprocess.DEVNULL)
        created.append(api)
        docker("run","-d","--name",gateway,"--network",network,"--network-alias","gateway",
               "-v",f"{folder / 'htpasswd'}:/etc/nginx/.htpasswd:ro",
               "-v",f"{folder / 'nginx.conf'}:/etc/nginx/conf.d/default.conf:ro",
               args.frontend_image,stdout=subprocess.DEVNULL)
        created.append(gateway)
        docker("exec",api,"python","-c",PROBE)
    finally:
        for name in reversed(created):
            subprocess.run([args.docker,"rm","-f",name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        if net_created:
            subprocess.run([args.docker,"network","rm",network],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

if __name__=="__main__":
    main()
