import os
import smtplib
import uuid
from datetime import datetime
from email.message import EmailMessage

from config import MAIL_FROM, MAILPIT_HOST, MAILPIT_PORT

RESERVATIONS_DIR = os.path.join(os.path.dirname(__file__), "reservations")


def _send_confirmation_email(
    to_address: str, data: dict, reservation_id: str
) -> None:
    """Send a reservation confirmation email via MailPit (local SMTP)."""
    msg = EmailMessage()
    msg["Subject"] = "Your Columbia Self Storage Reservation Confirmation"
    msg["From"] = MAIL_FROM
    msg["To"] = to_address

    move_in = data.get("move_in_date", "")
    unit_size = data.get("unit_size", "")
    unit_type = data.get("unit_type", "")
    name = data.get("customer_name", "")

    msg.set_content(f"""\
Hi {name},

Thank you for choosing Columbia Self Storage! Your reservation has been
received and our team will be in touch shortly to finalize the details.

Reservation Summary
-------------------
Unit Size  : {unit_size}
Unit Type  : {unit_type}
Move-In    : {move_in}

Location   : 1524 PA-739, Dingmans Ferry, Pennsylvania 18328
Phone      : (570) 260-1132
Email      : dingmans@columbiaselfstorage.com
Gate Hours : Daily 6 AM – 11 PM
Office     : Mon–Fri 9 AM – 5 PM

If you have any questions before your move-in date, please don't
hesitate to call or email us.

Warm regards,
Alex
Columbia Self Storage | PA 739
""")

    with smtplib.SMTP(MAILPIT_HOST, MAILPIT_PORT) as smtp:
        smtp.send_message(msg)


def save_reservation(data: dict) -> str:
    """
    Saves reservation data to a uniquely named text file.
    Sends a confirmation email if the customer provided an address.
    Returns a confirmation string.
    """
    os.makedirs(RESERVATIONS_DIR, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    uid = uuid.uuid4().hex[:6].upper()
    filename = f"{timestamp}_{uid}.txt"
    filepath = os.path.join(RESERVATIONS_DIR, filename)
    reservation_id = f"{timestamp}_{uid}"

    created = datetime.now().strftime("%B %d, %Y at %I:%M %p")
    lines = [
        "Columbia Self Storage | PA 739 — Unit Reservation",
        "=" * 50,
        f"Reservation ID : {reservation_id}",
        f"Created        : {created}",
        "",
        f"Customer Name  : {data.get('customer_name', '')}",
        f"Phone          : {data.get('phone', '')}",
        f"Email          : {data.get('email', 'Not provided')}",
        "",
        f"Unit Size      : {data.get('unit_size', '')}",
        f"Unit Type      : {data.get('unit_type', '')}",
        f"Move-In Date   : {data.get('move_in_date', '')}",
        "",
        f"Notes          : {data.get('notes', 'None')}",
    ]

    with open(filepath, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    email = data.get("email", "").strip()
    if email:
        try:
            _send_confirmation_email(email, data, reservation_id)
        except Exception as exc:
            print(f"[email] Failed to send confirmation to {email}: {exc}")

    return "Reservation saved successfully."
