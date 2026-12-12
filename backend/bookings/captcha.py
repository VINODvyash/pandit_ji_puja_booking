import random
import secrets
import uuid
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from core.ids import safe_equal, sha256

from .models import Captcha

_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
TTL = timedelta(minutes=10)
MAX_ATTEMPTS = 3


def _svg(text):
    rnd = random.SystemRandom()
    w, h = 150, 48
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
             '<rect width="100%" height="100%" fill="#f1f5f9"/>']
    for _ in range(5):
        parts.append(f'<line x1="{rnd.randint(0, w)}" y1="{rnd.randint(0, h)}" x2="{rnd.randint(0, w)}" '
                     f'y2="{rnd.randint(0, h)}" stroke="#94a3b8" stroke-width="1.2"/>')
    for i, ch in enumerate(text):
        x, y = 18 + i * 25, rnd.randint(30, 36)
        rot = rnd.randint(-22, 22)
        parts.append(f'<text x="{x}" y="{y}" font-family="monospace" font-size="{rnd.randint(24, 30)}" '
                     f'font-weight="700" fill="#1e293b" transform="rotate({rot} {x} {y})">{ch}</text>')
    for _ in range(25):
        parts.append(f'<circle cx="{rnd.randint(0, w)}" cy="{rnd.randint(0, h)}" '
                     f'r="{rnd.random() * 1.4 + 0.3:.1f}" fill="#64748b"/>')
    parts.append("</svg>")
    return "".join(parts)


def issue(text=None):
    """Create a one-use captcha. Returns (id, text, svg); the text is never sent to the client."""
    text = text or "".join(secrets.choice(_CHARS) for _ in range(5))
    cid = uuid.uuid4()
    Captcha.objects.filter(expires_at__lt=timezone.now()).delete()
    Captcha.objects.create(id=cid, answer_hash=sha256(f"{cid}:{text.lower()}"), expires_at=timezone.now() + TTL)
    return str(cid), text, _svg(text)


def verify(captcha_id, answer):
    """Consume the captcha. Wrong answers count; after 3 the captcha is burned."""
    if not captcha_id or not isinstance(answer, str):
        return False
    try:
        cid = uuid.UUID(str(captcha_id))
    except ValueError:
        return False
    with transaction.atomic():
        c = Captcha.objects.select_for_update().filter(id=cid).first()
        if c is None or c.expires_at < timezone.now():
            return False
        if safe_equal(c.answer_hash, sha256(f"{cid}:{answer.strip().lower()}")):
            c.delete()
            return True
        c.attempts += 1
        if c.attempts >= MAX_ATTEMPTS:
            c.delete()
        else:
            c.save(update_fields=["attempts"])
        return False
