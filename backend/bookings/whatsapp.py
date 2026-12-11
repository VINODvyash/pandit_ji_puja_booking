"""WhatsApp delivery. Providers: console (prints, default for local), meta (WhatsApp Cloud API), twilio.
Free-text messages only reach people who messaged the business in the last 24h on Meta; for everyone else
configure approved templates (see README). Send errors raise so the outbox retries them."""
import logging

import requests
from django.conf import settings

from core.phone import digits

log = logging.getLogger(__name__)
TIMEOUT = 10


class SendError(Exception):
    def __init__(self, message, permanent=False):
        super().__init__(message)
        self.permanent = permanent


def send(to_e164, text, template=None):
    provider = settings.WHATSAPP["PROVIDER"]
    if provider == "console":
        log.info("[whatsapp:console] to=%s\n%s", to_e164, text)
        return "console"
    if provider == "meta":
        return _meta(to_e164, text, template)
    if provider == "twilio":
        return _twilio(to_e164, text)
    raise SendError(f"unknown WHATSAPP_PROVIDER {provider!r}", permanent=True)


def _check(resp):
    if resp.status_code < 300:
        return
    permanent = 400 <= resp.status_code < 500 and resp.status_code != 429
    raise SendError(f"HTTP {resp.status_code}: {resp.text[:300]}", permanent=permanent)


def _meta(to, text, template):
    cfg = settings.WHATSAPP
    url = f"https://graph.facebook.com/{cfg['META_API_VERSION']}/{cfg['META_PHONE_NUMBER_ID']}/messages"
    if template:
        body = {"messaging_product": "whatsapp", "to": digits(to), "type": "template", "template": {
            "name": template["name"], "language": {"code": template.get("lang", "en")},
            "components": [{"type": "body", "parameters": [{"type": "text", "text": str(p)} for p in template["params"]]}]}}
    else:
        body = {"messaging_product": "whatsapp", "to": digits(to), "type": "text", "text": {"body": text}}
    try:
        r = requests.post(url, json=body, headers={"Authorization": f"Bearer {cfg['META_ACCESS_TOKEN']}"}, timeout=TIMEOUT)
    except requests.RequestException as exc:
        raise SendError(f"network error: {exc}") from exc
    _check(r)
    return (r.json().get("messages") or [{}])[0].get("id", "")


def _twilio(to, text):
    cfg = settings.WHATSAPP
    url = f"https://api.twilio.com/2010-04-01/Accounts/{cfg['TWILIO_ACCOUNT_SID']}/Messages.json"
    try:
        r = requests.post(url, data={"From": f"whatsapp:{cfg['TWILIO_WHATSAPP_FROM']}", "To": f"whatsapp:{to}", "Body": text},
                          auth=(cfg["TWILIO_ACCOUNT_SID"], cfg["TWILIO_AUTH_TOKEN"]), timeout=TIMEOUT)
    except requests.RequestException as exc:
        raise SendError(f"network error: {exc}") from exc
    _check(r)
    return r.json().get("sid", "")
