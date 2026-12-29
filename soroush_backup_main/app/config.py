import os
from dataclasses import dataclass

@dataclass(frozen=True)
class Settings:
    supabase_url: str = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    supabase_key: str = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    admin_token: str = os.getenv("ADMIN_TOKEN", "").strip()
    fernet_key: str = os.getenv("FERNET_KEY", "").strip()
    bot_token: str = os.getenv("SPLUS_BOT_TOKEN", "").strip()
    mini_app_url: str = os.getenv("MINI_APP_URL", "").strip()
    require_miniapp_auth: bool = os.getenv("REQUIRE_MINIAPP_AUTH", "true").lower() == "true"
    max_messages_per_chat: int = 100

settings = Settings()
