import hashlib
import hmac
import secrets

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I


def new_order_id():
    return "PJ-" + "".join(secrets.choice(_ALPHABET) for _ in range(8))


def new_token(nbytes=24):
    return secrets.token_urlsafe(nbytes)


def sha256(value):
    return hashlib.sha256(value.encode()).hexdigest()


def safe_equal(a, b):
    return hmac.compare_digest(a.encode(), b.encode())
