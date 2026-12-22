from django.db import models


class OutboxEvent(models.Model):
    """Transactional outbox: rows are written in the same DB transaction as the business change, then
    delivered to MongoDB (history), Elasticsearch (indexing) and WhatsApp with retries. Nothing is lost
    if one of those systems is down."""

    class Kind(models.TextChoices):
        HISTORY = "history"
        INDEX_PUJA = "index_puja"
        INDEX_BOOKING = "index_booking"
        WHATSAPP = "whatsapp"
        REFUND = "refund"

    class Status(models.TextChoices):
        PENDING = "pending"
        DONE = "done"
        FAILED = "failed"

    kind = models.CharField(max_length=20, choices=Kind.choices)
    payload = models.JSONField(default=dict)
    dedupe_key = models.CharField(max_length=120, unique=True, null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    attempts = models.PositiveIntegerField(default=0)
    next_attempt_at = models.DateTimeField(auto_now_add=True)
    last_error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["status", "next_attempt_at"])]
        ordering = ["id"]
