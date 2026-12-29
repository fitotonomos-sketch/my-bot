from cryptography.fernet import Fernet
from .config import settings


def cipher() -> Fernet:
    if not settings.fernet_key:
        raise RuntimeError("FERNET_KEY is missing")
    return Fernet(settings.fernet_key.encode())


def seal(value: str) -> str:
    return cipher().encrypt(value.encode()).decode()


def unseal(value: str) -> str:
    return cipher().decrypt(value.encode()).decode()
