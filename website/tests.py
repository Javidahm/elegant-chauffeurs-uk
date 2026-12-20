import json
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from .models import Driver, DriverBookingOffer, Enquiry, Invoice, Vehicle
from .forms import InvoiceForm
from .pricing import RouteEstimateUnavailable, calculate_booking_estimate
from .storage import PrivateDocumentStorage
from .urls import PAGES

VALID = {
    "Trip": "One way", "Pickup": "Heathrow Airport (LHR)", "Dropoff": "Mayfair",
    "Address details": "Flight BA123", "Date": "2030-01-10", "Time": "10:00",
    "Vehicle": "Mercedes-Benz S Class", "Passengers": "2", "Name": "Test", "Phone": "+44 7000 000000",
    "Email": "test@example.com", "Estimated price": "£150", "Terms accepted": "yes",
}


class PageTests(TestCase):
    def test_all_pages_render(self):
        for url, tpl in PAGES:
            with self.subTest(url=url):
                r = self.client.get("/" + url)
                self.assertEqual(r.status_code, 200)
                self.assertContains(r, "uec-header")
                self.assertNotContains(r, "/wp-content/")
                self.assertNotContains(r, "/wp-json/")

    def test_contact_has_enquiry_endpoint(self):
        r = self.client.get(reverse("website:contact"))
        self.assertContains(r, reverse("website:enquiry"))
        self.assertContains(r, "X-CSRFToken")
        self.assertContains(r, 'name="Terms accepted"')
        self.assertContains(r, reverse("website:terms-and-conditions"))
        self.assertContains(r, reverse("website:privacy-policy"))
        self.assertEqual(len(r.context["booking_vehicles"]), 9)

    def test_booking_catalog_only_lists_active_vehicles(self):
        Vehicle.objects.create(make="Test", model="Inactive", registration="HIDDEN", active=False)
        response = self.client.get(reverse("website:contact"))
        self.assertContains(response, "Mercedes-Benz S Class")
        self.assertNotContains(response, "Test Inactive")

    def test_only_catalog_models_with_known_rates_get_a_price_key(self):
        self.assertEqual(
            Vehicle.objects.get(make="Bentley", model="Continental GT").pricing_key,
            "Bentley",
        )
        unknown = Vehicle.objects.create(make="Bentley", model="New Model", registration="QUOTE 1")
        self.assertEqual(unknown.pricing_key, "")

    def test_booking_catalog_shows_one_choice_for_duplicate_vehicle_types(self):
        Vehicle.objects.create(
            make="Mercedes-Benz",
            model="S Class",
            registration="SECOND S",
        )
        response = self.client.get(reverse("website:contact"))
        self.assertEqual(
            sum(vehicle.booking_name == "Mercedes-Benz S Class"
                for vehicle in response.context["booking_vehicles"]),
            1,
        )

    def test_footer_links_to_legal_pages(self):
        response = self.client.get(reverse("website:terms-and-conditions"))
        self.assertContains(response, 'href="/terms-and-conditions/"')
        self.assertContains(response, 'href="/privacy-policy/"')


class BookingPricingTests(TestCase):
    def setUp(self):
        self.vehicle = Vehicle.objects.create(
            make="Mercedes-Benz",
            model="E Class",
            registration="PRICE 123",
        )

    def test_hourly_price_is_calculated_from_server_rate_card(self):
        estimate = calculate_booking_estimate(
            trip="By the hour",
            pickup="London",
            dropoff="",
            service_time="10:00",
            hours="3 hours",
            vehicle=self.vehicle,
        )
        self.assertEqual(estimate, "£180 (3 hours, includes 30 miles; extra miles £2.50 per mile.)")

    @patch("website.pricing.get_route_distance_miles", return_value=20)
    def test_transfer_price_uses_server_route_distance_and_airport_fee(self, _route):
        vehicle = Vehicle.objects.create(
            make="Mercedes-Benz",
            model="S Class",
            registration="PRICE 456",
        )
        estimate = calculate_booking_estimate(
            trip="One way",
            pickup="Heathrow Airport (LHR)",
            dropoff="Mayfair",
            service_time="10:00",
            hours="",
            vehicle=vehicle,
        )
        self.assertEqual(
            estimate,
            "£160 (about 20 road miles; airport fee included; estimate subject to confirmation.)",
        )


class EnquiryTests(TestCase):
    def post(self, data, client=None):
        with patch(
            "website.views.calculate_booking_estimate",
            return_value="£180 (server estimate)",
        ):
            return (client or self.client).post(
                reverse("website:enquiry"),
                json.dumps(data),
                content_type="application/json",
            )

    def test_valid_enquiry_is_saved_and_mailed(self):
        payload = {
            **VALID,
            "Amount": "£1",
            "final_price": "0.01",
        }
        r = self.post(payload)
        self.assertEqual(r.json()["ok"], True)
        e = Enquiry.objects.get()
        self.assertEqual(e.vehicle, "Mercedes-Benz S Class")
        self.assertEqual(e.address_details, "Flight BA123")
        self.assertEqual(e.status, Enquiry.Status.NEW)
        self.assertEqual(e.estimated_price, "£180 (server estimate)")
        self.assertEqual(r.json()["estimated_price"], e.estimated_price)
        self.assertEqual(e.data["Estimated price"], e.estimated_price)
        self.assertNotIn("Amount", e.data)
        self.assertNotIn("final_price", e.data)
        self.assertEqual(e.data["Terms accepted"], "yes")
        self.assertEqual(mail.outbox[-1].to, ["test@example.com"])

    def test_booking_is_saved_as_quote_required_when_route_service_is_unavailable(self):
        with patch(
            "website.views.calculate_booking_estimate",
            side_effect=RouteEstimateUnavailable,
        ):
            response = self.client.post(
                reverse("website:enquiry"),
                json.dumps(VALID),
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["estimated_price"], "Price on request")
        self.assertEqual(Enquiry.objects.get().estimated_price, "Price on request")

    def test_matching_drivers_receive_offers_and_first_acceptance_wins(self):
        user_model = get_user_model()
        drivers = []
        for username, name, registration, email in (
            ("first", "First Driver", "FIRST S", "first@example.com"),
            ("second", "Second Driver", "SECOND S", "second@example.com"),
        ):
            user = user_model.objects.create_user(username=username, password="DriverPassword!234")
            driver = Driver.objects.create(
                user=user,
                name=name,
                phone="+447000000001",
                email=email,
            )
            vehicle = Vehicle.objects.create(
                make="Mercedes-Benz",
                model="S Class",
                registration=registration,
                assigned_driver=driver,
            )
            driver.assigned_vehicle = vehicle
            driver.save(update_fields=("assigned_vehicle",))
            drivers.append((user, driver, vehicle))

        response = self.post(VALID)
        self.assertTrue(response.json()["ok"])
        booking = Enquiry.objects.get()
        offers = list(booking.driver_offers.order_by("driver_id"))
        self.assertEqual(len(offers), 2)
        self.assertEqual(
            booking.assignment_status,
            Enquiry.AssignmentStatus.WAITING_FOR_DRIVER,
        )
        self.assertEqual(
            {message.to[0] for message in mail.outbox if message.to[0].endswith("@example.com")},
            {"first@example.com", "second@example.com", "test@example.com"},
        )

        first_client = Client()
        first_client.force_login(drivers[0][0])
        inbox = first_client.get(reverse("website:driver_booking_offers"))
        self.assertContains(inbox, "Accept booking")
        self.assertContains(inbox, "Mercedes-Benz S Class")
        accepted = first_client.post(
            reverse("website:driver_respond_to_offer", args=[offers[0].pk, "accept"])
        )
        self.assertRedirects(accepted, reverse("website:driver_booking_offers"))
        booking.refresh_from_db()
        offers[0].refresh_from_db()
        offers[1].refresh_from_db()
        self.assertEqual(booking.assigned_driver, drivers[0][1])
        self.assertEqual(booking.assigned_vehicle, drivers[0][2])
        self.assertEqual(booking.assignment_status, Enquiry.AssignmentStatus.ASSIGNED)
        self.assertEqual(offers[0].status, DriverBookingOffer.Status.ACCEPTED)
        self.assertEqual(offers[1].status, DriverBookingOffer.Status.CLOSED)

        second_client = Client()
        second_client.force_login(drivers[1][0])
        second_client.post(
            reverse("website:driver_respond_to_offer", args=[offers[1].pk, "accept"])
        )
        booking.refresh_from_db()
        self.assertEqual(booking.assigned_driver, drivers[0][1])

    def test_enquiry_without_terms_acceptance_is_rejected(self):
        data = {key: value for key, value in VALID.items() if key != "Terms accepted"}
        r = self.post(data)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"], "terms_required")
        self.assertFalse(Enquiry.objects.exists())

    def test_inactive_or_unknown_vehicle_is_rejected(self):
        vehicle = Vehicle.objects.get(make="Mercedes-Benz", model="S Class")
        vehicle.active = False
        vehicle.save(update_fields=("active",))
        response = self.post(VALID)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "invalid_vehicle")
        self.assertFalse(Enquiry.objects.exists())

    def test_missing_fields_rejected(self):
        r = self.post({"Name": "x"})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Enquiry.objects.exists())

    def test_honeypot_not_saved(self):
        r = self.post(dict(VALID, website="spam"))
        self.assertEqual(r.json()["ok"], True)
        self.assertFalse(Enquiry.objects.exists())

    def test_csrf_required(self):
        r = self.post(VALID, client=Client(enforce_csrf_checks=True))
        self.assertEqual(r.status_code, 403)

    def test_get_not_allowed(self):
        self.assertEqual(self.client.get(reverse("website:enquiry")).status_code, 405)


class DashboardTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.admin = user_model.objects.create_user(
            username="admin", password="AdminPassword!234", is_staff=True
        )
        self.driver_user = user_model.objects.create_user(
            username="driver", password="DriverPassword!234"
        )
        self.other_driver_user = user_model.objects.create_user(
            username="other", password="OtherPassword!234"
        )
        self.driver = Driver.objects.create(
            user=self.driver_user,
            name="Test Driver",
            phone="+447000000001",
            email="driver@example.com",
        )
        self.other_driver = Driver.objects.create(
            user=self.other_driver_user,
            name="Other Driver",
            phone="+447000000002",
            email="other@example.com",
        )
        self.vehicle = Vehicle.objects.create(
            make="Mercedes-Benz",
            model="E Class",
            registration="TEST 123",
            assigned_driver=self.driver,
        )
        self.driver.assigned_vehicle = self.vehicle
        self.driver.save(update_fields=("assigned_vehicle",))
        self.own_booking = Enquiry.objects.create(
            name="Own Customer",
            phone="+447000000003",
            email="own@example.com",
            trip="One way",
            pickup="Own pickup",
            dropoff="Own destination",
            address_details="Flight BA123",
            date="2030-01-10",
            time="10:00",
            vehicle="Mercedes-Benz S Class",
            passengers="2",
            luggage="1-2 suitcases",
            notes="Please call on arrival.",
            estimated_price="£150",
            data={
                "Trip": "One way",
                "Pickup": "Own pickup",
                "Dropoff": "Own destination",
                "Address details": "Flight BA123",
                "Vehicle": "Mercedes-Benz S Class",
                "Passengers": "2",
                "Luggage": "1-2 suitcases",
                "Service": "Airport transfer",
                "Notes": "Please call on arrival.",
                "Terms accepted": "yes",
            },
            assigned_driver=self.driver,
            assigned_vehicle=self.vehicle,
            status=Enquiry.Status.CONFIRMED,
            assignment_status=Enquiry.AssignmentStatus.ASSIGNED,
        )
        self.other_booking = Enquiry.objects.create(
            name="Other Customer",
            phone="+447000000004",
            email="other@example.com",
            pickup="Private pickup",
            dropoff="Private destination",
            date="2030-01-11",
            time="11:00",
            assigned_driver=self.other_driver,
            status=Enquiry.Status.COMPLETED,
            completed_at=timezone.now(),
        )

    def test_driver_can_sign_in_from_dashboard_login(self):
        response = self.client.post(
            reverse("website:dashboard_login"),
            {"username": "driver", "password": "DriverPassword!234"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("website:dashboard"))
        self.assertEqual(
            self.client.get(reverse("website:dashboard")).url,
            reverse("website:driver_dashboard"),
        )

    def test_driver_can_change_password(self):
        self.client.login(username="driver", password="DriverPassword!234")
        response = self.client.post(
            reverse("website:dashboard_password_change"),
            {
                "old_password": "DriverPassword!234",
                "new_password1": "ChangedDriverPassword!567",
                "new_password2": "ChangedDriverPassword!567",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("website:dashboard"))
        self.assertTrue(
            get_user_model().objects.get(pk=self.driver_user.pk).check_password(
                "ChangedDriverPassword!567"
            )
        )

    def test_driver_login_only_sees_own_jobs_and_can_complete_them(self):
        self.assertTrue(self.client.login(username="driver", password="DriverPassword!234"))
        response = self.client.get(reverse("website:driver_upcoming_bookings"))
        self.assertContains(response, "Own Customer")
        self.assertContains(response, reverse("website:driver_completed_bookings"))
        self.assertNotContains(response, "Other Customer")
        self.assertNotContains(response, "Private pickup")

        response = self.client.post(
            reverse("website:driver_complete_booking", args=[self.own_booking.pk])
        )
        self.assertRedirects(response, reverse("website:driver_upcoming_bookings"))
        self.own_booking.refresh_from_db()
        self.assertEqual(self.own_booking.status, Enquiry.Status.COMPLETED)
        self.assertIsNotNone(self.own_booking.completed_at)

    def test_driver_cannot_complete_another_drivers_booking(self):
        self.client.login(username="driver", password="DriverPassword!234")
        response = self.client.post(
            reverse("website:driver_complete_booking", args=[self.other_booking.pk])
        )
        self.assertEqual(response.status_code, 404)
        self.other_booking.refresh_from_db()
        self.assertEqual(self.other_booking.status, Enquiry.Status.COMPLETED)

    def test_driver_pdf_contains_only_their_completed_bookings(self):
        self.own_booking.status = Enquiry.Status.COMPLETED
        self.own_booking.completed_at = timezone.now()
        self.own_booking.save(update_fields=("status", "completed_at"))
        self.client.login(username="driver", password="DriverPassword!234")
        response = self.client.get(reverse("website:driver_completed_pdf"))
        self.assertEqual(response["Content-Type"], "application/pdf")
        pdf = b"".join(response.streaming_content)
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertIn(b"Own Customer", pdf)
        self.assertNotIn(b"Other Customer", pdf)

    def test_admin_can_create_driver_and_vehicle_and_assign_booking(self):
        self.client.login(username="admin", password="AdminPassword!234")
        overview = self.client.get(reverse("website:admin_dashboard"))
        self.assertContains(overview, "All bookings")
        self.assertContains(overview, reverse("website:admin_drivers"))
        page = self.client.get(reverse("website:admin_bookings"))
        self.assertContains(page, "Own Customer")
        self.assertContains(page, "Other Customer")
        self.assertContains(page, "Mercedes-Benz S Class")
        self.assertContains(page, "Test Driver")
        self.assertContains(page, "Driver confirmation")
        self.assertContains(page, "Assigned")
        self.assertContains(page, reverse("website:admin_booking_detail", args=[self.own_booking.pk]))
        self.assertContains(page, "Open booking / change driver or vehicle")
        self.assertNotContains(page, 'name="assigned_driver"')
        driver_page = self.client.get(reverse("website:admin_drivers"))
        self.assertContains(driver_page, "Add driver")
        self.assertNotContains(driver_page, 'name="username"')
        add_driver_page = self.client.get(reverse("website:admin_driver_add"))
        self.assertContains(add_driver_page, 'name="username"')
        vehicle_page = self.client.get(reverse("website:admin_vehicles"))
        self.assertContains(vehicle_page, "Add vehicle")
        self.assertNotContains(vehicle_page, 'name="make"')
        add_vehicle_page = self.client.get(reverse("website:admin_vehicle_add"))
        self.assertContains(add_vehicle_page, 'name="make"')

        response = self.client.post(
            reverse("website:admin_driver_add"),
            {
                "username": "newdriver",
                "first_name": "New",
                "last_name": "Driver",
                "email": "newdriver@example.com",
                "phone": "+447000000005",
                "assigned_vehicle": Vehicle.objects.get(
                    make="Mercedes-Benz", model="S Class"
                ).pk,
                "password1": "StrongPassword!789",
                "password2": "StrongPassword!789",
            },
        )
        self.assertRedirects(response, reverse("website:admin_drivers"))
        new_driver = Driver.objects.get(user__username="newdriver")
        self.assertEqual(new_driver.name, "New Driver")
        self.assertEqual(new_driver.assigned_vehicle.model, "S Class")
        usual_vehicle = new_driver.assigned_vehicle
        driver_detail = self.client.get(
            reverse("website:admin_driver_detail", args=[new_driver.pk])
        )
        self.assertContains(driver_detail, "New Driver")
        self.assertContains(driver_detail, "newdriver@example.com")

        response = self.client.post(
            reverse("website:admin_vehicle_add"),
            {
                "make": "Mercedes-Benz",
                "model": "S Class",
                "assigned_driver": new_driver.pk,
                "registration": "NEW 456",
                "year": "2025",
                "colour": "Black",
                "passenger_capacity": "3",
                "luggage_capacity": "2 suitcases",
                "description": "Executive saloon",
                "features": "Wi-Fi",
            },
        )
        self.assertRedirects(response, reverse("website:admin_vehicles"))
        new_vehicle = Vehicle.objects.get(registration="NEW 456")
        self.assertEqual(new_vehicle.assigned_driver, new_driver)
        detail_page = self.client.get(
            reverse("website:admin_vehicle_detail", args=[new_vehicle.pk])
        )
        self.assertContains(detail_page, "Executive saloon")
        self.assertContains(detail_page, "Wi-Fi")
        self.assertContains(detail_page, "Registration")
        self.assertContains(detail_page, "New Driver")

        response = self.client.post(
            reverse("website:admin_assign_vehicle_driver", args=[new_vehicle.pk]),
            {"assigned_driver": self.other_driver.pk},
        )
        self.assertRedirects(
            response,
            reverse("website:admin_vehicle_detail", args=[new_vehicle.pk]),
        )
        new_vehicle.refresh_from_db()
        new_driver.refresh_from_db()
        self.other_driver.refresh_from_db()
        self.assertEqual(new_vehicle.assigned_driver, self.other_driver)
        self.assertEqual(new_driver.assigned_vehicle, usual_vehicle)
        self.assertEqual(self.other_driver.assigned_vehicle, new_vehicle)

        response = self.client.post(
            reverse("website:admin_update_booking", args=[self.own_booking.pk]),
            {
                "status": Enquiry.Status.CONFIRMED,
                "assignment_status": Enquiry.AssignmentStatus.WAITING_FOR_DRIVER,
                "assigned_driver": new_driver.pk,
                "assigned_vehicle": usual_vehicle.pk,
                "final_price": "120.00",
            },
        )
        self.assertRedirects(response, reverse("website:admin_bookings"))
        self.own_booking.refresh_from_db()
        self.assertEqual(self.own_booking.assigned_driver, new_driver)
        self.assertEqual(self.own_booking.assigned_vehicle, usual_vehicle)
        self.assertEqual(
            self.own_booking.assignment_status,
            Enquiry.AssignmentStatus.WAITING_FOR_DRIVER,
        )
        self.assertEqual(str(self.own_booking.final_price), "120.00")

    def test_booking_detail_shows_selected_vehicle_customer_message_and_submitted_fields(self):
        self.client.login(username="admin", password="AdminPassword!234")
        response = self.client.get(
            reverse("website:admin_booking_detail", args=[self.own_booking.pk])
        )
        self.assertContains(response, "Vehicle chosen by customer")
        self.assertContains(response, "Mercedes-Benz S Class")
        self.assertContains(response, "Please call on arrival.")
        self.assertContains(response, "Flight BA123")
        self.assertContains(response, "Airport transfer")
        self.assertContains(response, "Terms accepted")
        self.assertContains(response, "Update booking or change driver")
        self.assertContains(response, "Assigned vehicle")
        self.assertContains(response, 'name="assigned_driver"')
        self.assertContains(response, 'name="assigned_vehicle"')

    def test_invoice_form_prefills_transfer_and_hourly_booking_details(self):
        self.own_booking.estimated_price = (
            "£150 (About 22 road miles; extra miles £2.50 per mile.)"
        )
        transfer_form = InvoiceForm(enquiry=self.own_booking)
        self.assertEqual(
            transfer_form.initial["service_category"],
            Invoice.ServiceCategory.TRANSFER,
        )
        self.assertEqual(transfer_form.initial["customer_address"], "Flight BA123")
        self.assertEqual(transfer_form.initial["pickup"], "Own pickup")
        self.assertEqual(transfer_form.initial["dropoff"], "Own destination")
        self.assertEqual(transfer_form.initial["service_date"], "2030-01-10")
        self.assertEqual(transfer_form.initial["service_time"], "10:00")
        self.assertEqual(transfer_form.initial["vehicle"], "Mercedes-Benz S Class")
        self.assertEqual(transfer_form.initial["passengers"], "2")
        self.assertEqual(transfer_form.initial["luggage"], "1-2 suitcases")
        self.assertEqual(
            transfer_form.initial["customer_notes"],
            "Please call on arrival.",
        )
        self.assertEqual(transfer_form.initial["amount"], Decimal("150"))

        self.own_booking.trip = "Hourly hire"
        self.own_booking.hours = "3"
        self.own_booking.return_date = "2030-01-11"
        self.own_booking.return_time = "13:00"
        hourly_form = InvoiceForm(enquiry=self.own_booking)
        self.assertEqual(
            hourly_form.initial["service_category"],
            Invoice.ServiceCategory.HOURLY,
        )
        self.assertEqual(hourly_form.initial["hours"], "3")
        self.assertEqual(hourly_form.initial["return_date"], "2030-01-11")
        self.assertEqual(hourly_form.initial["return_time"], "13:00")
        self.assertIn("3 hours", hourly_form.initial["description"])

        self.own_booking.estimated_price = "Price on request"
        request_form = InvoiceForm(enquiry=self.own_booking)
        self.assertNotIn("amount", request_form.initial)

    def test_admin_can_edit_and_download_private_driver_and_vehicle_documents(self):
        with TemporaryDirectory() as private_root:
            private_storage = PrivateDocumentStorage(location=private_root)
            driver_field = Driver._meta.get_field("driving_license_front")
            vehicle_field = Vehicle._meta.get_field("logbook")
            insurance_field = Vehicle._meta.get_field("insurance_document")
            with (
                patch.object(driver_field, "storage", private_storage),
                patch.object(vehicle_field, "storage", private_storage),
                patch.object(insurance_field, "storage", private_storage),
            ):
                self.client.login(username="admin", password="AdminPassword!234")
                driver_upload = SimpleUploadedFile(
                    "licence.pdf",
                    b"private licence content",
                    content_type="application/pdf",
                )
                response = self.client.post(
                    reverse("website:admin_driver_detail", args=[self.driver.pk]),
                    {
                        "name": self.driver.name,
                        "phone": self.driver.phone,
                        "email": self.driver.email,
                        "notes": self.driver.notes,
                        "hire_type": Driver.HireType.PRIVATE_HIRE,
                        "bank_sort_code": "12-34-56",
                        "bank_account_number": "12345678",
                        "dvla_code": "DVLA1234",
                        "driving_license_front": driver_upload,
                    },
                )
                self.assertRedirects(
                    response,
                    reverse("website:admin_driver_detail", args=[self.driver.pk]),
                )
                self.driver.refresh_from_db()
                self.assertEqual(self.driver.bank_sort_code, "12-34-56")
                self.assertEqual(self.driver.dvla_code, "DVLA1234")
                with self.assertRaises(ValueError):
                    _ = self.driver.driving_license_front.url
                self.assertContains(
                    self.client.get(
                        reverse("website:admin_driver_detail", args=[self.driver.pk])
                    ),
                    "Download document",
                )

                download_url = reverse(
                    "website:admin_private_document",
                    args=["driver-license-front", self.driver.pk],
                )
                download = self.client.get(download_url)
                self.assertEqual(download.status_code, 200)
                self.assertTrue(download["Content-Disposition"].startswith("attachment;"))
                self.assertEqual(
                    b"".join(download.streaming_content),
                    b"private licence content",
                )

                self.client.force_login(self.driver_user)
                self.assertEqual(self.client.get(download_url).status_code, 403)

                self.client.force_login(self.admin)
                response = self.client.post(
                    reverse("website:admin_vehicle_detail", args=[self.vehicle.pk]),
                    {
                        "make": self.vehicle.make,
                        "model": self.vehicle.model,
                        "registration": self.vehicle.registration,
                        "year": "",
                        "colour": self.vehicle.colour,
                        "passenger_capacity": self.vehicle.passenger_capacity,
                        "luggage_capacity": self.vehicle.luggage_capacity,
                        "description": self.vehicle.description,
                        "features": self.vehicle.features,
                        "mot_due_date": "2027-06-01",
                        "insurance_frequency": "Q",
                        "logbook": SimpleUploadedFile(
                            "logbook.pdf",
                            b"private logbook content",
                            content_type="application/pdf",
                        ),
                        "insurance_document": SimpleUploadedFile(
                            "insurance.pdf",
                            b"private insurance content",
                            content_type="application/pdf",
                        ),
                    },
                )
                self.assertRedirects(
                    response,
                    reverse("website:admin_vehicle_detail", args=[self.vehicle.pk]),
                )
                self.vehicle.refresh_from_db()
                self.assertEqual(self.vehicle.mot_due_date.isoformat(), "2027-06-01")
                self.assertEqual(self.vehicle.insurance_frequency, "Q")
                self.assertContains(
                    self.client.get(
                        reverse("website:admin_vehicle_detail", args=[self.vehicle.pk])
                    ),
                    "Download document",
                )
                for document_type, expected in (
                    ("vehicle-logbook", b"private logbook content"),
                    ("vehicle-insurance", b"private insurance content"),
                ):
                    with self.subTest(document_type=document_type):
                        response = self.client.get(
                            reverse(
                                "website:admin_private_document",
                                args=[document_type, self.vehicle.pk],
                            )
                        )
                        self.assertEqual(response.status_code, 200)
                        self.assertEqual(b"".join(response.streaming_content), expected)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_admin_can_create_update_download_and_email_vat_invoice(self):
        self.own_booking.final_price = Decimal("100.00")
        self.own_booking.save(update_fields=("final_price",))
        self.client.login(username="admin", password="AdminPassword!234")
        create_url = reverse("website:admin_invoice_create", args=[self.own_booking.pk])
        response = self.client.get(create_url)
        self.assertContains(response, 'value="100.00"')
        self.assertContains(response, "Business legal name")

        issue_date = timezone.localdate()
        due_date = issue_date + timedelta(days=14)
        invoice_data = {
            "issue_date": issue_date.isoformat(),
            "due_date": due_date.isoformat(),
            "customer_name": "Own Customer",
            "customer_email": "own@example.com",
            "customer_address": "10 Downing Street\nLondon",
            "service_category": "transfer",
            "pickup": "Own pickup",
            "dropoff": "Own destination",
            "service_date": "2030-01-10",
            "service_time": "10:00",
            "vehicle": "Mercedes-Benz S Class",
            "passengers": "2",
            "luggage": "1-2 suitcases",
            "customer_notes": "Please call on arrival.",
            "business_name": "UK Elegant Chauffeurs Ltd",
            "business_address": "1 High Street\nLondon",
            "company_number": "12345678",
            "vat_number": "",
            "description": "Chauffeur service: Own pickup to Own destination",
            "amount": "100.00",
            "vat_rate": "20.00",
            "payment_details": "Please pay by bank transfer.",
        }
        response = self.client.post(create_url, invoice_data)
        invoice = Invoice.objects.get(enquiry=self.own_booking)
        self.assertRedirects(
            response,
            reverse("website:admin_invoice_detail", args=[invoice.pk]),
        )
        self.assertTrue(invoice.number.startswith(f"INV-{issue_date.year}-"))
        self.assertEqual(invoice.vat_amount, Decimal("20.00"))
        self.assertEqual(invoice.total_amount, Decimal("120.00"))

        response = self.client.post(reverse("website:admin_invoice_send", args=[invoice.pk]))
        self.assertRedirects(response, reverse("website:admin_invoice_detail", args=[invoice.pk]))
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.DRAFT)
        self.assertFalse(mail.outbox)

        invoice_data["vat_number"] = "GB123456789"
        response = self.client.post(
            reverse("website:admin_invoice_update", args=[invoice.pk]),
            invoice_data,
        )
        self.assertRedirects(response, reverse("website:admin_invoice_detail", args=[invoice.pk]))
        with override_settings(
            EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend"
        ):
            response = self.client.post(
                reverse("website:admin_invoice_send", args=[invoice.pk]),
                follow=True,
            )
        self.assertContains(response, "configure an SMTP email backend")
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.DRAFT)
        self.assertFalse(mail.outbox)

        pdf_response = self.client.get(reverse("website:admin_invoice_pdf", args=[invoice.pk]))
        self.assertEqual(pdf_response["Content-Type"], "application/pdf")
        self.assertTrue(b"".join(pdf_response.streaming_content).startswith(b"%PDF"))

        response = self.client.post(reverse("website:admin_invoice_send", args=[invoice.pk]))
        self.assertRedirects(response, reverse("website:admin_invoice_detail", args=[invoice.pk]))
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.SENT)
        self.assertIsNotNone(invoice.sent_at)
        email = mail.outbox[-1]
        self.assertEqual(email.to, ["own@example.com"])
        self.assertIn(invoice.number, email.subject)
        self.assertEqual(email.attachments[0].filename, f"{invoice.number}.pdf")
        self.assertEqual(email.attachments[0].mimetype, "application/pdf")

    def test_admin_can_reassign_accepted_booking_and_new_driver_must_confirm(self):
        first_vehicle = Vehicle.objects.create(
            make="Mercedes-Benz",
            model="S Class",
            registration="FIRST S",
            assigned_driver=self.driver,
        )
        second_vehicle = Vehicle.objects.create(
            make="Mercedes-Benz",
            model="S Class",
            registration="SECOND S",
            assigned_driver=self.other_driver,
        )
        self.client.login(username="admin", password="AdminPassword!234")
        with patch(
            "website.views.calculate_booking_estimate",
            return_value="£180 (server estimate)",
        ):
            response = self.client.post(
                reverse("website:enquiry"),
                json.dumps(VALID),
                content_type="application/json",
            )
        booking = Enquiry.objects.get(pk=response.json()["id"])
        first_offer = booking.driver_offers.get(driver=self.driver)
        second_offer = booking.driver_offers.get(driver=self.other_driver)

        first_client = Client()
        first_client.force_login(self.driver_user)
        first_client.post(
            reverse("website:driver_respond_to_offer", args=[first_offer.pk, "accept"])
        )
        booking.refresh_from_db()
        self.assertEqual(booking.assigned_driver, self.driver)

        response = self.client.post(
            reverse("website:admin_update_booking", args=[booking.pk]),
            {
                "status": booking.status,
                "assignment_status": Enquiry.AssignmentStatus.ASSIGNED,
                "assigned_driver": self.other_driver.pk,
                "assigned_vehicle": second_vehicle.pk,
                "final_price": "",
            },
        )
        self.assertRedirects(response, reverse("website:admin_bookings"))
        booking.refresh_from_db()
        first_offer.refresh_from_db()
        second_offer.refresh_from_db()
        self.assertEqual(booking.assigned_driver, self.other_driver)
        self.assertEqual(booking.assigned_vehicle, second_vehicle)
        self.assertEqual(
            booking.assignment_status,
            Enquiry.AssignmentStatus.WAITING_FOR_DRIVER,
        )
        self.assertEqual(first_offer.status, DriverBookingOffer.Status.CLOSED)
        self.assertEqual(second_offer.status, DriverBookingOffer.Status.OFFERED)

        second_client = Client()
        second_client.force_login(self.other_driver_user)
        second_client.post(
            reverse("website:driver_respond_to_offer", args=[second_offer.pk, "accept"])
        )
        booking.refresh_from_db()
        self.assertEqual(booking.assigned_driver, self.other_driver)
        self.assertEqual(booking.assignment_status, Enquiry.AssignmentStatus.ASSIGNED)

    def test_admin_can_upload_a_vehicle_photo(self):
        self.client.login(username="admin", password="AdminPassword!234")
        image_buffer = BytesIO()
        Image.new("RGB", (2, 2), color="black").save(image_buffer, format="PNG")
        upload = SimpleUploadedFile("fleet.png", image_buffer.getvalue(), content_type="image/png")

        with TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                response = self.client.post(
                    reverse("website:admin_vehicle_add"),
                    {
                        "make": "Test",
                        "model": "Photo",
                        "assigned_driver": self.driver.pk,
                        "registration": "PHOTO 1",
                        "year": "2025",
                        "colour": "Black",
                        "passenger_capacity": "3",
                        "luggage_capacity": "2 suitcases",
                        "description": "Test vehicle",
                        "features": "",
                        "image": upload,
                    },
                )
                self.assertRedirects(response, reverse("website:admin_vehicles"))
                vehicle = Vehicle.objects.get(registration="PHOTO 1")
                self.assertTrue(vehicle.image.storage.exists(vehicle.image.name))

    def test_admin_can_upload_a_driver_photo(self):
        self.client.login(username="admin", password="AdminPassword!234")
        image_buffer = BytesIO()
        Image.new("RGB", (2, 2), color="black").save(image_buffer, format="PNG")
        upload = SimpleUploadedFile("driver.png", image_buffer.getvalue(), content_type="image/png")

        with TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                response = self.client.post(
                    reverse("website:admin_driver_add"),
                    {
                        "username": "photodriver",
                        "first_name": "Photo",
                        "last_name": "Driver",
                        "email": "photo@example.com",
                        "phone": "+447000000006",
                        "notes": "Experienced chauffeur",
                        "password1": "StrongPassword!789",
                        "password2": "StrongPassword!789",
                        "photo": upload,
                    },
                )
                self.assertRedirects(response, reverse("website:admin_drivers"))
                driver = Driver.objects.get(user__username="photodriver")
                self.assertTrue(driver.photo.storage.exists(driver.photo.name))

    def test_confirmed_assignment_emails_driver_photo_and_vehicle_to_customer(self):
        self.client.login(username="admin", password="AdminPassword!234")
        image_buffer = BytesIO()
        Image.new("RGB", (2, 2), color="black").save(image_buffer, format="PNG")
        upload = SimpleUploadedFile("driver.png", image_buffer.getvalue(), content_type="image/png")

        with TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                self.driver.photo.save("driver.png", upload, save=True)
                response = self.client.post(
                    reverse("website:admin_update_booking", args=[self.other_booking.pk]),
                    {
                        "status": Enquiry.Status.CONFIRMED,
                        "assignment_status": Enquiry.AssignmentStatus.PENDING,
                        "assigned_driver": self.driver.pk,
                        "assigned_vehicle": self.vehicle.pk,
                        "final_price": "150.00",
                    },
                )
                self.assertRedirects(response, reverse("website:admin_bookings"))
                offer = self.other_booking.driver_offers.get(driver=self.driver)
                driver_client = Client()
                driver_client.force_login(self.driver_user)
                driver_client.post(
                    reverse(
                        "website:driver_respond_to_offer",
                        args=[offer.pk, "accept"],
                    )
                )
                confirmation = mail.outbox[-1]
                self.assertEqual(confirmation.to, ["other@example.com"])
                self.assertIn(self.driver.name, confirmation.body)
                self.assertIn(self.vehicle.registration, confirmation.body)
                self.assertIn(self.driver.photo.url, confirmation.alternatives[0][0])

    def test_booking_uses_the_drivers_usual_vehicle_when_no_vehicle_is_selected(self):
        self.driver.assigned_vehicle = self.vehicle
        self.driver.save(update_fields=("assigned_vehicle",))
        self.client.login(username="admin", password="AdminPassword!234")

        response = self.client.post(
            reverse("website:admin_update_booking", args=[self.other_booking.pk]),
            {
                "status": Enquiry.Status.CONFIRMED,
                "assignment_status": Enquiry.AssignmentStatus.PENDING,
                "assigned_driver": self.driver.pk,
                "assigned_vehicle": "",
                "final_price": "",
            },
        )
        self.assertRedirects(response, reverse("website:admin_bookings"))
        self.other_booking.refresh_from_db()
        self.assertEqual(self.other_booking.status, Enquiry.Status.CONFIRMED)
        self.assertEqual(self.other_booking.assigned_driver, self.driver)
        self.assertEqual(self.other_booking.assigned_vehicle, self.vehicle)
        self.assertEqual(
            self.other_booking.assignment_status,
            Enquiry.AssignmentStatus.WAITING_FOR_DRIVER,
        )
        offer = self.other_booking.driver_offers.get(driver=self.driver)
        driver_client = Client()
        driver_client.force_login(self.driver_user)
        driver_client.post(
            reverse("website:driver_respond_to_offer", args=[offer.pk, "accept"])
        )
        self.other_booking.refresh_from_db()
        self.assertEqual(
            self.other_booking.assignment_status,
            Enquiry.AssignmentStatus.ASSIGNED,
        )

    def test_assignment_status_can_be_changed_manually(self):
        self.client.login(username="admin", password="AdminPassword!234")
        response = self.client.post(
            reverse("website:admin_update_booking", args=[self.own_booking.pk]),
            {
                "status": Enquiry.Status.CONFIRMED,
                "assignment_status": Enquiry.AssignmentStatus.NEEDS_CHANGE,
                "assigned_driver": self.driver.pk,
                "assigned_vehicle": self.vehicle.pk,
                "final_price": "",
            },
        )
        self.assertRedirects(response, reverse("website:admin_bookings"))
        self.own_booking.refresh_from_db()
        self.assertEqual(
            self.own_booking.assignment_status,
            Enquiry.AssignmentStatus.NEEDS_CHANGE,
        )

    def test_admin_can_deactivate_driver_without_deleting_booking_history(self):
        self.client.login(username="admin", password="AdminPassword!234")
        response = self.client.post(
            reverse("website:admin_set_driver_active", args=[self.driver.pk]),
            {"active": "0"},
        )
        self.assertRedirects(response, reverse("website:admin_drivers"))
        self.driver.refresh_from_db()
        self.own_booking.refresh_from_db()
        self.assertFalse(self.driver.active)
        self.assertEqual(self.own_booking.assigned_driver, self.driver)

    def test_non_admin_cannot_open_admin_dashboard(self):
        self.client.login(username="driver", password="DriverPassword!234")
        self.assertEqual(self.client.get(reverse("website:admin_dashboard")).status_code, 403)

    def test_dashboard_requires_login(self):
        response = self.client.get(reverse("website:dashboard"))
        self.assertRedirects(
            response,
            f"{reverse('website:dashboard_login')}?next={reverse('website:dashboard')}",
        )
