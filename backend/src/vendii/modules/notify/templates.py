"""Transactional email templates: short localized copy inside one branded layout (design.py), RTL for Arabic.

Kept in code (not a template engine): every string is escaped by the design blocks. The layout itself is
emails/layout.html. Copy can be overridden per language from the dashboard: namespace "emails", key
"<template>.<part>" (parts: subject, title, subtitle, body, steps, cta, notice, foot; "<part>.<variant>" too).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from vendii.modules.carrental.copy import COPY as CAR_RENTAL_COPY
from vendii.modules.notify import design
from vendii.modules.notify.copy_more import (
    BADGES,
    CATEGORY,
    CHROME,
    EXTRA_PARTS,
    LABELS,
    NEW_COPY,
    OTP_VARIANTS,
    ROLES,
)
from vendii.modules.payouts.copy import COPY as PAYOUT_COPY
from vendii.modules.stays.copy import COPY as STAY_COPY

RTL = {"ar"}

COPY: dict[str, dict[str, dict[str, str]]] = {
    "team_invite": {
        # Sent to a colleague's work address; accepting it proves the address and puts them on the business's team.
        # Works with or without an account: the join page signs them in, or opens a free account, then joins them.
        "en": {"subject": "{inviter} invited you to join {company} on VENDII", "title": "You're invited to join {company}",
               "hero": "{inviter} invited you to the team as {role}",
               "body": "Accept to join {company}'s team on VENDII with your email {email}. Already on VENDII? "
                       "Sign in and you're in. New here? Create your free account in a minute and you join the team "
                       "right after.",
               "steps": "Press Accept the invitation|Sign in, or create your free VENDII account|You're on the team, "
                        "ready to post and answer for {company}",
               "cta": "Accept the invitation", "foot": "If you don't work at {company}, ignore this email."},
        "sq": {"subject": "{inviter} ju ftoi të bashkoheni me {company} në VENDII", "title": "Jeni të ftuar në {company}",
               "hero": "{inviter} ju ftoi në ekip si {role}",
               "body": "Pranoni për t'u bashkuar me ekipin e {company} në VENDII me email-in tuaj {email}. "
                       "Keni llogari? Hyni dhe jeni brenda. Të rinj këtu? Krijoni llogarinë falas për një minutë dhe "
                       "bashkoheni me ekipin menjëherë pas saj.",
               "steps": "Shtypni Prano ftesën|Hyni, ose krijoni llogarinë tuaj falas në VENDII|Jeni në ekip, gati të "
                        "publikoni dhe të përgjigjeni për {company}",
               "cta": "Prano ftesën", "foot": "Nëse nuk punoni në {company}, injorojeni këtë email."},
        "it": {"subject": "{inviter} ti ha invitato a unirti a {company} su VENDII", "title": "Sei invitato in {company}",
               "hero": "{inviter} ti ha invitato nel team come {role}",
               "body": "Accetta per entrare nel team di {company} su VENDII con la tua email {email}. "
                       "Hai già un account? Accedi e sei dentro. Nuovo su VENDII? Crea il tuo account gratuito in un "
                       "minuto ed entri nel team subito dopo.",
               "steps": "Premi Accetta l'invito|Accedi, o crea il tuo account VENDII gratuito|Sei nel team, pronto a "
                        "pubblicare e rispondere per {company}",
               "cta": "Accetta l'invito", "foot": "Se non lavori in {company}, ignora questa email."},
        "ar": {"subject": "دعاك {inviter} للانضمام إلى {company} على VENDII", "title": "أنت مدعو للانضمام إلى {company}",
               "hero": "دعاك {inviter} إلى الفريق بصفة {role}",
               "body": "اقبل الدعوة لتنضم إلى فريق {company} على VENDII ببريدك {email}. لديك حساب؟ سجّل الدخول "
                       "وتنضم فورًا. جديد على VENDII؟ أنشئ حسابك المجاني في دقيقة وتنضم إلى الفريق مباشرة بعدها.",
               "steps": "اضغط «قبول الدعوة»|سجّل الدخول، أو أنشئ حسابك المجاني على VENDII|أنت الآن في الفريق، جاهز "
                        "للنشر والرد باسم {company}",
               "cta": "قبول الدعوة", "foot": "إن لم تكن تعمل في {company}، تجاهل هذه الرسالة."},
    },
    "otp": {
        "en": {"subject": "Your VENDII code: {code}", "title": "Your sign-in code",
               "body": "Enter this code to continue. It expires in 5 minutes.", "foot": "If you did not ask for it, ignore this email."},
        "sq": {"subject": "Kodi juaj VENDII: {code}", "title": "Kodi juaj i hyrjes",
               "body": "Shkruani këtë kod për të vazhduar. Skadon pas 5 minutash.", "foot": "Nëse nuk e kërkuat, injorojeni këtë email."},
        "it": {"subject": "Il tuo codice VENDII: {code}", "title": "Il tuo codice di accesso",
               "body": "Inserisci questo codice per continuare. Scade tra 5 minuti.", "foot": "Se non l'hai richiesto, ignora questa email."},
        "ar": {"subject": "رمز VENDII الخاص بك: {code}", "title": "رمز الدخول",
               "body": "أدخل هذا الرمز للمتابعة. ينتهي خلال 5 دقائق.", "foot": "إن لم تطلبه، تجاهل هذه الرسالة."},
    },
    "marketing_banner_live": {
        "en": {"subject": "Your banner is ready ({code})", "title": "Your banner is designed and scheduled",
               "body": "Our team finished your banner. It goes live on its start date and rotates in the slot you chose.", "cta": "See your campaign"},
        "sq": {"subject": "Baneri juaj është gati ({code})", "title": "Baneri juaj u dizajnua dhe u planifikua",
               "body": "Ekipi ynë e përfundoi banerin. Del në datën e fillimit dhe rrotullohet në vendin që zgjodhët.", "cta": "Shiko fushatën"},
        "ar": {"subject": "البانر جاهز ({code})", "title": "صممنا البانر وجدولناه",
               "body": "أنهى فريقنا تصميم البانر. يبدأ الظهور في تاريخ البدء ويتناوب في المكان الذي اخترته.", "cta": "عرض الحملة"},
        "it": {"subject": "Il tuo banner è pronto ({code})", "title": "Il tuo banner è pronto e programmato",
               "body": "Il nostro team ha completato il banner. Va online alla data di inizio e ruota nello spazio scelto.", "cta": "Vedi la campagna"},
    },
    "marketing_delivered": {
        "en": {"subject": "Your campaign is published ({code})", "title": "Your social media campaign is out",
               "body": "Our team published your campaign. The links and details are in your order.", "cta": "Open the order"},
        "sq": {"subject": "Fushata juaj u publikua ({code})", "title": "Fushata në rrjetet sociale u publikua",
               "body": "Ekipi ynë e publikoi fushatën. Lidhjet dhe detajet janë te porosia.", "cta": "Hap porosinë"},
        "ar": {"subject": "تم نشر حملتك ({code})", "title": "حملتك على السوشيال ميديا منشورة",
               "body": "نشر فريقنا حملتك. الروابط والتفاصيل موجودة في طلبك.", "cta": "فتح الطلب"},
        "it": {"subject": "La tua campagna è pubblicata ({code})", "title": "La tua campagna social è online",
               "body": "Il nostro team ha pubblicato la campagna. Link e dettagli sono nell'ordine.", "cta": "Apri l'ordine"},
    },
    "viewing_requested": {
        "en": {"subject": "New viewing request: {title}", "title": "Someone wants to view “{title}”",
               "body": "Requested time: {when}. Confirm it, propose another time or decline from your viewings.", "cta": "Answer the request"},
        "sq": {"subject": "Kërkesë e re për vizitë: {title}", "title": "Dikush dëshiron të vizitojë “{title}”",
               "body": "Ora e kërkuar: {when}. Konfirmojeni, propozoni një orë tjetër ose refuzojeni te vizitat tuaja.", "cta": "Përgjigjuni kërkesës"},
        "ar": {"subject": "طلب معاينة جديد: {title}", "title": "شخص يريد معاينة «{title}»",
               "body": "الموعد المطلوب: {when}. أكّده أو اقترح موعدًا آخر أو ارفضه من صفحة المعاينات.", "cta": "الرد على الطلب"},
        "it": {"subject": "Nuova richiesta di visita: {title}", "title": "Qualcuno vuole visitare “{title}”",
               "body": "Orario richiesto: {when}. Confermalo, proponi un altro orario o rifiuta dalle tue visite.", "cta": "Rispondi alla richiesta"},
    },
    "viewing_confirmed": {
        "en": {"subject": "Viewing confirmed: {title}", "title": "Your viewing of “{title}” is confirmed",
               "body": "See you on {when}. You can add it to your calendar or change it from your viewings.", "cta": "See the viewing"},
        "sq": {"subject": "Vizita u konfirmua: {title}", "title": "Vizita juaj në “{title}” u konfirmua",
               "body": "Shihemi më {when}. Mund ta shtoni në kalendar ose ta ndryshoni te vizitat tuaja.", "cta": "Shiko vizitën"},
        "ar": {"subject": "تأكدت المعاينة: {title}", "title": "تأكدت معاينة «{title}»",
               "body": "الموعد: {when}. يمكنك إضافته إلى التقويم أو تغييره من صفحة المعاينات.", "cta": "عرض المعاينة"},
        "it": {"subject": "Visita confermata: {title}", "title": "La tua visita a “{title}” è confermata",
               "body": "Ci vediamo il {when}. Puoi aggiungerla al calendario o cambiarla dalle tue visite.", "cta": "Vedi la visita"},
    },
    "viewing_rescheduled": {
        "en": {"subject": "New time proposed: {title}", "title": "A new time was proposed for viewing “{title}”",
               "body": "Proposed time: {when}. Confirm it or pick another from your viewings.", "cta": "Answer"},
        "sq": {"subject": "U propozua një orë e re: {title}", "title": "U propozua një orë e re për vizitën në “{title}”",
               "body": "Ora e propozuar: {when}. Konfirmojeni ose zgjidhni një tjetër te vizitat tuaja.", "cta": "Përgjigjuni"},
        "ar": {"subject": "اقتُرح موعد جديد: {title}", "title": "اقتُرح موعد جديد لمعاينة «{title}»",
               "body": "الموعد المقترح: {when}. أكّده أو اختر موعدًا آخر من صفحة المعاينات.", "cta": "الرد"},
        "it": {"subject": "Nuovo orario proposto: {title}", "title": "È stato proposto un nuovo orario per visitare “{title}”",
               "body": "Orario proposto: {when}. Confermalo o scegline un altro dalle tue visite.", "cta": "Rispondi"},
    },
    "viewing_reminder": {
        "en": {"subject": "Reminder: viewing of {title}", "title": "Your viewing of “{title}” is coming up",
               "body": "It is on {when}. If plans changed, let the other side know from your viewings.", "cta": "See the viewing"},
        "sq": {"subject": "Kujtesë: vizita në {title}", "title": "Vizita juaj në “{title}” po afron",
               "body": "Është më {when}. Nëse planet ndryshuan, njoftoni palën tjetër te vizitat tuaja.", "cta": "Shiko vizitën"},
        "ar": {"subject": "تذكير: معاينة {title}", "title": "معاينة «{title}» قريبة",
               "body": "موعدها {when}. إذا تغيّرت خططك، أبلغ الطرف الآخر من صفحة المعاينات.", "cta": "عرض المعاينة"},
        "it": {"subject": "Promemoria: visita a {title}", "title": "La tua visita a “{title}” si avvicina",
               "body": "È il {when}. Se i piani sono cambiati, avvisa l'altra parte dalle tue visite.", "cta": "Vedi la visita"},
    },
    "booking_requested": {
        "en": {"subject": "New booking request: {title}", "title": "Someone wants to stay at “{title}”",
               "body": "Dates: {dates}. Accept or decline it from your rentals before the request lapses.", "cta": "Answer the request"},
        "sq": {"subject": "Kërkesë e re për rezervim: {title}", "title": "Dikush dëshiron të qëndrojë te “{title}”",
               "body": "Datat: {dates}. Pranojeni ose refuzojeni te qiratë tuaja para se kërkesa të skadojë.", "cta": "Përgjigjuni kërkesës"},
        "ar": {"subject": "طلب حجز جديد: {title}", "title": "شخص يريد الإقامة في «{title}»",
               "body": "التواريخ: {dates}. اقبل الطلب أو ارفضه من صفحة الإيجارات قبل أن تنتهي مهلته.", "cta": "الرد على الطلب"},
        "it": {"subject": "Nuova richiesta di prenotazione: {title}", "title": "Qualcuno vuole soggiornare a “{title}”",
               "body": "Date: {dates}. Accettala o rifiutala dai tuoi affitti prima che scada.", "cta": "Rispondi alla richiesta"},
    },
    "booking_accepted": {
        "en": {"subject": "Booking accepted: {title}", "title": "Your stay at “{title}” is confirmed",
               "body": "Dates: {dates}. The address and the owner's details are in your rentals. Any payment is arranged directly with the owner.", "cta": "See the booking"},
        "sq": {"subject": "Rezervimi u pranua: {title}", "title": "Qëndrimi juaj te “{title}” u konfirmua",
               "body": "Datat: {dates}. Adresa dhe të dhënat e pronarit janë te qiratë tuaja. Pagesa rregullohet drejtpërdrejt me pronarin.", "cta": "Shiko rezervimin"},
        "ar": {"subject": "تم قبول الحجز: {title}", "title": "إقامتك في «{title}» مؤكدة",
               "body": "التواريخ: {dates}. العنوان وبيانات المالك في صفحة الإيجارات. أي دفع يتم مباشرة مع المالك.", "cta": "عرض الحجز"},
        "it": {"subject": "Prenotazione accettata: {title}", "title": "Il tuo soggiorno a “{title}” è confermato",
               "body": "Date: {dates}. L'indirizzo e i contatti del proprietario sono nei tuoi affitti. Il pagamento si concorda direttamente con il proprietario.", "cta": "Vedi la prenotazione"},
    },
    "booking_declined": {
        "en": {"subject": "Booking request declined: {title}", "title": "The owner of “{title}” can't host you",
               "body": "Your request was declined. Other homes may still be free on your dates.", "cta": "See your rentals"},
        "sq": {"subject": "Kërkesa për rezervim u refuzua: {title}", "title": "Pronari i “{title}” nuk mund t'ju presë",
               "body": "Kërkesa juaj u refuzua. Shtëpi të tjera mund të jenë ende të lira në datat tuaja.", "cta": "Shiko qiratë"},
        "ar": {"subject": "تم رفض طلب الحجز: {title}", "title": "مالك «{title}» لا يستطيع استضافتك",
               "body": "رُفض طلبك. قد تكون أماكن أخرى متاحة في نفس التواريخ.", "cta": "عرض الإيجارات"},
        "it": {"subject": "Richiesta di prenotazione rifiutata: {title}", "title": "Il proprietario di “{title}” non può ospitarti",
               "body": "La tua richiesta è stata rifiutata. Altre case potrebbero essere libere nelle tue date.", "cta": "Vedi i tuoi affitti"},
    },
    "booking_cancelled": {
        "en": {"subject": "Booking cancelled: {title}", "title": "A stay at “{title}” was cancelled",
               "body": "The other side cancelled the booking. The dates are free again.", "cta": "See the booking"},
        "sq": {"subject": "Rezervimi u anulua: {title}", "title": "Një qëndrim te “{title}” u anulua",
               "body": "Pala tjetër e anuloi rezervimin. Datat janë sërish të lira.", "cta": "Shiko rezervimin"},
        "ar": {"subject": "تم إلغاء الحجز: {title}", "title": "أُلغيت إقامة في «{title}»",
               "body": "ألغى الطرف الآخر الحجز. أصبحت التواريخ متاحة مرة أخرى.", "cta": "عرض الحجز"},
        "it": {"subject": "Prenotazione annullata: {title}", "title": "Un soggiorno a “{title}” è stato annullato",
               "body": "L'altra parte ha annullato la prenotazione. Le date sono di nuovo libere.", "cta": "Vedi la prenotazione"},
    },
    "booking_reminder": {
        "en": {"subject": "Reminder: stay at {title} starts tomorrow", "title": "The stay at “{title}” starts tomorrow",
               "body": "Dates: {dates}. If plans changed, let the other side know from your rentals.", "cta": "See the booking"},
        "sq": {"subject": "Kujtesë: qëndrimi te {title} fillon nesër", "title": "Qëndrimi te “{title}” fillon nesër",
               "body": "Datat: {dates}. Nëse planet ndryshuan, njoftoni palën tjetër te qiratë tuaja.", "cta": "Shiko rezervimin"},
        "ar": {"subject": "تذكير: الإقامة في {title} تبدأ غدًا", "title": "الإقامة في «{title}» تبدأ غدًا",
               "body": "التواريخ: {dates}. إذا تغيّرت الخطط، أبلغ الطرف الآخر من صفحة الإيجارات.", "cta": "عرض الحجز"},
        "it": {"subject": "Promemoria: il soggiorno a {title} inizia domani", "title": "Il soggiorno a “{title}” inizia domani",
               "body": "Date: {dates}. Se i piani sono cambiati, avvisa l'altra parte dai tuoi affitti.", "cta": "Vedi la prenotazione"},
    },
    "application_received": {
        "en": {"subject": "New rental application: {title}", "title": "Someone applied to rent “{title}”",
               "body": "Read the application and its documents, then shortlist, approve with your lease terms or decline.", "cta": "Read the application"},
        "sq": {"subject": "Aplikim i ri për qira: {title}", "title": "Dikush aplikoi për të marrë me qira “{title}”",
               "body": "Lexoni aplikimin dhe dokumentet, pastaj vendoseni në listën e shkurtër, miratojeni me kushtet e kontratës ose refuzojeni.", "cta": "Lexo aplikimin"},
        "ar": {"subject": "طلب إيجار جديد: {title}", "title": "شخص قدّم طلبًا لاستئجار «{title}»",
               "body": "اقرأ الطلب ومستنداته، ثم ضعه في القائمة المختصرة أو وافق عليه بشروط العقد أو ارفضه.", "cta": "قراءة الطلب"},
        "it": {"subject": "Nuova candidatura per l'affitto: {title}", "title": "Qualcuno si è candidato per affittare “{title}”",
               "body": "Leggi la candidatura e i documenti, poi mettila in lista, approvala con le condizioni del contratto o rifiutala.", "cta": "Leggi la candidatura"},
    },
    "application_approved": {
        "en": {"subject": "Your rental application was approved: {title}", "title": "The owner of “{title}” approved you",
               "body": "Read the lease terms they propose and agree to them in your rentals. The contract is then signed with the owner.", "cta": "See the lease terms"},
        "sq": {"subject": "Aplikimi juaj për qira u miratua: {title}", "title": "Pronari i “{title}” ju miratoi",
               "body": "Lexoni kushtet e kontratës që propozon dhe pranojini te qiratë tuaja. Kontrata pastaj nënshkruhet me pronarin.", "cta": "Shiko kushtet"},
        "ar": {"subject": "تمت الموافقة على طلب الإيجار: {title}", "title": "وافق مالك «{title}» على طلبك",
               "body": "اقرأ شروط العقد المقترحة ووافق عليها من صفحة الإيجارات. بعدها يُوقَّع العقد مع المالك.", "cta": "عرض شروط العقد"},
        "it": {"subject": "La tua candidatura è stata approvata: {title}", "title": "Il proprietario di “{title}” ti ha approvato",
               "body": "Leggi le condizioni del contratto proposte e accettale nei tuoi affitti. Il contratto si firma poi con il proprietario.", "cta": "Vedi le condizioni"},
    },
    "application_declined": {
        "en": {"subject": "Rental application closed: {title}", "title": "Your application for “{title}” didn't go ahead",
               "body": "The owner declined it, or let the home to someone else. Your documents are deleted after a while.", "cta": "See your rentals"},
        "sq": {"subject": "Aplikimi për qira u mbyll: {title}", "title": "Aplikimi juaj për “{title}” nuk vazhdoi",
               "body": "Pronari e refuzoi ose ia dha shtëpinë dikujt tjetër. Dokumentet tuaja fshihen pas një kohe.", "cta": "Shiko qiratë"},
        "ar": {"subject": "أُغلق طلب الإيجار: {title}", "title": "طلبك لاستئجار «{title}» لم يكتمل",
               "body": "رفضه المالك أو أجّر المكان لشخص آخر. تُحذف مستنداتك بعد فترة.", "cta": "عرض الإيجارات"},
        "it": {"subject": "Candidatura chiusa: {title}", "title": "La tua candidatura per “{title}” non è andata avanti",
               "body": "Il proprietario l'ha rifiutata o ha affittato a qualcun altro. I tuoi documenti vengono cancellati dopo un po'.", "cta": "Vedi i tuoi affitti"},
    },
    "lease_agreed": {
        "en": {"subject": "Lease terms agreed: {title}", "title": "The tenant agreed to your terms for “{title}”",
               "body": "Sign the contract with them directly. Their contact details are in your rentals.", "cta": "See the application"},
        "sq": {"subject": "Kushtet e kontratës u pranuan: {title}", "title": "Qiramarrësi pranoi kushtet tuaja për “{title}”",
               "body": "Nënshkruani kontratën drejtpërdrejt me të. Të dhënat e kontaktit janë te qiratë tuaja.", "cta": "Shiko aplikimin"},
        "ar": {"subject": "تمت الموافقة على شروط العقد: {title}", "title": "وافق المستأجر على شروطك لـ«{title}»",
               "body": "وقّع العقد مع المستأجر مباشرة. بيانات التواصل في صفحة الإيجارات.", "cta": "عرض الطلب"},
        "it": {"subject": "Condizioni del contratto accettate: {title}", "title": "L'inquilino ha accettato le tue condizioni per “{title}”",
               "body": "Firma il contratto direttamente con l'inquilino. I contatti sono nei tuoi affitti.", "cta": "Vedi la candidatura"},
    },
    "mediation_requested": {
        "en": {"subject": "Mediation request: {title}", "title": "A buyer asked VENDII to mediate on “{title}”",
               "body": "Case {code}. A VENDII mediator coordinates the papers and the steps between you; VENDII never holds the money for the property. Accept or decline before the request lapses.", "cta": "Answer the request"},
        "sq": {"subject": "Kërkesë për ndërmjetësim: {title}", "title": "Një klient i kërkoi VENDII të ndërmjetësojë për “{title}”",
               "body": "Rasti {code}. Një ndërmjetës i VENDII koordinon dokumentet dhe hapat mes jush; VENDII nuk mban kurrë paratë e pronës. Pranojeni ose refuzojeni para se kërkesa të skadojë.", "cta": "Përgjigjuni kërkesës"},
        "ar": {"subject": "طلب وساطة: {title}", "title": "عميل طلب وساطة VENDII على «{title}»",
               "body": "رقم الحالة {code}. وسيط من VENDII ينسّق المستندات والخطوات بينكما، وVENDII لا تستلم أبدًا ثمن العقار. اقبل الطلب أو ارفضه قبل انتهاء مهلته.", "cta": "الرد على الطلب"},
        "it": {"subject": "Richiesta di mediazione: {title}", "title": "Un cliente ha chiesto a VENDII di mediare per “{title}”",
               "body": "Pratica {code}. Un mediatore VENDII coordina documenti e passaggi tra voi; VENDII non trattiene mai il denaro dell'immobile. Accetta o rifiuta prima che la richiesta scada.", "cta": "Rispondi alla richiesta"},
    },
    "mediation_accepted": {
        "en": {"subject": "Mediation started: {title}", "title": "Your mediation on “{title}” has started",
               "body": "Case {code}. A VENDII mediator will join the conversation. Share your papers there and follow each step.", "cta": "Open the case"},
        "sq": {"subject": "Ndërmjetësimi filloi: {title}", "title": "Ndërmjetësimi juaj për “{title}” filloi",
               "body": "Rasti {code}. Një ndërmjetës i VENDII do të bashkohet në bisedë. Ndani dokumentet tuaja atje dhe ndiqni çdo hap.", "cta": "Hap rastin"},
        "ar": {"subject": "بدأت الوساطة: {title}", "title": "بدأت الوساطة على «{title}»",
               "body": "رقم الحالة {code}. سينضم وسيط من VENDII للمحادثة. شارك مستنداتك هناك وتابع كل خطوة.", "cta": "فتح الحالة"},
        "it": {"subject": "Mediazione avviata: {title}", "title": "La mediazione per “{title}” è iniziata",
               "body": "Pratica {code}. Un mediatore VENDII si unirà alla conversazione. Condividi lì i tuoi documenti e segui ogni passaggio.", "cta": "Apri la pratica"},
    },
    "mediation_declined": {
        "en": {"subject": "Mediation declined: {title}", "title": "The seller's side declined mediation on “{title}”",
               "body": "Case {code}. You can still contact them directly from the listing.", "cta": "See your cases"},
        "sq": {"subject": "Ndërmjetësimi u refuzua: {title}", "title": "Pala shitëse refuzoi ndërmjetësimin për “{title}”",
               "body": "Rasti {code}. Mund t'i kontaktoni ende drejtpërdrejt nga njoftimi.", "cta": "Shiko rastet"},
        "ar": {"subject": "رُفض طلب الوساطة: {title}", "title": "الطرف البائع رفض الوساطة على «{title}»",
               "body": "رقم الحالة {code}. ما زال بإمكانك التواصل معه مباشرة من صفحة الإعلان.", "cta": "عرض الحالات"},
        "it": {"subject": "Mediazione rifiutata: {title}", "title": "La parte venditrice ha rifiutato la mediazione per “{title}”",
               "body": "Pratica {code}. Puoi ancora contattarla direttamente dall'annuncio.", "cta": "Vedi le pratiche"},
    },
    "mediation_cancelled": {
        "en": {"subject": "Mediation closed: {title}", "title": "The mediation on “{title}” was closed",
               "body": "Case {code}. The reason is in the case.", "cta": "Open the case"},
        "sq": {"subject": "Ndërmjetësimi u mbyll: {title}", "title": "Ndërmjetësimi për “{title}” u mbyll",
               "body": "Rasti {code}. Arsyeja është te rasti.", "cta": "Hap rastin"},
        "ar": {"subject": "أُغلقت الوساطة: {title}", "title": "أُغلقت الوساطة على «{title}»",
               "body": "رقم الحالة {code}. السبب مكتوب في صفحة الحالة.", "cta": "فتح الحالة"},
        "it": {"subject": "Mediazione chiusa: {title}", "title": "La mediazione per “{title}” è stata chiusa",
               "body": "Pratica {code}. Il motivo è nella pratica.", "cta": "Apri la pratica"},
    },
    "mediation_completed": {
        "en": {"subject": "Mediation completed: {title}", "title": "The mediation on “{title}” is complete",
               "body": "Case {code}. Thank you for using VENDII. The shared papers stay in the case for a while, then they are deleted.", "cta": "Open the case"},
        "sq": {"subject": "Ndërmjetësimi përfundoi: {title}", "title": "Ndërmjetësimi për “{title}” përfundoi",
               "body": "Rasti {code}. Faleminderit që përdorët VENDII. Dokumentet qëndrojnë te rasti për një kohë, pastaj fshihen.", "cta": "Hap rastin"},
        "ar": {"subject": "اكتملت الوساطة: {title}", "title": "اكتملت الوساطة على «{title}»",
               "body": "رقم الحالة {code}. شكرًا لاستخدامك VENDII. تبقى المستندات في الحالة فترة ثم تُحذف.", "cta": "فتح الحالة"},
        "it": {"subject": "Mediazione completata: {title}", "title": "La mediazione per “{title}” è completata",
               "body": "Pratica {code}. Grazie per aver usato VENDII. I documenti restano nella pratica per un po', poi vengono cancellati.", "cta": "Apri la pratica"},
    },
    "listing_verified": {
        "en": {"subject": "Your listing is verified: {title}", "title": "“{title}” now shows the Verified badge",
               "body": "Our team checked it. Buyers see the badge on the listing and can filter for verified homes.", "cta": "See the listing"},
        "sq": {"subject": "Njoftimi juaj u verifikua: {title}", "title": "“{title}” tani ka shenjën E verifikuar",
               "body": "Ekipi ynë e kontrolloi. Blerësit e shohin shenjën te njoftimi dhe mund të filtrojnë pronat e verifikuara.", "cta": "Shiko njoftimin"},
        "ar": {"subject": "تم توثيق إعلانك: {title}", "title": "«{title}» يحمل الآن شارة «موثّق»",
               "body": "راجعه فريقنا. يرى المشترون الشارة على الإعلان ويمكنهم تصفية العقارات الموثّقة.", "cta": "عرض الإعلان"},
        "it": {"subject": "Il tuo annuncio è verificato: {title}", "title": "“{title}” ora ha il badge Verificato",
               "body": "Il nostro team lo ha controllato. Gli acquirenti vedono il badge e possono filtrare gli immobili verificati.", "cta": "Vedi l'annuncio"},
    },
    "listing_verification_rejected": {
        "en": {"subject": "We couldn't verify {title}", "title": "We couldn't verify “{title}” yet",
               "body": "Reason: {reason}. Fix it and ask again from the listing's verification page.", "cta": "See what to fix"},
        "sq": {"subject": "Nuk mundëm ta verifikojmë {title}", "title": "Nuk mundëm ta verifikojmë ende “{title}”",
               "body": "Arsyeja: {reason}. Rregullojeni dhe kërkoni përsëri nga faqja e verifikimit të njoftimit.", "cta": "Shiko çfarë duhet rregulluar"},
        "ar": {"subject": "لم نتمكّن من توثيق {title}", "title": "لم نتمكّن من توثيق «{title}» بعد",
               "body": "السبب: {reason}. صحّح ذلك واطلب التوثيق مرة أخرى من صفحة توثيق الإعلان.", "cta": "ما الذي يجب تصحيحه"},
        "it": {"subject": "Non abbiamo potuto verificare {title}", "title": "Non abbiamo ancora potuto verificare “{title}”",
               "body": "Motivo: {reason}. Correggi e richiedi di nuovo dalla pagina di verifica dell'annuncio.", "cta": "Vedi cosa correggere"},
    },
    "listing_verification_expired": {
        "en": {"subject": "Verified badge ended: {title}", "title": "The Verified badge on “{title}” has ended",
               "body": "Badges last a set time so buyers can trust them. Ask for a new check whenever you are ready.", "cta": "Ask again"},
        "sq": {"subject": "Shenja E verifikuar mbaroi: {title}", "title": "Shenja E verifikuar te “{title}” mbaroi",
               "body": "Shenjat zgjasin për një kohë të caktuar që blerësit t'u besojnë. Kërkoni një kontroll të ri kur të jeni gati.", "cta": "Kërko përsëri"},
        "ar": {"subject": "انتهت شارة التوثيق: {title}", "title": "انتهت شارة «موثّق» على «{title}»",
               "body": "تستمر الشارة مدة محددة حتى يثق بها المشترون. اطلب مراجعة جديدة متى كنت جاهزًا.", "cta": "اطلب مرة أخرى"},
        "it": {"subject": "Badge Verificato scaduto: {title}", "title": "Il badge Verificato su “{title}” è scaduto",
               "body": "I badge durano un tempo stabilito perché gli acquirenti possano fidarsi. Richiedi un nuovo controllo quando vuoi.", "cta": "Richiedi di nuovo"},
    },
    "listing_expiring": {
        "en": {"subject": "Your listing ends in {days} days", "title": "“{title}” ends in {days} days",
               "body": "Renew it in one click to keep it in search. If it ends, it is removed {purge_days} days later.", "cta": "Renew listing"},
        "sq": {"subject": "Njoftimi juaj mbaron pas {days} ditësh", "title": "“{title}” mbaron pas {days} ditësh",
               "body": "Rinovojeni me një klik që të mbetet në kërkim. Nëse mbaron, hiqet pas {purge_days} ditësh.", "cta": "Rinovo njoftimin"},
        "ar": {"subject": "ينتهي إعلانك خلال {days} أيام", "title": "«{title}» ينتهي خلال {days} أيام",
               "body": "جدّده بنقرة واحدة ليبقى في نتائج البحث. إذا انتهى، يُحذف بعد {purge_days} أيام.", "cta": "تجديد الإعلان"},
        "it": {"subject": "Il tuo annuncio scade tra {days} giorni", "title": "“{title}” scade tra {days} giorni",
               "body": "Rinnovalo con un clic per restare nei risultati. Se scade, viene rimosso dopo {purge_days} giorni.", "cta": "Rinnova annuncio"},
    },
    "listing_expired": {
        "en": {"subject": "Your listing has ended", "title": "“{title}” has ended",
               "body": "It is no longer in search. Renew it within {purge_days} days or it will be removed. A plan keeps listings up for 6 months.", "cta": "Renew listing"},
        "sq": {"subject": "Njoftimi juaj ka mbaruar", "title": "“{title}” ka mbaruar",
               "body": "Nuk shfaqet më në kërkim. Rinovojeni brenda {purge_days} ditëve ose do të hiqet. Me një plan njoftimet qëndrojnë 6 muaj.", "cta": "Rinovo njoftimin"},
        "ar": {"subject": "انتهى إعلانك", "title": "انتهى «{title}»",
               "body": "لم يعد يظهر في البحث. جدّده خلال {purge_days} أيام وإلا سيُحذف. مع الاشتراك تبقى الإعلانات 6 أشهر.", "cta": "تجديد الإعلان"},
        "it": {"subject": "Il tuo annuncio è scaduto", "title": "“{title}” è scaduto",
               "body": "Non compare più nei risultati. Rinnovalo entro {purge_days} giorni o verrà rimosso. Con un piano gli annunci restano 6 mesi.", "cta": "Rinnova annuncio"},
    },
    "invoice_issued": {
        "en": {"subject": "Your VENDII invoice {number}", "title": "Invoice {number}",
               "body": "Thank you for your payment of {amount}. Your invoice is ready: open it to view, print or save it as PDF.", "cta": "View invoice"},
        "sq": {"subject": "Fatura juaj VENDII {number}", "title": "Fatura {number}",
               "body": "Faleminderit për pagesën prej {amount}. Fatura është gati: hapeni për ta parë, printuar ose ruajtur si PDF.", "cta": "Shiko faturën"},
        "ar": {"subject": "فاتورتك من VENDII رقم {number}", "title": "فاتورة {number}",
               "body": "شكرًا لدفعك {amount}. فاتورتك جاهزة: افتحها لتعرضها أو تطبعها أو تحفظها PDF.", "cta": "عرض الفاتورة"},
        "it": {"subject": "La tua fattura VENDII {number}", "title": "Fattura {number}",
               "body": "Grazie per il pagamento di {amount}. La fattura è pronta: aprila per vederla, stamparla o salvarla in PDF.", "cta": "Vedi fattura"},
    },
    "credit_note_issued": {
        "en": {"subject": "Credit note {number} for your refund", "title": "Credit note {number}",
               "body": "We refunded {amount}. The credit note is in your account.", "cta": "View credit note"},
        "sq": {"subject": "Nota e kreditit {number} për rimbursimin", "title": "Nota e kreditit {number}",
               "body": "Ju rimbursuam {amount}. Nota e kreditit është në llogarinë tuaj.", "cta": "Shiko notën"},
        "ar": {"subject": "إشعار دائن {number} عن الاسترداد", "title": "إشعار دائن {number}",
               "body": "رددنا لك {amount}. الإشعار الدائن موجود في حسابك.", "cta": "عرض الإشعار"},
        "it": {"subject": "Nota di credito {number} per il rimborso", "title": "Nota di credito {number}",
               "body": "Ti abbiamo rimborsato {amount}. La nota di credito è nel tuo account.", "cta": "Vedi nota di credito"},
    },
    "listing_published": {
        "en": {"subject": "Thanks for listing with VENDII: your listing is live", "title": "“{title}” is live",
               "body": "Thank you for listing with us. Code {code}. It stays up for {days} days; we'll remind you before it ends. From My listings you can edit it any time or put it up front.", "cta": "View listing"},
        "sq": {"subject": "Faleminderit që publikuat në VENDII: njoftimi është publik", "title": "“{title}” është publik",
               "body": "Faleminderit që publikuat me ne. Kodi {code}. Qëndron {days} ditë; do t'ju kujtojmë para se të mbarojë. Nga Njoftimet e mia mund ta ndryshoni ose ta vendosni në krye.", "cta": "Shiko njoftimin"},
        "ar": {"subject": "شكرًا لإعلانك على VENDII: إعلانك منشور", "title": "«{title}» منشور الآن",
               "body": "شكرًا لإعلانك معنا. الكود {code}. يبقى منشورًا {days} يومًا وسنذكّرك قبل انتهائه. من «إعلاناتي» تقدر تعدّله في أي وقت أو تخلّيه في المقدّمة.", "cta": "عرض الإعلان"},
        "it": {"subject": "Grazie per aver pubblicato su VENDII: il tuo annuncio è online", "title": "“{title}” è online",
               "body": "Grazie per aver pubblicato con noi. Codice {code}. Resta online {days} giorni; ti avviseremo prima della scadenza. Da I miei annunci puoi modificarlo o metterlo in evidenza.", "cta": "Vedi annuncio"},
    },
    "listing_in_review": {
        "en": {"subject": "Your listing is getting a quick check", "title": "“{title}” is waiting for a quick check",
               "body": "It looks a lot like another listing on VENDII, so a person checks it first. That usually takes a few hours; we'll email you as soon as it's live.", "cta": "My listings"},
        "sq": {"subject": "Njoftimi juaj po kontrollohet shkurt", "title": "“{title}” pret një kontroll të shkurtër",
               "body": "Ngjan shumë me një njoftim tjetër në VENDII, ndaj e kontrollon një person më parë. Zakonisht zgjat disa orë; do t'ju shkruajmë sapo të jetë publik.", "cta": "Njoftimet e mia"},
        "ar": {"subject": "إعلانك قيد مراجعة سريعة", "title": "«{title}» بانتظار مراجعة سريعة",
               "body": "الإعلان يشبه إعلانًا آخر على VENDII جدًا، فيراجعه أحد الفريق أولًا. يستغرق ذلك عادةً بضع ساعات، وسنراسلك فور نشره.", "cta": "إعلاناتي"},
        "it": {"subject": "Il tuo annuncio è in breve verifica", "title": "“{title}” attende un breve controllo",
               "body": "Somiglia molto a un altro annuncio su VENDII, quindi una persona lo controlla prima. Di solito servono poche ore; ti scriveremo appena è online.", "cta": "I miei annunci"},
    },
    "listing_approved": {
        "en": {"subject": "Your listing is live", "title": "“{title}” is live",
               "body": "Buyers can now find it in search. Share it to get your first messages faster.", "cta": "View listing"},
        "sq": {"subject": "Njoftimi juaj është publik", "title": "“{title}” është publik",
               "body": "Blerësit tani mund ta gjejnë. Ndajeni për mesazhet e para më shpejt.", "cta": "Shiko njoftimin"},
        "ar": {"subject": "إعلانك منشور", "title": "«{title}» منشور الآن",
               "body": "يستطيع المشترون الآن العثور عليه. شاركه لتصلك أول الرسائل أسرع.", "cta": "عرض الإعلان"},
        "it": {"subject": "Il tuo annuncio è online", "title": "“{title}” è online",
               "body": "Ora chi cerca può trovarlo. Condividilo per ricevere prima i primi messaggi.", "cta": "Vedi annuncio"},
    },
    "listing_approved_promo": {
        "en": {"subject": "Your listing is live: finish your promotion", "title": "“{title}” is live",
               "body": "It passed the check and buyers can find it now. The promotion you picked while posting is "
                       "saved: open it to review the total and switch it on.", "cta": "Finish the promotion"},
        "sq": {"subject": "Njoftimi juaj është publik: përfundoni promovimin", "title": "“{title}” është publik",
               "body": "Kaloi kontrollin dhe blerësit tani mund ta gjejnë. Promovimi që zgjodhët kur e postuat "
                       "është ruajtur: hapeni për të parë totalin dhe për ta aktivizuar.", "cta": "Përfundo promovimin"},
        "ar": {"subject": "إعلانك منشور: أكمل الترويج", "title": "«{title}» منشور الآن",
               "body": "اجتاز المراجعة ويستطيع المشترون العثور عليه الآن. الترويج الذي اخترته وقت النشر محفوظ: "
                       "افتحه لتراجع المبلغ وتفعّله.", "cta": "أكمل الترويج"},
        "it": {"subject": "Il tuo annuncio è online: completa la promozione", "title": "“{title}” è online",
               "body": "Ha superato il controllo e ora chi cerca può trovarlo. La promozione scelta durante la "
                       "pubblicazione è salvata: aprila per vedere il totale e attivarla.", "cta": "Completa la promozione"},
    },
    "listing_rejected": {
        "en": {"subject": "Your listing needs changes", "title": "“{title}” was not published",
               "body": "Reason: {reason}. Edit the listing and publish it again.", "cta": "Edit listing"},
        "sq": {"subject": "Njoftimi juaj ka nevojë për ndryshime", "title": "“{title}” nuk u publikua",
               "body": "Arsyeja: {reason}. Ndryshojeni dhe publikojeni përsëri.", "cta": "Ndrysho njoftimin"},
        "it": {"subject": "Il tuo annuncio va modificato", "title": "“{title}” non è stato pubblicato",
               "body": "Motivo: {reason}. Modifica l'annuncio e pubblicalo di nuovo.", "cta": "Modifica l'annuncio"},
        "ar": {"subject": "إعلانك يحتاج تعديلات", "title": "لم يُنشر «{title}»",
               "body": "السبب: {reason}. عدّل الإعلان وانشره مرة أخرى.", "cta": "تعديل الإعلان"},
    },
    "new_message": {
        "en": {"subject": "New message about “{title}”", "title": "{sender} sent you a message",
               "body": "Reply quickly — fast responders get the “Responds fast” badge.", "cta": "Open conversation"},
        "sq": {"subject": "Mesazh i ri për “{title}”", "title": "{sender} ju dërgoi një mesazh",
               "body": "Përgjigjuni shpejt — kush përgjigjet shpejt merr shenjën “Përgjigjet shpejt”.", "cta": "Hap bisedën"},
        "it": {"subject": "Nuovo messaggio su “{title}”", "title": "{sender} ti ha scritto",
               "body": "Rispondi presto: chi risponde in fretta riceve il badge “Risponde subito”.", "cta": "Apri la conversazione"},
        "ar": {"subject": "رسالة جديدة بخصوص «{title}»", "title": "أرسل لك {sender} رسالة",
               "body": "ردّ بسرعة — أصحاب الردود السريعة يحصلون على شارة «يرد بسرعة».", "cta": "فتح المحادثة"},
    },
    "team_message": {
        "en": {"subject": "{sender} wrote in the {business} team chat", "title": "{sender} sent you a message",
               "body": "{preview}", "cta": "Open the team chat"},
        "sq": {"subject": "{sender} shkroi në bisedën e ekipit të {business}", "title": "{sender} ju dërgoi një mesazh",
               "body": "{preview}", "cta": "Hap bisedën e ekipit"},
        "it": {"subject": "{sender} ha scritto nella chat del team di {business}", "title": "{sender} ti ha scritto",
               "body": "{preview}", "cta": "Apri la chat del team"},
        "ar": {"subject": "{sender} كتب في محادثة فريق {business}", "title": "أرسل لك {sender} رسالة",
               "body": "{preview}", "cta": "فتح محادثة الفريق"},
    },
    "saved_search_match": {
        "en": {"subject": "New match: {title}", "title": "A new listing matches “{search}”", "body": "{title}", "cta": "See it"},
        "sq": {"subject": "Përputhje e re: {title}", "title": "Një njoftim i ri përputhet me “{search}”", "body": "{title}", "cta": "Shikoje"},
        "it": {"subject": "Nuovo risultato: {title}", "title": "Un nuovo annuncio corrisponde a “{search}”", "body": "{title}",
               "cta": "Guardalo"},
        "ar": {"subject": "نتيجة جديدة: {title}", "title": "إعلان جديد يطابق «{search}»", "body": "{title}", "cta": "عرضه"},
    },
    "offer_received": {
        "en": {"subject": "New offer: {amount}", "title": "You received an offer of {amount}",
               "body": "Accept it, counter, or let your VENDII agent answer within your limits.", "cta": "Review the offer"},
        "sq": {"subject": "Ofertë e re: {amount}", "title": "Morët një ofertë prej {amount}",
               "body": "Pranojeni, bëni kundërofertë, ose lëreni agjentin tuaj VENDII të përgjigjet brenda kufijve tuaj.",
               "cta": "Shiko ofertën"},
        "it": {"subject": "Nuova offerta: {amount}", "title": "Hai ricevuto un'offerta di {amount}",
               "body": "Accettala, fai una controfferta o lascia rispondere il tuo agente VENDII entro i tuoi limiti.",
               "cta": "Vedi l'offerta"},
        "ar": {"subject": "عرض جديد: {amount}", "title": "وصلك عرض بقيمة {amount}",
               "body": "اقبله أو قدّم عرضًا مقابلًا أو اترك وكيل VENDII يرد ضمن حدودك.", "cta": "مراجعة العرض"},
    },
    "confirm_needed": {
        "en": {"subject": "Confirm the price for “{title}”", "title": "The agents agreed on {amount}",
               "body": "Nothing is final until you confirm. If both sides confirm, the deal room opens.",
               "cta": "Confirm or decline"},
        "sq": {"subject": "Konfirmoni çmimin për “{title}”", "title": "Agjentët ranë dakord për {amount}",
               "body": "Asgjë nuk është përfundimtare pa konfirmimin tuaj. Kur konfirmojnë të dyja palët, hapet dhoma e marrëveshjes.",
               "cta": "Konfirmo ose refuzo"},
        "it": {"subject": "Conferma il prezzo per “{title}”", "title": "Gli agenti hanno concordato {amount}",
               "body": "Niente è definitivo finché non confermi. Quando entrambe le parti confermano, si apre la stanza dell'accordo.",
               "cta": "Conferma o rifiuta"},
        "ar": {"subject": "أكّد السعر لـ «{title}»", "title": "اتفق الوكيلان على {amount}",
               "body": "لا شيء نهائي حتى تؤكد. عندما يؤكد الطرفان تُفتح غرفة الصفقة.", "cta": "تأكيد أو رفض"},
    },
    "deal_agreed": {
        "en": {"subject": "Deal agreed: “{title}”", "title": "Both sides confirmed {amount}",
               "body": "Your deal room is open: arrange the viewing, documents and payment there.", "cta": "Open the deal room"},
        "sq": {"subject": "Marrëveshje e arritur: “{title}”", "title": "Të dyja palët konfirmuan {amount}",
               "body": "Dhoma e marrëveshjes është e hapur: organizoni vizitën, dokumentet dhe pagesën aty.",
               "cta": "Hap dhomën e marrëveshjes"},
        "it": {"subject": "Accordo raggiunto: “{title}”", "title": "Entrambe le parti hanno confermato {amount}",
               "body": "La stanza dell'accordo è aperta: organizza lì visita, documenti e pagamento.",
               "cta": "Apri la stanza dell'accordo"},
        "ar": {"subject": "تم الاتفاق: «{title}»", "title": "أكّد الطرفان {amount}",
               "body": "غرفة الصفقة مفتوحة: رتّبوا المعاينة والمستندات والدفع من هناك.", "cta": "فتح غرفة الصفقة"},
    },
    "job_update": {
        # One email kind with a version per stage; render() picks it by params["variant"].
        "en": {"subject": "Update on your application: {title}", "title": "There's news on your application for “{title}”",
               "body": "{company} updated your application. See where it stands in your applications.", "cta": "See my applications",
               "subject.shortlisted": "You're on the shortlist: {title}", "title.shortlisted": "{company} shortlisted you for “{title}”",
               "body.shortlisted": "Your application stood out. They may get in touch in your chat with them soon.",
               "subject.interview": "Interview invitation: {title}", "title.interview": "{company} wants to interview you for “{title}”",
               "body.interview": "They'll arrange the time with you in your chat with them. Keep an eye on your messages.",
               "subject.offer": "You have an offer: {title}", "title.offer": "{company} is making you an offer for “{title}”",
               "body.offer": "They'll share the details with you in your chat with them.",
               "subject.hired": "Congratulations: {title}", "title.hired": "{company} hired you for “{title}”",
               "body.hired": "Congratulations on the new job. Your chat with them stays open for the next steps.",
               "subject.rejected": "Your application for {title}", "title.rejected": "{company} won't be going ahead with your application for “{title}”",
               "body.rejected": "Thank you for applying. Your profile is ready for the next job that fits you."},
        "sq": {"subject": "Përditësim për aplikimin tuaj: {title}", "title": "Ka të reja për aplikimin tuaj për “{title}”",
               "body": "{company} përditësoi aplikimin tuaj. Shikoni ku ndodhet te aplikimet tuaja.", "cta": "Shiko aplikimet e mia",
               "subject.shortlisted": "Jeni në listën e shkurtër: {title}", "title.shortlisted": "{company} ju vendosi në listën e shkurtër për “{title}”",
               "body.shortlisted": "Aplikimi juaj ra në sy. Mund t'ju kontaktojnë së shpejti në bisedën me ta.",
               "subject.interview": "Ftesë për intervistë: {title}", "title.interview": "{company} dëshiron t'ju intervistojë për “{title}”",
               "body.interview": "Do ta caktojnë orën me ju në bisedën me ta. Ndiqni mesazhet tuaja.",
               "subject.offer": "Keni një ofertë: {title}", "title.offer": "{company} po ju bën një ofertë për “{title}”",
               "body.offer": "Do t'jua ndajnë detajet në bisedën me ta.",
               "subject.hired": "Urime: {title}", "title.hired": "{company} ju punësoi për “{title}”",
               "body.hired": "Urime për punën e re. Biseda me ta mbetet e hapur për hapat e ardhshëm.",
               "subject.rejected": "Aplikimi juaj për {title}", "title.rejected": "{company} nuk do të vazhdojë me aplikimin tuaj për “{title}”",
               "body.rejected": "Faleminderit që aplikuat. Profili juaj është gati për punën e ardhshme që ju përshtatet."},
        "it": {"subject": "Aggiornamento sulla tua candidatura: {title}", "title": "Ci sono novità sulla tua candidatura per “{title}”",
               "body": "{company} ha aggiornato la tua candidatura. Guarda a che punto è nelle tue candidature.", "cta": "Vedi le mie candidature",
               "subject.shortlisted": "Sei nella rosa dei candidati: {title}", "title.shortlisted": "{company} ti ha inserito nella rosa per “{title}”",
               "body.shortlisted": "La tua candidatura si è distinta. Potrebbero contattarti presto nella chat con loro.",
               "subject.interview": "Invito a un colloquio: {title}", "title.interview": "{company} vuole farti un colloquio per “{title}”",
               "body.interview": "Fisseranno l'orario con te nella chat con loro. Tieni d'occhio i messaggi.",
               "subject.offer": "Hai un'offerta: {title}", "title.offer": "{company} ti sta facendo un'offerta per “{title}”",
               "body.offer": "Ti daranno i dettagli nella chat con loro.",
               "subject.hired": "Congratulazioni: {title}", "title.hired": "{company} ti ha assunto per “{title}”",
               "body.hired": "Congratulazioni per il nuovo lavoro. La chat con loro resta aperta per i prossimi passi.",
               "subject.rejected": "La tua candidatura per {title}", "title.rejected": "{company} non proseguirà con la tua candidatura per “{title}”",
               "body.rejected": "Grazie per la tua candidatura. Il tuo profilo è pronto per il prossimo lavoro adatto a te."},
        "ar": {"subject": "تحديث على طلبك: {title}", "title": "هناك جديد في طلبك لوظيفة «{title}»",
               "body": "حدّثت {company} طلبك. اطّلع على حالته من صفحة طلباتك.", "cta": "عرض طلباتي",
               "subject.shortlisted": "أنت في القائمة المختصرة: {title}", "title.shortlisted": "اختارتك {company} في القائمة المختصرة لوظيفة «{title}»",
               "body.shortlisted": "لفت طلبك انتباههم، وقد يتواصلون معك قريبًا في المحادثة.",
               "subject.interview": "دعوة إلى مقابلة: {title}", "title.interview": "تريد {company} إجراء مقابلة معك لوظيفة «{title}»",
               "body.interview": "سيتفقون معك على الموعد في المحادثة، فتابع رسائلك.",
               "subject.offer": "لديك عرض عمل: {title}", "title.offer": "تقدّم لك {company} عرضًا لوظيفة «{title}»",
               "body.offer": "سيشاركونك التفاصيل في المحادثة.",
               "subject.hired": "تهانينا: {title}", "title.hired": "اختارتك {company} لوظيفة «{title}»",
               "body.hired": "تهانينا على العمل الجديد. تبقى المحادثة معهم مفتوحة للخطوات التالية.",
               "subject.rejected": "طلبك لوظيفة {title}", "title.rejected": "قررت {company} عدم المتابعة في طلبك لوظيفة «{title}»",
               "body.rejected": "شكرًا لتقديمك. ملفك جاهز للوظيفة التالية التي تناسبك."},
    },
}


for _name, _langs in NEW_COPY.items():
    COPY[_name] = _langs
COPY.update(CAR_RENTAL_COPY)
COPY.update(STAY_COPY)
COPY.update(PAYOUT_COPY)
for _lang, _parts in OTP_VARIANTS.items():
    COPY["otp"].setdefault(_lang, {}).update(_parts)
for _name, _langs in EXTRA_PARTS.items():
    for _lang, _parts in _langs.items():
        COPY[_name].setdefault(_lang, {}).update(_parts)


@dataclass(frozen=True)
class RenderedEmail:
    subject: str
    html: str
    text: str


def _fmt(text: str, params: dict[str, Any]) -> str:
    safe = {k: str(v) for k, v in params.items()}
    try:
        return text.format(**safe)
    except (KeyError, IndexError):
        return text


UNSUBSCRIBE = {"en": "Don't want these emails? Turn them off", "ar": "لا تريد هذه الرسائل؟ أوقفها من هنا",
               "sq": "Nuk i doni këto email-e? Çaktivizojini", "it": "Non vuoi queste email? Disattivale"}


def _site() -> tuple[str, str]:
    """The site's address and the logo's (a public PNG; mail apps can't show SVG)."""
    from vendii.config import get_settings

    s = get_settings()
    web = s.public_web_url.rstrip("/")
    return web, s.mail_logo_url or f"{web}/email/vendii-logo.png"


def _chrome(lang: str) -> dict[str, str]:
    return {**CHROME["en"], **CHROME.get(lang, {})}


def _prefs_line(lang: str, unsubscribe_url: str | None, settings_url: str | None, *, news: bool = False) -> str:
    """The way out, at the foot of every optional email: turn this kind off, or open email settings."""
    words = _chrome(lang)
    links = []
    if unsubscribe_url and design.safe_url(unsubscribe_url):
        text = words["unsubscribe"] if news else UNSUBSCRIBE.get(lang, UNSUBSCRIBE["en"])
        links.append(f'<a class="footer-link" href="{design.e(unsubscribe_url)}" target="_blank" '
                     f'style="color:#afb4bd;text-decoration:underline;">{design.e(text)}</a>')
    if settings_url and design.safe_url(settings_url):
        links.append(f'<a class="footer-link" href="{design.e(settings_url)}" target="_blank" '
                     f'style="color:#afb4bd;text-decoration:underline;">{design.e(words["settings"])}</a>')
    if not links:
        return ""
    sep = '<span style="color:#40454f;">&nbsp;&bull;&nbsp;</span>'
    return f'<p style="margin:0 0 14px 0;color:#7b818c;font-size:11px;line-height:1.9;">{sep.join(links)}</p>'


def render(template: str, locale: str, params: dict[str, Any], *, cta_url: str | None = None,
           overrides: dict[str, str] | None = None, unsubscribe_url: str | None = None,
           details: list[tuple[str, str]] | None = None, status: tuple[str, str, str] | None = None,
           name: str | None = None, hero: str | None = None) -> RenderedEmail:
    """One email in the reader's language, inside the VENDII layout, with a plain-text twin.

    details: facts for the card, as (label key from copy_more.LABELS or a label of its own, value).
    status: (label key, text, tone) shown as a coloured pill under the facts.
    name: the reader's name, for a greeting line.
    hero: a name to feature in a card above the title (the company of an invitation), with the copy's "hero" line."""
    lang = locale if locale in COPY[template] else "en"
    copy = {**COPY[template]["en"], **COPY[template][lang], **(overrides or {})}
    # One template can carry several versions of its copy ("title.interview"), picked by params["variant"].
    variant = str(params.get("variant") or "")

    def part(key: str, default: str = "") -> str:
        return copy.get(f"{key}.{variant}") or copy.get(key, default) if variant else copy.get(key, default)

    words = _chrome(lang)
    labels = {**LABELS["en"], **LABELS.get(lang, {})}
    subject = _fmt(part("subject"), params)
    title = _fmt(part("title"), params)
    sub = _fmt(part("subtitle"), params)
    body = _fmt(part("body"), params)
    foot = _fmt(part("foot"), params)
    note = _fmt(part("notice"), params)
    steps = [s for s in _fmt(part("steps"), params).split("|") if s.strip()]
    code = params.get("code") if template == "otp" else None
    direction = "rtl" if lang in RTL else "ltr"
    align = "right" if direction == "rtl" else "left"
    url = cta_url if design.safe_url(cta_url) and not (cta_url or "").startswith("mailto:") else None
    cta = part("cta") if url else ""
    badge_key, tone = CATEGORY.get(template, ("account", "cobalt"))
    roles = {**ROLES["en"], **ROLES.get(lang, {})}
    rows = [(labels.get(k, k), roles.get(str(v), str(v)) if k == "role" else str(v))
            for k, v in (details or []) if str(v).strip()]
    pill = (labels.get(status[0], status[0]), status[1], status[2]) if status else None

    blocks = [design.badge(BADGES.get(lang, BADGES["en"]).get(badge_key, BADGES["en"][badge_key]), tone)]
    if hero:
        blocks.append(design.hero_card(hero, _fmt(part("hero"), params)))
    blocks.append(design.title(title, align))
    blocks.append(design.subtitle(sub, align, tone if tone != "danger" else "cobalt") if sub
                  else '<div style="height:12px;line-height:12px;font-size:1px;">&nbsp;</div>')
    blocks.append(design.greeting(name, words["hello"], align))
    blocks.append(design.paragraphs(body, align))
    if code:
        blocks.append(design.code_box(str(code)))
    if hero and cta and url:  # an invitation: the one thing to do goes right under what it is
        blocks.append(design.button(cta, url))
    if steps:
        blocks.append(design.steps(words["next"], steps, align))
    if rows or pill:
        blocks.append(design.details(words["details"], rows, align, status=pill))
    if cta and url and not hero:
        blocks.append(design.button(cta, url))
    if note:
        blocks.append(design.notice(words["security"], note, align, "danger" if template in {"otp", "security_alert"}
                                    else "neutral"))
    if url:
        blocks.append(design.link_box(words["cant_click"], words["copy_link"], url, align))
    if foot:
        blocks.append(design.small(foot, align))

    web, logo = _site()
    chrome = {**words, "context": words["context"]}
    settings_url = f"{web}/{lang}/account/notifications" if unsubscribe_url else None
    html = design.page(lang=lang, direction=direction, title_text=title, preheader=sub or body[:140] or title,
                       content=design.section("".join(blocks)), chrome=chrome, home_url=web, logo_url=logo,
                       prefs_line=_prefs_line(lang, unsubscribe_url, settings_url))

    lines = [title, sub, body, str(code) if code else ""]
    lines += [f"{i}. {s}" for i, s in enumerate(steps, 1)]
    lines += [f"{label}: {value}" for label, value in rows]
    if pill:
        lines.append(f"{pill[0]}: {pill[1]}")
    lines += [f"{cta}: {url}" if cta and url else (url or ""), note, foot]
    if unsubscribe_url and design.safe_url(unsubscribe_url):
        lines.append(f"{UNSUBSCRIBE.get(lang, UNSUBSCRIBE['en'])}: {unsubscribe_url}")
    lines.append(f"VENDII · {words['powered']} · {words['address']}")
    text = "\n\n".join(x for x in lines if x)
    return RenderedEmail(subject=subject, html=html, text=text)


# --- announcements (news) -------------------------------------------------------------------------------------------

def render_news(locale: str, *, subject: str, title: str, body: str, preheader: str = "", cta_label: str = "",
                cta_url: str | None = None, unsubscribe_url: str | None = None) -> RenderedEmail:
    """An announcement written in the dashboard. body takes a tiny markdown (design.markdown)."""
    lang = locale if locale in CHROME else "en"
    words = _chrome(lang)
    direction = "rtl" if lang in RTL else "ltr"
    align = "right" if direction == "rtl" else "left"
    url = cta_url if design.safe_url(cta_url) and not (cta_url or "").startswith("mailto:") else None
    blocks = [design.badge(BADGES.get(lang, BADGES["en"])["news"], "signal"), design.title(title or subject, align),
              '<div style="height:12px;line-height:12px;font-size:1px;">&nbsp;</div>', design.markdown(body, align)]
    if url and cta_label:
        blocks.append(design.button(cta_label, url))
    web, logo = _site()
    html = design.page(lang=lang, direction=direction, title_text=title or subject, preheader=preheader or title or subject,
                       content=design.section("".join(blocks)), chrome={**words, "context": words["context_news"]},
                       home_url=web, logo_url=logo,
                       prefs_line=_prefs_line(lang, unsubscribe_url, f"{web}/{lang}/account/notifications", news=True))
    plain = re.sub(r"\[([^\]]+)\]\((https://[^)]+)\)", r"\1 (\2)", body).replace("**", "")
    lines = [title or subject, plain, f"{cta_label}: {url}" if url and cta_label else "",
             f"{words['unsubscribe']}: {unsubscribe_url}" if unsubscribe_url else "",
             f"VENDII · {words['powered']} · {words['address']}"]
    return RenderedEmail(subject=subject, html=html, text="\n\n".join(x for x in lines if x))


# --- notices for the VENDII team (marketing desk, finance, team inbox) -------------------------------------------------

def render_staff(subject: str, lines: list[str], *, cta_label: str = "Open in the dashboard",
                 cta_url: str | None = None, facts: list[tuple[str, str]] | None = None) -> RenderedEmail:
    """English, short, for people who work on VENDII. Same layout, so these look as cared for as the rest."""
    words = _chrome("en")
    url = cta_url if design.safe_url(cta_url) else None
    blocks = [design.badge("VENDII team", "neutral"), design.title(subject, "left"),
              '<div style="height:12px;line-height:12px;font-size:1px;">&nbsp;</div>',
              design.paragraphs("\n\n".join(lines), "left")]
    if facts:
        blocks.append(design.details(words["details"], facts, "left"))
    if url:
        blocks.append(design.button(cta_label, url))
    web, logo = _site()
    html = design.page(lang="en", direction="ltr", title_text=subject, preheader=lines[0] if lines else subject,
                       content=design.section("".join(blocks)), chrome={**words, "context": words["context_staff"]},
                       home_url=web, logo_url=logo)
    text = "\n\n".join([subject, *lines, *(f"{k}: {v}" for k, v in (facts or [])), url or ""]).strip()
    return RenderedEmail(subject=subject, html=html, text=text)
