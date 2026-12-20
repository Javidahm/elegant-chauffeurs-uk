from io import BytesIO
from xml.sax.saxutils import escape

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _paragraph(value, style):
    return Paragraph(escape(str(value)).replace("\n", "<br/>"), style)


def build_invoice_pdf(invoice):
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        title=f"Invoice {invoice.number}",
        leftMargin=42,
        rightMargin=42,
        topMargin=42,
        bottomMargin=42,
    )
    styles = getSampleStyleSheet()
    styles["Title"].textColor = colors.HexColor("#17171b")
    styles["Heading2"].textColor = colors.HexColor("#17171b")

    seller_details = [
        invoice.business_name,
        invoice.business_address,
    ]
    if invoice.company_number:
        seller_details.append(f"Company number: {invoice.company_number}")
    if invoice.vat_number:
        seller_details.append(f"VAT number: {invoice.vat_number}")

    customer_details = [
        invoice.customer_name,
        invoice.customer_address,
        invoice.customer_email,
    ]
    parties = Table(
        [[
            [
                _paragraph("From", styles["Heading2"]),
                _paragraph("\n".join(seller_details), styles["BodyText"]),
            ],
            [
                _paragraph("Bill to", styles["Heading2"]),
                _paragraph("\n".join(customer_details), styles["BodyText"]),
            ],
        ]],
        colWidths=(255, 255),
    )
    parties.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 14),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 14),
    ]))

    issue_date = invoice.issue_date.strftime("%d %b %Y")
    due_date = invoice.due_date.strftime("%d %b %Y")
    metadata_rows = [
        ["Invoice number", invoice.number],
        ["Invoice date", issue_date],
        ["Payment due", due_date],
        ["Service date", invoice.service_date],
    ]
    metadata = Table(metadata_rows, colWidths=(120, 150))
    metadata.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))

    net_amount = f"GBP £{invoice.amount:,.2f}"
    vat_amount = f"GBP £{invoice.vat_amount:,.2f}"
    total_amount = f"GBP £{invoice.total_amount:,.2f}"
    item_table = Table(
        [
            ["Description", "Net amount"],
            [_paragraph(invoice.description, styles["BodyText"]), net_amount],
            [f"VAT ({invoice.vat_rate:.2f}%)", vat_amount],
            ["Total due", total_amount],
        ],
        colWidths=(390, 120),
    )
    item_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17171b")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (0, 3), (-1, 3), "Helvetica-Bold"),
        ("ALIGN", (1, 1), (1, -1), "RIGHT"),
        ("LINEABOVE", (0, 3), (-1, 3), 0.8, colors.HexColor("#c9a045")),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d6d6d6")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("PADDING", (0, 0), (-1, -1), 8),
    ]))

    service_rows = [
        ["Service category", invoice.get_service_category_display()],
        ["Pick-up", invoice.pickup],
        ["Drop-off", invoice.dropoff],
        ["Pick-up time", invoice.service_time],
        ["Return date", invoice.return_date],
        ["Return time", invoice.return_time],
        ["Hours", invoice.hours],
        ["Vehicle", invoice.vehicle],
        ["Passengers", invoice.passengers],
        ["Luggage", invoice.luggage],
    ]
    service_rows = [
        [label, _paragraph(value, styles["BodyText"])]
        for label, value in service_rows
        if value
    ]
    service_table = Table(service_rows, colWidths=(120, 390))
    service_table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d6d6d6")),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))

    story = [
        Paragraph("VAT INVOICE", styles["Title"]),
        Spacer(1, 20),
        parties,
        metadata,
        Spacer(1, 22),
        Paragraph("Journey details", styles["Heading2"]),
        service_table,
        Spacer(1, 18),
        item_table,
    ]
    if invoice.customer_notes:
        story.extend([
            Spacer(1, 12),
            Paragraph("Customer notes", styles["Heading2"]),
            _paragraph(invoice.customer_notes, styles["BodyText"]),
        ])
    if invoice.payment_details:
        story.extend([
            Spacer(1, 22),
            Paragraph("Payment instructions", styles["Heading2"]),
            _paragraph(invoice.payment_details, styles["BodyText"]),
        ])

    document.build(story)
    buffer.seek(0)
    return buffer


def email_invoice(invoice):
    pdf = build_invoice_pdf(invoice)
    message = EmailMultiAlternatives(
        f"VAT invoice {invoice.number} from {invoice.business_name}",
        (
            f"Dear {invoice.customer_name},\n\n"
            f"Please find attached VAT invoice {invoice.number} for "
            f"GBP £{invoice.total_amount:,.2f}, due by "
            f"{invoice.due_date.strftime('%d %b %Y')}.\n\n"
            "Kind regards,\n"
            f"{invoice.business_name}"
        ),
        settings.DEFAULT_FROM_EMAIL,
        [invoice.customer_email],
    )
    message.attach(f"{invoice.number}.pdf", pdf.getvalue(), "application/pdf")
    return message.send(fail_silently=False)
