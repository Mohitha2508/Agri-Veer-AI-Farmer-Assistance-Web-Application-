"""Simple cache-backed brute-force protection for login."""
from django.conf import settings
from django.core.cache import cache


def _key(email: str, ip: str) -> str:
    return f"login-fail:{(email or '').lower()}:{ip}"


def client_ip(request) -> str:
    return request.META.get("REMOTE_ADDR", "unknown")


def is_locked(email: str, ip: str) -> bool:
    return cache.get(_key(email, ip), 0) >= settings.LOGIN_MAX_ATTEMPTS


def record_failure(email: str, ip: str) -> None:
    key = _key(email, ip)
    if cache.add(key, 1, settings.LOGIN_LOCKOUT_SECONDS):
        return
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, settings.LOGIN_LOCKOUT_SECONDS)


def reset(email: str, ip: str) -> None:
    cache.delete(_key(email, ip))
