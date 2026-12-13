import json

from django.core import mail
from django.test import Client, TestCase
from django.urls import reverse

from .models import Enquiry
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

    def test_footer_links_to_legal_pages(self):
        response = self.client.get(reverse("website:terms-and-conditions"))
        self.assertContains(response, 'href="/terms-and-conditions/"')
        self.assertContains(response, 'href="/privacy-policy/"')


class EnquiryTests(TestCase):
    def post(self, data, client=None):
        return (client or self.client).post(reverse("website:enquiry"), json.dumps(data), content_type="application/json")

    def test_valid_enquiry_is_saved_and_mailed(self):
        r = self.post(VALID)
        self.assertEqual(r.json()["ok"], True)
        e = Enquiry.objects.get()
        self.assertEqual(e.vehicle, "Mercedes-Benz S Class")
        self.assertEqual(e.address_details, "Flight BA123")
        self.assertEqual(e.status, Enquiry.Status.NEW)
        self.assertEqual(e.data["Terms accepted"], "yes")
        self.assertEqual(mail.outbox[-1].to, ["test@example.com"])

    def test_enquiry_without_terms_acceptance_is_rejected(self):
        data = {key: value for key, value in VALID.items() if key != "Terms accepted"}
        r = self.post(data)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"], "terms_required")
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
