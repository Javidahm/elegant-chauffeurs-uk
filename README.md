# UK Elegant Chauffeurs – Website (Django)

Nachbau der Website https://elegantchauffeursuk.fixand-build.co.uk/ (vorher WordPress) in Django.
Gleiche Seiten, gleiche Adressen, gleiches Design und gleiche Funktionen (Schnellbuchung,
3-Schritte-Buchungsformular mit Preisschätzung und Karte, Stundenpreis-Rechner, Gebietskarte).
Ein Zahlungssystem kommt später.

## Start

```bash
cd elegant_chauffeurs
source .venv/bin/activate            # oder: python3 -m venv .venv && pip install -r requirements.txt
cp .env.example .env                 # Werte eintragen
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Website: http://127.0.0.1:8000 · Dashboard: http://127.0.0.1:8000/dashboard/login/ · Django-Verwaltung: http://127.0.0.1:8000/admin

## Dashboard

Melde dich mit einem Django-Admin-Konto (`createsuperuser`) unter `/dashboard/login/` an.
Administratoren mit `is_staff` können Buchungen verwalten, Fahrten Fahrern und Fahrzeugen
zuweisen, Fahrer-Konten anlegen und Fahrzeuge hinzufügen. Fahrer erhalten einen eigenen
Benutzernamen und ein initiales Passwort und sehen ausschließlich ihnen zugewiesene
Buchungen und neue Buchungsanfragen. Bei mehreren passenden Fahrzeugen erhalten alle
zugehörigen aktiven Fahrer die Anfrage im Dashboard und per E-Mail; die erste Annahme weist
Fahrer und konkretes Fahrzeug zu und schließt die übrigen Anfragen. Fahrer können Anfragen
annehmen oder ablehnen. Administratoren können einen verhinderten Fahrer durch einen anderen
Fahrer ersetzen; der Ersatz muss die Buchung ebenfalls bestätigen. Fahrer können erledigte
Fahrten als abgeschlossen markieren und ihre abgeschlossenen Fahrten über „Export PDF“
herunterladen. Konten und Fahrzeuge werden deaktiviert statt
gelöscht, damit die Buchungshistorie erhalten bleibt.

Das Dashboard hat eine linke Navigation. Administrator-Seiten: `/dashboard/` (Übersicht),
`/dashboard/admin/bookings/`, `/dashboard/admin/drivers/` und `/dashboard/admin/vehicles/`.
In der Buchungsliste werden Kundenwunsch, zugewiesenes Fahrzeug, Fahrer, Fahrerbestätigung
und Buchungsstatus angezeigt. Das Öffnen eines Bookings zeigt alle vom Kunden übermittelten
Angaben und erlaubt den Wechsel von Fahrer und Fahrzeug sowie die Anfrage an einen Ersatzfahrer.
Über die Booking-Detailseite kann ein Entwurf für eine GBP-Rechnung erstellt, als PDF geladen
und nach Prüfung per E-Mail an den Kunden gesendet werden. Buchungsart (Hourly oder Transfer),
Route, Zeiten, Fahrzeug, Passagiere, Gepäck und Kundennotizen werden vorbelegt und bleiben im
Entwurf änderbar. Die Adresseingabe des Bookings wird als Rechnungsadresse übernommen und muss
vor dem Versand geprüft werden; der Booking-Endpreis wird als Netto übernommen und der VAT-Satz
ist im Entwurf änderbar. VAT-Nummer und Geschäftsangaben müssen vor dem Versand vollständig sein.
Gesendete Rechnungen sind gesperrt und erhalten einen Versandzeitpunkt.
Die Fahrzeugübersicht enthält „Add vehicle“ zum Anlegen sowie anklickbare Fahrzeuge für die
Detailansicht mit Foto, Kapazität, Beschreibung, Ausstattung und zugewiesenem Fahrer. Beim
Hinzufügen eines Autos muss ein Fahrer ausgewählt werden; diese Zuordnung kann auf der
Fahrzeug-Detailseite geändert werden. Ein Fahrer kann mehreren Autos zugeordnet sein.
Fahrer werden ebenfalls über eine eigene Liste, ein separates Formular mit optionalem Foto und
eine Detailansicht verwaltet. Dort werden auch Hire-Typ, Bankdaten, DVLA-Code, Führerschein-
und Right-to-work-Dokumente gepflegt. Bei Fahrzeugen können Logbook, nächster MOT-/Sechsmonats-
Termin sowie Insurance-Dokument und Intervall erfasst werden. Diese Akten sind keine öffentlichen
Media-Dateien und lassen sich nur angemeldet mit Administratorrechten herunterladen.
Jedem Fahrer kann ein übliches Fahrzeug zugeordnet werden; dieses
wird bei der Buchungszuweisung vorausgewählt und kann pro Fahrt geändert werden. Beim Bestätigen einer Buchung mit Fahrer und Fahrzeug erhält der
Kunde eine E-Mail mit den Abholdetails, dem Chauffeurfoto (falls vorhanden) und dem Fahrzeug.
Der Zuweisungsstatus zeigt „Awaiting driver confirmation“, bis ein Fahrer die Anfrage annimmt;
erst danach wird sie als „Assigned“ geführt.
Fahrer-Seiten: `/dashboard/` (persönliche Übersicht), `/dashboard/driver/requests/`,
`/dashboard/driver/upcoming/` und `/dashboard/driver/completed/`.

Fahrer können ihr Passwort nach der Anmeldung über „Change password“ ändern.
PDF-Export wird mit ReportLab erzeugt; die Abhängigkeit ist in `requirements.txt` enthalten.
Die neun bisherigen Buchungsfahrzeuge werden bei der Migration in den Fahrzeugkatalog übernommen.
Nur aktive Fahrzeuge erscheinen im Buchungsformular. Fahrzeugfotos lassen sich im Dashboard hochladen
(maximal 5 MB); Fahrzeuge ohne eigenen Upload verwenden ihr Katalog- oder ein allgemeines Ersatzbild.
Für Fahrzeugmodelle ohne hinterlegte Preisregel wird im Buchungsformular ein individuelles Angebot
angefordert.

## Struktur

| Pfad | Inhalt |
|---|---|
| `website/urls.py` | Alle Seiten (gleiche URLs wie das Original) + `api/enquiry/` |
| `website/templates/website/base.html` | Kopf, Menü, Footer (für alle Seiten) |
| `website/templates/website/pages/` | Eine Vorlage pro Seite |
| `website/static/website/css/site.css` | Gesamtes Design |
| `website/static/website/js/site.js` | Menü, Animationen, Adress-Autovervollständigung, Schnellformular |
| `website/static/website/uploads/` | Alle Bilder |
| `website/models.py` | Buchungsanfragen, Fahrer, Fahrzeuge, Rechnungen und Bewertungen |

## Buchungsanfragen

Das Formular auf `/contact/#book` sendet an `/api/enquiry/`. Jede Anfrage wird gespeichert
(Admin → „Booking enquiries“). Der Kunde bekommt eine Bestätigungs-E-Mail, und wenn
`BOOKING_NOTIFY_EMAIL` gesetzt ist, geht eine Benachrichtigung an das Büro. Gleichzeitig
erhalten aktive, zu passenden Fahrzeugen gehörende Fahrer eine Bestätigungsanfrage per E-Mail
und im Dashboard. Eine Fahrerannahme wird atomar gespeichert, damit bei mehreren Antworten nur
die erste gewinnt.
Ohne SMTP-Daten in `.env` werden E-Mails nur in der Konsole ausgegeben.

Vorbereitet für das Zahlungssystem: Status `Paid` und Feld `final_price` (bestätigter Preis).

Preisvorschauen werden beim Absenden serverseitig aus Fahrzeug, Fahrtart, Zeit und Stunden
berechnet; ein vom Browser gesendeter Betrag wird ignoriert. Für Transfers ermittelt der Server
die Straßenentfernung über OpenStreetMap Nominatim und OSRM. Wenn die Routendienste nicht
verfügbar sind, wird die Buchung mit „Price on request“ gespeichert und der Admin setzt den
Endpreis. Eine Preisvorschau ist kein bestätigter Endpreis.

Externe Dienste: Google Fonts, Leaflet + OpenStreetMap (Karten), postcodes.io / Nominatim
(Adresssuche) und OSRM (Straßenentfernung für die serverseitige Preisschätzung).

## Tests

```bash
python manage.py test website
```

## Vor dem Livegang

* `.env`: `DJANGO_DEBUG=0`, eigener `DJANGO_SECRET_KEY`, Domain in `DJANGO_ALLOWED_HOSTS`
* Für MySQL `DB_ENGINE=mysql` setzen und `DB_NAME`, `DB_USER`, `DB_PASSWORD` sowie `DB_HOST` eintragen. `DB_PORT` ist standardmäßig `3306`. Lokal bleibt SQLite der Standard.
* E-Mail-Versand nutzt GoDaddy SMTP (`smtpout.secureserver.net:465`, SSL). Das Postfach und der Absender sind `inquiries@ukelegantchauffeur.co.uk`; das Postfach-Passwort ausschließlich als `EMAIL_HOST_PASSWORD` in `.env` bzw. in der PythonAnywhere-Umgebung setzen. `BOOKING_NOTIFY_EMAIL` ist optional die Büro-Adresse für neue Anfragen.
* Für Rechnungen `INVOICE_BUSINESS_NAME`, `INVOICE_BUSINESS_ADDRESS`, `INVOICE_VAT_NUMBER` und optional `INVOICE_COMPANY_NUMBER` sowie `INVOICE_PAYMENT_DETAILS` in `.env` eintragen. `INVOICE_VAT_RATE` ist standardmäßig `20.00` und kann je Rechnung angepasst werden. Rechnungen werden bei Konsolen-Mailbackend nicht als versendet markiert.
* Auf PythonAnywhere `mysqlclient` installieren, die MySQL-Zugangsdaten sicher in `.env` auf dem Server hinterlegen und anschließend `python manage.py migrate` sowie `python manage.py collectstatic` ausführen. Für Fahrzeug-Uploads im Web-Tab `/media/` auf den absoluten Pfad zu `media/` im Projektordner abbilden. Die Zugangsdaten nicht ins Git-Repository committen.
