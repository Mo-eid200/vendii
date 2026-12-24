"""Email copy for the bookings ledger, in every language (same shape as notify.templates.COPY).

Parameters: {code} the booking code, {title} the listing, {amount} what the customer paid, {gateway} the card
gateway's fee, {fee} VENDII's fee, {net} what the merchant receives or owes, {due} the date it falls due.
The facts card under each mail shows the full breakdown.
"""

from __future__ import annotations

COPY: dict[str, dict[str, dict[str, str]]] = {
    "payout_card_booked": {
        "en": {"subject": "New booking paid by card: {title}", "title": "{amount} paid for “{title}”",
               "body": "Booking {code}. After the card gateway's fee ({gateway}) and VENDII's fee ({fee}) you receive {net}, paid out once the booking is over.",
               "cta": "See your payments"},
        "sq": {"subject": "Rezervim i ri i paguar me kartë: {title}", "title": "{amount} u paguan për “{title}”",
               "body": "Rezervimi {code}. Pas tarifës së portës së pagesave ({gateway}) dhe tarifës së VENDII ({fee}) merrni {net}, që paguhen pasi të mbarojë rezervimi.",
               "cta": "Shikoni pagesat"},
        "ar": {"subject": "حجز جديد مدفوع بالبطاقة: {title}", "title": "تم دفع {amount} مقابل «{title}»",
               "body": "الحجز {code}. بعد رسوم بوابة الدفع ({gateway}) وعمولة VENDII ({fee}) تستلم {net}، ويُحوَّل المبلغ بعد انتهاء الحجز.",
               "cta": "عرض المدفوعات"},
        "it": {"subject": "Nuova prenotazione pagata con carta: {title}", "title": "{amount} pagati per “{title}”",
               "body": "Prenotazione {code}. Dopo la commissione del gateway ({gateway}) e quella di VENDII ({fee}) ricevi {net}, versati a prenotazione conclusa.",
               "cta": "Vedi i pagamenti"},
    },
    "payout_cash_booked": {
        "en": {"subject": "New cash booking: {title}", "title": "“{title}” is booked, paid in cash",
               "body": "Booking {code}: the customer pays you {amount} in cash. VENDII's fee of {fee} is due from you once the booking is over.",
               "cta": "See your payments"},
        "sq": {"subject": "Rezervim i ri me para në dorë: {title}", "title": "“{title}” u rezervua, me para në dorë",
               "body": "Rezervimi {code}: klienti ju paguan {amount} në dorë. Tarifa e VENDII prej {fee} paguhet nga ju pasi të mbarojë rezervimi.",
               "cta": "Shikoni pagesat"},
        "ar": {"subject": "حجز نقدي جديد: {title}", "title": "تم حجز «{title}» بالدفع نقدًا",
               "body": "الحجز {code}: يدفع لك العميل {amount} نقدًا. عمولة VENDII البالغة {fee} مستحقة عليك بعد انتهاء الحجز.",
               "cta": "عرض المدفوعات"},
        "it": {"subject": "Nuova prenotazione in contanti: {title}", "title": "“{title}” prenotata, pagamento in contanti",
               "body": "Prenotazione {code}: il cliente ti paga {amount} in contanti. La commissione VENDII di {fee} è dovuta da te a prenotazione conclusa.",
               "cta": "Vedi i pagamenti"},
    },
    "payout_due": {
        "en": {"subject": "Payout scheduled: {net} for {title}", "title": "{net} will be paid to you by {due}",
               "body": "Booking {code} is over. The amount after the gateway's and VENDII's fees is on its way, within the payout period.",
               "cta": "See your payments"},
        "sq": {"subject": "Pagesa u planifikua: {net} për {title}", "title": "{net} do t'ju paguhen deri më {due}",
               "body": "Rezervimi {code} mbaroi. Shuma pas tarifave të portës dhe të VENDII është në rrugë, brenda afatit të pagesës.",
               "cta": "Shikoni pagesat"},
        "ar": {"subject": "تمت جدولة التحويل: {net} عن {title}", "title": "سيُحوَّل لك {net} بحلول {due}",
               "body": "انتهى الحجز {code}. المبلغ بعد رسوم البوابة وعمولة VENDII في طريقه إليك خلال مدة التحويل.",
               "cta": "عرض المدفوعات"},
        "it": {"subject": "Pagamento programmato: {net} per {title}", "title": "{net} ti saranno versati entro il {due}",
               "body": "La prenotazione {code} è conclusa. L'importo al netto delle commissioni del gateway e di VENDII arriva entro i tempi di pagamento.",
               "cta": "Vedi i pagamenti"},
    },
    "payout_fee_owed": {
        "en": {"subject": "VENDII fee due: {fee} for {title}", "title": "VENDII's fee of {fee} is due by {due}",
               "body": "Booking {code} was paid to you in cash ({amount}). The fee can be settled with VENDII or taken from your next card payout.",
               "cta": "See your payments"},
        "sq": {"subject": "Tarifa e VENDII për t'u paguar: {fee} për {title}", "title": "Tarifa e VENDII prej {fee} paguhet deri më {due}",
               "body": "Rezervimi {code} ju u pagua në dorë ({amount}). Tarifa mund të shlyhet me VENDII ose të mbahet nga pagesa juaj e radhës me kartë.",
               "cta": "Shikoni pagesat"},
        "ar": {"subject": "عمولة VENDII مستحقة: {fee} عن {title}", "title": "عمولة VENDII البالغة {fee} مستحقة بحلول {due}",
               "body": "دُفع لك الحجز {code} نقدًا ({amount}). يمكن تسوية العمولة مع VENDII أو خصمها من تحويلك القادم بالبطاقة.",
               "cta": "عرض المدفوعات"},
        "it": {"subject": "Commissione VENDII dovuta: {fee} per {title}", "title": "La commissione VENDII di {fee} è dovuta entro il {due}",
               "body": "La prenotazione {code} ti è stata pagata in contanti ({amount}). Puoi saldarla con VENDII o trattenerla dal prossimo pagamento con carta.",
               "cta": "Vedi i pagamenti"},
    },
}

# The icon group and tone of each notification in the app.
CATEGORY: dict[str, tuple[str, str]] = {k: ("billing", "trust") for k in (
    "payout_card_booked", "payout_cash_booked", "payout_due", "payout_fee_owed", "payout_paid", "payout_cancelled")}

# Labels of the facts card under each mail.
LABELS: dict[str, dict[str, str]] = {
    "en": {"booking_amount": "Booking amount", "gateway_fee": "Card gateway fee", "vendii_fee": "VENDII fee",
           "you_receive": "You receive", "paid_in_cash": "Paid to you in cash", "vendii_fee_owed": "VENDII fee you owe",
           "due_on": "Due by"},
    "sq": {"booking_amount": "Shuma e rezervimit", "gateway_fee": "Tarifa e portës së kartës", "vendii_fee": "Tarifa e VENDII",
           "you_receive": "Merrni", "paid_in_cash": "Ju paguan në dorë", "vendii_fee_owed": "Tarifa e VENDII që detyroheni",
           "due_on": "Deri më"},
    "ar": {"booking_amount": "مبلغ الحجز", "gateway_fee": "رسوم بوابة البطاقة", "vendii_fee": "عمولة VENDII",
           "you_receive": "تستلم", "paid_in_cash": "دُفع لك نقدًا", "vendii_fee_owed": "عمولة VENDII المستحقة عليك",
           "due_on": "الاستحقاق بحلول"},
    "it": {"booking_amount": "Importo della prenotazione", "gateway_fee": "Commissione del gateway", "vendii_fee": "Commissione VENDII",
           "you_receive": "Ricevi", "paid_in_cash": "Pagato a te in contanti", "vendii_fee_owed": "Commissione VENDII dovuta",
           "due_on": "Entro il"},
}
