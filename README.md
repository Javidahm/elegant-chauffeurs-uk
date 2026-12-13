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

Website: http://127.0.0.1:8000 · Verwaltung: http://127.0.0.1:8000/admin

## Struktur

| Pfad | Inhalt |
|---|---|
| `website/urls.py` | Alle Seiten (gleiche URLs wie das Original) + `api/enquiry/` |
| `website/templates/website/base.html` | Kopf, Menü, Footer (für alle Seiten) |
| `website/templates/website/pages/` | Eine Vorlage pro Seite |
| `website/static/website/css/site.css` | Gesamtes Design |
| `website/static/website/js/site.js` | Menü, Animationen, Adress-Autovervollständigung, Schnellformular |
| `website/static/website/uploads/` | Alle Bilder |
| `website/models.py` | `Enquiry` – Buchungsanfragen |

## Buchungsanfragen

Das Formular auf `/contact/#book` sendet an `/api/enquiry/`. Jede Anfrage wird gespeichert
(Admin → „Booking enquiries“). Der Kunde bekommt eine Bestätigungs-E-Mail, und wenn
`BOOKING_NOTIFY_EMAIL` gesetzt ist, geht eine Benachrichtigung an das Büro.
Ohne SMTP-Daten in `.env` werden E-Mails nur in der Konsole ausgegeben.

Vorbereitet für das Zahlungssystem: Status `Paid` und Feld `final_price` (bestätigter Preis).

Externe Dienste (wie im Original): Google Fonts, Leaflet + OpenStreetMap (Karten),
postcodes.io / Nominatim (Adresssuche), OSRM (Straßenentfernung für die Preisschätzung).

## Tests

```bash
python manage.py test website
```

## Vor dem Livegang

* `.env`: `DJANGO_DEBUG=0`, eigener `DJANGO_SECRET_KEY`, Domain in `DJANGO_ALLOWED_HOSTS`
* Für MySQL `DB_ENGINE=mysql` setzen und `DB_NAME`, `DB_USER`, `DB_PASSWORD` sowie `DB_HOST` eintragen. `DB_PORT` ist standardmäßig `3306`. Lokal bleibt SQLite der Standard.
* Für E-Mail SMTP-Host, Port, Benutzername und Passwort eintragen. `EMAIL_USE_TLS=1` verwendet STARTTLS; für SSL `EMAIL_USE_SSL=1` setzen und TLS deaktivieren. Beide Optionen dürfen nicht gleichzeitig aktiv sein. `BOOKING_NOTIFY_EMAIL` ist die Büro-Adresse für neue Anfragen. Ohne `EMAIL_HOST` werden E-Mails nur in der Konsole ausgegeben.
* Auf PythonAnywhere `mysqlclient` installieren, die MySQL-Zugangsdaten sicher in `.env` auf dem Server hinterlegen und anschließend `python manage.py migrate` sowie `python manage.py collectstatic` ausführen. Die Zugangsdaten nicht ins Git-Repository committen.
