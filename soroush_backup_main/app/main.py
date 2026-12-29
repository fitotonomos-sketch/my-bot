import asyncio, uuid, secrets, logging
from datetime import datetime, timedelta, timezone
from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from .config import settings
from .crypto import seal, unseal
from .miniapp_auth import validate_init_data
from .supabase import SupabaseStore
from .soroush import make_client, get_phone_hash, obj_value
from .sync import sync_one_account

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("soroush_backup")
app = FastAPI(title="Soroush Plus Backup", version="1.1.0")
app.mount("/static", StaticFiles(directory="static"), name="static")
store = None
pending_tasks: set[asyncio.Task] = set()
bot_task = None

@app.on_event("startup")
async def startup():
    global store, bot_task
    try:
        store = SupabaseStore()
        log.info("Supabase configuration loaded")
    except Exception as exc:
        store = None
        log.error("Supabase initialization failed: %s", exc)
    if settings.bot_token:
        from .bot import run_soroush_bot
        bot_task = asyncio.create_task(run_soroush_bot())

@app.on_event("shutdown")
async def shutdown():
    tasks = list(pending_tasks)
    for task in tasks: task.cancel()
    if tasks: await asyncio.gather(*tasks, return_exceptions=True)
    if bot_task:
        bot_task.cancel()
        await asyncio.gather(bot_task, return_exceptions=True)

@app.get("/health")
async def health():
    return {"ok": True, "service": "soroush-plus-backup", "supabase_configured": store is not None}

@app.get("/api/status")
async def api_status():
    missing = [k for k, v in (("SUPABASE_URL", settings.supabase_url), ("SUPABASE_SERVICE_ROLE_KEY", settings.supabase_key), ("FERNET_KEY", settings.fernet_key), ("ADMIN_TOKEN", settings.admin_token), ("SPLUS_BOT_TOKEN", settings.bot_token)) if not v]
    result = {"ok": not missing, "supabase_configured": store is not None, "missing_environment": missing,
              "miniapp_auth_required": settings.require_miniapp_auth}
    if store is not None:
        try:
            await store.ping()
            result["supabase_connection"] = "connected"
            result["schema"] = "available"
        except Exception as exc:
            result["supabase_connection"] = "failed"
            result["supabase_error"] = str(exc)[:400]
    else:
        result["supabase_connection"] = "not_configured"
    return result

@app.get("/")
async def home(): return FileResponse("static/admin.html")

@app.get("/miniapp")
async def miniapp(): return FileResponse("static/miniapp.html")

class LoginRequest(BaseModel):
    phone: str = Field(min_length=7, max_length=24)
    initData: str = ""

class VerifyRequest(BaseModel):
    challenge_id: str
    code: str = Field(min_length=4, max_length=10)
    password: str | None = None
    initData: str = ""

async def miniapp_user(init_data: str):
    if not settings.require_miniapp_auth and not init_data:
        return {"id": "local-dev", "first_name": "Local"}
    try:
        user = validate_init_data(init_data)
        # Soroush identity is treated as an opaque string; no numeric-ID assumption.
        identity = user.get("id") or user.get("user_id")
        if identity is None or not str(identity).strip(): raise ValueError("Mini App user identity is missing")
        user["id"] = str(identity)
        return user
    except Exception as exc:
        raise HTTPException(401, f"Mini App authentication failed: {exc}")

def require_store():
    global store
    if store is None:
        try: store = SupabaseStore()
        except Exception as exc: raise HTTPException(503, str(exc))
    return store

async def admin_guard(authorization: str | None = Header(default=None)):
    token = (authorization or "").removeprefix("Bearer ").strip()
    if not settings.admin_token or not secrets.compare_digest(token, settings.admin_token):
        raise HTTPException(401, "رمز پنل نامعتبر است؛ مقدار ADMIN_TOKEN را بررسی کنید.")
    return True

def normalize_phone(value: str) -> str:
    phone = "".join(ch for ch in value.strip() if ch.isdigit() or ch == "+")
    if phone.startswith("0098"): phone = "+98" + phone[4:]
    elif phone.startswith("98"): phone = "+" + phone
    elif phone.startswith("09"): phone = "+98" + phone[1:]
    if not phone.startswith("+"):
        raise HTTPException(422, "شماره را با کد کشور وارد کنید؛ برای ایران 09xxxxxxxxx یا +989xxxxxxxxx قابل قبول است.")
    if len(phone) < 9 or len(phone) > 16:
        raise HTTPException(422, "فرمت شماره تلفن معتبر نیست.")
    return phone

@app.post("/api/login/request")
async def request_login(body: LoginRequest, db: SupabaseStore = Depends(require_store)):
    user = await miniapp_user(body.initData)
    phone = normalize_phone(body.phone)
    client = make_client("")
    try:
        await client.connect()
        sent = await client.send_code_request(phone)
        phone_hash = obj_value(sent, "phone_code_hash") or get_phone_hash(client, phone)
        if not phone_hash: raise RuntimeError("SPlusthon did not provide phone_code_hash; update/check the SPlusthon login API")
        session_string = client.session.save()
        if not session_string: raise RuntimeError("Could not save the temporary login session")
        challenge_id = str(uuid.uuid4())
        await db.insert("splus_login_challenges", {"id": challenge_id, "owner_id": str(user["id"]), "phone": phone,
            "phone_code_hash_ciphertext": seal(str(phone_hash)), "session_ciphertext": seal(session_string),
            "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()})
        return {"ok": True, "challenge_id": challenge_id, "message": "کد ورود ارسال شد؛ کد را در همین صفحه وارد کنید."}
    except HTTPException: raise
    except Exception as exc:
        log.exception("Soroush login request failed")
        raise HTTPException(400, f"Login request failed: {str(exc)[:300]}")
    finally:
        try: await client.disconnect()
        except Exception: pass

@app.post("/api/login/verify")
async def verify_login(body: VerifyRequest, db: SupabaseStore = Depends(require_store)):
    user = await miniapp_user(body.initData)
    rows = await db.select("splus_login_challenges", {"id": f"eq.{body.challenge_id}", "owner_id": f"eq.{user['id']}", "select": "*"})
    if not rows: raise HTTPException(404, "Login challenge not found; request a fresh code")
    challenge = rows[0]
    if datetime.fromisoformat(challenge["expires_at"].replace("Z", "+00:00")) < datetime.now(timezone.utc):
        await db.delete("splus_login_challenges", {"id": f"eq.{body.challenge_id}"})
        raise HTTPException(410, "Login code expired. Request a new one.")
    client = make_client(unseal(challenge["session_ciphertext"]))
    try:
        await client.connect()
        try:
            me = await client.sign_in(phone=challenge["phone"], code=body.code,
                                      phone_code_hash=unseal(challenge["phone_code_hash_ciphertext"]))
        except Exception as exc:
            if "SessionPasswordNeeded" in type(exc).__name__:
                if not body.password: raise HTTPException(428, "Two-step verification password required")
                me = await client.sign_in(phone=challenge["phone"], password=body.password)
            else: raise
        if not await client.is_user_authorized(): raise HTTPException(401, "Soroush did not authorize this session")
        me = me or await client.get_me()
        session_string = client.session.save()
        if not session_string: raise RuntimeError("Could not save authenticated session")
        account_id = str(uuid.uuid4())
        first = obj_value(me, "first_name", default="") or ""
        last = obj_value(me, "last_name", default="") or ""
        await db.insert("splus_accounts", {"id": account_id, "owner_id": str(user["id"]), "phone": challenge["phone"],
            "display_name": (first + " " + last).strip(), "remote_user_id": str(obj_value(me, "id", default="") or ""),
            "session_ciphertext": seal(session_string), "status": "queued"})
        await db.delete("splus_login_challenges", {"id": f"eq.{body.challenge_id}"})
        task = asyncio.create_task(sync_one_account(db, {"id": account_id, "session_ciphertext": seal(session_string)}))
        pending_tasks.add(task)
        task.add_done_callback(pending_tasks.discard)
        return {"ok": True, "account_id": account_id, "message": "ورود موفق بود؛ پشتیبان‌گیری شروع شد."}
    except HTTPException: raise
    except Exception as exc:
        log.exception("Soroush login verification failed")
        raise HTTPException(400, f"Verification failed: {str(exc)[:350]}")
    finally:
        try: await client.disconnect()
        except Exception: pass

@app.get("/api/admin/accounts")
async def admin_accounts(db: SupabaseStore = Depends(require_store), _=Depends(admin_guard)):
    return await db.select("splus_accounts", {"select":"id,owner_id,phone,display_name,status,last_backup_at,last_error,created_at", "order":"created_at.desc"})

@app.post("/api/admin/accounts/{account_id}/sync")
async def admin_sync(account_id: str, db: SupabaseStore = Depends(require_store), _=Depends(admin_guard)):
    rows = await db.select("splus_accounts", {"id":f"eq.{account_id}","select":"*"})
    if not rows: raise HTTPException(404,"Account not found")
    task = asyncio.create_task(sync_one_account(db, rows[0]))
    pending_tasks.add(task); task.add_done_callback(pending_tasks.discard)
    return {"ok":True,"message":"Backup queued"}

@app.get("/api/admin/accounts/{account_id}/chats")
async def admin_chats(account_id: str, db: SupabaseStore = Depends(require_store), _=Depends(admin_guard)):
    return await db.select("splus_chats", {"account_id":f"eq.{account_id}","select":"remote_id,title,phone,username,last_message_at","order":"last_message_at.desc.nullslast"})

@app.get("/api/admin/accounts/{account_id}/messages/{chat_id}")
async def admin_messages(account_id: str, chat_id: str, db: SupabaseStore = Depends(require_store), _=Depends(admin_guard)):
    return await db.select("splus_messages", {"account_id":f"eq.{account_id}","chat_id":f"eq.{chat_id}","select":"remote_id,sender_id,message_text,sent_at,is_outgoing,media_type","order":"sent_at.asc"})

@app.get("/api/admin/accounts/{account_id}/contacts")
async def admin_contacts(account_id: str, db: SupabaseStore = Depends(require_store), _=Depends(admin_guard)):
    return await db.select("splus_contacts", {"account_id":f"eq.{account_id}","select":"remote_id,first_name,last_name,username,phone","order":"first_name.asc"})

@app.get("/api/admin/accounts/{account_id}/export")
async def admin_export(account_id: str, db: SupabaseStore = Depends(require_store), _=Depends(admin_guard)):
    accounts = await db.select("splus_accounts", {"id":f"eq.{account_id}","select":"phone,display_name"})
    if not accounts: raise HTTPException(404,"Account not found")
    chats = await db.select("splus_chats", {"account_id":f"eq.{account_id}","select":"remote_id,title"})
    contacts = await db.select("splus_contacts", {"account_id":f"eq.{account_id}","select":"first_name,last_name,phone,username"})
    import html
    esc = lambda x: html.escape(str(x or ""), quote=True)
    sections=[]
    for chat in chats:
        msgs=await db.select("splus_messages", {"account_id":f"eq.{account_id}","chat_id":f"eq.{chat['remote_id']}","select":"sender_id,message_text,sent_at,is_outgoing,media_type","order":"sent_at.asc"})
        blocks="".join(f"<article class='{ 'out' if m.get('is_outgoing') else 'in' }'><small>{esc(m.get('sent_at'))} · {esc(m.get('sender_id'))}</small><p>{esc(m.get('message_text') or '[رسانه]')}</p></article>" for m in msgs)
        sections.append(f"<section><h2>{esc(chat.get('title'))}</h2>{blocks}</section>")
    contact_html="".join(f"<li>{esc((c.get('first_name') or '')+' '+(c.get('last_name') or ''))} · {esc(c.get('phone') or c.get('username'))}</li>" for c in contacts)
    html_doc=f"<!doctype html><html lang='fa' dir='rtl'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>بک‌آپ سروش‌پلاس</title><style>body{{font:15px sans-serif;background:#101827;color:#e8eef8;max-width:1000px;margin:30px auto;padding:20px}}section{{background:#182438;padding:16px;border-radius:14px;margin:18px 0}}article{{padding:10px 14px;margin:8px;border-radius:10px;background:#24364e;max-width:80%}}.out{{margin-right:auto;background:#124b45}}small{{color:#a8b7cb}}p{{white-space:pre-wrap}}</style><h1>پشتیبان سروش‌پلاس</h1><p>{esc(accounts[0].get('display_name'))} · {esc(accounts[0].get('phone'))}</p><h2>مخاطبین ({len(contacts)})</h2><ul>{contact_html}</ul><h2>گفت‌وگوهای خصوصی ({len(chats)})</h2>{''.join(sections)}</html>"
    return Response(content=html_doc, media_type="text/html; charset=utf-8", headers={"Content-Disposition":f"attachment; filename=soroush-backup-{account_id}.html"})
