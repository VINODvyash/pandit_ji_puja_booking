from django.contrib import admin

from .models import Pandit


@admin.register(Pandit)
class PanditAdmin(admin.ModelAdmin):
    list_display = ["name", "phone", "city", "experience_years", "active"]
    list_filter = ["active", "city"]
    search_fields = ["name", "phone", "city"]

    def has_delete_permission(self, request, obj=None):
        return False
