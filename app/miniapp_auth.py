import hashlib, hmac, json, time
from urllib.parse import parse_qsl
from .config import settings


def validate_init_data(init_data: str) -> dict:
    """Validate Soroush Mini App initData using the algorithm in its WebApp docs."""
    if not settings.bot_token:
        raise ValueError("SPLUS_BOT_TOKEN is not configured")
    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    supplied_hash = pairs.pop("hash", None)
    if not supplied_hash:
        raise ValueError("Missing Mini App signature")
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(settings.bot_token.encode(), b"WebAppData", hashlib.sha256).digest()
    calculated = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calculated, supplied_hash):
        raise ValueError("Invalid Mini App signature")
    auth_date = int(pairs.get("auth_date", "0"))
    if auth_date <= 0 or abs(time.time() - auth_date) > 86400:
        raise ValueError("Mini App authorization expired")
    raw_user = pairs.get("user")
    if not raw_user:
        raise ValueError("Mini App user is missing")
    user = json.loads(raw_user)
    if not user.get("id"):
        raise ValueError("Invalid Mini App user")
    return user
