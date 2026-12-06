/**
 * Our wording for Clerk's components, merged over the localizations Clerk provides
 * (@clerk/localizations, marked experimental by Clerk). Clerk's French and Arabic packs are
 * incomplete: a missing string falls back to English. Every string of the flows we use (sign-in,
 * sign-up, e-mail code, reverification, second factor, security settings, errors) is completed
 * here; a few provided strings are replaced where they do not match the English meaning, and the
 * Arabic sign-up title is corrected. Organization, billing, API key, SSO and Web3 screens are not
 * used and stay as provided. Keys follow Clerk's LocalizationResource.
 */
import { arSA, enUS, frFR } from "@clerk/localizations";

type Tree = { [key: string]: string | Tree };

const frProtect = { loading: "Chargement…", retryButton: "Réessayer", subtitle: "Patientez pendant la vérification de votre demande.", title: "Vérification de votre demande" };
const arProtect = { loading: "جارٍ التحميل…", retryButton: "إعادة المحاولة", subtitle: "يُرجى الانتظار ريثما نتحقّق من طلبك.", title: "جارٍ التحقق من طلبك" };
const arCode = { formTitle: "رمز التحقق", resendButton: "لم يصلك رمز؟ إعادة الإرسال", title: "التحقق مطلوب" };

export const clerkText: Record<"fr" | "en" | "ar", Tree> = {
  fr: {
    actionBlocked: { subtitle: "Par sécurité, cette demande n'a pas pu aboutir.", title: "Nous n'avons pas pu traiter cette demande", traceIdLabel: "Référence" },
    formFieldInputPlaceholder__signUpPassword: "Créez un mot de passe",
    formFieldInput__emailAddress_format: "Format attendu : nom@example.com",
    identityPreviewEditButton__emailAddress: "Modifier l'adresse e-mail",
    identityPreviewEditButton__identifier: "Modifier l'identifiant",
    identityPreviewEditButton__phoneNumber: "Modifier le numéro de téléphone",
    reverification: {
      alternativeMethods: { actionLink: "Obtenir de l'aide", actionText: "Aucune de ces méthodes ?" },
      password: { actionLink: "Utiliser une autre méthode" },
      passwordCompromised: { subtitle__saveNewPassword: "Votre mot de passe actuel ne peut plus être utilisé. Confirmez votre identité pour enregistrer le nouveau.", title: "Mot de passe compromis" },
      passwordPwned: { subtitle__saveNewPassword: "Votre mot de passe actuel figure dans une fuite de données. Confirmez votre identité pour enregistrer le nouveau.", title: "Mot de passe compromis" },
      resetPassword: { formButtonPrimary: "Continuer", title: "Définir un nouveau mot de passe" },
      resetPasswordAlternativeMethods: { blockButton__resetPassword: "Réinitialiser le mot de passe", label__alternativeMethods: "Ou vérifiez avec une autre méthode" },
      resetPasswordCode: {
        formTitle: "Code de réinitialisation",
        resendButton: "Vous n'avez pas reçu de code ? Renvoyer",
        subtitle__saveNewPassword_email: "Saisissez le code envoyé à votre adresse e-mail pour enregistrer le nouveau mot de passe",
        subtitle__saveNewPassword_phone: "Saisissez le code envoyé à votre téléphone pour enregistrer le nouveau mot de passe",
        title__saveNewPassword_email: "Vérifiez votre boîte de réception",
        title__saveNewPassword_phone: "Vérifiez votre téléphone",
      },
    },
    signIn: {
      start: { title: "Connexion", subtitle: "Accédez à votre espace TalentFlow AI." },
      emailLink: { verifiedTransferable: { subtitle: "Revenez à l'onglet d'origine pour continuer", title: "Adresse e-mail vérifiée" } },
      passwordCompromised: { title: "Mot de passe compromis" },
      passwordUntrusted: { title: "Mot de passe non fiable" },
      protectCheck: frProtect,
    },
    signUp: {
      start: { title: "Créer un compte", subtitle: "Votre rôle (candidat·e ou recruteur·se) se choisit juste après.", subtitleCombined: "Votre rôle (candidat·e ou recruteur·se) se choisit juste après." },
      protectCheck: frProtect,
      restrictedAccess: { actionLink: "Se connecter", actionText: "Vous avez déjà un compte ?" },
    },
    taskResetPassword: {
      formButtonPrimary: "Réinitialiser le mot de passe",
      signOut: { actionLink: "Se déconnecter", actionText: "Connecté·e en tant que {{identifier}}" },
      subtitle: "Votre compte exige un nouveau mot de passe avant de continuer",
      title: "Réinitialisez votre mot de passe",
    },
    unstable__errors: {
      action_blocked: "Cette action n'a pas pu aboutir. Réessayez plus tard ou contactez le support si le problème persiste.",
      external_account_not_found: "Compte introuvable. Créez un compte ou connectez-vous avec un autre compte.",
      form_new_password_matches_current: "Le nouveau mot de passe doit être différent de l'actuel.",
      form_password_length_too_short: "Votre mot de passe est trop court : 8 caractères au minimum.",
      form_password_matches_identifier: "Le mot de passe ne peut pas être votre adresse e-mail, votre numéro de téléphone ou votre nom d'utilisateur. Choisissez-en un autre.",
      form_password_untrusted__sign_in: "Votre mot de passe a peut-être été compromis. Pour protéger votre compte, continuez avec une autre méthode de connexion ; vous devrez ensuite réinitialiser votre mot de passe.",
      oauth_access_denied: "Vous n'avez pas autorisé l'accès à votre compte.",
      protect_check_execution_failed: "La vérification n'a pas abouti. Réessayez.",
      protect_check_invalid_script: "Impossible de charger la vérification. Contactez le support si le problème persiste.",
      protect_check_invalid_sdk_url: "La vérification n'a pas pu démarrer. Contactez le support.",
      protect_check_required: "Cette connexion demande une vérification supplémentaire qui ne peut pas s'afficher ici. Réessayez ou utilisez une autre méthode de connexion.",
      protect_check_script_load_failed: "Impossible de charger la vérification. Cela peut venir du réseau ou d'une politique de sécurité du contenu qui bloque le script de vérification. Réessayez ou contactez le support.",
      protect_check_timed_out: "La vérification n'a pas abouti à temps. Réessayez.",
      protect_check_unsupported_environment: "La vérification n'est pas prise en charge dans cet environnement. Continuez dans un navigateur standard ou contactez le support.",
      signup_rate_limit_exceeded: "Trop de demandes. Réessayez dans un moment.",
      something_went_wrong: "Une erreur est survenue. Réessayez.",
      ticket_expired_code: "Ce lien a expiré. Recommencez ou demandez un nouveau lien.",
      ticket_invalid_code: "Ce lien n'est plus valide ou a déjà été utilisé. Recommencez ou demandez un nouveau lien.",
      too_many_requests: "Trop de demandes. Réessayez dans un moment.",
      too_many_unverified_identifications: "Trop de vérifications sont en attente sur ce compte. Retirez une adresse e-mail ou un numéro de téléphone non vérifié dont vous n'avez plus besoin, ou patientez quelques minutes, puis réessayez.",
    },
  },
  en: {
    signIn: {
      start: { title: "Sign in", subtitle: "Access your TalentFlow AI space." },
    },
    signUp: {
      start: { title: "Create an account", subtitle: "You choose your role (candidate or recruiter) right after.", subtitleCombined: "You choose your role (candidate or recruiter) right after." },
    },
  },
  ar: {
    actionBlocked: { subtitle: "حرصًا على أمانك، تعذّر إتمام هذا الطلب.", title: "تعذّر علينا إتمام هذا الطلب", traceIdLabel: "المرجع" },
    formFieldInputPlaceholder__backupCode: "أدخل رمز الاحتياط",
    formFieldInputPlaceholder__emailAddress: "أدخل بريدك الإلكتروني",
    formFieldInputPlaceholder__emailAddress_username: "أدخل البريد الإلكتروني أو اسم المستخدم",
    formFieldInputPlaceholder__firstName: "الاسم الشخصي",
    formFieldInputPlaceholder__lastName: "الاسم العائلي",
    formFieldInputPlaceholder__password: "أدخل كلمة المرور",
    formFieldInputPlaceholder__phoneNumber: "أدخل رقم هاتفك",
    formFieldInputPlaceholder__signUpPassword: "أنشئ كلمة مرور",
    formFieldInputPlaceholder__username: "أدخل اسم المستخدم",
    formFieldInput__emailAddress_format: "صيغة المثال: name@example.com",
    identityPreviewEditButton__emailAddress: "تعديل البريد الإلكتروني",
    identityPreviewEditButton__identifier: "تعديل المعرّف",
    identityPreviewEditButton__phoneNumber: "تعديل رقم الهاتف",
    reverification: {
      alternativeMethods: {
        actionLink: "الحصول على المساعدة",
        actionText: "لا تملك أيًّا من هذه الطرق؟",
        blockButton__backupCode: "استعمال رمز احتياطي",
        blockButton__emailCode: "إرسال رمز بالبريد الإلكتروني إلى {{identifier}}",
        blockButton__passkey: "استعمال مفتاح المرور",
        blockButton__password: "المتابعة بكلمة المرور",
        blockButton__phoneCode: "إرسال رمز برسالة نصية إلى {{identifier}}",
        blockButton__totp: "استعمال تطبيق المصادقة",
        getHelp: {
          blockButton__emailSupport: "مراسلة الدعم",
          content: "إذا واجهت صعوبة في التحقق من حسابك، فراسلنا وسنعمل معك على استعادة الوصول في أقرب وقت.",
          title: "الحصول على المساعدة",
        },
        subtitle: "تواجه مشكلة؟ يمكنك استعمال أيٍّ من هذه الطرق للتحقق.",
        title: "استعمال طريقة أخرى",
      },
      backupCodeMfa: { subtitle: "أدخل رمز الاحتياط الذي حصلت عليه عند إعداد المصادقة الثنائية", title: "إدخال رمز احتياطي" },
      emailCode: { ...arCode, subtitle: "أدخل الرمز المرسل إلى بريدك الإلكتروني للمتابعة" },
      noAvailableMethods: { message: "تعذّرت متابعة التحقق: لا توجد وسيلة مصادقة مناسبة مُعَدّة", subtitle: "حدث خطأ", title: "تعذّر التحقق من حسابك" },
      password: { actionLink: "استعمال طريقة أخرى", subtitle: "أدخل كلمة المرور الحالية للمتابعة", title: "التحقق مطلوب" },
      passwordCompromised: { subtitle__saveNewPassword: "لم يعد بالإمكان استعمال كلمة المرور الحالية. أكِّد هويتك لحفظ كلمة المرور الجديدة.", title: "كلمة مرور مخترقة" },
      passwordPwned: { subtitle__saveNewPassword: "وُجدت كلمة المرور الحالية في تسريب للبيانات. أكِّد هويتك لحفظ كلمة المرور الجديدة.", title: "كلمة مرور مخترقة" },
      phoneCode: { ...arCode, subtitle: "أدخل الرمز المرسل إلى هاتفك للمتابعة" },
      phoneCodeMfa: { ...arCode, subtitle: "أدخل الرمز المرسل إلى هاتفك للمتابعة" },
      resetPassword: { formButtonPrimary: "متابعة", title: "تعيين كلمة مرور جديدة" },
      resetPasswordAlternativeMethods: { blockButton__resetPassword: "إعادة تعيين كلمة المرور", label__alternativeMethods: "أو تحقّق بطريقة أخرى" },
      resetPasswordCode: {
        formTitle: "رمز إعادة التعيين",
        resendButton: "لم يصلك رمز؟ إعادة الإرسال",
        subtitle__saveNewPassword_email: "أدخل الرمز المرسل إلى بريدك الإلكتروني لحفظ كلمة المرور الجديدة",
        subtitle__saveNewPassword_phone: "أدخل الرمز المرسل إلى هاتفك لحفظ كلمة المرور الجديدة",
        title__saveNewPassword_email: "تحقّق من بريدك الإلكتروني",
        title__saveNewPassword_phone: "تحقّق من هاتفك",
      },
      totpMfa: { formTitle: "رمز التحقق", subtitle: "أدخل الرمز الذي يولّده تطبيق المصادقة للمتابعة", title: "التحقق مطلوب" },
    },
    signIn: {
      start: {
        title: "تسجيل الدخول",
        subtitle: "ادخل إلى فضائك في TalentFlow AI.",
        titleCombined: "المتابعة إلى {{applicationName}}",
        actionLink__join_waitlist: "الانضمام إلى قائمة الانتظار",
        actionText__join_waitlist: "تريد وصولًا مبكرًا؟",
      },
      emailLink: { verifiedTransferable: { subtitle: "عد إلى علامة التبويب الأصلية للمتابعة", title: "تمّ التحقق من البريد الإلكتروني" } },
      passwordCompromised: { title: "كلمة مرور مخترقة" },
      passwordUntrusted: { title: "كلمة مرور غير موثوقة" },
      protectCheck: arProtect,
    },
    signUp: {
      start: {
        // Corrects the provided "أنشاء" (hamza) to "إنشاء".
        title: "إنشاء حساب",
        titleCombined: "إنشاء حساب",
        subtitle: "تختار دورك (مرشّح أو مسؤول توظيف) مباشرة بعد ذلك.",
        subtitleCombined: "تختار دورك (مرشّح أو مسؤول توظيف) مباشرة بعد ذلك.",
        actionLink__use_email: "استعمال البريد الإلكتروني بدلًا من ذلك",
        actionLink__use_phone: "استعمال الهاتف بدلًا من ذلك",
      },
      legalConsent: {
        checkbox: {
          label__onlyPrivacyPolicy: "أوافق على {{ privacyPolicyLink || link(\"سياسة الخصوصية\") }}",
          label__onlyTermsOfService: "أوافق على {{ termsOfServiceLink || link(\"شروط الخدمة\") }}",
          label__termsOfServiceAndPrivacyPolicy: "أوافق على {{ termsOfServiceLink || link(\"شروط الخدمة\") }} و{{ privacyPolicyLink || link(\"سياسة الخصوصية\") }}",
        },
        continue: { subtitle: "يُرجى قراءة الشروط وقبولها للمتابعة", title: "الموافقة القانونية" },
      },
      protectCheck: arProtect,
      restrictedAccess: {
        actionLink: "تسجيل الدخول",
        actionText: "لديك حساب بالفعل؟",
        blockButton__emailSupport: "مراسلة الدعم",
        blockButton__joinWaitlist: "الانضمام إلى قائمة الانتظار",
        subtitle: "التسجيل معطّل حاليًّا. إذا كنت ترى أنه يحق لك الوصول، فراسل الدعم.",
        subtitleWaitlist: "التسجيل معطّل حاليًّا. لتكون أول من يعلم عند الإطلاق، انضمّ إلى قائمة الانتظار.",
        title: "وصول مقيَّد",
      },
    },
    taskResetPassword: {
      formButtonPrimary: "إعادة تعيين كلمة المرور",
      signOut: { actionLink: "تسجيل الخروج", actionText: "مسجَّل الدخول باسم {{identifier}}" },
      subtitle: "يتطلّب حسابك كلمة مرور جديدة قبل المتابعة",
      title: "إعادة تعيين كلمة المرور",
    },
    unstable__errors: {
      action_blocked: "تعذّر إتمام هذا الإجراء. أعد المحاولة لاحقًا أو راسل الدعم إذا استمرّت المشكلة.",
      external_account_not_found: "الحساب غير موجود. أنشئ حسابًا أو سجّل الدخول بحساب آخر.",
      form_new_password_matches_current: "يجب أن تختلف كلمة المرور الجديدة عن الحالية.",
      form_password_length_too_short: "كلمة المرور قصيرة جدًّا: يجب ألا تقل عن 8 أحرف.",
      form_password_matches_identifier: "لا يمكن أن تطابق كلمة المرور بريدك الإلكتروني أو رقم هاتفك أو اسم المستخدم. اختر كلمة مرور أخرى حفاظًا على أمان حسابك.",
      form_password_untrusted__sign_in: "ربما تعرّضت كلمة المرور للاختراق. لحماية حسابك، تابع بطريقة دخول أخرى؛ وسيُطلب منك إعادة تعيين كلمة المرور بعد الدخول.",
      form_username_invalid_length: "يجب أن يتراوح طول اسم المستخدم بين {{min_length}} و{{max_length}} حرفًا.",
      oauth_access_denied: "لم تمنح الإذن بالوصول إلى حسابك.",
      protect_check_execution_failed: "لم يكتمل التحقق. أعد المحاولة.",
      protect_check_invalid_script: "تعذّر تحميل التحقق. راسل الدعم إذا استمرّت المشكلة.",
      protect_check_invalid_sdk_url: "تعذّر بدء التحقق. راسل الدعم.",
      protect_check_required: "يتطلّب تسجيل الدخول هذا خطوة تحقق إضافية لا يمكن عرضها هنا. أعد المحاولة أو استعمل طريقة دخول أخرى.",
      protect_check_script_load_failed: "تعذّر تحميل التحقق، وقد يعود ذلك إلى مشكلة في الشبكة أو إلى سياسة أمان محتوى تحجب برنامج التحقق. أعد المحاولة أو راسل الدعم.",
      protect_check_timed_out: "لم يكتمل التحقق في الوقت المحدد. أعد المحاولة.",
      protect_check_unsupported_environment: "التحقق غير مدعوم في هذه البيئة. تابع في متصفح عادي أو راسل الدعم.",
      signup_rate_limit_exceeded: "طلبات كثيرة جدًّا. أعد المحاولة بعد قليل.",
      something_went_wrong: "حدث خطأ ما. أعد المحاولة.",
      ticket_expired_code: "انتهت صلاحية هذا الرابط. ابدأ من جديد أو اطلب رابطًا جديدًا.",
      ticket_invalid_code: "هذا الرابط لم يعد صالحًا أو سبق استعماله. ابدأ من جديد أو اطلب رابطًا جديدًا.",
      too_many_requests: "طلبات كثيرة جدًّا. أعد المحاولة بعد قليل.",
      too_many_unverified_identifications: "توجد عمليات تحقق معلّقة كثيرة على هذا الحساب. احذف عنوان بريد إلكتروني أو رقم هاتف غير مؤكَّد لم تعد تحتاجه، أو انتظر بضع دقائق، ثم أعد المحاولة.",
    },
    userProfile: {
      emailAddressPage: { formHint: "يجب التحقق من هذا العنوان قبل إضافته إلى حسابك." },
      start: { connectedAccountsSection: { subtitle__disconnected: "تمّ فصل هذا الحساب." } },
    },
  },
};

type Node = { [key: string]: unknown };

function merge(base: Node, extra: Node): Node {
  const result: Node = { ...base };
  for (const [key, value] of Object.entries(extra)) {
    const current = result[key];
    result[key] = value && typeof value === "object" && current && typeof current === "object" ? merge(current as Node, value as Node) : value;
  }
  return result;
}

const PROVIDED = { fr: frFR, en: enUS, ar: arSA } as const;

/** Clerk's localization for the interface language: the provided pack, completed by ours. */
export function localizationFor(language: string) {
  const key = language === "ar" || language === "en" ? language : "fr";
  return merge(PROVIDED[key] as unknown as Node, clerkText[key]) as unknown as typeof enUS;
}
