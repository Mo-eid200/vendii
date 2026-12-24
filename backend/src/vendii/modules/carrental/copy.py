"""Email copy for car rentals, in every language (same shape as notify.templates.COPY: template -> language -> part).

Parameters: {title} the car's listing title, {code} the booking code, {dates} pick-up – return.
"""

from __future__ import annotations

COPY: dict[str, dict[str, dict[str, str]]] = {
    "car_rental_requested": {
        "en": {"subject": "New rental request: {title}", "title": "Someone wants to rent “{title}”",
               "body": "Dates: {dates}. Accept or decline it before it lapses.", "cta": "Answer the request"},
        "sq": {"subject": "Kërkesë e re për qira: {title}", "title": "Dikush dëshiron të marrë me qira “{title}”",
               "body": "Datat: {dates}. Pranojeni ose refuzojeni para se të skadojë.", "cta": "Përgjigjuni kërkesës"},
        "ar": {"subject": "طلب إيجار جديد: {title}", "title": "شخص يريد استئجار «{title}»",
               "body": "المواعيد: {dates}. اقبل الطلب أو ارفضه قبل انتهاء مهلته.", "cta": "الرد على الطلب"},
        "it": {"subject": "Nuova richiesta di noleggio: {title}", "title": "Qualcuno vuole noleggiare “{title}”",
               "body": "Date: {dates}. Accetta o rifiuta prima che scada.", "cta": "Rispondi alla richiesta"},
    },
    "car_rental_booked": {
        "en": {"subject": "New booking: {title}", "title": "“{title}” is booked",
               "body": "Dates: {dates}. Booking {code}. Get the car ready for pick-up.", "cta": "See the booking"},
        "sq": {"subject": "Rezervim i ri: {title}", "title": "“{title}” u rezervua",
               "body": "Datat: {dates}. Rezervimi {code}. Përgatitni makinën për marrje.", "cta": "Shiko rezervimin"},
        "ar": {"subject": "حجز جديد: {title}", "title": "تم حجز «{title}»",
               "body": "المواعيد: {dates}. رقم الحجز {code}. جهّز السيارة للاستلام.", "cta": "عرض الحجز"},
        "it": {"subject": "Nuova prenotazione: {title}", "title": "“{title}” è prenotata",
               "body": "Date: {dates}. Prenotazione {code}. Prepara l'auto per il ritiro.", "cta": "Vedi la prenotazione"},
    },
    "car_rental_confirmed": {
        "en": {"subject": "Your rental is confirmed: {title}", "title": "Your rental of “{title}” is confirmed",
               "body": "Dates: {dates}. Booking {code}. Bring your driving licence and ID to pick-up.",
               "cta": "See your rental"},
        "sq": {"subject": "Qiraja juaj u konfirmua: {title}", "title": "Qiraja e “{title}” u konfirmua",
               "body": "Datat: {dates}. Rezervimi {code}. Merrni me vete patentën dhe ID-në kur ta merrni.",
               "cta": "Shiko qiranë"},
        "ar": {"subject": "تم تأكيد إيجارك: {title}", "title": "تم تأكيد إيجار «{title}»",
               "body": "المواعيد: {dates}. رقم الحجز {code}. أحضر رخصة القيادة والهوية عند الاستلام.", "cta": "عرض الإيجار"},
        "it": {"subject": "Il tuo noleggio è confermato: {title}", "title": "Il noleggio di “{title}” è confermato",
               "body": "Date: {dates}. Prenotazione {code}. Porta patente e documento al ritiro.", "cta": "Vedi il noleggio"},
    },
    "car_rental_accepted_pay": {
        "en": {"subject": "Accepted: pay to hold {title}", "title": "Your request for “{title}” was accepted",
               "body": "Dates: {dates}. Pay by card to hold the car; if you don't, it's released.", "cta": "Pay now"},
        "sq": {"subject": "U pranua: paguani për të mbajtur {title}", "title": "Kërkesa për “{title}” u pranua",
               "body": "Datat: {dates}. Paguani me kartë për ta mbajtur makinën; përndryshe lirohet.", "cta": "Paguaj tani"},
        "ar": {"subject": "تم القبول: ادفع لحجز {title}", "title": "تم قبول طلبك لـ«{title}»",
               "body": "المواعيد: {dates}. ادفع بالبطاقة لتثبيت السيارة لك، وإلا يُلغى الحجز.", "cta": "ادفع الآن"},
        "it": {"subject": "Accettata: paga per bloccare {title}", "title": "La tua richiesta per “{title}” è accettata",
               "body": "Date: {dates}. Paga con carta per bloccare l'auto, altrimenti viene liberata.", "cta": "Paga ora"},
    },
    "car_rental_declined": {
        "en": {"subject": "Rental request declined: {title}", "title": "Your request for “{title}” was declined",
               "body": "Dates: {dates}. Other cars may be free at those times.", "cta": "Find another car"},
        "sq": {"subject": "Kërkesa për qira u refuzua: {title}", "title": "Kërkesa për “{title}” u refuzua",
               "body": "Datat: {dates}. Makina të tjera mund të jenë të lira në ato data.", "cta": "Gjeni një makinë tjetër"},
        "ar": {"subject": "تم رفض طلب الإيجار: {title}", "title": "تم رفض طلبك لـ«{title}»",
               "body": "المواعيد: {dates}. قد تجد سيارات أخرى متاحة في المواعيد نفسها.", "cta": "ابحث عن سيارة أخرى"},
        "it": {"subject": "Richiesta di noleggio rifiutata: {title}", "title": "La tua richiesta per “{title}” è stata rifiutata",
               "body": "Date: {dates}. Altre auto potrebbero essere libere in quelle date.", "cta": "Trova un'altra auto"},
    },
    "car_rental_cancelled": {
        "en": {"subject": "Rental cancelled: {title}", "title": "A rental of “{title}” was cancelled",
               "body": "Booking {code}, {dates}. Any refund follows the cancellation policy.", "cta": "See the details"},
        "sq": {"subject": "Qiraja u anulua: {title}", "title": "Një qira e “{title}” u anulua",
               "body": "Rezervimi {code}, {dates}. Rimbursimi ndjek politikën e anulimit.", "cta": "Shiko detajet"},
        "ar": {"subject": "تم إلغاء الإيجار: {title}", "title": "تم إلغاء إيجار «{title}»",
               "body": "الحجز {code}، {dates}. يتم أي استرداد وفق سياسة الإلغاء.", "cta": "عرض التفاصيل"},
        "it": {"subject": "Noleggio annullato: {title}", "title": "Un noleggio di “{title}” è stato annullato",
               "body": "Prenotazione {code}, {dates}. L'eventuale rimborso segue la politica di cancellazione.",
               "cta": "Vedi i dettagli"},
    },
    "car_rental_disputed": {
        "en": {"subject": "A problem was reported: {title}", "title": "A problem was reported on “{title}”",
               "body": "Booking {code}. Our team looks at it with both of you.", "cta": "See the report"},
        "sq": {"subject": "U raportua një problem: {title}", "title": "U raportua një problem për “{title}”",
               "body": "Rezervimi {code}. Ekipi ynë e shqyrton me të dy palët.", "cta": "Shiko raportin"},
        "ar": {"subject": "تم الإبلاغ عن مشكلة: {title}", "title": "تم الإبلاغ عن مشكلة في «{title}»",
               "body": "الحجز {code}. سيراجعها فريقنا مع الطرفين.", "cta": "عرض البلاغ"},
        "it": {"subject": "È stato segnalato un problema: {title}", "title": "Segnalato un problema su “{title}”",
               "body": "Prenotazione {code}. Il nostro team lo esamina con entrambi.", "cta": "Vedi la segnalazione"},
    },
    "car_rental_pickup_reminder": {
        "en": {"subject": "Pick-up tomorrow: {title}", "title": "“{title}” is picked up soon",
               "body": "{dates}. Booking {code}.", "cta": "See the rental"},
        "sq": {"subject": "Marrja nesër: {title}", "title": "“{title}” merret së shpejti",
               "body": "{dates}. Rezervimi {code}.", "cta": "Shiko qiranë"},
        "ar": {"subject": "الاستلام غدًا: {title}", "title": "موعد استلام «{title}» يقترب",
               "body": "{dates}. رقم الحجز {code}.", "cta": "عرض الإيجار"},
        "it": {"subject": "Ritiro domani: {title}", "title": "“{title}” si ritira a breve",
               "body": "{dates}. Prenotazione {code}.", "cta": "Vedi il noleggio"},
    },
    "car_rental_overdue": {
        "en": {"subject": "Car not returned yet: {title}", "title": "“{title}” was due back",
               "body": "Booking {code}, {dates}. Late return costs a late fee; let the other side know.",
               "cta": "See the rental"},
        "sq": {"subject": "Makina nuk është kthyer ende: {title}", "title": "“{title}” duhej kthyer",
               "body": "Rezervimi {code}, {dates}. Kthimi me vonesë ka tarifë; njoftoni palën tjetër.",
               "cta": "Shiko qiranë"},
        "ar": {"subject": "لم تُرجع السيارة بعد: {title}", "title": "فات موعد إرجاع «{title}»",
               "body": "الحجز {code}، {dates}. على التأخير غرامة؛ أبلغ الطرف الآخر.", "cta": "عرض الإيجار"},
        "it": {"subject": "Auto non ancora restituita: {title}", "title": "“{title}” doveva essere restituita",
               "body": "Prenotazione {code}, {dates}. Il ritardo ha un costo; avvisa l'altra parte.",
               "cta": "Vedi il noleggio"},
    },
}

# The icon group and tone of each notification in the app.
CATEGORY: dict[str, tuple[str, str]] = {k: ("booking", "teal") for k in (
    "car_rental_requested", "car_rental_booked", "car_rental_confirmed", "car_rental_accepted_pay",
    "car_rental_declined", "car_rental_cancelled", "car_rental_paid", "car_rental_picked_up", "car_rental_returned",
    "car_rental_driver", "car_rental_disputed", "car_rental_expired", "car_rental_pickup_reminder",
    "car_rental_return_reminder", "car_rental_overdue")}
