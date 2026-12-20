import json
import logging
from smtplib import SMTPException
from io import BytesIO
from pathlib import PurePosixPath
from uuid import uuid4
from xml.sax.saxutils import escape

from django.contrib import messages
from django.core.mail import EmailMultiAlternatives
from django.contrib.auth import login as auth_login
from django.contrib.auth import logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .forms import (
    BookingAssignmentForm,
    DriverAccountForm,
    DriverProfileForm,
    DriverVehicleAssignmentForm,
    InvoiceForm,
    VehicleDriverAssignmentForm,
    VehicleForm,
    VehicleProfileForm,
)
from .invoice_documents import build_invoice_pdf, email_invoice
from .models import Driver, DriverBookingOffer, Enquiry, Invoice, Vehicle
from .pricing import RouteEstimateUnavailable, calculate_booking_estimate

log = logging.getLogger(__name__)

DRIVER_OPEN_STATUSES = [
    status for status, _ in Enquiry.Status.choices
    if status not in (Enquiry.Status.COMPLETED, Enquiry.Status.CANCELLED)
]

# Formularfeld (Name im HTML) -> Model-Feld
FIELD_MAP = {
    "Trip": "trip", "Pickup": "pickup", "Dropoff": "dropoff", "Address details": "address_details", "Date": "date", "Time": "time",
    "Return date": "return_date", "Return time": "return_time", "Hours": "hours",
    "Vehicle": "vehicle", "Passengers": "passengers", "Luggage": "luggage",
    "Name": "name", "Phone": "phone", "Email": "email", "Notes": "notes",
}


@ensure_csrf_cookie
def page(request, template):
    context = {}
    if template == "contact":
        vehicles = Vehicle.objects.filter(active=True)
        booking_vehicles = []
        seen_vehicle_types = set()
        for vehicle in vehicles:
            vehicle_type = (vehicle.make, vehicle.model)
            if vehicle_type not in seen_vehicle_types:
                booking_vehicles.append(vehicle)
                seen_vehicle_types.add(vehicle_type)
        context["booking_vehicles"] = booking_vehicles
    return render(request, f"website/pages/{template}.html", context)


def matching_driver_vehicles(enquiry):
    requested_vehicle = enquiry.vehicle.strip()
    if not requested_vehicle:
        return []

    vehicles = Vehicle.objects.filter(
        active=True,
        assigned_driver__active=True,
        assigned_driver__user__is_active=True,
    ).select_related("assigned_driver", "assigned_driver__user", "assigned_driver__assigned_vehicle")
    matches_by_driver = {}
    for vehicle in vehicles:
        if requested_vehicle not in (vehicle.booking_name, vehicle.pricing_key):
            continue
        matches_by_driver.setdefault(vehicle.assigned_driver_id, []).append(vehicle)

    result = []
    for driver_id, matches in matches_by_driver.items():
        driver = matches[0].assigned_driver
        preferred_vehicle = next(
            (vehicle for vehicle in matches if vehicle.pk == driver.assigned_vehicle_id),
            matches[0],
        )
        result.append((driver, preferred_vehicle))
    return result


def send_driver_offer_email(request, offer):
    driver = offer.driver
    recipient = driver.email or (driver.user.email if driver.user_id else "")
    if not recipient:
        log.warning(
            "Booking offer %s for driver %s was not emailed because no email address is set.",
            offer.pk,
            driver.pk,
        )
        return False

    response_url = request.build_absolute_uri(
        reverse("website:driver_booking_offers")
    )
    vehicle_name = f"{offer.vehicle.make} {offer.vehicle.model}".strip()
    if offer.vehicle.registration:
        vehicle_name += f" ({offer.vehicle.registration})"
    body = (
        f"Hello {driver.name},\n\n"
        f"A new booking request #{offer.enquiry_id} is available for your response.\n\n"
        f"Date: {offer.enquiry.date}\n"
        f"Time: {offer.enquiry.time}\n"
        f"Pick-up: {offer.enquiry.pickup}\n"
        f"Drop-off: {offer.enquiry.dropoff or 'Hourly hire'}\n"
        f"Vehicle: {vehicle_name}\n\n"
        f"Sign in to accept or decline: {response_url}\n"
    )
    html_body = render_to_string(
        "website/emails/driver_booking_offer.html",
        {
            "driver": driver,
            "offer": offer,
            "vehicle_name": vehicle_name,
            "response_url": response_url,
        },
    )
    email = EmailMultiAlternatives(
        f"Booking request #{offer.enquiry_id} – UK Elegant Chauffeurs",
        body,
        settings.DEFAULT_FROM_EMAIL,
        [recipient],
    )
    email.attach_alternative(html_body, "text/html")
    return email.send(fail_silently=False)


def create_initial_driver_offers(request, enquiry):
    offers = []
    for driver, vehicle in matching_driver_vehicles(enquiry):
        offer, _ = DriverBookingOffer.objects.update_or_create(
            enquiry=enquiry,
            driver=driver,
            defaults={
                "vehicle": vehicle,
                "status": DriverBookingOffer.Status.OFFERED,
                "responded_at": None,
            },
        )
        offers.append(offer)

    if offers:
        enquiry.assignment_status = Enquiry.AssignmentStatus.WAITING_FOR_DRIVER
        enquiry.save(update_fields=("assignment_status",))
        for offer in offers:
            try:
                send_driver_offer_email(request, offer)
            except (OSError, SMTPException):
                log.exception(
                    "Driver notification failed for booking %s and driver %s",
                    enquiry.pk,
                    offer.driver_id,
                )
    return offers


def queue_booking_for_driver(enquiry, driver, vehicle):
    if vehicle.assigned_driver_id != driver.pk:
        raise ValueError("The selected vehicle is not assigned to this driver.")

    DriverBookingOffer.objects.filter(
        enquiry=enquiry,
        status__in=(DriverBookingOffer.Status.OFFERED, DriverBookingOffer.Status.ACCEPTED),
    ).exclude(driver=driver).update(
        status=DriverBookingOffer.Status.CLOSED,
        responded_at=timezone.now(),
    )
    offer, _ = DriverBookingOffer.objects.update_or_create(
        enquiry=enquiry,
        driver=driver,
        defaults={
            "vehicle": vehicle,
            "status": DriverBookingOffer.Status.OFFERED,
            "responded_at": None,
        },
    )
    enquiry.assigned_driver = driver
    enquiry.assigned_vehicle = vehicle
    enquiry.assignment_status = Enquiry.AssignmentStatus.WAITING_FOR_DRIVER
    enquiry.save(
        update_fields=("assigned_driver", "assigned_vehicle", "assignment_status")
    )
    return offer


@require_http_methods(["GET", "POST"])
def dashboard_login(request):
    if request.user.is_authenticated:
        return redirect("website:dashboard")

    form = AuthenticationForm(request, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        auth_login(request, form.get_user())
        return redirect("website:dashboard")
    return render(request, "website/dashboard/login.html", {"form": form})


@login_required(login_url="website:dashboard_login")
def dashboard(request):
    if request.user.is_staff:
        return redirect("website:admin_dashboard")

    driver = Driver.objects.filter(user=request.user, active=True).first()
    if driver is None:
        return HttpResponse("Your account is not linked to an active driver profile.", status=403)
    return redirect("website:driver_dashboard")


@login_required(login_url="website:dashboard_login")
@require_POST
def dashboard_logout(request):
    auth_logout(request)
    return redirect("website:dashboard_login")


@login_required(login_url="website:dashboard_login")
@require_http_methods(["GET", "POST"])
def dashboard_password_change(request):
    form = PasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        messages.success(request, "Your password has been changed.")
        return redirect("website:dashboard")
    return render(request, "website/dashboard/password_change.html", {"form": form})


@login_required(login_url="website:dashboard_login")
@require_GET
def admin_dashboard(request):
    if not request.user.is_staff:
        return HttpResponse("Administrator access required.", status=403)

    return render(request, "website/dashboard/admin.html", {
        "booking_count": Enquiry.objects.count(),
        "new_booking_count": Enquiry.objects.filter(
            status__in=(Enquiry.Status.NEW, Enquiry.Status.QUOTED)
        ).count(),
        "driver_count": Driver.objects.filter(active=True).count(),
        "vehicle_count": Vehicle.objects.filter(active=True).count(),
        "recent_bookings": Enquiry.objects.order_by("-created")[:5],
    })


@login_required(login_url="website:dashboard_login")
@require_GET
def admin_bookings(request):
    if not request.user.is_staff:
        return HttpResponse("Administrator access required.", status=403)
    return render(request, "website/dashboard/admin_bookings.html", {
        "bookings": Enquiry.objects.select_related(
            "assigned_driver", "assigned_vehicle"
        ).all(),
    })


@login_required(login_url="website:dashboard_login")
@require_GET
def admin_booking_detail(request, booking_id):
    if not request.user.is_staff:
        return HttpResponse("Administrator access required.", status=403)
    booking = get_object_or_404(
        Enquiry.objects.select_related("assigned_driver", "assigned_vehicle"),
        pk=booking_id,
    )
    return render(request, "website/dashboard/admin_booking_detail.html", {
        "booking": booking,
        "assignment_form": BookingAssignmentForm(instance=booking),
        "invoice": Invoice.objects.filter(enquiry=booking).first(),
        "driver_offers": booking.driver_offers.select_related(
            "driver", "vehicle"
        ).all(),
    })


@login_required(login_url="website:dashboard_login")
@require_GET
def admin_invoices(request):
    if not request.user.is_staff:
        return HttpResponse("Administrator access required.", status=403)
    return render(request, "website/dashboard/admin_invoices.html", {
        "invoices": Invoice.objects.select_related("enquiry").all(),
    })


@login_required(login_url="website:dashboard_login")
@require_http_methods(["GET", "POST"])
def admin_invoice_create(request, booking_id):
    if not request.user.is_staff:
        return HttpResponse("Administrator access required.", status=403)
    booking = get_object_or_404(Enquiry, pk=booking_id)
    existing_invoice = Invoice.objects.filter(enquiry=booking).first()
    if existing_invoice:
        return redirect("website:admin_invoice_detail", invoice_id=existing_invoice.pk)

    form = InvoiceForm(request.POST or None, enquiry=booking)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            booking = get_object_or_404(
                Enquiry.objects.select_for_update(), pk=booking_id
            )
            existing_invoice = Invoice.objects.filter(enquiry=booking).first()
            if existing_invoice:
                messages.info(request, "An invoice already exists for this booking.")
                return redirect(
                    "website:admin_invoice_detail",
                    invoice_id=existing_invoice.pk,
                )
            invoice = form.save(commit=False)
            invoice.enquiry = booking
            invoice.created_by = request.user
            invoice.number = uuid4().hex
            invoice.save()
            invoice.number = f"INV-{invoice.issue_date.year}-{invoice.pk:06d}"
            invoice.save(update_fields=("number",))
        messages.success(request, f"Draft invoice {invoice.number} created.")
        return redirect("website:admin_invoice_detail", invoice_id=invoice.pk)

    return render(request, "website/dashboard/admin_invoice_form.html", {
        "booking": booking,
        "invoice_form": form,
    })


@login_required(login_url="website:dashboard_login")
@require_GET
def admin_invoice_detail(request, invoice_id):
    if not request.user.is_staff:
        return HttpResponse("Administrator access required.", status=403)
    invoice = get_object_or_404(
        Invoice.objects.select_related("enquiry"),
        pk=invoice_id,
    )
    return render(request, "website/dashboard/admin_invoice_detail.html", {
        "invoice": invoice,
        "invoice_form": InvoiceForm(instance=invoice) if invoice.status == Invoice.Status.DRAFT else None,
    })


@login_required(login_url="website:dashboard_login")
@require_POST
def admin_invoice_update(request, invoice_id):
    if not request.user.is_staff:
        return HttpResponse("Administrator access required.", status=403)
    invoice = get_object_or_404(Invoice, pk=invoice_id)
    if invoice.status != Invoice.Status.DRAFT:
        messages.error(request, "Only draft invoices can be edited.")
        return redirect("website:admin_invoice_detail", invoice_id=invoice.pk)
    form = InvoiceForm(request.POST, instance=invoice)
    if form.is_valid():
        form.save()
        messages.success(request, f"Draft invoice {invoice.number} updated.")
    else:
        messages.error(
            request,
            f"Invoice could not be saved: {form.errors.as_text()}",
        )
    return redirect("website:admin_invoice_detail", invoice_id=invoice.pk)


@login_required(login_url="website:dashboard_login")
@require_GET
def admin_invoice_pdf(request, invoice_id):
    if not request.user.is_staff:
        return HttpResponse("Administrator access required.", status=403)
    invoice = get_object_or_404(Invoice.objects.select_related("enquiry"), pk=invoice_id)
    pdf = build_invoice_pdf(invoice)
    return FileResponse(
        pdf,
        as_attachment=True,
        filename=f"{invoice.number}.pdf",
        content_type="application/pdf",
    )


@login_required(login_url="website:dashboard_login")
@require_POST
def admin_invoice_send(request, invoice_id):
    if not request.user.is_staff:
        return HttpResponse("Administrator access required.", status=403)
    invoice = get_object_or_404(
        Invoice.objects.select_related("enquiry"),
        pk=invoice_id,
    )
    if invoice.status == Invoice.Status.PAID:
        messages.error(request, "A paid invoice cannot be sent again.")
        return redirect("website:admin_invoice_detail", invoice_id=invoice.pk)

    required_fields = {
        "business name": invoice.business_name,
        "business address": invoice.business_address,
        "VAT registration number": invoice.vat_number,
        "customer name": invoice.customer_name,
        "customer email": invoice.customer_email,
        "customer billing address": invoice.customer_address,
    }
    missing_fields = [label for label, value in required_fields.items() if not value.strip()]
    if missing_fields:
        messages.error(
            request,
            "Invoice not sent. Complete these required fields first: "
            + ", ".join(missing_fields)
            + ".",
        )
        return redirect("website:admin_invoice_detail", invoice_id=invoice.pk)
    if invoice.amount <= 0:
        messages.error(request, "Invoice not sent. The net amount must be greater than £0.00.")
        return redirect("website:admin_invoice_detail", invoice_id=invoice.pk)
    if settings.EMAIL_BACKEND == "django.core.mail.backends.console.EmailBackend":
        messages.error(
            request,
            "Invoice not sent: configure an SMTP email backend before sending invoices to customers.",
        )
        return redirect("website:admin_invoice_detail", invoice_id=invoice.pk)

    try:
        sent = email_invoice(invoice)
    except (OSError, SMTPException):
        log.exception("Invoice email failed for invoice %s", invoice.pk)
        messages.error(
            request,
            f"Invoice {invoice.number} was not sent; check the email configuration and try again.",
        )
    else:
        if sent:
            invoice.status = Invoice.Status.SENT
            invoice.sent_at = timezone.now()
            invoice.save(update_fields=("status", "sent_at"))
            messages.success(request, f"Invoice {invoice.number} sent to {invoice.customer_email}.")
        else:
            messages.error(request, f"Invoice {invoice.number} could not be sent.")
    return redirect("website:admin_invoice_detail", invoice_id=invoice.pk)


@login_required(login_url="website:dashboard_login")
@require_GET
def admin_drivers(request):
    if not request.user.is_staff:
        return HttpResponse("Administrator access required.", status=403)
    return render(request, "website/dashboard/admin_drivers.html", {
        "drivers": Driver.objects.select_related("user").all(),
    })


@login_required(login_url="website:dashboard_login")
@require_http_methods(["GET", "POST"])
def admin_driver_add(request):
    if not request.user.is_staff:
        return HttpResponse("Administrator access required.", status=403)
    form = DriverAccountForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            form.save()
        messages.success(request, "Driver account created.")
        return redirect("website:admin_drivers")
    return render(request, "website/dashboard/admin_driver_add.html", {
        "driver_form": form,
    })


@login_required(login_url="website:dashboard_login")
@require_http_methods(["GET", "POST"])
def admin_driver_detail(request, driver_id):
    if not request.user.is_staff:
        return HttpResponse("Administrator access required.", status=403)
    driver = get_object_or_404(Driver.objects.select_related("user"), pk=driver_id)
    if request.method == "POST":
        form = DriverProfileForm(request.POST, request.FILES, instance=driver)
        if form.is_valid():
            form.save()
            messages.success(request, f"Driver profile for {driver.name} updated.")
            return redirect("website:admin_driver_detail", driver_id=driver.pk)
    else:
        form = DriverProfileForm(instance=driver)
    return render(request, "website/dashboard/admin_driver_detail.html", {
        "driver": driver,
        "driver_form": form,
        "driver_vehicle_form": DriverVehicleAssignmentForm(instance=driver),
    })


@login_required(login_url="website:dashboard_login")
@require_POST
def admin_assign_driver_vehicle(request, driver_id):
    if not request.user.is_staff:
        return HttpResponse("Administrator access required.", status=403)
    driver = get_object_or_404(Driver, pk=driver_id)
    form = DriverVehicleAssignmentForm(request.POST, instance=driver)
    if form.is_valid():
        form.save()
        messages.success(request, f"Usual vehicle updated for {driver.name}.")
    else:
        messages.error(
            request,
            f"Vehicle assignment could not be updated: {form.errors.as_text()}",
        )
    return redirect("website:admin_driver_detail", driver_id=driver.pk)


@login_required(login_url="website:dashboard_login")
@require_GET
def admin_vehicles(request):
    if not request.user.is_staff:
        return HttpResponse("Administrator access required.", status=403)
    return render(request, "website/dashboard/admin_vehicles.html", {
        "vehicles": Vehicle.objects.select_related("assigned_driver").all(),
    })


@login_required(login_url="website:dashboard_login")
@require_http_methods(["GET", "POST"])
def admin_vehicle_add(request):
    if not request.user.is_staff:
        return HttpResponse("Administrator access required.", status=403)
    form = VehicleForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            vehicle = form.save()
            driver = vehicle.assigned_driver
            if not driver.assigned_vehicle_id:
                driver.assigned_vehicle = vehicle
                driver.save(update_fields=("assigned_vehicle",))
        messages.success(request, "Vehicle added.")
        return redirect("website:admin_vehicles")
    return render(request, "website/dashboard/admin_vehicle_add.html", {
        "vehicle_form": form,
    })


@login_required(login_url="website:dashboard_login")
@require_http_methods(["GET", "POST"])
def admin_vehicle_detail(request, vehicle_id):
    if not request.user.is_staff:
        return HttpResponse("Administrator access required.", status=403)
    vehicle = get_object_or_404(
        Vehicle.objects.select_related("assigned_driver"),
        pk=vehicle_id,
    )
    if request.method == "POST":
        form = VehicleProfileForm(request.POST, request.FILES, instance=vehicle)
        if form.is_valid():
            form.save()
            messages.success(request, f"Vehicle {vehicle.booking_name} updated.")
            return redirect("website:admin_vehicle_detail", vehicle_id=vehicle.pk)
    else:
        form = VehicleProfileForm(instance=vehicle)
    return render(request, "website/dashboard/admin_vehicle_detail.html", {
        "vehicle": vehicle,
        "vehicle_form": form,
        "vehicle_driver_form": VehicleDriverAssignmentForm(instance=vehicle),
    })


PRIVATE_DOCUMENT_FIELDS = {
    "driver-license-front": (Driver, "driving_license_front"),
    "driver-license-back": (Driver, "driving_license_back"),
    "driver-right-to-work": (Driver, "right_to_work_document"),
    "vehicle-logbook": (Vehicle, "logbook"),
    "vehicle-insurance": (Vehicle, "insurance_document"),
}


@login_required(login_url="website:dashboard_login")
@require_GET
def admin_private_document(request, document_type, object_id):
    if not request.user.is_staff:
        return HttpResponse("Administrator access required.", status=403)
    model, field_name = PRIVATE_DOCUMENT_FIELDS.get(document_type, (None, None))
    if model is None:
        raise Http404
    record = get_object_or_404(model, pk=object_id)
    document = getattr(record, field_name)
    if not document or not document.storage.exists(document.name):
        raise Http404
    return FileResponse(
        document.open("rb"),
        as_attachment=True,
        filename=PurePosixPath(document.name).name,
    )


@login_required(login_url="website:dashboard_login")
@require_POST
def admin_assign_vehicle_driver(request, vehicle_id):
    if not request.user.is_staff:
        return HttpResponse("Administrator access required.", status=403)
    vehicle = get_object_or_404(Vehicle, pk=vehicle_id)
    previous_driver_id = vehicle.assigned_driver_id
    form = VehicleDriverAssignmentForm(request.POST, instance=vehicle)
    if form.is_valid():
        with transaction.atomic():
            vehicle = form.save()
            driver = vehicle.assigned_driver
            if (
                previous_driver_id
                and previous_driver_id != vehicle.assigned_driver_id
            ):
                previous_driver = Driver.objects.get(pk=previous_driver_id)
                if previous_driver.assigned_vehicle_id == vehicle.pk:
                    previous_driver.assigned_vehicle = (
                        previous_driver.assigned_vehicles.filter(active=True)
                        .exclude(pk=vehicle.pk)
                        .first()
                    )
                    previous_driver.save(update_fields=("assigned_vehicle",))
            if driver and not driver.assigned_vehicle_id:
                driver.assigned_vehicle = vehicle
                driver.save(update_fields=("assigned_vehicle",))
        messages.success(request, f"Driver assignment updated for {vehicle.booking_name}.")
    else:
        messages.error(
            request,
            f"Driver assignment could not be updated: {form.errors.as_text()}",
        )
    return redirect("website:admin_vehicle_detail", vehicle_id=vehicle.pk)


@login_required(login_url="website:dashboard_login")
@require_POST
def admin_set_driver_active(request, driver_id):
    if not request.user.is_staff:
        return HttpResponse("Administrator access required.", status=403)
    if request.POST.get("active") not in {"0", "1"}:
        return HttpResponse("Invalid driver status.", status=400)
    driver = get_object_or_404(Driver, pk=driver_id)
    driver.active = request.POST["active"] == "1"
    driver.save(update_fields=("active",))
    messages.success(request, f"Driver account for {driver.name} updated.")
    return redirect("website:admin_drivers")


@login_required(login_url="website:dashboard_login")
@require_POST
def admin_set_vehicle_active(request, vehicle_id):
    if not request.user.is_staff:
        return HttpResponse("Administrator access required.", status=403)
    if request.POST.get("active") not in {"0", "1"}:
        return HttpResponse("Invalid vehicle status.", status=400)
    vehicle = get_object_or_404(Vehicle, pk=vehicle_id)
    vehicle.active = request.POST["active"] == "1"
    vehicle.save(update_fields=("active",))
    messages.success(request, f"Vehicle {vehicle.booking_name} updated.")
    return redirect("website:admin_vehicles")


@login_required(login_url="website:dashboard_login")
@require_GET
def driver_dashboard(request):
    if request.user.is_staff:
        return redirect("website:admin_dashboard")
    driver = Driver.objects.filter(user=request.user, active=True).first()
    if driver is None:
        return HttpResponse("Your account is not linked to an active driver profile.", status=403)

    bookings = Enquiry.objects.filter(
        assigned_driver=driver,
        assignment_status=Enquiry.AssignmentStatus.ASSIGNED,
    )
    pending_offers = DriverBookingOffer.objects.filter(
        driver=driver,
        status=DriverBookingOffer.Status.OFFERED,
    ).count()
    context = {
        "driver": driver,
        "pending_offer_count": pending_offers,
        "upcoming_count": bookings.filter(status__in=DRIVER_OPEN_STATUSES).count(),
        "completed_count": bookings.filter(status=Enquiry.Status.COMPLETED).count(),
        "recent_bookings": bookings.select_related("assigned_vehicle").order_by(
            "-completed_at", "date", "time", "pk"
        )[:5],
    }
    return render(request, "website/dashboard/driver.html", context)


@login_required(login_url="website:dashboard_login")
@require_GET
def driver_booking_offers(request):
    if request.user.is_staff:
        return redirect("website:admin_dashboard")
    driver = Driver.objects.filter(user=request.user, active=True).first()
    if driver is None:
        return HttpResponse("Your account is not linked to an active driver profile.", status=403)
    offers = DriverBookingOffer.objects.filter(
        driver=driver,
        status=DriverBookingOffer.Status.OFFERED,
    ).select_related("enquiry", "vehicle").order_by(
        "enquiry__date", "enquiry__time", "enquiry__pk"
    )
    return render(request, "website/dashboard/driver.html", {
        "driver": driver,
        "page_view": "offers",
        "page_title": "Booking requests",
        "offers": offers,
    })


@login_required(login_url="website:dashboard_login")
@require_POST
def driver_respond_to_offer(request, offer_id, decision):
    if request.user.is_staff:
        return HttpResponse("Driver access required.", status=403)
    driver = Driver.objects.filter(user=request.user, active=True).first()
    if driver is None:
        return HttpResponse("Your account is not linked to an active driver profile.", status=403)
    if decision not in ("accept", "decline"):
        return HttpResponse("Invalid booking response.", status=400)

    customer_confirmation = None
    with transaction.atomic():
        offer_reference = get_object_or_404(
            DriverBookingOffer.objects.filter(driver=driver).only("pk", "enquiry_id"),
            pk=offer_id,
        )
        booking = get_object_or_404(
            Enquiry.objects.select_for_update(),
            pk=offer_reference.enquiry_id,
        )
        offer = get_object_or_404(
            DriverBookingOffer.objects.select_for_update(),
            pk=offer_id,
            driver=driver,
            enquiry=booking,
        )
        if offer.status != DriverBookingOffer.Status.OFFERED:
            messages.info(request, "This booking request is no longer available.")
        elif booking.status in (Enquiry.Status.CANCELLED, Enquiry.Status.COMPLETED):
            offer.status = DriverBookingOffer.Status.CLOSED
            offer.responded_at = timezone.now()
            offer.save(update_fields=("status", "responded_at"))
            messages.error(request, "This booking is no longer open for confirmation.")
        elif decision == "accept":
            if (
                booking.assignment_status == Enquiry.AssignmentStatus.ASSIGNED
                or (
                    booking.assigned_driver_id is not None
                    and booking.assigned_driver_id != driver.pk
                )
            ):
                offer.status = DriverBookingOffer.Status.CLOSED
                offer.responded_at = timezone.now()
                offer.save(update_fields=("status", "responded_at"))
                messages.info(request, "Another driver has already accepted this booking.")
            else:
                assigned = Enquiry.objects.filter(
                    pk=booking.pk,
                    assignment_status=Enquiry.AssignmentStatus.WAITING_FOR_DRIVER,
                    status__in=DRIVER_OPEN_STATUSES,
                ).filter(
                    Q(assigned_driver__isnull=True)
                    | Q(assigned_driver=driver)
                ).update(
                    assigned_driver=driver,
                    assigned_vehicle=offer.vehicle,
                    assignment_status=Enquiry.AssignmentStatus.ASSIGNED,
                )
                if not assigned:
                    offer.status = DriverBookingOffer.Status.CLOSED
                    offer.responded_at = timezone.now()
                    offer.save(update_fields=("status", "responded_at"))
                    messages.info(request, "Another driver has already accepted this booking.")
                else:
                    booking.refresh_from_db()
                    offer.status = DriverBookingOffer.Status.ACCEPTED
                    offer.responded_at = timezone.now()
                    offer.save(update_fields=("status", "responded_at"))
                    DriverBookingOffer.objects.filter(
                        enquiry=booking,
                        status=DriverBookingOffer.Status.OFFERED,
                    ).exclude(pk=offer.pk).update(
                        status=DriverBookingOffer.Status.CLOSED,
                        responded_at=timezone.now(),
                    )
                    messages.success(request, f"You accepted booking #{booking.pk}.")
                    if booking.status == Enquiry.Status.CONFIRMED:
                        customer_confirmation = booking
        else:
            offer.status = DriverBookingOffer.Status.DECLINED
            offer.responded_at = timezone.now()
            offer.save(update_fields=("status", "responded_at"))
            if booking.assigned_driver_id == driver.pk:
                booking.assigned_driver = None
                booking.assigned_vehicle = None
            remaining_offers = DriverBookingOffer.objects.filter(
                enquiry=booking,
                status=DriverBookingOffer.Status.OFFERED,
            ).exists()
            booking.assignment_status = (
                Enquiry.AssignmentStatus.WAITING_FOR_DRIVER
                if remaining_offers
                else Enquiry.AssignmentStatus.NEEDS_CHANGE
            )
            booking.save(
                update_fields=(
                    "assigned_driver",
                    "assigned_vehicle",
                    "assignment_status",
                )
            )
            messages.success(request, f"You declined booking #{booking.pk}.")

    if customer_confirmation:
        try:
            sent = send_booking_confirmation_email(request, customer_confirmation)
        except (OSError, SMTPException):
            log.exception(
                "Customer confirmation email failed for booking %s",
                customer_confirmation.pk,
            )
            messages.error(
                request,
                f"Booking #{customer_confirmation.pk} was accepted, but the customer email could not be sent.",
            )
        else:
            if not sent:
                messages.error(
                    request,
                    f"Booking #{customer_confirmation.pk} was accepted, but the customer email was not sent.",
                )
    return redirect("website:driver_booking_offers")


@login_required(login_url="website:dashboard_login")
@require_GET
def driver_upcoming_bookings(request):
    if request.user.is_staff:
        return redirect("website:admin_dashboard")
    driver = Driver.objects.filter(user=request.user, active=True).first()
    if driver is None:
        return HttpResponse("Your account is not linked to an active driver profile.", status=403)
    bookings = Enquiry.objects.filter(
        assigned_driver=driver,
        assignment_status=Enquiry.AssignmentStatus.ASSIGNED,
        status__in=DRIVER_OPEN_STATUSES,
    ).select_related("assigned_vehicle").order_by("date", "time", "pk")
    return render(request, "website/dashboard/driver.html", {
        "driver": driver,
        "page_view": "upcoming",
        "page_title": "Upcoming jobs",
        "bookings": bookings,
    })


@login_required(login_url="website:dashboard_login")
@require_GET
def driver_completed_bookings(request):
    if request.user.is_staff:
        return redirect("website:admin_dashboard")
    driver = Driver.objects.filter(user=request.user, active=True).first()
    if driver is None:
        return HttpResponse("Your account is not linked to an active driver profile.", status=403)
    bookings = Enquiry.objects.filter(
        assigned_driver=driver,
        status=Enquiry.Status.COMPLETED,
    ).select_related("assigned_vehicle").order_by("-completed_at", "-date", "-time")
    return render(request, "website/dashboard/driver.html", {
        "driver": driver,
        "page_view": "completed",
        "page_title": "Completed jobs",
        "bookings": bookings,
    })


@login_required(login_url="website:dashboard_login")
@require_POST
def driver_complete_booking(request, booking_id):
    if request.user.is_staff:
        return HttpResponse("Driver access required.", status=403)
    driver = Driver.objects.filter(user=request.user, active=True).first()
    if driver is None:
        return HttpResponse("Your account is not linked to an active driver profile.", status=403)

    with transaction.atomic():
        booking = get_object_or_404(
            Enquiry.objects.select_for_update(),
            pk=booking_id,
            assigned_driver=driver,
            assignment_status=Enquiry.AssignmentStatus.ASSIGNED,
        )
        if booking.status == Enquiry.Status.CANCELLED:
            messages.error(request, "Cancelled bookings cannot be marked complete.")
        elif booking.status == Enquiry.Status.COMPLETED:
            messages.info(request, "This booking is already marked complete.")
        else:
            booking.status = Enquiry.Status.COMPLETED
            booking.completed_at = timezone.now()
            booking.save(update_fields=("status", "completed_at"))
            messages.success(request, "Booking marked as completed.")
    return redirect("website:driver_upcoming_bookings")


@login_required(login_url="website:dashboard_login")
def driver_completed_pdf(request):
    if request.user.is_staff:
        return HttpResponse("Driver access required.", status=403)
    driver = Driver.objects.filter(user=request.user, active=True).first()
    if driver is None:
        return HttpResponse("Your account is not linked to an active driver profile.", status=403)

    bookings = Enquiry.objects.filter(
        assigned_driver=driver,
        status=Enquiry.Status.COMPLETED,
    ).select_related("assigned_vehicle").order_by("date", "time", "pk")
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        title=f"Completed bookings - {driver.name}",
        leftMargin=28,
        rightMargin=28,
        topMargin=30,
        bottomMargin=30,
        pageCompression=0,
    )
    styles = getSampleStyleSheet()
    story = [
        Paragraph(f"Completed journeys — {escape(driver.name)}", styles["Title"]),
        Spacer(1, 12),
    ]
    rows = [[
        "Date / time",
        "Customer",
        "Pick-up",
        "Drop-off",
        "Vehicle",
        "Completed",
    ]]
    for booking in bookings:
        vehicle = str(booking.assigned_vehicle) if booking.assigned_vehicle else booking.vehicle
        rows.append([
            Paragraph(escape(f"{booking.date} {booking.time}"), styles["BodyText"]),
            Paragraph(escape(booking.name), styles["BodyText"]),
            Paragraph(escape(booking.pickup), styles["BodyText"]),
            Paragraph(escape(booking.dropoff or "Hourly hire"), styles["BodyText"]),
            Paragraph(escape(vehicle), styles["BodyText"]),
            Paragraph(
                escape(timezone.localtime(booking.completed_at).strftime("%d/%m/%Y %H:%M"))
                if booking.completed_at else "—",
                styles["BodyText"],
            ),
        ])
    table = Table(rows, colWidths=(94, 92, 130, 130, 115, 98), repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17171b")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d6d6d6")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f5f5f7")]),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(table)
    document.build(story)
    buffer.seek(0)
    return FileResponse(
        buffer,
        as_attachment=True,
        filename="completed-journeys.pdf",
        content_type="application/pdf",
    )


@login_required(login_url="website:dashboard_login")
@require_POST
def admin_update_booking(request, booking_id):
    if not request.user.is_staff:
        return HttpResponse("Administrator access required.", status=403)
    offer_to_email = None
    customer_confirmation = None
    form_errors = None
    with transaction.atomic():
        booking = get_object_or_404(
            Enquiry.objects.select_for_update(), pk=booking_id
        )
        previous_status = booking.status
        previous_assignment_status = booking.assignment_status
        previous_driver_id = booking.assigned_driver_id
        previous_vehicle_id = booking.assigned_vehicle_id
        form = BookingAssignmentForm(request.POST, instance=booking)
        if form.is_valid():
            booking = form.save(commit=False)
            if booking.status == Enquiry.Status.COMPLETED and previous_status != Enquiry.Status.COMPLETED:
                booking.completed_at = timezone.now()
            elif booking.status != Enquiry.Status.COMPLETED:
                booking.completed_at = None
            assignment_changed = (
                previous_driver_id != booking.assigned_driver_id
                or previous_vehicle_id != booking.assigned_vehicle_id
            )
            if assignment_changed:
                if booking.assigned_driver and booking.assigned_vehicle:
                    booking.assignment_status = Enquiry.AssignmentStatus.WAITING_FOR_DRIVER
                else:
                    booking.assignment_status = Enquiry.AssignmentStatus.PENDING
            elif (
                booking.assignment_status == Enquiry.AssignmentStatus.ASSIGNED
                and previous_assignment_status != Enquiry.AssignmentStatus.ASSIGNED
                and booking.assigned_driver_id
                and not booking.driver_offers.filter(
                    driver_id=booking.assigned_driver_id,
                    vehicle_id=booking.assigned_vehicle_id,
                    status=DriverBookingOffer.Status.ACCEPTED,
                ).exists()
            ):
                form.add_error(
                    "assignment_status",
                    "A driver must accept the booking before it can be marked assigned.",
                )

            if form.is_valid():
                booking.save()
                if assignment_changed:
                    if booking.assigned_driver and booking.assigned_vehicle:
                        offer_to_email = queue_booking_for_driver(
                            booking, booking.assigned_driver, booking.assigned_vehicle
                        )
                    else:
                        DriverBookingOffer.objects.filter(
                            enquiry=booking,
                            status__in=(
                                DriverBookingOffer.Status.OFFERED,
                                DriverBookingOffer.Status.ACCEPTED,
                            ),
                        ).update(
                            status=DriverBookingOffer.Status.CLOSED,
                            responded_at=timezone.now(),
                        )
                messages.success(request, f"Booking #{booking.pk} updated.")
                if (
                    not assignment_changed
                    and booking.status == Enquiry.Status.CONFIRMED
                    and previous_status != Enquiry.Status.CONFIRMED
                    and booking.assignment_status == Enquiry.AssignmentStatus.ASSIGNED
                ):
                    customer_confirmation = booking
            else:
                form_errors = form.errors.as_text()
        else:
            form_errors = form.errors.as_text()

    if form_errors:
        messages.error(request, f"Booking #{booking.pk} could not be updated: {form_errors}")
    if offer_to_email:
        try:
            sent = send_driver_offer_email(request, offer_to_email)
        except (OSError, SMTPException):
            log.exception(
                "Driver notification failed for booking %s and driver %s",
                booking.pk,
                offer_to_email.driver_id,
            )
            messages.error(
                request,
                f"Booking #{booking.pk} was saved, but the driver email could not be sent.",
            )
        else:
            if sent:
                messages.success(
                    request,
                    f"Confirmation request sent to {offer_to_email.driver.name}.",
                )
            else:
                messages.error(
                    request,
                    f"Booking #{booking.pk} was saved, but the driver has no email address.",
                )
    if customer_confirmation:
        try:
            sent = send_booking_confirmation_email(request, customer_confirmation)
        except (OSError, SMTPException):
            log.exception("Confirmation email failed for booking %s", booking.pk)
            messages.error(
                request,
                f"Booking #{booking.pk} was saved, but the customer confirmation email could not be sent.",
            )
        else:
            if sent:
                messages.success(request, f"Confirmation email sent to {booking.email}.")
            else:
                messages.error(
                    request,
                    f"Booking #{booking.pk} was saved, but the customer confirmation email was not sent.",
                )
    if request.POST.get("return_to") == "detail":
        return redirect("website:admin_booking_detail", booking_id=booking_id)
    return redirect("website:admin_bookings")


def send_booking_confirmation_email(request, booking):
    driver = booking.assigned_driver
    vehicle = booking.assigned_vehicle
    driver_photo_url = (
        request.build_absolute_uri(driver.photo.url) if driver.photo else ""
    )
    vehicle_name = f"{vehicle.make} {vehicle.model}".strip()
    if vehicle.registration:
        vehicle_name += f" ({vehicle.registration})"
    body = (
        f"Dear {booking.name},\n\n"
        "Your booking is confirmed. Your chauffeur and vehicle details are below.\n\n"
        f"Date: {booking.date}\n"
        f"Pick-up time: {booking.time}\n"
        f"Pick-up: {booking.pickup}\n"
        f"Drop-off: {booking.dropoff or 'Hourly hire'}\n"
        f"Chauffeur: {driver.name}\n"
        f"Vehicle: {vehicle_name}\n\n"
        f"For assistance, call {settings.COMPANY_PHONE}.\n\n"
        "UK Elegant Chauffeurs"
    )
    html_body = render_to_string(
        "website/emails/booking_confirmation.html",
        {
            "booking": booking,
            "driver": driver,
            "driver_photo_url": driver_photo_url,
            "vehicle_name": vehicle_name,
            "company_phone": settings.COMPANY_PHONE,
        },
    )
    email = EmailMultiAlternatives(
        "Your booking is confirmed – UK Elegant Chauffeurs",
        body,
        settings.DEFAULT_FROM_EMAIL,
        [booking.email],
    )
    email.attach_alternative(html_body, "text/html")
    return email.send(fail_silently=False)


@require_POST
def enquiry(request):
    try:
        data = json.loads(request.body or b"{}")
        if not isinstance(data, dict):
            raise ValueError
    except ValueError:
        return JsonResponse({"ok": False, "error": "invalid"}, status=400)

    if data.get("website"):  # Honeypot – Bots füllen das versteckte Feld aus
        return JsonResponse({"ok": True})

    data = {str(k)[:60]: str(v)[:2000] for k, v in data.items()}
    for key in list(data):
        normalized_key = " ".join(key.casefold().replace("_", " ").split())
        if normalized_key in {
            "estimated price",
            "amount",
            "final price",
            "final amount",
        }:
            data.pop(key)
    values = {field: data.get(key, "").strip() for key, field in FIELD_MAP.items()}
    model_max = {f.name: f.max_length for f in Enquiry._meta.fields if getattr(f, "max_length", None)}
    values = {k: (v[: model_max[k]] if k in model_max else v) for k, v in values.items()}

    missing = [k for k in ("name", "phone", "email", "pickup") if not values[k]]
    if missing or "@" not in values["email"]:
        return JsonResponse({"ok": False, "error": "missing", "fields": missing}, status=400)
    if data.get("Terms accepted") != "yes":
        return JsonResponse({"ok": False, "error": "terms_required"}, status=400)
    active_vehicles = list(Vehicle.objects.filter(active=True))
    selected_vehicle = None
    if values["vehicle"]:
        selected_vehicle = next(
            (vehicle for vehicle in active_vehicles if vehicle.booking_name == values["vehicle"]),
            None,
        )
        if selected_vehicle is None:
            selected_vehicle = next(
                (vehicle for vehicle in active_vehicles if vehicle.pricing_key == values["vehicle"]),
                None,
            )
    if values["vehicle"] and selected_vehicle is None:
        return JsonResponse({"ok": False, "error": "invalid_vehicle"}, status=400)

    try:
        server_estimate = calculate_booking_estimate(
            trip=values["trip"],
            pickup=values["pickup"],
            dropoff=values["dropoff"],
            service_time=values["time"],
            hours=values["hours"],
            vehicle=selected_vehicle,
        )
    except RouteEstimateUnavailable:
        log.warning("Route estimate unavailable for a new booking enquiry.")
        server_estimate = None
    values["estimated_price"] = server_estimate or "Price on request"
    data["Estimated price"] = values["estimated_price"]

    e = Enquiry.objects.create(data=data, **values)
    create_initial_driver_offers(request, e)

    lines = "\n".join(f"{k}: {v}" for k, v in data.items() if v and k != "website")
    try:
        if settings.BOOKING_NOTIFY_EMAIL:
            send_mail(f"New booking enquiry #{e.pk} – {e.name}", lines,
                      settings.DEFAULT_FROM_EMAIL, [settings.BOOKING_NOTIFY_EMAIL])
        send_mail(
            "Your booking enquiry – UK Elegant Chauffeurs",
            f"Dear {e.name},\n\nThank you for your enquiry. We will reply by email or phone with your quote.\n"
            f"If it is urgent, call us on {settings.COMPANY_PHONE}.\n\nYour details:\n{lines}\n\n"
            "UK Elegant Chauffeurs",
            settings.DEFAULT_FROM_EMAIL, [e.email],
        )
    except Exception:  # Anfrage ist gespeichert, auch wenn der Mailversand scheitert
        log.exception("Booking enquiry %s saved, but email failed", e.pk)

    return JsonResponse({
        "ok": True,
        "id": e.pk,
        "estimated_price": e.estimated_price,
    })
