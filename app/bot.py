import asyncio
import logging
from .config import settings

log = logging.getLogger(__name__)

async def run_soroush_bot():
    """Optional SPlusthon bot process: responds to /start with the Mini App URL."""
    if not settings.bot_token:
        return
    from splusthon import SoroushClient, events
    from splusthon.sessions import StringSession

    bot = SoroushClient(StringSession())

    @bot.on(events.NewMessage)
    async def on_message(event):
        text = (getattr(event, "raw_text", "") or "").strip()
        if text.startswith("/start") or text.lower() in {"start", "شروع"}:
            url = settings.mini_app_url or ""
            if url:
                await event.respond("برای اتصال حساب شخصی و شروع پشتیبان‌گیری، مینی‌اپ را باز کنید:\n" + url)
            else:
                await event.respond("آدرس مینی‌اپ هنوز توسط مدیر تنظیم نشده است.")

    await bot.start(bot_token=settings.bot_token)
    log.info("Soroush bot started")
    await bot.run_until_disconnected()
