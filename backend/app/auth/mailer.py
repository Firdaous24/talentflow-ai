"""Transactional e-mail of our own: the inactivity notice (design §5.4).

Sign-up, verification and password e-mails are Clerk's (ADR 0001). Decision D8: no external
e-mail provider for ours; Compose sends to a local Mailpit, tests use the in-memory outbox.
Message bodies are never logged. Every template exists in French, English and Arabic.
`send_mail` is the only way to send one, and it leaves an `email.sent` audit entry.
"""

import smtplib
from dataclasses import dataclass
from email.message import EmailMessage

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import User
from app.storage.audit import audit


@dataclass(frozen=True)
class Mail:
    to: str
    subject: str
    body: str
    locale: str = "fr"


outbox: list[Mail] = []

TEMPLATES = {
    # Phase 11, design §5.4: sent at 11 months of inactivity, 30 days before the deletion.
    "inactivity_notice": {
        "fr": ("Votre compte TalentFlow AI sera supprimé dans 30 jours", "Bonjour,\n\nVotre compte candidat n'a pas été utilisé depuis 11 mois. Sans connexion de votre part dans les 30 jours, il sera supprimé avec toutes ses données (CV, offres suivies, consentements), comme le prévoit notre politique de conservation.\n\nPour le garder, il suffit de vous connecter : {link}\n\nVous pouvez aussi le supprimer vous-même dès maintenant depuis « Mon espace »."),
        "en": ("Your TalentFlow AI account will be deleted in 30 days", "Hello,\n\nYour candidate account has not been used for 11 months. Unless you sign in within 30 days, it will be deleted with all its data (CV, job posts you follow, consents), as our retention policy provides.\n\nTo keep it, simply sign in: {link}\n\nYou can also delete it yourself right now from \"My space\"."),
        "ar": ("سيُحذف حسابك على TalentFlow AI بعد 30 يومًا", "مرحبًا،\n\nلم يُستخدم حسابك كمرشّح(ة) منذ 11 شهرًا. إذا لم تسجّل الدخول خلال 30 يومًا، فسيُحذف مع جميع بياناته (السيرة الذاتية، والعروض التي تتابعها، والموافقات)، وفقًا لسياسة الاحتفاظ بالبيانات لدينا.\n\nللإبقاء عليه، يكفي أن تسجّل الدخول: {link}\n\nيمكنك أيضًا حذفه بنفسك الآن من «فضائي»."),
    },
}
LOCALES = ("fr", "en", "ar")


def render(template: str, locale: str, link: str) -> Mail:
    locale = locale if locale in LOCALES else "fr"
    subject, body = TEMPLATES[template][locale]
    return Mail(to="", subject=subject, body=body.format(link=link), locale=locale)


def send(settings: Settings, to: str, template: str, locale: str, link: str) -> None:
    rendered = render(template, locale, link)
    mail = Mail(to=to, subject=rendered.subject, body=rendered.body, locale=rendered.locale)
    if settings.email_backend == "memory":
        outbox.append(mail)
        return
    message = EmailMessage()
    message["From"] = settings.mail_from
    message["To"] = mail.to
    message["Subject"] = mail.subject
    message["Content-Language"] = mail.locale
    message.set_content(mail.body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        smtp.send_message(message)


def send_mail(db: Session, settings: Settings, user: User, template: str, locale: str, url: str) -> None:
    """Send one transactional e-mail (Mailpit in Compose), then log it: an `email.sent` audit
    entry with the template and the time only. Its `actor_ref` is the pseudonymous recipient;
    the address and the content are never stored."""
    try:
        send(settings, user.email, template, locale, url)
    except OSError as error:
        raise HTTPException(status_code=503, detail={"code": "email_unavailable", "message": "E-mail delivery is unavailable. Try again later."}) from error
    audit(db, settings, "email.sent", user.id, template=template)
