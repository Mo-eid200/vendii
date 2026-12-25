"""Words for the email system itself: the layout's footer, badges, detail labels, and the emails added with the
OpenQCore-style design (welcome, security alerts, a listing closed, a job applicant, a new team member, and one
version of the code email per purpose). Same shape as templates.COPY: template -> language -> part.

English is the fallback for any language or part that is missing. Albanian, Italian and Arabic are written out.
"""

from __future__ import annotations

from vendii.modules.carrental.copy import CATEGORY as CAR_RENTAL_CATEGORY
from vendii.modules.payouts.copy import CATEGORY as PAYOUT_CATEGORY
from vendii.modules.payouts.copy import LABELS as PAYOUT_LABELS
from vendii.modules.stays.copy import CATEGORY as STAY_CATEGORY

# The layout around every email, in the reader's language.
CHROME: dict[str, dict[str, str]] = {
    "en": {"tagline": "The AI Marketplace", "footer_tagline": "Buy, sell, rent and hire, with an AI agent on your side",
           "context": "You're receiving this email because of your VENDII account or something you did on VENDII.",
           "context_news": "You're receiving this because you chose to hear VENDII news and offers. You can stop at any time.",
           "context_staff": "Internal notice for the VENDII team.",
           "privacy": "Privacy", "terms": "Terms", "help": "Contact support", "help_url": "mailto:support@vendii.net",
           "powered": "A product of OpenQCore", "address": "Tirana, Albania", "rights": "All rights reserved.",
           "settings": "Email settings", "unsubscribe": "Unsubscribe",
           "cant_click": "Button not working?", "copy_link": "Copy this link into your browser:",
           "hello": "Hi {name},", "details": "Details", "security": "Security notice", "next": "Next steps"},
    "sq": {"tagline": "Tregu me AI", "footer_tagline": "Bli, shit, jep me qira dhe punëso, me një agjent AI në anën tënde",
           "context": "E merrni këtë email për shkak të llogarisë suaj VENDII ose diçkaje që bëtë në VENDII.",
           "context_news": "E merrni këtë sepse zgjodhët të merrni lajme dhe oferta nga VENDII. Mund të ndaloni në çdo kohë.",
           "context_staff": "Njoftim i brendshëm për ekipin e VENDII.",
           "privacy": "Privatësia", "terms": "Kushtet", "help": "Kontakto mbështetjen", "help_url": "mailto:support@vendii.net",
           "powered": "Një produkt i OpenQCore", "address": "Tiranë, Shqipëri", "rights": "Të gjitha të drejtat të rezervuara.",
           "settings": "Cilësimet e email-it", "unsubscribe": "Çregjistrohu",
           "cant_click": "Butoni nuk punon?", "copy_link": "Kopjojeni këtë lidhje në shfletues:",
           "hello": "Përshëndetje {name},", "details": "Detajet", "security": "Shënim sigurie", "next": "Hapat e ardhshëm"},
    "it": {"tagline": "Il marketplace con l'AI", "footer_tagline": "Compra, vendi, affitta e assumi, con un agente AI al tuo fianco",
           "context": "Ricevi questa email per il tuo account VENDII o per qualcosa che hai fatto su VENDII.",
           "context_news": "Ricevi questa email perché hai scelto di ricevere novità e offerte di VENDII. Puoi smettere quando vuoi.",
           "context_staff": "Avviso interno per il team VENDII.",
           "privacy": "Privacy", "terms": "Termini", "help": "Contatta l'assistenza", "help_url": "mailto:support@vendii.net",
           "powered": "Un prodotto di OpenQCore", "address": "Tirana, Albania", "rights": "Tutti i diritti riservati.",
           "settings": "Impostazioni email", "unsubscribe": "Annulla l'iscrizione",
           "cant_click": "Il pulsante non funziona?", "copy_link": "Copia questo link nel browser:",
           "hello": "Ciao {name},", "details": "Dettagli", "security": "Nota di sicurezza", "next": "Prossimi passi"},
    "ar": {"tagline": "سوق الذكاء الاصطناعي", "footer_tagline": "بِع واشترِ وأجّر ووظّف، ومعك وكيل ذكي يعمل لحسابك",
           "context": "وصلتك هذه الرسالة بسبب حسابك على VENDII أو شيء قمت به على VENDII.",
           "context_news": "وصلتك هذه الرسالة لأنك اخترت استلام أخبار وعروض VENDII. يمكنك الإيقاف في أي وقت.",
           "context_staff": "إشعار داخلي لفريق VENDII.",
           "privacy": "الخصوصية", "terms": "الشروط", "help": "تواصل مع الدعم", "help_url": "mailto:support@vendii.net",
           "powered": "أحد منتجات OpenQCore", "address": "تيرانا، ألبانيا", "rights": "جميع الحقوق محفوظة.",
           "settings": "إعدادات البريد", "unsubscribe": "إلغاء الاشتراك",
           "cant_click": "الزر لا يعمل؟", "copy_link": "انسخ هذا الرابط في المتصفح:",
           "hello": "مرحبًا {name}،", "details": "التفاصيل", "security": "تنبيه أمني", "next": "الخطوات التالية"},
}

# The small label above each email's title.
BADGES: dict[str, dict[str, str]] = {
    "en": {"account": "Account", "security": "Security", "team": "Team", "listing": "Your listing", "message": "Messages",
           "deal": "Offers & deals", "job": "Jobs", "billing": "Billing", "booking": "Booking", "viewing": "Viewing",
           "rental": "Rental", "mediation": "Mediation", "verification": "Verification", "marketing": "Marketing",
           "news": "VENDII news", "search": "Saved search", "code": "Verification code"},
    "sq": {"account": "Llogaria", "security": "Siguria", "team": "Ekipi", "listing": "Njoftimi juaj", "message": "Mesazhe",
           "deal": "Oferta e marrëveshje", "job": "Punë", "billing": "Faturimi", "booking": "Rezervim", "viewing": "Vizitë",
           "rental": "Qira", "mediation": "Ndërmjetësim", "verification": "Verifikim", "marketing": "Marketing",
           "news": "Lajme nga VENDII", "search": "Kërkim i ruajtur", "code": "Kod verifikimi"},
    "it": {"account": "Account", "security": "Sicurezza", "team": "Team", "listing": "Il tuo annuncio", "message": "Messaggi",
           "deal": "Offerte e accordi", "job": "Lavoro", "billing": "Fatturazione", "booking": "Prenotazione", "viewing": "Visita",
           "rental": "Affitto", "mediation": "Mediazione", "verification": "Verifica", "marketing": "Marketing",
           "news": "Novità VENDII", "search": "Ricerca salvata", "code": "Codice di verifica"},
    "ar": {"account": "الحساب", "security": "الأمان", "team": "الفريق", "listing": "إعلانك", "message": "الرسائل",
           "deal": "العروض والصفقات", "job": "الوظائف", "billing": "الفواتير", "booking": "الحجز", "viewing": "المعاينة",
           "rental": "الإيجار", "mediation": "الوساطة", "verification": "التوثيق", "marketing": "التسويق",
           "news": "أخبار VENDII", "search": "بحث محفوظ", "code": "رمز التحقق"},
}

# template -> (badge, tone). Tones are design.TONES.
CATEGORY: dict[str, tuple[str, str]] = {
    "otp": ("code", "cobalt"), "welcome": ("account", "trust"), "security_alert": ("security", "danger"),
    "team_invite": ("team", "cobalt"), "team_joined": ("team", "cobalt"), "team_message": ("team", "cobalt"),
    "new_message": ("message", "cobalt"), "saved_search_match": ("search", "cobalt"),
    "offer_received": ("deal", "signal"), "confirm_needed": ("deal", "signal"), "deal_agreed": ("deal", "trust"),
    "listing_published": ("listing", "trust"), "listing_in_review": ("listing", "signal"),
    "listing_approved": ("listing", "trust"), "listing_approved_promo": ("listing", "trust"),
    "listing_rejected": ("listing", "danger"), "listing_expiring": ("listing", "signal"),
    "listing_expired": ("listing", "danger"), "listing_closed": ("listing", "trust"),
    "listing_verified": ("verification", "trust"), "listing_verification_rejected": ("verification", "danger"),
    "listing_verification_expired": ("verification", "signal"),
    "invoice_issued": ("billing", "signal"), "credit_note_issued": ("billing", "signal"),
    "job_update": ("job", "violet"), "job_application": ("job", "violet"),
    "marketing_banner_live": ("marketing", "violet"), "marketing_delivered": ("marketing", "violet"),
    "news": ("news", "signal"),
}
for _k in ("viewing_requested", "viewing_confirmed", "viewing_rescheduled", "viewing_reminder"):
    CATEGORY[_k] = ("viewing", "teal")
for _k in ("booking_requested", "booking_accepted", "booking_declined", "booking_cancelled", "booking_reminder"):
    CATEGORY[_k] = ("booking", "teal")
for _k in ("application_received", "application_approved", "application_declined", "lease_agreed"):
    CATEGORY[_k] = ("rental", "teal")
for _k in ("mediation_requested", "mediation_accepted", "mediation_declined", "mediation_cancelled", "mediation_completed"):
    CATEGORY[_k] = ("mediation", "violet")
CATEGORY.update(CAR_RENTAL_CATEGORY)
CATEGORY.update(STAY_CATEGORY)
CATEGORY.update(PAYOUT_CATEGORY)

# Labels for the facts card. A detail whose label isn't here is shown with the label as given.
LABELS: dict[str, dict[str, str]] = {
    "en": {"company": "Company", "invited_by": "Invited by", "role": "Role", "work_email": "Work email",
           "expires": "Link valid for", "listing": "Listing", "code": "Reference", "applicant": "Applicant",
           "match": "Match", "status": "Status", "when": "When", "account": "Account", "member": "New member",
           "job": "Job", "visa": "Needs visa sponsorship", "removed_in": "Removed from your list in"},
    "sq": {"company": "Kompania", "invited_by": "Ftuar nga", "role": "Roli", "work_email": "Email-i i punës",
           "expires": "Lidhja vlen", "listing": "Njoftimi", "code": "Referenca", "applicant": "Aplikanti",
           "match": "Përputhja", "status": "Statusi", "when": "Kur", "account": "Llogaria", "member": "Anëtari i ri",
           "job": "Puna", "visa": "Ka nevojë për vizë", "removed_in": "Hiqet nga lista pas"},
    "it": {"company": "Azienda", "invited_by": "Invitato da", "role": "Ruolo", "work_email": "Email di lavoro",
           "expires": "Link valido per", "listing": "Annuncio", "code": "Riferimento", "applicant": "Candidato",
           "match": "Compatibilità", "status": "Stato", "when": "Quando", "account": "Account", "member": "Nuovo membro",
           "job": "Offerta", "visa": "Serve il visto", "removed_in": "Rimosso dalla lista tra"},
    "ar": {"company": "الشركة", "invited_by": "الدعوة من", "role": "الدور", "work_email": "بريد العمل",
           "expires": "صلاحية الرابط", "listing": "الإعلان", "code": "المرجع", "applicant": "المتقدّم",
           "match": "نسبة التطابق", "status": "الحالة", "when": "الوقت", "account": "الحساب", "member": "العضو الجديد",
           "job": "الوظيفة", "visa": "يحتاج كفالة تأشيرة", "removed_in": "يُحذف من قائمتك بعد"},
}

for _lang, _labels in PAYOUT_LABELS.items():
    LABELS.setdefault(_lang, {}).update(_labels)

WORDS: dict[str, dict[str, str]] = {
    "en": {"pending": "Waiting for you", "days": "{n} days", "yes": "Yes", "no": "No", "sold": "Sold", "rented": "Rented"},
    "sq": {"pending": "Në pritje", "days": "{n} ditë", "yes": "Po", "no": "Jo", "sold": "Shitur", "rented": "Dhënë me qira"},
    "it": {"pending": "In attesa", "days": "{n} giorni", "yes": "Sì", "no": "No", "sold": "Venduto", "rented": "Affittato"},
    "ar": {"pending": "بانتظارك", "days": "{n} يوم", "yes": "نعم", "no": "لا", "sold": "تم البيع", "rented": "تم التأجير"},
}

# A team role, as a label in a facts card ("role" details are translated with this when the value is a role key).
ROLES: dict[str, dict[str, str]] = {
    "en": {"owner": "Owner", "admin": "Admin", "manager": "Manager", "agent": "Sales agent", "member": "Team member"},
    "sq": {"owner": "Pronar", "admin": "Administrator", "manager": "Menaxher", "agent": "Agjent shitjesh",
           "member": "Anëtar i ekipit"},
    "it": {"owner": "Titolare", "admin": "Amministratore", "manager": "Responsabile", "agent": "Agente di vendita",
           "member": "Membro del team"},
    "ar": {"owner": "المالك", "admin": "مسؤول", "manager": "مدير", "agent": "مندوب مبيعات", "member": "عضو في الفريق"},
}

# One version of the code email per purpose, picked by params["variant"]; "login" is the plain one in COPY["otp"].
OTP_VARIANTS: dict[str, dict[str, str]] = {
    "en": {"subject.verify_email": "Confirm your email for VENDII: {code}", "title.verify_email": "Confirm your email address",
           "body.verify_email": "Enter this code in VENDII to confirm this address is yours. It expires in 5 minutes.",
           "subject.reset_password": "Reset your VENDII password: {code}", "title.reset_password": "Reset your password",
           "body.reset_password": "Enter this code to choose a new password. It expires in 5 minutes. If you didn't ask for it, "
                                  "your password stays as it is.",
           "subject.verify_business_email": "Verify your work email: {code}", "title.verify_business_email": "Verify your company email",
           "body.verify_business_email": "Enter this code in your business settings to verify this work address for your "
                                         "company on VENDII. It expires in 10 minutes.",
           "notice": "VENDII will never ask you for this code by phone, chat or email. Don't share it with anyone."},
    "sq": {"subject.verify_email": "Konfirmoni email-in për VENDII: {code}", "title.verify_email": "Konfirmoni adresën e email-it",
           "body.verify_email": "Shkruani këtë kod në VENDII për të konfirmuar që adresa është e juaja. Skadon pas 5 minutash.",
           "subject.reset_password": "Rivendosni fjalëkalimin VENDII: {code}", "title.reset_password": "Rivendosni fjalëkalimin",
           "body.reset_password": "Shkruani këtë kod për të zgjedhur një fjalëkalim të ri. Skadon pas 5 minutash. Nëse nuk e "
                                  "kërkuat, fjalëkalimi mbetet siç është.",
           "subject.verify_business_email": "Verifikoni email-in e punës: {code}", "title.verify_business_email": "Verifikoni email-in e kompanisë",
           "body.verify_business_email": "Shkruani këtë kod te cilësimet e biznesit për të verifikuar këtë adresë pune për "
                                         "kompaninë tuaj në VENDII. Skadon pas 10 minutash.",
           "notice": "VENDII nuk do t'jua kërkojë kurrë këtë kod me telefon, chat ose email. Mos ia jepni askujt."},
    "it": {"subject.verify_email": "Conferma la tua email per VENDII: {code}", "title.verify_email": "Conferma il tuo indirizzo email",
           "body.verify_email": "Inserisci questo codice su VENDII per confermare che l'indirizzo è tuo. Scade tra 5 minuti.",
           "subject.reset_password": "Reimposta la password VENDII: {code}", "title.reset_password": "Reimposta la password",
           "body.reset_password": "Inserisci questo codice per scegliere una nuova password. Scade tra 5 minuti. Se non l'hai "
                                  "chiesto, la password resta com'è.",
           "subject.verify_business_email": "Verifica la tua email di lavoro: {code}", "title.verify_business_email": "Verifica l'email aziendale",
           "body.verify_business_email": "Inserisci questo codice nelle impostazioni aziendali per verificare questo indirizzo "
                                         "di lavoro per la tua azienda su VENDII. Scade tra 10 minuti.",
           "notice": "VENDII non ti chiederà mai questo codice per telefono, chat o email. Non condividerlo con nessuno."},
    "ar": {"subject.verify_email": "أكّد بريدك على VENDII: {code}", "title.verify_email": "أكّد عنوان بريدك الإلكتروني",
           "body.verify_email": "أدخل هذا الرمز في VENDII لتأكيد أن هذا العنوان لك. ينتهي خلال 5 دقائق.",
           "subject.reset_password": "إعادة تعيين كلمة مرور VENDII: {code}", "title.reset_password": "إعادة تعيين كلمة المرور",
           "body.reset_password": "أدخل هذا الرمز لاختيار كلمة مرور جديدة. ينتهي خلال 5 دقائق. إن لم تطلبه، تبقى كلمة المرور كما هي.",
           "subject.verify_business_email": "تحقّق من بريد العمل: {code}", "title.verify_business_email": "تحقّق من بريد الشركة",
           "body.verify_business_email": "أدخل هذا الرمز في إعدادات النشاط التجاري للتحقق من عنوان العمل هذا لشركتك على VENDII. "
                                         "ينتهي خلال 10 دقائق.",
           "notice": "لن تطلب منك VENDII هذا الرمز أبدًا عبر الهاتف أو المحادثة أو البريد. لا تشاركه مع أي أحد."},
}

NEW_COPY: dict[str, dict[str, dict[str, str]]] = {
    "welcome": {
        "en": {"subject": "Welcome to VENDII, {name}", "subject.anon": "Welcome to VENDII", "title": "Welcome to VENDII",
               "subtitle": "Homes, cars and jobs in one place",
               "body": "Your account is ready. Search what's for sale, for rent and hiring near you, post a listing in a few "
                       "minutes, and let your own AI agent answer buyers and negotiate for you, within the limits you set.",
               "steps": "Complete your profile so people know who they're dealing with|Post your first listing|"
                        "Save a search and we'll email you when something new matches",
               "cta": "Start exploring", "foot": "Questions? Just reply to this email."},
        "sq": {"subject": "Mirë se vini në VENDII, {name}", "subject.anon": "Mirë se vini në VENDII", "title": "Mirë se vini në VENDII",
               "subtitle": "Prona, makina dhe punë në një vend",
               "body": "Llogaria juaj është gati. Kërkoni çfarë shitet, jepet me qira dhe punësohet pranë jush, publikoni një "
                       "njoftim në pak minuta dhe lëreni agjentin tuaj AI t'u përgjigjet blerësve dhe të negociojë për ju, "
                       "brenda kufijve që vendosni.",
               "steps": "Plotësoni profilin që njerëzit të dinë me kë kanë të bëjnë|Publikoni njoftimin e parë|"
                        "Ruani një kërkim dhe do t'ju shkruajmë kur të dalë diçka e re",
               "cta": "Filloni eksplorimin", "foot": "Pyetje? Thjesht përgjigjuni këtij email-i."},
        "it": {"subject": "Benvenuto su VENDII, {name}", "subject.anon": "Benvenuto su VENDII", "title": "Benvenuto su VENDII",
               "subtitle": "Case, auto e lavoro in un unico posto",
               "body": "Il tuo account è pronto. Cerca cosa è in vendita, in affitto e chi assume vicino a te, pubblica un "
                       "annuncio in pochi minuti e lascia che il tuo agente AI risponda agli acquirenti e tratti per te, "
                       "entro i limiti che scegli.",
               "steps": "Completa il profilo così le persone sanno con chi trattano|Pubblica il tuo primo annuncio|"
                        "Salva una ricerca e ti scriveremo quando arriva qualcosa di nuovo",
               "cta": "Inizia a esplorare", "foot": "Domande? Rispondi pure a questa email."},
        "ar": {"subject": "أهلًا بك في VENDII يا {name}", "subject.anon": "أهلًا بك في VENDII", "title": "أهلًا بك في VENDII",
               "subtitle": "العقارات والسيارات والوظائف في مكان واحد",
               "body": "حسابك جاهز. ابحث عمّا يُباع ويُؤجَّر ومن يوظّف بالقرب منك، وانشر إعلانك في دقائق، واترك وكيلك "
                       "الذكي يرد على المشترين ويفاوض نيابة عنك ضمن الحدود التي تحددها.",
               "steps": "أكمل ملفك الشخصي ليعرف الناس مع من يتعاملون|انشر إعلانك الأول|"
                        "احفظ بحثًا وسنراسلك عندما يظهر شيء جديد يطابقه",
               "cta": "ابدأ التصفح", "foot": "لديك سؤال؟ ردّ على هذه الرسالة."},
    },
    "security_alert": {
        "en": {"subject": "Security alert for your VENDII account", "title": "Something changed on your account",
               "body": "There was a security change on your VENDII account.", "cta": "Review your security",
               "notice": "If this wasn't you, reset your password now and turn on two-step sign-in in Security.",
               "subject.password_changed": "Your VENDII password was changed", "title.password_changed": "Your password was changed",
               "body.password_changed": "The password on your VENDII account was just reset. If this was you, there's nothing to do.",
               "subject.mfa_on": "Two-step sign-in is on", "title.mfa_on": "Two-step sign-in is now on",
               "body.mfa_on": "From now on, signing in to VENDII also asks for a code from your authenticator app. Keep your "
                              "recovery codes somewhere safe: each one gets you in once if you lose your phone.",
               "subject.recovery_code_used": "A recovery code was used on your VENDII account",
               "title.recovery_code_used": "A recovery code was used",
               "body.recovery_code_used": "Someone signed in to your VENDII account with one of your recovery codes. Each code "
                                          "works only once, so it can't be used again.",
               "subject.session_reuse": "We signed you out to protect your account",
               "title.session_reuse": "We signed you out on your devices",
               "body.session_reuse": "A sign-in key for your account was used twice, which can mean someone copied it. We "
                                     "closed those sessions. Sign in again to carry on."},
        "sq": {"subject": "Njoftim sigurie për llogarinë tuaj VENDII", "title": "Diçka ndryshoi në llogarinë tuaj",
               "body": "Pati një ndryshim sigurie në llogarinë tuaj VENDII.", "cta": "Kontrolloni sigurinë",
               "notice": "Nëse nuk ishit ju, rivendosni fjalëkalimin tani dhe aktivizoni hyrjen me dy hapa te Siguria.",
               "subject.password_changed": "Fjalëkalimi juaj VENDII u ndryshua", "title.password_changed": "Fjalëkalimi juaj u ndryshua",
               "body.password_changed": "Fjalëkalimi i llogarisë suaj VENDII sapo u rivendos. Nëse ishit ju, nuk ka asgjë për të bërë.",
               "subject.mfa_on": "Hyrja me dy hapa është aktive", "title.mfa_on": "Hyrja me dy hapa tani është aktive",
               "body.mfa_on": "Tani e tutje, hyrja në VENDII kërkon edhe një kod nga aplikacioni i vërtetimit. Mbajini kodet e "
                              "rikuperimit në një vend të sigurt: secili ju fut një herë nëse humbisni telefonin.",
               "subject.recovery_code_used": "U përdor një kod rikuperimi në llogarinë tuaj VENDII",
               "title.recovery_code_used": "U përdor një kod rikuperimi",
               "body.recovery_code_used": "Dikush hyri në llogarinë tuaj VENDII me një nga kodet e rikuperimit. Çdo kod vlen vetëm "
                                          "një herë, ndaj nuk mund të përdoret më.",
               "subject.session_reuse": "Ju nxorëm nga llogaria për ta mbrojtur",
               "title.session_reuse": "Ju nxorëm nga pajisjet tuaja",
               "body.session_reuse": "Një çelës hyrjeje i llogarisë suaj u përdor dy herë, që mund të thotë se dikush e kopjoi. "
                                     "I mbyllëm ato sesione. Hyni sërish për të vazhduar."},
        "it": {"subject": "Avviso di sicurezza per il tuo account VENDII", "title": "Qualcosa è cambiato nel tuo account",
               "body": "C'è stata una modifica di sicurezza sul tuo account VENDII.", "cta": "Controlla la sicurezza",
               "notice": "Se non sei stato tu, reimposta subito la password e attiva l'accesso in due passaggi in Sicurezza.",
               "subject.password_changed": "La tua password VENDII è stata cambiata", "title.password_changed": "La tua password è stata cambiata",
               "body.password_changed": "La password del tuo account VENDII è stata appena reimpostata. Se sei stato tu, non devi fare nulla.",
               "subject.mfa_on": "L'accesso in due passaggi è attivo", "title.mfa_on": "L'accesso in due passaggi ora è attivo",
               "body.mfa_on": "D'ora in poi, l'accesso a VENDII chiede anche un codice dalla tua app di autenticazione. Conserva i "
                              "codici di recupero in un posto sicuro: ognuno ti fa entrare una volta se perdi il telefono.",
               "subject.recovery_code_used": "È stato usato un codice di recupero sul tuo account VENDII",
               "title.recovery_code_used": "È stato usato un codice di recupero",
               "body.recovery_code_used": "Qualcuno è entrato nel tuo account VENDII con uno dei codici di recupero. Ogni codice "
                                          "vale una sola volta, quindi non può essere riusato.",
               "subject.session_reuse": "Ti abbiamo disconnesso per proteggere l'account",
               "title.session_reuse": "Ti abbiamo disconnesso dai tuoi dispositivi",
               "body.session_reuse": "Una chiave di accesso del tuo account è stata usata due volte, il che può voler dire che "
                                     "qualcuno l'ha copiata. Abbiamo chiuso quelle sessioni. Accedi di nuovo per continuare."},
        "ar": {"subject": "تنبيه أمني لحسابك على VENDII", "title": "حدث تغيير في حسابك",
               "body": "حدث تغيير أمني في حسابك على VENDII.", "cta": "مراجعة الأمان",
               "notice": "إن لم تكن أنت، أعد تعيين كلمة المرور الآن وفعّل الدخول بخطوتين من صفحة الأمان.",
               "subject.password_changed": "تم تغيير كلمة مرور VENDII", "title.password_changed": "تم تغيير كلمة المرور",
               "body.password_changed": "أُعيد تعيين كلمة مرور حسابك على VENDII للتو. إن كنت أنت، فلا داعي لأي إجراء.",
               "subject.mfa_on": "تم تفعيل الدخول بخطوتين", "title.mfa_on": "الدخول بخطوتين مفعّل الآن",
               "body.mfa_on": "من الآن، سيطلب الدخول إلى VENDII أيضًا رمزًا من تطبيق المصادقة. احفظ رموز الاسترداد في مكان "
                              "آمن: كل رمز يدخلك مرة واحدة إذا فقدت هاتفك.",
               "subject.recovery_code_used": "تم استخدام رمز استرداد في حسابك على VENDII",
               "title.recovery_code_used": "تم استخدام رمز استرداد",
               "body.recovery_code_used": "دخل شخص إلى حسابك على VENDII بأحد رموز الاسترداد. كل رمز يعمل مرة واحدة فقط، "
                                          "فلا يمكن استخدامه مجددًا.",
               "subject.session_reuse": "سجّلنا خروجك لحماية حسابك",
               "title.session_reuse": "سجّلنا خروجك من أجهزتك",
               "body.session_reuse": "استُخدم مفتاح دخول لحسابك مرتين، وقد يعني ذلك أن أحدًا نسخه. أغلقنا تلك الجلسات. "
                                     "سجّل الدخول مجددًا للمتابعة."},
    },
    "listing_closed": {
        "en": {"subject": "“{title}” is marked as sold", "title": "Congratulations on the sale",
               "body": "“{title}” is off search now, and buyers can no longer start new chats about it. It stays in your "
                       "listings for {days} days so you can look back at it, then it's removed for good.",
               "cta": "See my listings",
               "subject.rented": "“{title}” is marked as rented", "title.rented": "Congratulations, it's rented",
               "body.rented": "“{title}” is off search now, and nobody can start new chats about it. It stays in your "
                              "listings for {days} days so you can look back at it, then it's removed for good."},
        "sq": {"subject": "“{title}” u shënua si e shitur", "title": "Urime për shitjen",
               "body": "“{title}” nuk shfaqet më në kërkim dhe blerësit nuk mund të nisin biseda të reja për të. Mbetet te "
                       "njoftimet tuaja {days} ditë që ta shihni, pastaj hiqet përfundimisht.",
               "cta": "Shiko njoftimet e mia",
               "subject.rented": "“{title}” u shënua si e dhënë me qira", "title.rented": "Urime, u dha me qira",
               "body.rented": "“{title}” nuk shfaqet më në kërkim dhe askush nuk mund të nisë biseda të reja për të. Mbetet "
                              "te njoftimet tuaja {days} ditë që ta shihni, pastaj hiqet përfundimisht."},
        "it": {"subject": "“{title}” è segnato come venduto", "title": "Congratulazioni per la vendita",
               "body": "“{title}” non compare più nelle ricerche e gli acquirenti non possono aprire nuove chat. Resta tra i "
                       "tuoi annunci per {days} giorni, poi viene rimosso definitivamente.",
               "cta": "Vedi i miei annunci",
               "subject.rented": "“{title}” è segnato come affittato", "title.rented": "Congratulazioni, è affittato",
               "body.rented": "“{title}” non compare più nelle ricerche e nessuno può aprire nuove chat. Resta tra i tuoi "
                              "annunci per {days} giorni, poi viene rimosso definitivamente."},
        "ar": {"subject": "تم تعليم «{title}» كمُباع", "title": "مبروك على البيع",
               "body": "لم يعد «{title}» يظهر في البحث، ولا يستطيع المشترون بدء محادثات جديدة عنه. يبقى في إعلاناتك "
                       "{days} يومًا لتعود إليه، ثم يُحذف نهائيًا.",
               "cta": "عرض إعلاناتي",
               "subject.rented": "تم تعليم «{title}» كمُؤجَّر", "title.rented": "مبروك، تم التأجير",
               "body.rented": "لم يعد «{title}» يظهر في البحث، ولا يستطيع أحد بدء محادثات جديدة عنه. يبقى في إعلاناتك "
                              "{days} يومًا لتعود إليه، ثم يُحذف نهائيًا."},
    },
    "job_application": {
        "en": {"subject": "New applicant for {title}: {name}", "title": "{name} applied for “{title}”",
               "body": "Their CV, answers to your questions and how well they match are in your hiring board. You can "
                       "write to them in the chat that came with the application.", "cta": "Review the application"},
        "sq": {"subject": "Aplikant i ri për {title}: {name}", "title": "{name} aplikoi për “{title}”",
               "body": "CV-ja, përgjigjet e pyetjeve dhe sa përputhet janë te paneli i punësimit. Mund t'i shkruani në "
                       "bisedën që erdhi me aplikimin.", "cta": "Shiko aplikimin"},
        "it": {"subject": "Nuovo candidato per {title}: {name}", "title": "{name} si è candidato per “{title}”",
               "body": "Il CV, le risposte alle tue domande e la compatibilità sono nella tua bacheca assunzioni. Puoi "
                       "scrivergli nella chat arrivata con la candidatura.", "cta": "Vedi la candidatura"},
        "ar": {"subject": "متقدّم جديد على {title}: {name}", "title": "تقدّم {name} لوظيفة «{title}»",
               "body": "سيرته الذاتية وإجاباته على أسئلتك ونسبة تطابقه موجودة في لوحة التوظيف. يمكنك مراسلته في "
                       "المحادثة التي وصلت مع الطلب.", "cta": "مراجعة الطلب"},
    },
    "team_joined": {
        "en": {"subject": "{name} joined {company} on VENDII", "title": "{name} joined your team",
               "body": "{name} accepted the invitation and is now on {company}'s team. You can change their role or "
                       "groups from your team page.", "cta": "Manage the team"},
        "sq": {"subject": "{name} u bashkua me {company} në VENDII", "title": "{name} u bashkua me ekipin tuaj",
               "body": "{name} pranoi ftesën dhe tani është në ekipin e {company}. Mund t'ia ndryshoni rolin ose grupet "
                       "nga faqja e ekipit.", "cta": "Menaxho ekipin"},
        "it": {"subject": "{name} è entrato in {company} su VENDII", "title": "{name} è entrato nel tuo team",
               "body": "{name} ha accettato l'invito e ora fa parte del team di {company}. Puoi cambiare ruolo o gruppi "
                       "dalla pagina del team.", "cta": "Gestisci il team"},
        "ar": {"subject": "انضم {name} إلى {company} على VENDII", "title": "انضم {name} إلى فريقك",
               "body": "قبل {name} الدعوة وأصبح ضمن فريق {company}. يمكنك تغيير دوره أو مجموعاته من صفحة الفريق.",
               "cta": "إدارة الفريق"},
    },
}

# Extra parts for templates that already existed.
EXTRA_PARTS: dict[str, dict[str, dict[str, str]]] = {
    "team_invite": {
        "en": {"notice": "This invitation is for this email address only and can be accepted once. It waits for you for 7 days, even if you create your account later."},
        "sq": {"notice": "Kjo ftesë vlen vetëm për këtë adresë email-i dhe mund të pranohet një herë. Ju pret 7 ditë, edhe nëse e krijoni llogarinë më vonë."},
        "it": {"notice": "Questo invito vale solo per questo indirizzo email e si può accettare una volta. Ti aspetta per 7 giorni, anche se crei l'account più tardi."},
        "ar": {"notice": "هذه الدعوة لهذا البريد فقط ويمكن قبولها مرة واحدة، وتنتظرك 7 أيام حتى لو أنشأت حسابك لاحقًا."},
    },
}

# Who each kind of email comes from (config: mail_from_<sender>). Anything not listed: mail_from (no-reply).
SENDER: dict[str, str] = {
    "security_alert": "security",
    "invoice_issued": "billing", "credit_note_issued": "billing",
    "team_invite": "team", "team_joined": "team", "team_message": "team",
    "mediation_requested": "support", "mediation_accepted": "support", "mediation_declined": "support",
    "mediation_cancelled": "support", "mediation_completed": "support",
    "marketing_banner_live": "support", "marketing_delivered": "support", "welcome": "support",
    "news": "news",
}
