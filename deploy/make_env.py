#!/usr/bin/env python3
"""Ask a few questions and write .env.prod with strong passwords. Run on the server: python3 deploy/make_env.py"""
import os
import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / ".env.prod"


def ask(question, pattern=r".+", default=""):
    while True:
        answer = input(f"{question}{f' [{default}]' if default else ''}: ").strip() or default
        if re.fullmatch(pattern, answer):
            return answer
        print("  Please check that and type it again.")


def main():
    if TARGET.exists():
        sys.exit(f"{TARGET} already exists. Delete it first if you really want new passwords "
                 "(the databases keep the OLD passwords, so normally you should just edit the file).")
    phone = r"[6-9]\d{9}"
    values = {
        "DOMAIN": ask("Your domain, without https:// (example: book.yoursite.in)", r"[A-Za-z0-9.-]+"),
        "ADMIN_PHONE": ask("Your mobile number for the dashboard login (10 digits)", phone),
        "PANDIT_NAME": ask("Name of the first Pandit", r"[^$#\"']+"),
        "PANDIT_PHONE": ask("His mobile number (10 digits)", phone),
        "PANDIT_WHATSAPP": "91" + ask("WhatsApp number that receives new bookings (10 digits)", phone),
        "PANDIT_EMAIL": ask("Business email", r"[^\s@$]+@[^\s@$]+"),
        "PANDIT_ADDRESS": ask("Business address", r"[^$#\"']+"),
        "RAZORPAY_KEY_ID": ask("Razorpay Key Id (rzp_test_... first)", r"rzp_(test|live)_\w+"),
        "RAZORPAY_KEY_SECRET": ask("Razorpay Key Secret", r"\w+"),
    }
    admin_password = secrets.token_urlsafe(12)
    webhook = secrets.token_urlsafe(24)
    values.update(SECRET_KEY=secrets.token_urlsafe(50), POSTGRES_PASSWORD=secrets.token_hex(24),
                  MONGO_PASSWORD=secrets.token_hex(24), ADMIN_PASSWORD=admin_password, RAZORPAY_WEBHOOK_SECRET=webhook)
    lines = []
    for line in (ROOT / ".env.prod.example").read_text().splitlines():
        key = line.split("=", 1)[0]
        lines.append(f"{key}={values[key]}" if key in values else line)
    with os.fdopen(os.open(TARGET, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"""
Saved {TARGET}

Write these down now:
  Dashboard login:    {values['ADMIN_PHONE']}  password: {admin_password}
  Razorpay webhook:   https://{values['DOMAIN']}/api/v1/payments/razorpay/webhook
  Webhook secret:     {webhook}
  Webhook events:     payment.authorized, payment.captured, order.paid, refund.processed, refund.failed

Next:  docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
""")


if __name__ == "__main__":
    main()
