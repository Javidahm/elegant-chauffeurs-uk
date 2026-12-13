from django.urls import path

from . import views

app_name = "website"

# (URL, Template-Name) – gleiche Adressen wie die Original-Website
PAGES = [
    ("", "home"),
    ("services/", "services"),
    ("fleet/", "fleet"),
    ("fleet/s-class/", "s-class"),
    ("fleet/e-class/", "e-class"),
    ("fleet/v-class/", "v-class"),
    ("fleet/jet-class/", "jet-class"),
    ("hourly-chauffeur-hire/", "hourly-chauffeur-hire"),
    ("contact/", "contact"),
    ("airports/", "airports"),
    ("areas/", "areas"),
    ("events/", "events"),
    ("faqs/", "faqs"),
    ("about/", "about"),
    ("blog/", "blog"),
    ("terms-and-conditions/", "terms-and-conditions"),
    ("privacy-policy/", "privacy-policy"),
    ("2026/11/12/christmas-in-london-by-chauffeur/", "post-christmas-in-london-by-chauffeur"),
]

urlpatterns = [
    path(url, views.page, {"template": tpl}, name=tpl) for url, tpl in PAGES
] + [
    path("api/enquiry/", views.enquiry, name="enquiry"),
]
