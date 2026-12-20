from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from .storage import private_document_storage


class Driver(models.Model):
    class HireType(models.TextChoices):
        PRIVATE_HIRE = "private_hire", "Private Hire"
        COMPANY_HIRE = "company_hire", "Company Hire"

    id = models.BigAutoField(primary_key=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="driver_profile",
    )
    assigned_vehicle = models.ForeignKey(
        "Vehicle",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assigned_drivers",
    )
    name = models.CharField(max_length=120)
    phone = models.CharField(max_length=40)
    email = models.EmailField(blank=True)
    notes = models.TextField(blank=True)
    photo = models.ImageField(upload_to="drivers/", blank=True, null=True)
    driving_license_front = models.FileField(
        storage=private_document_storage,
        upload_to="drivers/licences/",
        blank=True,
    )
    driving_license_back = models.FileField(
        storage=private_document_storage,
        upload_to="drivers/licences/",
        blank=True,
    )
    hire_type = models.CharField(
        max_length=20,
        choices=HireType.choices,
        blank=True,
    )
    bank_sort_code = models.CharField(max_length=10, blank=True)
    bank_account_number = models.CharField(max_length=16, blank=True)
    dvla_code = models.CharField(max_length=32, blank=True)
    right_to_work_document = models.FileField(
        storage=private_document_storage,
        upload_to="drivers/right-to-work/",
        blank=True,
    )
    active = models.BooleanField(default=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Vehicle(models.Model):
    id = models.BigAutoField(primary_key=True)
    make = models.CharField(max_length=80)
    model = models.CharField(max_length=100)
    assigned_driver = models.ForeignKey(
        Driver,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assigned_vehicles",
    )
    registration = models.CharField(max_length=20, unique=True, blank=True, null=True)
    year = models.PositiveSmallIntegerField(blank=True, null=True)
    colour = models.CharField(max_length=40, blank=True)
    passenger_capacity = models.PositiveSmallIntegerField(default=3)
    luggage_capacity = models.CharField(max_length=80, blank=True)
    description = models.TextField(blank=True)
    features = models.TextField(blank=True, help_text="List notable amenities or equipment.")
    image = models.ImageField(upload_to="vehicles/", blank=True, null=True)
    logbook = models.FileField(
        storage=private_document_storage,
        upload_to="vehicles/logbooks/",
        blank=True,
    )
    mot_due_date = models.DateField(
        blank=True,
        null=True,
        help_text="Next MOT / six-month inspection date.",
    )
    insurance_document = models.FileField(
        storage=private_document_storage,
        upload_to="vehicles/insurance/",
        blank=True,
    )
    insurance_frequency = models.CharField(
        max_length=1,
        choices=[
            ("M", "Monthly"),
            ("Q", "Quarterly"),
            ("Y", "Yearly"),
        ],
        blank=True,
    )
    catalog_image = models.CharField(max_length=255, blank=True, editable=False)
    active = models.BooleanField(default=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["make", "model", "registration"]

    def __str__(self):
        name = self.booking_name
        return f"{name} ({self.registration})" if self.registration else name

    @property
    def booking_name(self):
        name = f"{self.make} {self.model}".strip()
        return name[:80]

    @property
    def pricing_key(self):
        rate_keys = {
            ("Mercedes-Benz", "E Class"): "Mercedes-Benz E Class",
            ("Mercedes-Benz", "S Class"): "Mercedes-Benz S Class",
            ("Mercedes-Benz", "V Class"): "Mercedes-Benz V Class",
            ("Mercedes-Benz", "Jet Class"): "Mercedes-Benz Jet Class",
            ("Mercedes-Benz", "Sprinter 15 Seater"): "Mercedes-Benz Sprinter 15 Seater",
            ("Rolls-Royce", "Cullinan"): "Rolls-Royce Cullinan",
            ("Rolls-Royce", "Phantom"): "Rolls-Royce Phantom",
            ("Rolls-Royce", "Ghost"): "Rolls-Royce Ghost",
            ("Bentley", "Continental GT"): "Bentley",
        }
        return rate_keys.get((self.make, self.model), "")


class Invoice(models.Model):
    id = models.BigAutoField(primary_key=True)

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SENT = "sent", "Sent"
        PAID = "paid", "Paid"

    class ServiceCategory(models.TextChoices):
        HOURLY = "hourly", "Hourly"
        TRANSFER = "transfer", "Transfer"

    number = models.CharField(max_length=32, blank=True, unique=True)
    issue_date = models.DateField(default=timezone.localdate)
    due_date = models.DateField()
    customer_name = models.CharField(max_length=120, blank=True)
    customer_email = models.EmailField(blank=True)
    customer_address = models.TextField()
    service_category = models.CharField(
        max_length=10,
        choices=ServiceCategory.choices,
        default=ServiceCategory.TRANSFER,
    )
    pickup = models.CharField(max_length=255, blank=True)
    dropoff = models.CharField(max_length=255, blank=True)
    service_date = models.CharField(max_length=20, blank=True)
    service_time = models.CharField(max_length=10, blank=True)
    return_date = models.CharField(max_length=20, blank=True)
    return_time = models.CharField(max_length=10, blank=True)
    hours = models.CharField(max_length=20, blank=True)
    vehicle = models.CharField(max_length=80, blank=True)
    passengers = models.CharField(max_length=20, blank=True)
    luggage = models.CharField(max_length=40, blank=True)
    customer_notes = models.TextField(blank=True)
    business_name = models.CharField(max_length=160, blank=True)
    business_address = models.TextField(blank=True)
    company_number = models.CharField(max_length=40, blank=True)
    vat_number = models.CharField(max_length=32, blank=True)
    payment_details = models.TextField(blank=True)
    description = models.CharField(max_length=255, default="Chauffeur service")
    amount = models.DecimalField(
        max_digits=9,
        decimal_places=2,
        help_text="Net amount in GBP before VAT.",
    )
    vat_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("20.00"),
        validators=(MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))),
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    sent_at = models.DateTimeField(blank=True, null=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, blank=True, null=True, on_delete=models.SET_NULL
    )
    enquiry = models.OneToOneField(
        "Enquiry", on_delete=models.PROTECT, related_name="invoice"
    )

    class Meta:
        ordering = ["-issue_date", "-pk"]

    @property
    def vat_amount(self):
        return (self.amount * self.vat_rate / Decimal("100")).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )

    @property
    def total_amount(self):
        return self.amount + self.vat_amount


class Review(models.Model):
    id = models.BigAutoField(primary_key=True)
    class Status(models.TextChoices):
        PENDING = "pending", "Pending moderation"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    driver_rating = models.PositiveSmallIntegerField(
        choices=[(rating, f"{rating} star{'s' if rating != 1 else ''}") for rating in range(1, 6)]
    )
    vehicle_rating = models.PositiveSmallIntegerField(
        choices=[(rating, f"{rating} star{'s' if rating != 1 else ''}") for rating in range(1, 6)]
    )
    comment = models.TextField(blank=True, max_length=2000)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    submitted = models.DateTimeField(auto_now_add=True)
    enquiry = models.OneToOneField(
        "Enquiry", on_delete=models.CASCADE, related_name="review"
    )

    class Meta:
        ordering = ["-submitted"]


class Enquiry(models.Model):
    """Buchungsanfrage aus dem 3-Schritte-Formular (/contact/#book)."""

    class Status(models.TextChoices):
        NEW = "new", "New"
        QUOTED = "quoted", "Quote sent"
        CONFIRMED = "confirmed", "Confirmed"
        PAID = "paid", "Paid"  # für das spätere Zahlungssystem
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    class AssignmentStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        WAITING_FOR_DRIVER = "waiting_for_driver", "Awaiting driver confirmation"
        ASSIGNED = "assigned", "Assigned"
        NEEDS_CHANGE = "needs_change", "Change required"

    created = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NEW)
    assignment_status = models.CharField(
        max_length=20,
        choices=AssignmentStatus.choices,
        default=AssignmentStatus.PENDING,
    )
    review_token = models.UUIDField(blank=True, editable=False, null=True, unique=True)
    assigned_driver = models.ForeignKey(
        Driver,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="enquiries",
    )
    assigned_vehicle = models.ForeignKey(
        Vehicle,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="enquiries",
    )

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


class DriverBookingOffer(models.Model):
    id = models.BigAutoField(primary_key=True)

    class Status(models.TextChoices):
        OFFERED = "offered", "Awaiting response"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"
        CLOSED = "closed", "Closed"

    enquiry = models.ForeignKey(
        Enquiry, on_delete=models.CASCADE, related_name="driver_offers"
    )
    driver = models.ForeignKey(
        Driver, on_delete=models.CASCADE, related_name="booking_offers"
    )
    vehicle = models.ForeignKey(
        Vehicle, on_delete=models.PROTECT, related_name="booking_offers"
    )
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.OFFERED
    )
    created = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=("enquiry", "driver"), name="unique_driver_offer_per_enquiry"
            )
        ]

    def __str__(self):
        return f"Booking #{self.enquiry_id} offered to {self.driver}"
