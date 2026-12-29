import httpx
from typing import Any
from .config import settings

class SupabaseStore:
    def __init__(self):
        missing = []
        if not settings.supabase_url: missing.append("SUPABASE_URL")
        if not settings.supabase_key: missing.append("SUPABASE_SERVICE_ROLE_KEY")
        if missing:
            raise RuntimeError("Missing Render environment variable(s): " + ", ".join(missing))
        if not settings.supabase_url.startswith("https://") or ".supabase.co" not in settings.supabase_url:
            raise RuntimeError("SUPABASE_URL format is invalid; use https://<project-ref>.supabase.co")
        self.base = settings.supabase_url + "/rest/v1"
        self.headers = {
            "apikey": settings.supabase_key,
            "Authorization": f"Bearer {settings.supabase_key}",
            "Content-Type": "application/json",
        }

    async def request(self, method: str, table: str, *, params=None, json=None, prefer=None):
        headers = dict(self.headers)
        if prefer: headers["Prefer"] = prefer
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(25.0, connect=10.0)) as client:
                response = await client.request(method, f"{self.base}/{table}", params=params, json=json, headers=headers)
        except httpx.TimeoutException as exc:
            raise RuntimeError("Supabase connection timed out; check Render outbound network and project status") from exc
        except httpx.HTTPError as exc:
            raise RuntimeError(f"Could not reach Supabase: {type(exc).__name__}: {exc}") from exc
        if response.status_code >= 400:
            body = response.text[:500]
            if response.status_code in (401, 403):
                raise RuntimeError("Supabase rejected the API key (401/403). Set SUPABASE_SERVICE_ROLE_KEY to the project's service_role/secret key, not anon/public. Details: " + body)
            if response.status_code == 404:
                raise RuntimeError("Supabase table/API path not found. Run supabase/schema.sql in the correct project. Details: " + body)
            raise RuntimeError(f"Supabase {table} error {response.status_code}: {body}")
        if not response.content: return []
        return response.json()

    async def insert(self, table: str, row: dict[str, Any]):
        return await self.request("POST", table, json=row, prefer="return=representation")

    async def upsert(self, table: str, rows: list[dict[str, Any]], conflict: str):
        if not rows: return []
        return await self.request("POST", table, params={"on_conflict": conflict}, json=rows,
                                  prefer="resolution=merge-duplicates,return=minimal")

    async def select(self, table: str, params: dict[str, str]):
        return await self.request("GET", table, params=params)

    async def update(self, table: str, params: dict[str, str], row: dict[str, Any]):
        return await self.request("PATCH", table, params=params, json=row, prefer="return=minimal")

    async def delete(self, table: str, params: dict[str, str]):
        return await self.request("DELETE", table, params=params, prefer="return=minimal")

    async def ping(self):
        await self.select("splus_accounts", {"select": "id", "limit": "1"})
        return True
