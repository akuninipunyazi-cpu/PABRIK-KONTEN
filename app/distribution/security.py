from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken

from app.config.settings import Settings


def _fernet(settings: Settings) -> Fernet:
    key = settings.tiktok_token_encryption_key
    if key is None or not key.get_secret_value():
        raise RuntimeError("TIKTOK_TOKEN_ENCRYPTION_KEY is required")
    try:
        return Fernet(key.get_secret_value().encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise RuntimeError("TIKTOK_TOKEN_ENCRYPTION_KEY must be a valid Fernet key") from exc


def encrypt_token(settings: Settings, token: str) -> str:
    return _fernet(settings).encrypt(token.encode("utf-8")).decode("ascii")


def decrypt_token(settings: Settings, ciphertext: str) -> str:
    try:
        return _fernet(settings).decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeEncodeError) as exc:
        raise RuntimeError("Stored TikTok token could not be decrypted") from exc
