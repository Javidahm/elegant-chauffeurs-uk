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
    path("dashboard/login/", views.dashboard_login, name="dashboard_login"),
    path("dashboard/logout/", views.dashboard_logout, name="dashboard_logout"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("dashboard/password/", views.dashboard_password_change, name="dashboard_password_change"),
    path("dashboard/admin/", views.admin_dashboard, name="admin_dashboard"),
    path("dashboard/admin/bookings/", views.admin_bookings, name="admin_bookings"),
    path("dashboard/admin/bookings/<int:booking_id>/details/", views.admin_booking_detail, name="admin_booking_detail"),
    path("dashboard/admin/bookings/<int:booking_id>/invoice/", views.admin_invoice_create, name="admin_invoice_create"),
    path("dashboard/admin/invoices/", views.admin_invoices, name="admin_invoices"),
    path("dashboard/admin/invoices/<int:invoice_id>/", views.admin_invoice_detail, name="admin_invoice_detail"),
    path("dashboard/admin/invoices/<int:invoice_id>/update/", views.admin_invoice_update, name="admin_invoice_update"),
    path("dashboard/admin/invoices/<int:invoice_id>/pdf/", views.admin_invoice_pdf, name="admin_invoice_pdf"),
    path("dashboard/admin/invoices/<int:invoice_id>/send/", views.admin_invoice_send, name="admin_invoice_send"),
    path("dashboard/admin/drivers/", views.admin_drivers, name="admin_drivers"),
    path("dashboard/admin/drivers/add/", views.admin_driver_add, name="admin_driver_add"),
    path("dashboard/admin/drivers/<int:driver_id>/", views.admin_driver_detail, name="admin_driver_detail"),
    path("dashboard/admin/documents/<slug:document_type>/<int:object_id>/", views.admin_private_document, name="admin_private_document"),
    path("dashboard/admin/drivers/<int:driver_id>/vehicle/", views.admin_assign_driver_vehicle, name="admin_assign_driver_vehicle"),
    path("dashboard/admin/vehicles/", views.admin_vehicles, name="admin_vehicles"),
    path("dashboard/admin/vehicles/add/", views.admin_vehicle_add, name="admin_vehicle_add"),
    path("dashboard/admin/vehicles/<int:vehicle_id>/", views.admin_vehicle_detail, name="admin_vehicle_detail"),
    path("dashboard/admin/vehicles/<int:vehicle_id>/driver/", views.admin_assign_vehicle_driver, name="admin_assign_vehicle_driver"),
    path("dashboard/admin/drivers/<int:driver_id>/active/", views.admin_set_driver_active, name="admin_set_driver_active"),
    path("dashboard/admin/vehicles/<int:vehicle_id>/active/", views.admin_set_vehicle_active, name="admin_set_vehicle_active"),
    path("dashboard/admin/bookings/<int:booking_id>/", views.admin_update_booking, name="admin_update_booking"),
    path("dashboard/driver/", views.driver_dashboard, name="driver_dashboard"),
    path("dashboard/driver/requests/", views.driver_booking_offers, name="driver_booking_offers"),
    path("dashboard/driver/requests/<int:offer_id>/<str:decision>/", views.driver_respond_to_offer, name="driver_respond_to_offer"),
    path("dashboard/driver/upcoming/", views.driver_upcoming_bookings, name="driver_upcoming_bookings"),
    path("dashboard/driver/completed/", views.driver_completed_bookings, name="driver_completed_bookings"),
    path("dashboard/driver/bookings/<int:booking_id>/complete/", views.driver_complete_booking, name="driver_complete_booking"),
    path("dashboard/driver/completed.pdf", views.driver_completed_pdf, name="driver_completed_pdf"),
    path("api/enquiry/", views.enquiry, name="enquiry"),
]
