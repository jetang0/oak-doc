import hmac
import hashlib
import ipaddress
import os
from datetime import date
from typing import Optional

from fastapi import Request


def env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None or value == "":
        return default
    try:
        return int(value)
    except ValueError:
        return default


def normalize_ip(raw: str) -> str:
    try:
        address = ipaddress.ip_address(raw)
    except ValueError:
        return raw
    if address.version == 6:
        network = ipaddress.ip_network(str(address) + "/64", strict=False)
        return str(network.network_address)
    return str(address)


def ip_hash(secret: str, utc_date: date, raw_ip: str) -> str:
    normalized = normalize_ip(raw_ip)
    message = (utc_date.isoformat() + ":" + normalized).encode("utf-8")
    digest = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return digest


def client_ip(request: Request) -> Optional[str]:
    hops = env_int("TRUST_PROXY_HOPS", 0)
    if hops < 0:
        return None
    if hops == 0:
        host = request.client.host if request.client else ""
        return host if host else None

    forwarded = request.headers.get("x-forwarded-for", "")
    entries = [entry.strip() for entry in forwarded.split(",") if entry.strip()]
    if len(entries) < hops:
        return None
    return entries[-hops]


def validate_startup_config() -> None:
    secret = os.getenv("IP_HASH_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError("IP_HASH_SECRET is required and must be at least 32 characters")
