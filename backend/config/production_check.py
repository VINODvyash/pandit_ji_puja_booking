"""Startup guard used when APP_ENV=production: fail loudly instead of running an unsafe or half-configured shop."""

PLACEHOLDERS = {
    "SECRET_KEY": ("change-me", "local-docker-secret", "dev-only"),
    "ADMIN_PASSWORD": ("ChangeMe#2026",),
    "ADMIN_PHONE": ("9000000001",),
    "PANDIT_PHONE": ("98765 43210", "9876543210"),
    "PANDIT_WHATSAPP": ("919876543210",),
    "POSTGRES_PASSWORD": ("pooja",),
}
REQUIRED = ["SECRET_KEY", "ALLOWED_HOSTS", "CORS_ORIGINS", "POSTGRES_PASSWORD", "PANDIT_NAME", "PANDIT_PHONE",
            "PANDIT_WHATSAPP", "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET"]


def problems(env, debug):
    out = [f"{name} is not set" for name in REQUIRED if not env.get(name)]
    for name, bad in PLACEHOLDERS.items():
        value = env.get(name, "")
        exact = name != "SECRET_KEY"
        if value and any(value == b or value.endswith(b) if exact else b in value for b in bad):
            out.append(f"{name} still has the example value")
    if env.get("SECRET_KEY") and len(env["SECRET_KEY"]) < 40:
        out.append("SECRET_KEY must be at least 40 characters")
    if debug:
        out.append("DEBUG must be false")
    if "*" in env.get("ALLOWED_HOSTS", ""):
        out.append("ALLOWED_HOSTS must list your domain, not *")
    if env.get("HTTPS", "").lower() not in ("1", "true", "yes", "on"):
        out.append("HTTPS must be true")
    return out


def check(env, debug):
    found = problems(env, debug)
    if found:
        raise RuntimeError("Not safe to start in production:\n  - " + "\n  - ".join(found))
