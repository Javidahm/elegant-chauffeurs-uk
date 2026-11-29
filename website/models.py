from django.db import models


class Enquiry(models.Model):
    """Buchungsanfrage aus dem 3-Schritte-Formular (/contact/#book)."""

    class Status(models.TextChoices):
        NEW = "new", "New"
        QUOTED = "quoted", "Quote sent"
        CONFIRMED = "confirmed", "Confirmed"
        PAID = "paid", "Paid"  # für das spätere Zahlungssystem
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    created = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NEW)

    trip = models.CharField("Journey type", max_length=40, blank=True)
    pickup = models.CharField("Pick-up", max_length=255, blank=True)
    dropoff = models.CharField("Drop-off", max_length=255, blank=True)
    address_details = models.CharField("House no. / street / flight no.", max_length=255, blank=True)
    date = models.CharField("Pick-up date", max_length=20, blank=True)
    time = models.CharField("Pick-up time", max_length=10, blank=True)
    return_date = models.CharField(max_length=20, blank=True)
    return_time = models.CharField(max_length=10, blank=True)
    hours = models.CharField(max_length=20, blank=True)
    vehicle = models.CharField(max_length=80, blank=True)
    passengers = models.CharField(max_length=20, blank=True)
    luggage = models.CharField(max_length=40, blank=True)

    name = models.CharField(max_length=120)
    phone = models.CharField(max_length=40)
    email = models.EmailField()
    notes = models.TextField(blank=True)
    estimated_price = models.CharField(max_length=255, blank=True)

    final_price = models.DecimalField(max_digits=9, decimal_places=2, null=True, blank=True,
                                      help_text="Confirmed price in GBP (used later for payment).")
    data = models.JSONField("All submitted fields", default=dict, blank=True)

    class Meta:
        ordering = ["-created"]
        verbose_name = "Booking enquiry"
        verbose_name_plural = "Booking enquiries"

    def __str__(self):
        return f"{self.name} – {self.pickup} → {self.dropoff or '(hourly)'} ({self.date})"
