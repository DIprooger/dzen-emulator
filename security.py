import os
from fastapi import Security, HTTPException, status
from fastapi.security.api_key import APIKeyHeader

# Берём ключ из переменной окружения
_API_KEY = os.getenv("API_KEY")
if not _API_KEY:
    raise RuntimeError("API_KEY env var is required")

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

async def verify_api_key(api_key: str = Security(api_key_header)):
    if api_key == _API_KEY:
        return api_key
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing API Key",
    )
