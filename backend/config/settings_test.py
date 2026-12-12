from .settings import *  # noqa: F403

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
MONGODB_DB = "pooja_test"
OUTBOX_INLINE = False
REST_FRAMEWORK = {**REST_FRAMEWORK, "DEFAULT_THROTTLE_RATES": {  # noqa: F405
    **REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"],  # noqa: F405
    "anon": "10000/min", "user": "10000/min", "auth": "10000/min", "captcha": "10000/min",
    "search": "10000/min", "booking": "10000/hour", "payment": "10000/hour", "enquiry": "10000/hour"}}
