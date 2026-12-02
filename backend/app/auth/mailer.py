"""Transactional e-mail (verification, reset, registration notice, inactivity notice).

Decision D8: no external provider in v1. Compose sends to a local Mailpit;
tests use the in-memory outbox. Message bodies are never logged.
Phase 11: every template exists in French, English and Arabic (`ar`, Modern Standard Arabic).
"""

import smtplib
from dataclasses import dataclass
from email.message import EmailMessage

from app.core.config import Settings


@dataclass(frozen=True)
class Mail:
    to: str
    subject: str
    body: str
    locale: str = "fr"


outbox: list[Mail] = []

TEMPLATES = {
    "verify_email": {
        "fr": ("Confirmez votre adresse e-mail", "Bonjour,\n\nConfirmez votre adresse pour activer votre compte TalentFlow AI :\n{link}\n\nCe lien expire dans 24 heures. Si vous n'êtes pas à l'origine de cette inscription, ignorez ce message.\n\nVersion de démonstration : n'utilisez que des données fictives."),
        "en": ("Confirm your e-mail address", "Hello,\n\nConfirm your address to activate your TalentFlow AI account:\n{link}\n\nThis link expires in 24 hours. If you did not sign up, ignore this message.\n\nDemo version: use fictional data only."),
        "ar": ("أكِّد عنوان بريدك الإلكتروني", "مرحبًا،\n\nأكِّد عنوانك لتفعيل حسابك على TalentFlow AI:\n{link}\n\nتنتهي صلاحية هذا الرابط بعد 24 ساعة. إذا لم تكن أنت من طلب إنشاء هذا الحساب، فتجاهل هذه الرسالة.\n\nنسخة تجريبية: لا تستخدم إلا بيانات وهمية."),
    },
    "reset_password": {
        "fr": ("Réinitialisez votre mot de passe", "Bonjour,\n\nPour choisir un nouveau mot de passe, ouvrez ce lien :\n{link}\n\nIl expire dans 30 minutes. Toutes vos sessions seront fermées. Si vous n'avez rien demandé, ignorez ce message."),
        "en": ("Reset your password", "Hello,\n\nTo choose a new password, open this link:\n{link}\n\nIt expires in 30 minutes. All your sessions will be signed out. If you did not ask for this, ignore this message."),
        "ar": ("أعِد تعيين كلمة المرور", "مرحبًا،\n\nلاختيار كلمة مرور جديدة، افتح هذا الرابط:\n{link}\n\nتنتهي صلاحيته بعد 30 دقيقة، وستُغلق جميع جلساتك. إذا لم تطلب ذلك، فتجاهل هذه الرسالة."),
    },
    "already_registered": {
        "fr": ("Tentative d'inscription avec votre adresse", "Bonjour,\n\nQuelqu'un a essayé de créer un compte TalentFlow AI avec votre adresse, qui en possède déjà un. Pour vous connecter : {link}\n\nMot de passe oublié ? Utilisez « Mot de passe oublié » sur la page de connexion. Si ce n'était pas vous, ignorez ce message."),
        "en": ("Sign-up attempt with your address", "Hello,\n\nSomeone tried to create a TalentFlow AI account with your address, which already has one. To sign in: {link}\n\nForgot your password? Use \"Forgot password\" on the sign-in page. If this was not you, ignore this message."),
        "ar": ("محاولة إنشاء حساب بعنوان بريدك", "مرحبًا،\n\nحاول شخص ما إنشاء حساب على TalentFlow AI بعنوانك، وهو مرتبط بحساب موجود. لتسجيل الدخول: {link}\n\nهل نسيت كلمة المرور؟ استخدم «نسيت كلمة المرور؟» في صفحة تسجيل الدخول. إذا لم تكن أنت، فتجاهل هذه الرسالة."),
    },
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
