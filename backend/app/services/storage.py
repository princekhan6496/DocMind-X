"""
Storage service — abstracts Supabase Storage (primary) with local fallback.
All file I/O goes through this service.
"""
from __future__ import annotations

import hashlib
import os
import uuid
from pathlib import Path

import aiofiles
from supabase import Client, create_client

from app.core.config import get_settings

settings = get_settings()
_supabase: Client | None = None


def _get_supabase() -> Client:
    global _supabase
    if _supabase is None:
        _supabase = create_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_KEY)
    return _supabase


class StorageService:
    """Upload, retrieve, and delete documents from Supabase Storage."""

    BUCKET = settings.SUPABASE_STORAGE_BUCKET

    async def upload_file(
        self,
        file_bytes: bytes,
        original_filename: str,
        user_id: str,
        content_type: str,
    ) -> tuple[str, str]:
        """Upload file and return (storage_path, public_url)."""
        ext = Path(original_filename).suffix.lower()
        unique_name = f"{user_id}/{uuid.uuid4()}{ext}"
        try:
            sb = _get_supabase()
            sb.storage.from_(self.BUCKET).upload(
                path=unique_name,
                file=file_bytes,
                file_options={"content-type": content_type, "upsert": "false"},
            )
            url_data = sb.storage.from_(self.BUCKET).get_public_url(unique_name)
            return unique_name, url_data
        except Exception:
            # Local fallback for development
            return await self._upload_local(file_bytes, unique_name)

    async def _upload_local(self, file_bytes: bytes, path: str) -> tuple[str, str]:
        local_dir = Path("./uploads") / Path(path).parent
        local_dir.mkdir(parents=True, exist_ok=True)
        local_path = Path("./uploads") / path
        async with aiofiles.open(local_path, "wb") as f:
            await f.write(file_bytes)
        return str(path), f"file://uploads/{path}"

    async def download_file(self, storage_path: str) -> bytes:
        try:
            sb = _get_supabase()
            data = sb.storage.from_(self.BUCKET).download(storage_path)
            return data
        except Exception:
            local_path = Path("./uploads") / storage_path
            async with aiofiles.open(local_path, "rb") as f:
                return await f.read()

    async def delete_file(self, storage_path: str) -> bool:
        try:
            sb = _get_supabase()
            sb.storage.from_(self.BUCKET).remove([storage_path])
            return True
        except Exception:
            local_path = Path("./uploads") / storage_path
            if local_path.exists():
                local_path.unlink()
            return True

    def get_signed_url(self, storage_path: str, expires_in: int = 3600) -> str:
        try:
            sb = _get_supabase()
            data = sb.storage.from_(self.BUCKET).create_signed_url(storage_path, expires_in)
            return data.get("signedURL", "")
        except Exception:
            return f"file://uploads/{storage_path}"

    @staticmethod
    def compute_hash(file_bytes: bytes) -> str:
        return hashlib.sha256(file_bytes).hexdigest()

    @staticmethod
    def validate_file(filename: str, file_bytes: bytes) -> str | None:
        """Return error message or None if valid."""
        ext = Path(filename).suffix.lower().lstrip(".")
        if ext not in settings.allowed_extensions_list:
            return f"File type .{ext} not allowed"
        if len(file_bytes) > settings.max_upload_bytes:
            return f"File exceeds {settings.MAX_UPLOAD_SIZE_MB}MB limit"
        return None


storage_service = StorageService()
