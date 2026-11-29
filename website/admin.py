from django.contrib import admin

from .models import Enquiry


@admin.register(Enquiry)
class EnquiryAdmin(admin.ModelAdmin):
    list_display = ("created", "name", "phone", "trip", "pickup", "dropoff", "date", "time", "vehicle", "estimated_price", "status")
    list_filter = ("status", "trip", "vehicle", "created")
    search_fields = ("name", "email", "phone", "pickup", "dropoff")
    list_editable = ("status",)
    readonly_fields = ("created", "data")
    fieldsets = (
        (None, {"fields": ("status", "created", "final_price")}),
        ("Journey", {"fields": ("trip", "pickup", "dropoff", "address_details", "date", "time", "return_date", "return_time", "hours", "vehicle", "passengers", "luggage", "estimated_price")}),
        ("Customer", {"fields": ("name", "phone", "email", "notes")}),
        ("Raw data", {"classes": ("collapse",), "fields": ("data",)}),
    )
