"""Column labels for the dashboard. English is derived from the column name; Arabic and Albanian
come from these dictionaries (anything missing falls back to English)."""

from __future__ import annotations

AR: dict[str, str] = {
    "id": "المعرّف", "key": "المفتاح", "code": "الرمز", "name": "الاسم", "name_i18n": "الاسم", "title": "العنوان",
    "label_i18n": "التسمية", "description": "الوصف", "description_i18n": "الوصف", "help_i18n": "نص المساعدة",
    "status": "الحالة", "status_reason": "سبب الحالة", "kind": "النوع", "level": "المستوى", "slug": "الرابط المختصر",
    "path": "المسار", "depth": "العمق", "icon": "الأيقونة", "is_active": "مفعّل", "is_leaf": "فئة نهائية",
    "is_popular": "شائع", "is_default": "افتراضي", "is_private": "خاص", "sort_order": "الترتيب",
    "created_at": "تاريخ الإنشاء", "updated_at": "آخر تحديث", "deleted_at": "تاريخ الحذف", "published_at": "تاريخ النشر",
    "expires_at": "تاريخ الانتهاء", "occurred_at": "وقت الحدث", "decided_at": "تاريخ القرار", "resolved_at": "تاريخ الحل",
    "sector_key": "القطاع", "parent_id": "الأب", "category_id": "الفئة", "attribute_id": "الخاصية", "parent_option_id": "الخيار الأب",
    "data_type": "نوع البيانات", "unit_kind": "نوع الوحدة", "canonical_unit": "الوحدة القياسية", "validation": "قواعد التحقق",
    "options_source": "مصدر الخيارات", "depends_on_attribute_id": "يعتمد على", "is_pii": "بيانات شخصية",
    "value_key": "قيمة الخيار", "metadata": "بيانات إضافية", "is_required": "إلزامي", "is_filterable": "قابل للفلترة",
    "filter_widget": "شكل الفلتر", "is_searchable": "قابل للبحث", "show_in_card": "يظهر في البطاقة", "form_group": "مجموعة النموذج",
    "validation_override": "تجاوز التحقق", "applies_to_transaction_types": "أنواع المعاملات", "is_inherited": "موروث للفروع",
    "transaction_type": "نوع المعاملة", "price_period": "فترة السعر", "workflow_key": "سير العمل", "version": "الإصدار",
    "definition": "التعريف", "capabilities": "القدرات", "launched_countries": "الدول المفعّلة", "allowed_countries": "الدول المسموحة",
    "current_schema_version": "إصدار المخطط الحالي", "json_schema": "مخطط JSON", "ui_schema": "مخطط الواجهة", "published_by": "نُشر بواسطة",
    "country_code": "الدولة", "default_currency": "العملة الافتراضية", "default_locale": "اللغة الافتراضية",
    "supported_locales": "اللغات المدعومة", "phone_prefix": "مفتاح الهاتف", "area_unit": "وحدة المساحة", "distance_unit": "وحدة المسافة",
    "timezone": "المنطقة الزمنية", "launched_at": "تاريخ الإطلاق", "settings": "الإعدادات", "minor_units": "الخانات العشرية",
    "symbol": "الرمز", "base": "العملة الأساسية", "quote": "العملة المقابلة", "rate": "السعر", "as_of": "بتاريخ", "source": "المصدر",
    "aliases": "أسماء بديلة", "centroid": "الإحداثيات", "point": "الموقع", "source_ref": "مرجع المصدر",
    "name_native": "الاسم الأصلي", "name_en": "الاسم بالإنجليزية", "direction": "اتجاه الكتابة", "namespace": "المساحة",
    "locale": "اللغة", "value": "القيمة", "updated_by": "عُدّل بواسطة", "term_key": "المصطلح", "translations": "الترجمات",
    "do_not_translate": "لا يُترجم", "notes": "ملاحظات", "entity_type": "نوع الكيان", "entity_id": "معرّف الكيان", "field": "الحقل",
    "text": "النص", "model_key": "النموذج", "source_hash": "بصمة المصدر",
    "email": "البريد", "email_verified_at": "توثيق البريد", "phone_e164": "الهاتف", "phone_verified_at": "توثيق الهاتف",
    "currency": "العملة", "mfa_enabled": "تحقق ثنائي", "last_login_at": "آخر دخول", "user_id": "المستخدم",
    "organization_id": "المنظمة", "handle": "اسم المستخدم", "display_name": "الاسم الظاهر", "bio": "نبذة", "languages": "اللغات",
    "home_location_id": "المنطقة", "features": "المزايا", "legal_name": "الاسم القانوني", "trade_name": "الاسم التجاري",
    "registration_number": "رقم التسجيل", "vat_number": "الرقم الضريبي", "industry": "المجال", "employees_range": "عدد الموظفين",
    "website": "الموقع", "about": "عن المنظمة", "verified_at": "تاريخ التوثيق", "recruitment_enabled": "التوظيف مفعّل",
    "role": "الدور", "permissions": "الصلاحيات", "joined_at": "تاريخ الانضمام", "removed_at": "تاريخ الإزالة",
    "account_id": "الحساب", "method": "الطريقة", "provider": "المزوّد", "provider_ref": "مرجع المزوّد", "evidence": "الأدلة",
    "reviewed_by": "روجع بواسطة", "broker_type": "نوع الوسيط", "agency_org_id": "الوكالة", "license_number": "رقم الرخصة",
    "license_authority": "جهة الترخيص", "license_country": "دولة الرخصة", "license_status": "حالة الرخصة",
    "license_expires_at": "انتهاء الرخصة", "specialties": "التخصصات", "principal_account_id": "المالك",
    "agent_account_id": "الوكيل", "scope": "النطاق", "listing_id": "الإعلان", "final_acceptance_by": "الموافقة النهائية",
    "starts_at": "يبدأ", "ends_at": "ينتهي", "blocker_account_id": "الحاجب", "blocked_account_id": "المحجوب",
    "public_code": "الرمز العام", "managed_by_account_id": "يديره", "seller_type": "نوع البائع", "description_text": "الوصف",
    "price_amount": "السعر", "price_currency": "العملة", "price_negotiable": "قابل للتفاوض", "quality_score": "درجة الجودة",
    "risk_level": "مستوى الخطورة", "promotion_level": "مستوى الترويج", "original_locale": "لغة الإعلان",
    "position": "الترتيب", "is_cover": "صورة الغلاف", "tag": "الوسم", "caption": "التعليق", "asset_id": "الملف",
    "old_amount": "السعر القديم", "new_amount": "السعر الجديد", "changed_by": "بواسطة", "changed_at": "التاريخ",
    "from_status": "من حالة", "to_status": "إلى حالة", "reason": "السبب", "actor_kind": "نوع الفاعل",
    "conversation_id": "المحادثة", "last_message_at": "آخر رسالة", "is_archived": "مؤرشف", "sender_account_id": "المرسل",
    "sent_by": "أُرسل بواسطة", "body": "النص", "risk_flags": "تحذيرات", "reporter_account_id": "المبلّغ",
    "subject_type": "نوع المبلّغ عنه", "subject_id": "معرّف المبلّغ عنه", "details": "التفاصيل", "case_id": "القضية",
    "queue": "الطابور", "priority": "الأولوية", "assigned_to": "مُسند إلى", "decision": "القرار", "decision_notes": "ملاحظات القرار",
    "ai_recommendation": "توصية الذكاء الاصطناعي", "score": "الدرجة", "reasons": "الأسباب", "action": "الإجراء",
    "model_version": "إصدار النموذج", "review_decision": "قرار المراجعة", "signal_key": "الإشارة", "weight": "الوزن",
    "polarity": "الاتجاه", "probability": "الاحتمال", "components": "المكوّنات", "same_owner": "نفس المالك",
    "listing_a_id": "الإعلان أ", "listing_b_id": "الإعلان ب", "decided_by": "قرره",
    "overall": "التقييم", "dimensions": "الأبعاد", "subject_account_id": "المُقيَّم", "reviewer_account_id": "المُقيِّم",
    "subject_role": "الدور", "reply_body": "الرد", "publish_after": "يُنشر بعد",
    "buyer_account_id": "المشتري", "seller_account_id": "البائع", "broker_account_id": "الوسيط", "state": "المرحلة",
    "agreed_amount": "المبلغ المتفق عليه", "outcome": "النتيجة", "resolution": "الحل", "opened_by_account_id": "فتحه",
    "stay": "فترة الإقامة", "guests": "الضيوف", "total_amount": "الإجمالي", "guest_account_id": "الضيف", "host_account_id": "المضيف",
    "period": "الفترة", "nightly_amount": "سعر الليلة", "booking_id": "الحجز",
    "purpose": "الغرض", "ref_type": "نوع المرجع", "ref_id": "المرجع", "payer_account_id": "الدافع", "payee_account_id": "المستفيد",
    "amount": "المبلغ", "tax_amount": "الضريبة", "account_code": "الحساب", "journal_id": "القيد", "payment_id": "الدفعة",
    "rate_bps": "النسبة (نقطة أساس)", "fixed_amount": "مبلغ ثابت", "min_amount": "الحد الأدنى", "max_amount": "الحد الأقصى",
    "payer": "يدفعها", "active_from": "فعّال من", "active_to": "فعّال حتى", "audience": "الجمهور", "interval": "الدورية",
    "entitlements": "الاستحقاقات", "plan_key": "الباقة", "current_period_end": "نهاية الفترة",
    "duration_hours": "المدة (ساعات)", "benefits": "المزايا", "package_id": "الباقة", "location_id": "المنطقة",
    "page": "الصفحة", "format": "الشكل", "sizes": "المقاسات", "max_items": "أقصى عدد", "frequency_cap_per_day": "حد الظهور اليومي",
    "advertiser_account_id": "المعلن", "objective": "الهدف", "targeting": "الاستهداف", "budget_amount": "الميزانية",
    "review": "المراجعة", "campaign_id": "الحملة", "variant": "النسخة", "headline": "العنوان", "cta": "زر الإجراء",
    "target_url": "الرابط", "config": "الإعدادات", "visible_from": "يظهر من", "visible_to": "يظهر حتى",
    "role_key": "الدور", "country_scope": "نطاق الدول", "granted_by": "منحها", "granted_at": "تاريخ المنح",
    "enabled": "مفعّل", "rules": "القواعد", "template": "القالب", "output_schema": "مخطط المخرجات",
    "task_key": "المهمة", "input_tokens": "رموز الإدخال", "output_tokens": "رموز الإخراج", "cost_micros": "التكلفة",
    "latency_ms": "زمن الاستجابة", "event_type": "نوع الحدث", "aggregate_type": "نوع الكيان", "aggregate_id": "معرّف الكيان",
    "payload": "المحتوى", "attempts": "المحاولات", "last_error": "آخر خطأ", "actor_user_id": "المستخدم", "actor_account_id": "الحساب",
    "target_type": "نوع الهدف", "target_id": "الهدف", "before": "قبل", "after": "بعد", "trace_id": "معرّف التتبع",
    "title_key": "مفتاح العنوان", "params": "المعطيات", "link": "الرابط", "read_at": "قُرئ", "natural_query": "نص البحث",
    "structured_query": "الفلاتر", "notify": "التنبيه", "watch_events": "أحداث المتابعة", "last_match_at": "آخر تطابق",
}

SQ: dict[str, str] = {
    "id": "ID", "key": "Çelësi", "code": "Kodi", "name": "Emri", "name_i18n": "Emri", "title": "Titulli",
    "label_i18n": "Etiketa", "description": "Përshkrimi", "status": "Statusi", "kind": "Lloji", "slug": "Slug",
    "path": "Rruga", "is_active": "Aktiv", "sort_order": "Renditja", "created_at": "Krijuar", "updated_at": "Përditësuar",
    "category_id": "Kategoria", "attribute_id": "Atributi", "country_code": "Shteti", "email": "Email",
    "phone_e164": "Telefoni", "price_amount": "Çmimi", "display_name": "Emri i shfaqur", "role": "Roli",
    "permissions": "Lejet", "value": "Vlera", "locale": "Gjuha", "enabled": "Aktiv", "config": "Konfigurimi",
}


def label_for(column: str) -> dict[str, str]:
    en = column.replace("_i18n", "").replace("_id", "").replace("_", " ").strip().capitalize()
    out = {"en": en}
    if column in AR:
        out["ar"] = AR[column]
    if column in SQ:
        out["sq"] = SQ[column]
    return out
