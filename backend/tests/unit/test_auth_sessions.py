from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.core.auth import AuthConfig, install_auth, COOKIE_NAME

ORIGIN="https://portfolio.example.test"
KEY="a"*64

def app_for(tmp_path, now, enabled=True):
    app=FastAPI()
    install_auth(app, AuthConfig(enabled, ORIGIN, tmp_path / "sessions.sqlite3", KEY), now=lambda: now[0])
    @app.get("/api/holdings")
    def holdings(): return {"private": True}
    @app.get("/api/health")
    def health(): return {"status": "ok"}
    @app.post("/api/holdings")
    def modify(): return {"ok":True}
    @app.post("/api/backups/restore")
    def restore(): return {"ok":True}
    return app

def headers(origin=ORIGIN):
    return {"Origin":origin,"X-Portfolio-Login-Proof":KEY,"X-Portfolio-Verified-User":"owner","Authorization":"Basic b3duZXI6b2xkLXBhc3N3b3Jk"}

def test_private_api_is_denied_without_cookie_and_forged_header(tmp_path):
    now=[1000]
    with TestClient(app_for(tmp_path,now),base_url=ORIGIN) as c:
        assert c.get("/api/holdings",headers=headers()).status_code==401
        assert c.get("/api/health").status_code==200
        assert c.get("/api/auth/session").json()["authenticated"] is False
        assert c.get("/api/auth/verify").status_code==401
        assert c.post("/api/auth/login",json={"remember":False},headers={"Origin":ORIGIN}).status_code==403
        assert c.post("/api/auth/login",json={"remember":False},headers=headers("https://evil.example.test")).status_code==403

def test_cookie_lifetime_logout_revoke_replay_and_origin(tmp_path):
    now=[1000]
    app=app_for(tmp_path,now)
    with TestClient(app,base_url=ORIGIN) as c:
        login=c.post("/api/auth/login",json={"remember":True},headers=headers())
        assert login.status_code==200
        cookie=login.headers["set-cookie"]
        assert COOKIE_NAME in cookie and "HttpOnly" in cookie and "Secure" in cookie and "SameSite=strict" in cookie
        assert "Max-Age=2592000" in cookie and "Domain=" not in cookie
        token=c.cookies[COOKIE_NAME]
        assert c.get("/api/holdings").status_code==200
        assert c.get("/api/auth/verify").status_code==204
        assert c.post("/api/holdings",headers={"Origin":"https://evil.example.test"}).status_code==403
        assert c.post("/api/holdings",headers={"Origin":ORIGIN}).status_code==200
        assert c.post("/api/auth/logout",headers={"Origin":ORIGIN}).status_code==204
        c.cookies.set(COOKIE_NAME,token)
        assert c.get("/api/holdings").status_code==401

def test_auth_expiry_and_sensitive_action_reauthentication(tmp_path):
    now=[1000]
    with TestClient(app_for(tmp_path,now),base_url=ORIGIN) as c:
        login=c.post("/api/auth/login",json={"remember":False},headers=headers())
        assert "Max-Age=604800" in login.headers["set-cookie"]
        assert c.post("/api/backups/restore",headers={"Origin":ORIGIN}).status_code==200
        now[0]+=601
        blocked=c.post("/api/backups/restore",headers={"Origin":ORIGIN})
        assert blocked.status_code==403 and blocked.json()["detail"]["code"]=="REAUTH_REQUIRED"
        assert c.post("/api/auth/reauthenticate",headers=headers()).status_code==200
        assert c.post("/api/backups/restore",headers={"Origin":ORIGIN}).status_code==200
        now[0]+=604801
        assert c.get("/api/holdings").status_code==401

def test_verify_fails_closed_when_auth_disabled(tmp_path):
    with TestClient(app_for(tmp_path,[1000],enabled=False),base_url=ORIGIN) as c:
        assert c.get("/api/auth/session").json()=={"enabled":False,"authenticated":True}
        assert c.get("/api/auth/verify").status_code==503
        assert c.post("/api/auth/login",json={"remember":False},headers=headers()).status_code==503

def test_password_change_checks_current_password_and_revokes_all_devices(tmp_path):
    import base64
    now=[1000]
    app=app_for(tmp_path,now)
    def auth(password, verified=True):
        h=headers()
        h["Authorization"]="Basic "+base64.b64encode(("owner:"+password).encode()).decode()
        if not verified: h.pop("X-Portfolio-Verified-User")
        return h
    def change(client, current, new, verified=True):
        return client.post("/api/auth/password",headers=auth(current,verified),json={"new_password":new,"confirm_password":new})
    with TestClient(app,base_url=ORIGIN) as a, TestClient(app,base_url=ORIGIN) as b:
        assert change(a,"old-password","New-password-123").status_code==401
        assert a.post("/api/auth/login",headers=auth("old-password"),json={}).status_code==200
        assert b.post("/api/auth/login",headers=auth("old-password"),json={}).status_code==200
        assert change(a,"wrong","New-password-123",False).status_code==403
        assert change(a,"old-password","short").status_code==400
        assert a.post("/api/auth/password",headers=auth("old-password"),json={"new_password":"New-password-123","confirm_password":"different-password"}).status_code==400
        assert a.post("/api/auth/password",headers=auth("old-password")|{"Origin":"https://evil.example.test"},json={"new_password":"New-password-123","confirm_password":"New-password-123"}).status_code==403
        token=b.cookies[COOKIE_NAME]
        assert change(a,"old-password","New-password-123").status_code==204
        assert a.get("/api/holdings").status_code==401
        assert b.get("/api/holdings").status_code==401
        assert b.post("/api/auth/login",headers=auth("old-password"),json={}).status_code==403
        assert b.post("/api/auth/login",headers=auth("New-password-123",False),json={}).status_code==200
        assert b.post("/api/auth/reauthenticate",headers=auth("old-password")).status_code==403
        assert b.post("/api/auth/reauthenticate",headers=auth("New-password-123",False)).status_code==200
        assert change(b,"New-password-123","Next-password-456",False).status_code==204
    with TestClient(app_for(tmp_path,now),base_url=ORIGIN) as c:
        assert c.post("/api/auth/login",headers=auth("New-password-123",False),json={}).status_code==403
        assert c.post("/api/auth/login",headers=auth("Next-password-456",False),json={}).status_code==200
        assert c.post("/api/auth/login",headers={"Origin":ORIGIN,"Authorization":auth("Next-password-456",False)["Authorization"]},json={}).status_code==403

def test_administrator_recovery_revokes_sessions_and_preserves_owner(tmp_path):
    import base64
    from app.core.auth import SessionStore
    with TestClient(app_for(tmp_path,[1000]),base_url=ORIGIN) as c:
        assert c.post("/api/auth/login",headers=headers(),json={}).status_code==200
        SessionStore(tmp_path / "sessions.sqlite3").reset_password("owner","Admin-recovery-123")
        assert c.get("/api/holdings").status_code==401
        assert c.post("/api/auth/login",headers=headers(),json={}).status_code==403
        h={"Origin":ORIGIN,"X-Portfolio-Login-Proof":KEY,"Authorization":"Basic "+base64.b64encode(b"owner:Admin-recovery-123").decode()}
        assert c.post("/api/auth/login",headers=h,json={}).status_code==200
