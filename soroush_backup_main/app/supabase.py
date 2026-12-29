import httpx
from typing import Any
from .config import settings

class SupabaseStore:
    def __init__(self):
        if not settings.supabase_url or not settings.supabase_key:
            raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be configured")
        self.base = settings.supabase_url + "/rest/v1"
        self.headers = {
            "apikey": settings.supabase_key,
            "Authorization": f"Bearer {settings.supabase_key}",
            "Content-Type": "application/json",
        }

    async def request(self, method: str, table: str, *, params=None, json=None, prefer=None):
        headers = dict(self.headers)
        if prefer:
            headers["Prefer"] = prefer
        async with httpx.AsyncClient(timeout=45) as client:
            response = await client.request(method, f"{self.base}/{table}", params=params, json=json, headers=headers)
        if response.status_code >= 400:
            raise RuntimeError(f"Supabase {table} error {response.status_code}: {response.text[:500]}")
        if not response.content:
            return []
        return response.json()

    async def insert(self, table: str, row: dict[str, Any]):
        return await self.request("POST", table, json=row, prefer="return=representation")

    async def upsert(self, table: str, rows: list[dict[str, Any]], conflict: str):
        if not rows:
            return []
        return await self.request("POST", table, params={"on_conflict": conflict}, json=rows,
                                  prefer="resolution=merge-duplicates,return=minimal")

    async def select(self, table: str, params: dict[str, str]):
        return await self.request("GET", table, params=params)

    async def update(self, table: str, params: dict[str, str], row: dict[str, Any]):
        return await self.request("PATCH", table, params=params, json=row, prefer="return=minimal")

    async def delete(self, table: str, params: dict[str, str]):
        return await self.request("DELETE", table, params=params, prefer="return=minimal")

