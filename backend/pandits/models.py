from django.db import models


class Pandit(models.Model):
    """A Pandit Ji the business can send. `expertise` lists the puja slugs (from the catalog) he performs."""
    name = models.CharField(max_length=80)
    phone = models.CharField(max_length=16, unique=True)  # also used for WhatsApp; never shown publicly
    city = models.CharField(max_length=80, blank=True)
    bio = models.CharField(max_length=1000, blank=True)
    experience_years = models.PositiveSmallIntegerField(default=0)
    languages = models.JSONField(default=list, blank=True)
    expertise = models.JSONField(default=list)
    photo_url = models.URLField(blank=True)
    active = models.BooleanField(default=True)
    sort_order = models.IntegerField(default=100)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sort_order", "name", "id"]

    def __str__(self):
        return self.name
