import os
import secrets

from fastapi import Header, HTTPException


def exigir_api_key(x_api_key: str | None = Header(default=None)) -> None:
    api_key = os.getenv("RPA_API_KEY")
    if not api_key:
        return
    if not x_api_key or not secrets.compare_digest(x_api_key, api_key):
        raise HTTPException(status_code=401, detail="API key inválida.")
