import json
import logging

from django.conf import settings
from django.core.mail import send_mail
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from .models import Enquiry

log = logging.getLogger(__name__)

# Formularfeld (Name im HTML) -> Model-Feld
FIELD_MAP = {
    "Trip": "trip", "Pickup": "pickup", "Dropoff": "dropoff", "Address details": "address_details", "Date": "date", "Time": "time",
    "Return date": "return_date", "Return time": "return_time", "Hours": "hours",
    "Vehicle": "vehicle", "Passengers": "passengers", "Luggage": "luggage",
    "Name": "name", "Phone": "phone", "Email": "email", "Notes": "notes",
    "Estimated price": "estimated_price",
}


@ensure_csrf_cookie
def page(request, template):
    return render(request, f"website/pages/{template}.html")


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
    values = {field: data.get(key, "").strip() for key, field in FIELD_MAP.items()}
    model_max = {f.name: f.max_length for f in Enquiry._meta.fields if getattr(f, "max_length", None)}
    values = {k: (v[: model_max[k]] if k in model_max else v) for k, v in values.items()}

    missing = [k for k in ("name", "phone", "email", "pickup") if not values[k]]
    if missing or "@" not in values["email"]:
        return JsonResponse({"ok": False, "error": "missing", "fields": missing}, status=400)
    if data.get("Terms accepted") != "yes":
        return JsonResponse({"ok": False, "error": "terms_required"}, status=400)

    e = Enquiry.objects.create(data=data, **values)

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

    return JsonResponse({"ok": True, "id": e.pk})
