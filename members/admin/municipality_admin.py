from django.conf import settings
from django.contrib import admin


class MunicipalityAdmin(admin.ModelAdmin):
    list_per_page = settings.LIST_PER_PAGE
    list_display = ("id", "name", "address", "zipcode", "city", "region", "dawa_id")
    search_fields = ("name", "address", "zipcode", "city", "region")
