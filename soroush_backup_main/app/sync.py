import asyncio
from datetime import datetime, timezone
from typing import Any
from .config import settings
from .crypto import unseal, seal
from .supabase import SupabaseStore
from .soroush import make_client, obj_value, date_text


def _message_row(account_id: str, chat_id: str, message: Any) -> dict:
    sender = obj_value(message, "sender_id", "from_id")
    if hasattr(sender, "user_id"):
        sender = sender.user_id
    elif hasattr(sender, "channel_id"):
        sender = sender.channel_id
    media = obj_value(message, "media")
    return {
        "account_id": account_id,
        "chat_id": chat_id,
        "remote_id": str(obj_value(message, "id", default="")),
        "sender_id": str(sender) if sender is not None else None,
        "message_text": obj_value(message, "message", "text", default="") or "",
        "sent_at": date_text(obj_value(message, "date")),
        "is_outgoing": bool(obj_value(message, "out", default=False)),
        "reply_to_id": str(obj_value(message, "reply_to_msg_id")) if obj_value(message, "reply_to_msg_id") else None,
        "media_type": type(media).__name__ if media else None,
    }

async def sync_one_account(store: SupabaseStore, account: dict):
    account_id = account["id"]
    client = make_client(unseal(account["session_ciphertext"]))
    started = datetime.now(timezone.utc).isoformat()
    contacts_count = chats_count = messages_count = 0
    try:
        await client.connect()
        if not await client.is_user_authorized():
            raise RuntimeError("Soroush session is no longer authorized; re-login required")

        # Contacts API is available in the SPlusthon TL layer.
        from splusthon.tl import functions
        result = await client(functions.contacts.GetContactsRequest(hash=0))
        contact_rows = []
        for user in getattr(result, "users", []) or []:
            uid = str(obj_value(user, "id", default=""))
            if not uid:
                continue
            contact_rows.append({
                "account_id": account_id,
                "remote_id": uid,
                "first_name": obj_value(user, "first_name", default="") or "",
                "last_name": obj_value(user, "last_name", default="") or "",
                "username": obj_value(user, "username"),
                "phone": obj_value(user, "phone"),
            })
        await store.upsert("splus_contacts", contact_rows, "account_id,remote_id")
        contacts_count = len(contact_rows)

        dialogs = await client.get_dialogs()
        for dialog in dialogs:
            # The requested archive is limited to private one-to-one conversations.
            if not bool(obj_value(dialog, "is_user", default=False)):
                continue
            entity = obj_value(dialog, "entity")
            remote_id = obj_value(dialog, "id", default=obj_value(entity, "id"))
            if remote_id is None:
                continue
            chat_id = str(remote_id)
            title = obj_value(dialog, "name", "title", default="") or ""
            chat_row = {
                "account_id": account_id,
                "remote_id": chat_id,
                "title": str(title),
                "chat_type": "private",
                "username": obj_value(entity, "username"),
                "phone": obj_value(entity, "phone"),
                "last_message_at": date_text(obj_value(obj_value(dialog, "message"), "date")),
            }
            await store.upsert("splus_chats", [chat_row], "account_id,remote_id")
            chats_count += 1
            messages = await client.get_messages(entity, limit=settings.max_messages_per_chat)
            rows = [_message_row(account_id, chat_id, m) for m in (messages or [])]
            rows = [r for r in rows if r["remote_id"]]
            await store.upsert("splus_messages", rows, "account_id,chat_id,remote_id")
            messages_count += len(rows)
            await asyncio.sleep(0.15)

        # Persist refreshed session in case the library rotated connection metadata.
        session_string = client.session.save()
        if session_string:
            await store.update("splus_accounts", {"id": f"eq.{account_id}"}, {
                "session_ciphertext": seal(session_string),
                "status": "active",
                "last_backup_at": datetime.now(timezone.utc).isoformat(),
                "last_error": None,
            })
        await store.insert("splus_backups", {
            "account_id": account_id,
            "started_at": started,
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "status": "completed",
            "contacts_count": contacts_count,
            "chats_count": chats_count,
            "messages_count": messages_count,
        })
        return {"contacts": contacts_count, "chats": chats_count, "messages": messages_count}
    except Exception as exc:
        await store.update("splus_accounts", {"id": f"eq.{account_id}"}, {"status": "error", "last_error": str(exc)[:900]})
        await store.insert("splus_backups", {
            "account_id": account_id,
            "started_at": started,
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "status": "failed",
            "contacts_count": contacts_count,
            "chats_count": chats_count,
            "messages_count": messages_count,
            "error_message": str(exc)[:900],
        })
        raise
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass
