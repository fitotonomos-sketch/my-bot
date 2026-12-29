from splusthon import SoroushClient
from splusthon.sessions import StringSession


def make_client(session_string: str = ""):
    return SoroushClient(StringSession(session_string or ""))


def get_phone_hash(client, phone: str):
    cache = getattr(client, "_phone_code_hash", {})
    # Library normalizes phone numbers before placing the code hash in its cache.
    if phone in cache:
        return cache[phone]
    for key, value in cache.items():
        if str(key).lstrip("+") == phone.lstrip("+"):
            return value
    return None


def obj_value(obj, *names, default=None):
    for name in names:
        try:
            value = getattr(obj, name)
            if value is not None:
                return value
        except Exception:
            pass
    return default


def date_text(value):
    if value is None:
        return None
    try:
        return value.isoformat()
    except Exception:
        return str(value)
