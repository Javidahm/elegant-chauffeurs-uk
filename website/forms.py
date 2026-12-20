import re
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.db.models import Q
from django.utils import timezone

from .models import Driver, Enquiry, Invoice, Vehicle

MAX_PRIVATE_DOCUMENT_SIZE = 10 * 1024 * 1024
PRIVATE_DOCUMENT_ACCEPT = ".pdf,.jpg,.jpeg,.png"
GBP_AMOUNT_PATTERN = re.compile(r"^\s*£\s*([0-9][0-9,]*(?:\.\d{1,2})?)")


def validate_private_document(form, field_name):
    document = form.cleaned_data.get(field_name)
    if document and document.size > MAX_PRIVATE_DOCUMENT_SIZE:
        raise forms.ValidationError("Documents must be 10 MB or smaller.")
    return document


class DriverAccountForm(UserCreationForm):
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)
    email = forms.EmailField()
    phone = forms.CharField(max_length=40)
    notes = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}))
    assigned_vehicle = forms.ModelChoiceField(
        queryset=Vehicle.objects.none(),
        required=False,
        label="Vehicle usually driven by this driver",
    )
    photo = forms.ImageField(
        required=False,
        widget=forms.ClearableFileInput(attrs={"accept": "image/*"}),
    )
    driving_license_front = forms.FileField(
        required=False,
        widget=forms.FileInput(attrs={"accept": PRIVATE_DOCUMENT_ACCEPT}),
        label="Driving licence (front)",
    )
    driving_license_back = forms.FileField(
        required=False,
        widget=forms.FileInput(attrs={"accept": PRIVATE_DOCUMENT_ACCEPT}),
        label="Driving licence (back)",
    )
    hire_type = forms.ChoiceField(
        required=False,
        choices=[("", "---------"), *Driver.HireType.choices],
        label="Private Hire or Company Hire",
    )
    bank_sort_code = forms.CharField(max_length=10, required=False, label="Bank sort code")
    bank_account_number = forms.CharField(
        max_length=16,
        required=False,
        label="Bank account number",
    )
    dvla_code = forms.CharField(max_length=32, required=False, label="DVLA check code")
    right_to_work_document = forms.FileField(
        required=False,
        widget=forms.FileInput(attrs={"accept": PRIVATE_DOCUMENT_ACCEPT}),
        label="Right-to-work document",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assigned_vehicle"].queryset = Vehicle.objects.filter(
            active=True,
            assigned_driver__isnull=True,
        )

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ("username", "first_name", "last_name", "email")

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        if commit:
            user.save()
            vehicle = self.cleaned_data.get("assigned_vehicle")
            driver = Driver.objects.create(
                user=user,
                name=f"{user.first_name} {user.last_name}".strip(),
                phone=self.cleaned_data["phone"],
                email=user.email,
                notes=self.cleaned_data["notes"],
                assigned_vehicle=vehicle,
                photo=self.cleaned_data.get("photo"),
                driving_license_front=self.cleaned_data.get("driving_license_front"),
                driving_license_back=self.cleaned_data.get("driving_license_back"),
                hire_type=self.cleaned_data["hire_type"],
                bank_sort_code=self.cleaned_data["bank_sort_code"],
                bank_account_number=self.cleaned_data["bank_account_number"],
                dvla_code=self.cleaned_data["dvla_code"],
                right_to_work_document=self.cleaned_data.get("right_to_work_document"),
            )
            if vehicle:
                vehicle.assigned_driver = driver
                vehicle.save(update_fields=("assigned_driver",))
        return user

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        if photo and photo.size > 5 * 1024 * 1024:
            raise forms.ValidationError("Driver photos must be 5 MB or smaller.")
        return photo

    def clean_driving_license_front(self):
        return validate_private_document(self, "driving_license_front")

    def clean_driving_license_back(self):
        return validate_private_document(self, "driving_license_back")

    def clean_right_to_work_document(self):
        return validate_private_document(self, "right_to_work_document")


class DriverProfileForm(forms.ModelForm):
    class Meta:
        model = Driver
        fields = (
            "name",
            "phone",
            "email",
            "notes",
            "photo",
            "driving_license_front",
            "driving_license_back",
            "hire_type",
            "bank_sort_code",
            "bank_account_number",
            "dvla_code",
            "right_to_work_document",
        )
        widgets = {
            "photo": forms.ClearableFileInput(attrs={"accept": "image/*"}),
            "driving_license_front": forms.FileInput(
                attrs={"accept": PRIVATE_DOCUMENT_ACCEPT}
            ),
            "driving_license_back": forms.FileInput(
                attrs={"accept": PRIVATE_DOCUMENT_ACCEPT}
            ),
            "right_to_work_document": forms.FileInput(
                attrs={"accept": PRIVATE_DOCUMENT_ACCEPT}
            ),
        }

    def clean_driving_license_front(self):
        return validate_private_document(self, "driving_license_front")

    def clean_driving_license_back(self):
        return validate_private_document(self, "driving_license_back")

    def clean_right_to_work_document(self):
        return validate_private_document(self, "right_to_work_document")


class DriverVehicleAssignmentForm(forms.ModelForm):
    class Meta:
        model = Driver
        fields = ("assigned_vehicle",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        vehicles = Vehicle.objects.filter(active=True).filter(
            Q(assigned_driver__isnull=True) | Q(assigned_driver=self.instance)
        )
        if self.instance.assigned_vehicle_id:
            vehicles = (
                vehicles
                | Vehicle.objects.filter(pk=self.instance.assigned_vehicle_id)
            ).distinct()
        self.fields["assigned_vehicle"].queryset = vehicles

    def save(self, commit=True):
        driver = super().save(commit=commit)
        if commit and driver.assigned_vehicle:
            vehicle = driver.assigned_vehicle
            if vehicle.assigned_driver_id != driver.pk:
                vehicle.assigned_driver = driver
                vehicle.save(update_fields=("assigned_driver",))
        return driver


class VehicleForm(forms.ModelForm):
    class Meta:
        model = Vehicle
        fields = (
            "make",
            "model",
            "assigned_driver",
            "registration",
            "year",
            "colour",
            "passenger_capacity",
            "luggage_capacity",
            "description",
            "features",
            "image",
            "logbook",
            "mot_due_date",
            "insurance_document",
            "insurance_frequency",
        )
        widgets = {
            "image": forms.ClearableFileInput(attrs={"accept": "image/*"}),
            "logbook": forms.FileInput(
                attrs={"accept": PRIVATE_DOCUMENT_ACCEPT}
            ),
            "mot_due_date": forms.DateInput(attrs={"type": "date"}),
            "insurance_document": forms.FileInput(
                attrs={"accept": PRIVATE_DOCUMENT_ACCEPT}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assigned_driver"].queryset = Driver.objects.filter(active=True)
        self.fields["assigned_driver"].required = True
        self.fields["assigned_driver"].help_text = "Choose the driver responsible for this vehicle."

    def clean_image(self):
        image = self.cleaned_data.get("image")
        if image and image.size > 5 * 1024 * 1024:
            raise forms.ValidationError("Vehicle photos must be 5 MB or smaller.")
        return image

    def clean_logbook(self):
        return validate_private_document(self, "logbook")

    def clean_insurance_document(self):
        return validate_private_document(self, "insurance_document")


class VehicleProfileForm(forms.ModelForm):
    class Meta:
        model = Vehicle
        fields = (
            "make",
            "model",
            "registration",
            "year",
            "colour",
            "passenger_capacity",
            "luggage_capacity",
            "description",
            "features",
            "image",
            "logbook",
            "mot_due_date",
            "insurance_document",
            "insurance_frequency",
        )
        widgets = {
            "image": forms.ClearableFileInput(attrs={"accept": "image/*"}),
            "logbook": forms.FileInput(
                attrs={"accept": PRIVATE_DOCUMENT_ACCEPT}
            ),
            "mot_due_date": forms.DateInput(attrs={"type": "date"}),
            "insurance_document": forms.FileInput(
                attrs={"accept": PRIVATE_DOCUMENT_ACCEPT}
            ),
        }

    def clean_image(self):
        image = self.cleaned_data.get("image")
        if image and image.size > 5 * 1024 * 1024:
            raise forms.ValidationError("Vehicle photos must be 5 MB or smaller.")
        return image

    def clean_logbook(self):
        return validate_private_document(self, "logbook")

    def clean_insurance_document(self):
        return validate_private_document(self, "insurance_document")


class VehicleDriverAssignmentForm(forms.ModelForm):
    class Meta:
        model = Vehicle
        fields = ("assigned_driver",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        drivers = Driver.objects.filter(active=True)
        if self.instance.assigned_driver_id:
            drivers = (
                drivers | Driver.objects.filter(pk=self.instance.assigned_driver_id)
            ).distinct()
        self.fields["assigned_driver"].queryset = drivers
        self.fields["assigned_driver"].required = True


class BookingAssignmentForm(forms.ModelForm):
    class Meta:
        model = Enquiry
        fields = (
            "status",
            "assignment_status",
            "assigned_driver",
            "assigned_vehicle",
            "final_price",
        )
        widgets = {
            "final_price": forms.NumberInput(attrs={"step": "0.01", "min": "0"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        drivers = Driver.objects.filter(
            active=True,
            user__is_active=True,
        ).select_related("user")
        vehicles = Vehicle.objects.filter(active=True)
        if self.instance.assigned_driver_id:
            drivers = (
                drivers
                | Driver.objects.filter(pk=self.instance.assigned_driver_id).select_related("user")
            ).distinct()
        if self.instance.assigned_vehicle_id:
            vehicles = (vehicles | Vehicle.objects.filter(pk=self.instance.assigned_vehicle_id)).distinct()
        self.fields["assigned_driver"].queryset = drivers
        self.fields["assigned_vehicle"].queryset = vehicles

    def clean(self):
        cleaned_data = super().clean()
        driver = cleaned_data.get("assigned_driver")
        vehicle = cleaned_data.get("assigned_vehicle")
        if driver and not vehicle and driver.assigned_vehicle and driver.assigned_vehicle.active:
            cleaned_data["assigned_vehicle"] = driver.assigned_vehicle
            vehicle = cleaned_data["assigned_vehicle"]
        assignment_changed = (
            (driver.pk if driver else None) != self.instance.assigned_driver_id
            or (vehicle.pk if vehicle else None) != self.instance.assigned_vehicle_id
        )
        if (
            assignment_changed
            and driver
            and vehicle
            and vehicle.assigned_driver_id != driver.pk
        ):
            self.add_error(
                "assigned_vehicle",
                "Choose a vehicle assigned to the selected driver.",
            )
        if (
            driver
            and assignment_changed
            and (not driver.user_id or not driver.user.is_active)
        ):
            self.add_error(
                "assigned_driver",
                "The selected driver must have an active dashboard account to confirm bookings.",
            )
        if assignment_changed and bool(driver) != bool(vehicle):
            self.add_error(
                "assigned_vehicle",
                "Choose both a driver and their assigned vehicle, or clear both fields.",
            )
        if (
            cleaned_data.get("assignment_status") == Enquiry.AssignmentStatus.ASSIGNED
            and (not driver or not cleaned_data.get("assigned_vehicle"))
            and (
                assignment_changed
                or self.instance.assignment_status != Enquiry.AssignmentStatus.ASSIGNED
            )
        ):
            self.add_error(
                "assignment_status",
                "Mark the assignment as assigned only after choosing both a driver and a vehicle.",
            )
        return cleaned_data


class InvoiceForm(forms.ModelForm):
    customer_name = forms.CharField(max_length=120, label="Customer name")
    customer_email = forms.EmailField(label="Customer email")
    customer_address = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}),
        label="Customer billing address",
        help_text="Prefilled from the booking address details. Review and edit before sending.",
    )
    business_name = forms.CharField(max_length=160, label="Business legal name")
    business_address = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}),
        label="Business address",
    )
    vat_number = forms.CharField(
        max_length=32,
        required=False,
        label="VAT registration number",
    )
    payment_details = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
        label="Payment instructions",
    )

    class Meta:
        model = Invoice
        fields = (
            "issue_date",
            "due_date",
            "customer_name",
            "customer_email",
            "customer_address",
            "service_category",
            "pickup",
            "dropoff",
            "service_date",
            "service_time",
            "return_date",
            "return_time",
            "hours",
            "vehicle",
            "passengers",
            "luggage",
            "customer_notes",
            "business_name",
            "business_address",
            "company_number",
            "vat_number",
            "description",
            "amount",
            "vat_rate",
            "payment_details",
        )
        widgets = {
            "issue_date": forms.DateInput(attrs={"type": "date"}),
            "due_date": forms.DateInput(attrs={"type": "date"}),
            "customer_address": forms.Textarea(attrs={"rows": 3}),
            "customer_notes": forms.Textarea(attrs={"rows": 3}),
            "description": forms.Textarea(attrs={"rows": 2}),
            "amount": forms.NumberInput(attrs={"step": "0.01", "min": "0.01"}),
            "vat_rate": forms.NumberInput(attrs={"step": "0.01", "min": "0", "max": "100"}),
        }

    def __init__(self, *args, enquiry=None, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk or self.is_bound:
            return

        self.initial.setdefault("business_name", settings.INVOICE_BUSINESS_NAME)
        self.initial.setdefault("business_address", settings.INVOICE_BUSINESS_ADDRESS)
        self.initial.setdefault("company_number", settings.INVOICE_COMPANY_NUMBER)
        self.initial.setdefault("vat_number", settings.INVOICE_VAT_NUMBER)
        self.initial.setdefault("vat_rate", settings.INVOICE_VAT_RATE)
        self.initial.setdefault("payment_details", settings.INVOICE_PAYMENT_DETAILS)
        today = timezone.localdate()
        self.initial.setdefault("issue_date", today)
        self.initial.setdefault("due_date", today + timedelta(days=14))

        if enquiry:
            trip_type = (enquiry.trip or "").casefold()
            category = (
                Invoice.ServiceCategory.HOURLY
                if "hour" in trip_type or enquiry.hours
                else Invoice.ServiceCategory.TRANSFER
            )
            if category == Invoice.ServiceCategory.HOURLY:
                description = (
                    f"Hourly chauffeur hire - {enquiry.hours} hours"
                    if enquiry.hours
                    else "Hourly chauffeur hire"
                )
            else:
                description = f"Chauffeur transfer - {enquiry.pickup} to {enquiry.dropoff}"
            self.initial.setdefault("customer_name", enquiry.name)
            self.initial.setdefault("customer_email", enquiry.email)
            self.initial.setdefault("customer_address", enquiry.address_details)
            self.initial.setdefault("service_category", category)
            self.initial.setdefault("pickup", enquiry.pickup)
            self.initial.setdefault("dropoff", enquiry.dropoff)
            self.initial.setdefault("service_date", enquiry.date)
            self.initial.setdefault("service_time", enquiry.time)
            self.initial.setdefault("return_date", enquiry.return_date)
            self.initial.setdefault("return_time", enquiry.return_time)
            self.initial.setdefault("hours", enquiry.hours)
            self.initial.setdefault("vehicle", enquiry.vehicle)
            self.initial.setdefault("passengers", enquiry.passengers)
            self.initial.setdefault("luggage", enquiry.luggage)
            self.initial.setdefault("customer_notes", enquiry.notes)
            self.initial.setdefault("description", description[:255])
            booking_amount = (
                enquiry.final_price
                if enquiry.final_price is not None
                else self._parse_estimated_price(enquiry.estimated_price)
            )
            if booking_amount is not None:
                self.initial.setdefault("amount", booking_amount)

    @staticmethod
    def _parse_estimated_price(value):
        value = value or ""
        price_match = GBP_AMOUNT_PATTERN.search(value)
        normalized = (
            price_match.group(1).replace(",", "")
            if price_match
            else value.replace(",", "").strip()
        )
        if not normalized:
            return None
        try:
            amount = Decimal(normalized)
        except InvalidOperation:
            return None
        return amount if amount > 0 else None

    def clean(self):
        cleaned_data = super().clean()
        amount = cleaned_data.get("amount")
        if amount is not None and amount <= Decimal("0"):
            self.add_error("amount", "Invoice amount must be greater than £0.00.")
        issue_date = cleaned_data.get("issue_date")
        due_date = cleaned_data.get("due_date")
        if issue_date and due_date and due_date < issue_date:
            self.add_error("due_date", "Payment due date cannot be before the invoice date.")
        return cleaned_data
