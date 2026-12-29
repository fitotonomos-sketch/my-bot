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

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("soroush_backup")
app = FastAPI(title="Soroush Plus Live Client", version="2.0.0")
app.mount("/static", StaticFiles(directory="static"), name="static")
store = None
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
    if bot_task:
        bot_task.cancel()
        await asyncio.gather(bot_task, return_exceptions=True)

@app.get("/health")
async def health():
    return {"ok": True, "service": "soroush-plus-live-client", "supabase_configured": store is not None}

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
            "session_ciphertext": seal(session_string), "status": "active"})
        await db.delete("splus_login_challenges", {"id": f"eq.{body.challenge_id}"})
        return {"ok": True, "account_id": account_id, "message": "ورود موفق بود؛ حساب به کلاینت زنده متصل شد."}
    except HTTPException: raise
    except Exception as exc:
        log.exception("Soroush login verification failed")
        raise HTTPException(400, f"Verification failed: {str(exc)[:350]}")
    finally:
        try: await client.disconnect()
        except Exception: pass


class SendMessageRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4096)

async def load_account(db: SupabaseStore, account_id: str):
    rows = await db.select("splus_accounts", {"id": f"eq.{account_id}", "select": "id,phone,display_name,remote_user_id,session_ciphertext,status"})
    if not rows:
        raise HTTPException(404, "حساب پیدا نشد.")
    return rows[0]

async def open_account_client(account: dict):
    client = make_client(unseal(account["session_ciphertext"]))
    await client.connect()
    if not await client.is_user_authorized():
        await client.disconnect()
        raise HTTPException(401, "نشست سروش‌پلاس منقضی یا لغو شده است؛ دوباره وارد شوید.")
    return client

def serialize_message(message):
    sender = obj_value(message, "sender_id", "from_id")
    if hasattr(sender, "user_id"): sender = sender.user_id
    elif hasattr(sender, "channel_id"): sender = sender.channel_id
    media = obj_value(message, "media")
    return {
        "id": str(obj_value(message, "id", default="") or ""),
        "sender_id": str(sender) if sender is not None else "",
        "text": obj_value(message, "message", "text", default="") or "",
        "date": str(obj_value(message, "date", default="") or ""),
        "out": bool(obj_value(message, "out", default=False)),
        "media": type(media).__name__ if media else None,
    }

def serialize_dialog(dialog):
    entity = obj_value(dialog, "entity")
    peer_id = obj_value(dialog, "id", default=obj_value(entity, "id", default=""))
    message = obj_value(dialog, "message")
    return {
        "id": str(peer_id or ""),
        "title": str(obj_value(dialog, "name", "title", default="") or obj_value(entity, "first_name", default="") or "گفت‌وگو"),
        "username": obj_value(entity, "username"),
        "phone": obj_value(entity, "phone"),
        "last_message": serialize_message(message) if message else None,
        "unread_count": int(obj_value(dialog, "unread_count", default=0) or 0),
        "is_user": bool(obj_value(dialog, "is_user", default=("user" in type(entity).__name__.lower() if entity else False))),
    }

@app.get("/api/admin/accounts")
async def admin_accounts(db: SupabaseStore = Depends(require_store), _=Depends(admin_guard)):
    rows = await db.select("splus_accounts", {"select":"id,phone,display_name,status,created_at", "order":"created_at.desc"})
    return rows

@app.get("/api/live/accounts/{account_id}/me")
async def live_me(account_id: str, db: SupabaseStore = Depends(require_store), _=Depends(admin_guard)):
    account = await load_account(db, account_id)
    client = await open_account_client(account)
    try:
        me = await client.get_me()
        return {
            "id": str(obj_value(me, "id", default="") or ""),
            "first_name": obj_value(me, "first_name", default="") or "",
            "last_name": obj_value(me, "last_name", default="") or "",
            "username": obj_value(me, "username"),
            "phone": obj_value(me, "phone", default=account.get("phone")),
            "bio": obj_value(me, "about", "bio", default="") or "",
            "account": account.get("display_name") or account.get("phone"),
        }
    finally:
        await client.disconnect()

@app.get("/api/live/accounts/{account_id}/dialogs")
async def live_dialogs(account_id: str, limit: int = 100, db: SupabaseStore = Depends(require_store), _=Depends(admin_guard)):
    account = await load_account(db, account_id)
    client = await open_account_client(account)
    try:
        dialogs = await client.get_dialogs(limit=max(1, min(limit, 200)))
        result = []
        for dialog in dialogs:
            item = serialize_dialog(dialog)
            if item["id"] and item["is_user"]:
                result.append(item)
        return result
    finally:
        await client.disconnect()

@app.get("/api/live/accounts/{account_id}/dialogs/{peer_id}/messages")
async def live_messages(account_id: str, peer_id: str, limit: int = 60, db: SupabaseStore = Depends(require_store), _=Depends(admin_guard)):
    account = await load_account(db, account_id)
    client = await open_account_client(account)
    try:
        try:
            entity = await client.get_entity(int(peer_id))
        except (ValueError, TypeError):
            entity = await client.get_entity(peer_id)
        messages = await client.get_messages(entity, limit=max(1, min(limit, 100)))
        return [serialize_message(m) for m in reversed(list(messages or []))]
    finally:
        await client.disconnect()

@app.post("/api/live/accounts/{account_id}/dialogs/{peer_id}/messages")
async def live_send_message(account_id: str, peer_id: str, body: SendMessageRequest, db: SupabaseStore = Depends(require_store), _=Depends(admin_guard)):
    account = await load_account(db, account_id)
    client = await open_account_client(account)
    try:
        try:
            entity = await client.get_entity(int(peer_id))
        except (ValueError, TypeError):
            entity = await client.get_entity(peer_id)
        message = await client.send_message(entity, body.text.strip())
        return {"ok": True, "message": serialize_message(message)}
    finally:
        await client.disconnect()

@app.get("/api/live/accounts/{account_id}/contacts")
async def live_contacts(account_id: str, db: SupabaseStore = Depends(require_store), _=Depends(admin_guard)):
    account = await load_account(db, account_id)
    client = await open_account_client(account)
    try:
        from splusthon.tl.functions.contacts import GetContactsRequest
        result = await client(GetContactsRequest(hash=0))
        contacts = []
        for person in getattr(result, "users", []) or []:
            uid = obj_value(person, "id")
            if uid is None: continue
            contacts.append({
                "id": str(uid),
                "first_name": obj_value(person, "first_name", default="") or "",
                "last_name": obj_value(person, "last_name", default="") or "",
                "username": obj_value(person, "username"),
                "phone": obj_value(person, "phone"),
            })
        return contacts
    finally:
        await client.disconnect()
