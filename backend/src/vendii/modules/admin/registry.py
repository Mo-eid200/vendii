"""Every table the Owner Dashboard manages, grouped into sections.

Rules of thumb used below:
* System-written columns (ids, timestamps, computed scores, hashes) are readonly.
* Append-only or provider-owned tables (audit log, ledger, payments) are read-only resources.
* Rows other tables depend on soft-delete (status / deleted_at) instead of being removed.
* Secrets never appear: no password hashes, token hashes, OTP hashes, sealed reservation prices.
The test suite checks every field here against the real database columns.
"""

from __future__ import annotations

from dataclasses import replace

from vendii.modules.admin.labels import label_for
from vendii.modules.admin.model import Action, Field, Resource


def T(en: str, ar: str, sq: str | None = None) -> dict[str, str]:
    return {"en": en, "ar": ar, "sq": sq or en}


F = Field
ID = F("id", "uuid", readonly=True)
CREATED = F("created_at", "datetime", readonly=True, list=True, sort=True)
UPDATED = F("updated_at", "datetime", readonly=True, sort=True)
SORT = F("sort_order", "int", list=True, sort=True)
ACTIVE = F("is_active", "bool", list=True, filter=True)


def ref(name: str, target: str, **kw: object) -> Field:
    return F(name, "ref", ref=target, **kw)  # type: ignore[arg-type]


def tref(name: str, target: str, **kw: object) -> Field:
    return F(name, "ref", ref=target, ref_text=True, **kw)  # type: ignore[arg-type]


# --- actions ----------------------------------------------------------------------------------------

A_APPROVE = Action("approve", T("Approve", "اعتماد", "Mirato"))
A_REJECT = Action("reject", T("Reject", "رفض", "Refuzo"), needs_reason=True, danger=True)
A_TAKEDOWN = Action("takedown", T("Take down", "إيقاف الإعلان", "Hiq"), needs_reason=True, danger=True)
A_RESTORE = Action("restore", T("Restore", "استعادة", "Rikthe"))
A_REINDEX = Action("reindex", T("Re-index in search", "إعادة الفهرسة", "Ri-indekso"), confirm=False)
A_SUSPEND = Action("suspend", T("Suspend", "إيقاف الحساب", "Pezullo"), needs_reason=True, danger=True)
A_REVOKE = Action("revoke_sessions", T("Sign out everywhere", "تسجيل الخروج من كل الأجهزة", "Dil kudo"), danger=True)
A_RESET_MFA = Action("reset_mfa", T("Reset authenticator", "إعادة تعيين تطبيق التحقق", "Rivendos autentikuesin"),
                     needs_reason=True, danger=True)
A_PUBLISH = Action("publish", T("Publish schema", "نشر المخطط", "Publiko skemën"), confirm=False)
A_RETRY = Action("retry", T("Retry delivery", "إعادة الإرسال", "Riprovo"), confirm=False)
A_DISMISS = Action("dismiss", T("Dismiss", "تجاهل", "Hidh poshtë"))
A_OPEN_CASE = Action("open_case", T("Open case", "فتح قضية", "Hap rast"), confirm=False)
A_HIDE = Action("hide", T("Hide", "إخفاء", "Fshih"), needs_reason=True, danger=True)
A_CONFIRM = Action("confirm", T("Confirm duplicate", "تأكيد التكرار", "Konfirmo"))

# --- enums copied from the schema CHECK constraints --------------------------------------------------

LISTING_STATUS = ("draft", "pending_review", "active", "paused", "reserved", "under_offer", "sold", "rented",
                  "expired", "rejected", "archived")
SELLER_TYPES = ("owner", "private", "individual_broker", "licensed_agent", "agency", "developer",
                "property_manager", "dealer", "business")
PERIODS = ("once", "night", "day", "week", "month", "year", "hour")
DATA_TYPES = ("text", "long_text", "integer", "decimal", "boolean", "enum", "multi_enum", "date", "year", "measure",
              "reference")
UNIT_KINDS = ("area", "length", "distance", "power", "energy", "volume", "weight", "duration")
ACCOUNT_STATUS = ("active", "restricted", "suspended", "closed")
ORG_KINDS = ("business", "real_estate_agency", "developer", "dealership", "car_rental", "store", "property_manager",
             "service_provider", "other")
ACCOUNT_SELLER_TYPES = ("private", "broker", "agency", "developer", "dealership", "store", "company")

# --- resources ----------------------------------------------------------------------------------------

RESOURCES_RAW: list[Resource] = [
    # ============================== CATALOG ==============================
    Resource("sectors", "catalog.sectors", T("Sectors", "القطاعات", "Sektorët"), "catalog", "catalog", pk=("key",),
             label_sql="t.key", default_sort="sort_order", fields=[
                 F("key", "text", required=True, create_only=True, list=True, search=True, sort=True, max_length=40),
                 F("name_i18n", "i18n", required=True, list=True, search=True),
                 F("icon", "text", max_length=60),
                 ACTIVE,
                 F("launched_countries", "tags", max_length=2, list=True),
                 F("capabilities", "tags", options=("map", "negotiation", "appointments", "reservation", "booking")),
                 SORT, CREATED, UPDATED]),
    Resource("categories", "catalog.categories", T("Categories", "الفئات", "Kategoritë"), "catalog", "catalog",
             label_sql="t.path::text", default_sort="path", soft_delete={"is_active": "false"},
             actions=[A_PUBLISH], fields=[
                 ID,
                 tref("sector_key", "sectors", required=True, create_only=True, list=True, filter=True),
                 ref("parent_id", "categories", filter=True),
                 F("slug", "text", required=True, list=True, search=True, max_length=60),
                 F("path", "ltree", readonly=True, list=True, sort=True, search=True),
                 F("depth", "int", readonly=True),
                 F("name_i18n", "i18n", required=True, list=True, search=True),
                 F("description_i18n", "i18n"),
                 F("icon", "text", max_length=60),
                 ACTIVE,
                 F("is_leaf", "bool", list=True, filter=True),
                 F("allowed_countries", "tags", max_length=2),
                 SORT,
                 F("current_schema_version", "int", readonly=True, list=True),
                 CREATED, UPDATED]),
    Resource("attribute_definitions", "catalog.attribute_definitions", T("Attributes", "الخصائص", "Atributet"),
             "catalog", "catalog", label_sql="t.key", default_sort="key", fields=[
                 ID,
                 F("key", "text", required=True, create_only=True, list=True, search=True, sort=True, max_length=60),
                 F("data_type", "enum", options=DATA_TYPES, required=True, list=True, filter=True),
                 F("label_i18n", "i18n", required=True, list=True, search=True),
                 F("help_i18n", "i18n"),
                 F("unit_kind", "enum", options=UNIT_KINDS, filter=True),
                 F("canonical_unit", "text", max_length=10),
                 F("validation", "json"),
                 F("options_source", "enum", options=("static", "attribute_options", "external")),
                 ref("depends_on_attribute_id", "attribute_definitions"),
                 F("is_pii", "bool", filter=True),
                 CREATED, UPDATED]),
    Resource("attribute_options", "catalog.attribute_options", T("Attribute options", "خيارات الخصائص", "Opsionet"),
             "catalog", "catalog", label_sql="t.value_key", default_sort="sort_order", fields=[
                 ID,
                 ref("attribute_id", "attribute_definitions", required=True, list=True, filter=True),
                 F("value_key", "text", required=True, list=True, search=True, sort=True, max_length=80),
                 F("label_i18n", "i18n", required=True, list=True, search=True),
                 ref("parent_option_id", "attribute_options", filter=True, list=True),
                 F("metadata", "json"),
                 ACTIVE, SORT]),
    Resource("category_attributes", "catalog.category_attributes",
             T("Category ↔ attributes", "خصائص الفئات", "Atributet e kategorive"), "catalog", "catalog",
             pk=("category_id", "attribute_id"), default_sort="sort_order", fields=[
                 ref("category_id", "categories", required=True, create_only=True, list=True, filter=True),
                 ref("attribute_id", "attribute_definitions", required=True, create_only=True, list=True, filter=True),
                 F("is_required", "bool", list=True),
                 F("is_filterable", "bool", list=True),
                 F("filter_widget", "enum", options=("range", "select", "multi_select", "toggle", "text")),
                 F("is_searchable", "bool"),
                 F("show_in_card", "bool", list=True),
                 F("form_group", "enum", options=("basics", "details", "features", "location"), list=True),
                 SORT,
                 F("validation_override", "json"),
                 F("applies_to_transaction_types", "tags", max_length=20),
                 F("is_inherited", "bool")]),
    Resource("transaction_types", "catalog.transaction_types", T("Transaction types", "أنواع المعاملات", "Llojet e transaksioneve"),
             "catalog", "catalog", pk=("key",), label_sql="t.key", default_sort="sort_order", fields=[
                 F("key", "text", required=True, create_only=True, list=True, max_length=20),
                 F("name_i18n", "i18n", required=True, list=True),
                 F("price_period", "enum", options=PERIODS, list=True),
                 SORT]),
    Resource("category_transaction_types", "catalog.category_transaction_types",
             T("Category transactions", "معاملات الفئات", "Transaksionet e kategorive"), "catalog", "catalog",
             pk=("category_id", "transaction_type"), default_sort="category_id", fields=[
                 ref("category_id", "categories", required=True, create_only=True, list=True, filter=True),
                 tref("transaction_type", "transaction_types", required=True, create_only=True, list=True, filter=True),
                 F("workflow_key", "text", required=True, list=True, max_length=60)]),
    Resource("workflow_definitions", "catalog.workflow_definitions", T("Deal workflows", "مراحل الصفقات", "Rrjedhat e marrëveshjeve"),
             "catalog", "catalog", label_sql="t.key || ' v' || t.version", default_sort="key", fields=[
                 ID,
                 F("key", "text", required=True, create_only=True, list=True, search=True, sort=True, max_length=60),
                 F("version", "int", required=True, create_only=True, list=True, min=1),
                 F("definition", "json", required=True),
                 F("is_active", "bool", list=True, filter=True),
                 CREATED]),
    Resource("category_schemas", "catalog.category_schemas", T("Published schemas", "المخططات المنشورة", "Skemat e publikuara"),
             "catalog", "catalog", pk=("category_id", "version"), default_sort="-published_at",
             can_create=False, can_update=False, can_delete=False, fields=[
                 ref("category_id", "categories", readonly=True, list=True, filter=True),
                 F("version", "int", readonly=True, list=True),
                 F("published_at", "datetime", readonly=True, list=True, sort=True),
                 ref("published_by", "users", readonly=True, list=True),
                 F("json_schema", "json", readonly=True, detail_only=True),
                 F("ui_schema", "json", readonly=True, detail_only=True)]),

    # ============================== GEO ==============================
    Resource("countries", "geo.countries", T("Countries", "الدول", "Shtetet"), "geo", "geo", pk=("code",),
             label_sql="t.code", default_sort="code", soft_delete={"is_active": "false"}, fields=[
                 F("code", "char", max_length=2, required=True, create_only=True, list=True, search=True, sort=True),
                 F("name_i18n", "i18n", required=True, list=True, search=True),
                 tref("default_currency", "currencies", required=True, list=True),
                 tref("default_locale", "languages", required=True, list=True),
                 F("supported_locales", "tags", max_length=10),
                 F("phone_prefix", "text", required=True, max_length=6),
                 F("area_unit", "enum", options=("m2", "ft2")),
                 F("distance_unit", "enum", options=("km", "mi")),
                 F("timezone", "text", required=True, max_length=64),
                 F("is_active", "bool", list=True),
                 F("launch_status", "enum", options=("draft", "ready", "live", "paused"), list=True, filter=True),
                 F("domain", "text", list=True, max_length=120),
                 F("vat_rate_bps", "int", min=0, max=5000),
                 F("trunk_prefix", "text", max_length=3),
                 F("whatsapp_locale", "text", max_length=10),
                 F("launched_at", "datetime"),
                 F("settings", "json"),
                 CREATED, UPDATED]),
    Resource("currencies", "geo.currencies", T("Currencies", "العملات", "Monedhat"), "geo", "geo", pk=("code",),
             label_sql="t.code", default_sort="code", soft_delete={"is_active": "false"}, fields=[
                 F("code", "char", max_length=3, required=True, create_only=True, list=True, search=True, sort=True),
                 F("name", "text", required=True, list=True, max_length=60),
                 F("minor_units", "int", min=0, max=4, list=True),
                 F("symbol", "text", required=True, max_length=6, list=True),
                 F("is_active", "bool", list=True)]),
    Resource("fx_rates", "geo.fx_rates", T("Exchange rates", "أسعار الصرف", "Kurset"), "geo", "geo",
             pk=("base", "quote", "as_of"), default_sort="-as_of", fields=[
                 tref("base", "currencies", required=True, create_only=True, list=True, filter=True),
                 tref("quote", "currencies", required=True, create_only=True, list=True, filter=True),
                 F("as_of", "date", required=True, create_only=True, list=True, sort=True),
                 F("rate", "number", required=True, list=True, min=0),
                 F("source", "text", required=True, max_length=60, list=True)]),
    Resource("locations", "geo.locations", T("Locations", "المناطق", "Vendndodhjet"), "geo", "geo",
             label_sql="t.path::text", default_sort="path", soft_delete={"is_active": "false"}, fields=[
                 ID,
                 tref("country_code", "countries", required=True, create_only=True, list=True, filter=True),
                 ref("parent_id", "locations", filter=True),
                 F("level", "enum", options=("region", "city", "district", "area", "neighborhood"), required=True,
                   list=True, filter=True),
                 F("slug", "text", required=True, max_length=60, search=True),
                 F("path", "ltree", readonly=True, list=True, sort=True, search=True),
                 F("name_i18n", "i18n", required=True, list=True, search=True),
                 F("aliases", "tags", search=True, max_length=80),
                 F("centroid", "point"),
                 F("is_active", "bool", list=True, filter=True),
                 F("is_popular", "bool", list=True, filter=True),
                 SORT, CREATED, UPDATED]),
    Resource("points_of_interest", "geo.points_of_interest", T("Points of interest", "نقاط الاهتمام", "Pika interesi"),
             "geo", "geo", label_sql="t.name", default_sort="name", fields=[
                 ID,
                 tref("country_code", "countries", required=True, list=True, filter=True),
                 F("kind", "text", required=True, list=True, filter=True, max_length=40),
                 F("name", "text", required=True, list=True, search=True, sort=True),
                 F("point", "point", required=True),
                 F("source", "text", max_length=40),
                 F("source_ref", "text", max_length=120),
                 F("updated_at", "datetime", readonly=True)]),

    # ============================== LANGUAGES & TEXT ==============================
    Resource("languages", "i18n.languages", T("Languages", "اللغات", "Gjuhët"), "i18n", "i18n", pk=("code",),
             label_sql="t.code", default_sort="sort_order", soft_delete={"is_active": "false"}, fields=[
                 F("code", "text", required=True, create_only=True, list=True, max_length=10),
                 F("name_native", "text", required=True, list=True),
                 F("name_en", "text", required=True, list=True),
                 F("direction", "enum", options=("ltr", "rtl"), list=True),
                 F("is_active", "bool", list=True),
                 F("is_default", "bool", list=True),
                 SORT, CREATED, UPDATED]),
    Resource("ui_strings", "i18n.ui_strings", T("Site texts", "نصوص الموقع", "Tekstet e faqes"), "i18n", "i18n",
             pk=("namespace", "key", "locale"), default_sort="namespace",
             description=T("Overrides any text on the website, per language. Key format: namespace + key, e.g. home / title.",
                           "يغيّر أي نص في الموقع لكل لغة. المفتاح: المساحة + المفتاح، مثل home / title."),
             fields=[
                 F("namespace", "text", required=True, create_only=True, list=True, filter=True, search=True, max_length=40),
                 F("key", "text", required=True, create_only=True, list=True, search=True, sort=True, max_length=120),
                 tref("locale", "languages", required=True, create_only=True, list=True, filter=True),
                 F("value", "textarea", required=True, list=True, search=True, max_length=5000),
                 F("source", "enum", options=("human", "ai", "import")),
                 F("status", "enum", options=("draft", "approved"), list=True, filter=True),
                 ref("updated_by", "users", readonly=True),
                 CREATED, UPDATED]),
    Resource("glossary_terms", "i18n.glossary_terms", T("Glossary", "المصطلحات", "Fjalori"), "i18n", "i18n",
             label_sql="t.term_key", default_sort="term_key", fields=[
                 ID,
                 F("term_key", "text", required=True, list=True, search=True, sort=True, max_length=80),
                 F("translations", "i18n", required=True, list=True),
                 F("do_not_translate", "bool", list=True),
                 F("notes", "textarea"),
                 CREATED, UPDATED]),
    Resource("content_translations", "i18n.content_translations", T("Content translations", "ترجمات المحتوى", "Përkthimet"),
             "i18n", "i18n", default_sort="-updated_at", fields=[
                 ID,
                 F("entity_type", "text", required=True, create_only=True, list=True, filter=True, max_length=40),
                 F("entity_id", "uuid", required=True, create_only=True, list=True),
                 F("field", "text", required=True, create_only=True, list=True, max_length=40),
                 tref("locale", "languages", required=True, create_only=True, list=True, filter=True),
                 F("text", "textarea", required=True, search=True),
                 F("source", "enum", options=("original", "ai", "human"), required=True, list=True),
                 F("model_key", "text", max_length=80),
                 F("source_hash", "text", required=True, readonly=False, max_length=128),
                 F("status", "enum", options=("active", "stale", "rejected"), list=True, filter=True),
                 CREATED, UPDATED]),

    # ============================== USERS & ACCOUNTS ==============================
    Resource("users", "identity.users", T("Users", "المستخدمون", "Përdoruesit"), "users", "users",
             label_sql="coalesce(t.email::text, t.phone_e164, t.id::text)",
             description=T("Add, suspend or delete people. Suspending or deleting signs them out everywhere at once. "
                           "New users sign in with a code sent to their email or phone, or with Google, Apple or Microsoft.",
                           "إضافة الأشخاص أو إيقافهم أو حذفهم. الإيقاف أو الحذف يُخرجهم من كل الأجهزة فورًا. "
                           "المستخدم الجديد يدخل برمز يصله على البريد أو الهاتف، أو عبر Google أو Apple أو Microsoft.",
                           "Shtoni, pezulloni ose fshini njerëz. Pezullimi ose fshirja i nxjerr menjëherë kudo."),
             soft_delete={"status": "'deleted'", "deleted_at": "now()"}, hide_deleted="deleted_at",
             actions=[A_SUSPEND, A_RESTORE, A_REVOKE, A_RESET_MFA], fields=[
                 ID,
                 F("email", "text", list=True, search=True, sort=True, max_length=254),
                 F("email_verified_at", "datetime"),
                 F("phone_e164", "text", list=True, search=True, max_length=16),
                 F("phone_verified_at", "datetime"),
                 F("status", "enum", options=("active", "restricted", "suspended", "deleted"), list=True, filter=True),
                 tref("locale", "languages", filter=True),
                 tref("currency", "currencies"),
                 tref("country_code", "countries", filter=True),
                 F("timezone", "text", max_length=64),
                 F("mfa_enabled", "bool", readonly=True),
                 F("last_login_at", "datetime", readonly=True, list=True, sort=True),
                 CREATED, UPDATED,
                 F("deleted_at", "datetime", readonly=True)]),
    Resource("accounts", "identity.accounts", T("Accounts", "الحسابات", "Llogaritë"), "users", "users",
             label_sql="t.display_name", can_create=False, can_delete=False, default_sort="-created_at", fields=[
                 ID,
                 F("kind", "enum", options=("individual", "organization"), readonly=True, list=True, filter=True),
                 ref("user_id", "users", readonly=True),
                 ref("organization_id", "organizations", readonly=True),
                 F("handle", "text", search=True, max_length=40),
                 F("display_name", "text", required=True, list=True, search=True, sort=True, max_length=80),
                 F("seller_type", "enum", options=ACCOUNT_SELLER_TYPES, list=True, filter=True),
                 F("tagline", "text", max_length=120),
                 F("bio", "textarea", max_length=2000),
                 F("avatar_media_id", "uuid", readonly=True),
                 F("cover_media_id", "uuid", readonly=True),
                 F("public_address", "text", max_length=200),
                 F("opening_hours", "json"),
                 F("social_links", "json"),
                 F("show_phone", "bool"),
                 F("is_public", "bool", list=True, filter=True),
                 F("languages", "tags", max_length=10),
                 tref("country_code", "countries", filter=True),
                 ref("home_location_id", "locations"),
                 F("status", "enum", options=ACCOUNT_STATUS, list=True, filter=True),
                 F("features", "tags", list=True,
                   options=("recruitment", "ads_self_serve", "managed_property", "agent_negotiation", "verified_badge")),
                 CREATED, UPDATED]),
    Resource("organizations", "identity.organizations", T("Organizations", "المنظمات", "Organizatat"), "users", "users",
             label_sql="t.legal_name", soft_delete={"status": "'closed'"}, fields=[
                 ID,
                 F("kind", "enum", options=ORG_KINDS, required=True, list=True, filter=True),
                 F("legal_name", "text", required=True, list=True, search=True, sort=True, max_length=200),
                 F("trade_name", "text", search=True, max_length=200),
                 F("registration_number", "text", list=True, search=True, max_length=40),
                 F("vat_number", "text", max_length=40),
                 tref("country_code", "countries", required=True, filter=True),
                 F("industry", "text", max_length=80),
                 F("employees_range", "enum", options=("1", "2-10", "11-50", "51-200", "201-1000", "1000+")),
                 F("website", "text", max_length=300),
                 F("about", "textarea", max_length=5000),
                 F("logo_media_id", "uuid", readonly=True),
                 F("founded_year", "int"),
                 F("verified_at", "datetime", list=True),
                 F("recruitment_enabled", "bool"),
                 F("status", "enum", options=("active", "restricted", "suspended", "closed"), list=True, filter=True),
                 CREATED, UPDATED]),
    Resource("organization_members", "identity.organization_members", T("Organization members", "أعضاء المنظمات", "Anëtarët"),
             "users", "users", pk=("organization_id", "user_id"), default_sort="-joined_at", fields=[
                 ref("organization_id", "organizations", required=True, create_only=True, list=True, filter=True),
                 ref("user_id", "users", required=True, create_only=True, list=True, filter=True),
                 F("role", "enum", options=("owner", "admin", "manager", "agent", "member"), required=True, list=True,
                   filter=True),
                 F("permissions", "tags", max_length=40),
                 F("title", "text", max_length=80),
                 F("joined_at", "datetime", readonly=True, list=True, sort=True),
                 F("removed_at", "datetime"),
                 F("work_email", "text", readonly=True, list=True, filter=True),
                 F("work_email_verified_at", "datetime", readonly=True)]),
    Resource("organization_groups", "identity.organization_groups", T("Company groups", "مجموعات الشركات", "Grupet e kompanive"),
             "users", "users", label_sql="t.name", can_create=False, can_delete=False, default_sort="-created_at", fields=[
                 ID,
                 ref("organization_id", "organizations", readonly=True, list=True, filter=True),
                 F("name", "text", readonly=True, list=True, filter=True),
                 F("description", "text", readonly=True),
                 ref("created_by", "users", readonly=True),
                 F("synced_at", "datetime", readonly=True, list=True),
                 F("sync_error", "text", readonly=True, list=True),
                 F("archived_at", "datetime", list=True),
                 CREATED]),
    Resource("organization_invites", "identity.organization_invites",
             T("Team invitations", "دعوات الفرق", "Ftesat e ekipeve"), "users", "users",
             can_create=False, can_delete=False, default_sort="-created_at", fields=[
                 ID,
                 ref("organization_id", "organizations", readonly=True, list=True, filter=True),
                 F("work_email", "text", readonly=True, list=True, filter=True),
                 F("role", "enum", options=("admin", "manager", "agent", "member"), readonly=True, list=True, filter=True),
                 F("title", "text", readonly=True),
                 ref("invited_by", "users", readonly=True),
                 F("sent_count", "int", readonly=True, list=True),
                 F("expires_at", "datetime", readonly=True, list=True, sort=True),
                 ref("accepted_by", "users", readonly=True, list=True),
                 F("accepted_at", "datetime", readonly=True, list=True),
                 F("revoked_at", "datetime", list=True),
                 CREATED]),
    Resource("verifications", "identity.verifications", T("Verifications", "طلبات التوثيق", "Verifikimet"), "users", "users",
             actions=[A_APPROVE, A_REJECT], fields=[
                 ID,
                 ref("account_id", "accounts", required=True, create_only=True, list=True, filter=True),
                 F("kind", "enum", options=("email", "phone", "identity", "business", "broker_license", "address"),
                   required=True, list=True, filter=True),
                 F("status", "enum", options=("pending", "in_review", "verified", "rejected", "expired"), list=True,
                   filter=True),
                 F("method", "enum", options=("otp", "document_review", "registry_api", "third_party_kyc"), required=True),
                 F("provider", "text", max_length=60),
                 F("provider_ref", "text", max_length=120),
                 F("evidence", "json"),
                 ref("reviewed_by", "users", readonly=True),
                 F("decided_at", "datetime", readonly=True, list=True),
                 F("expires_at", "datetime"),
                 F("notes", "textarea"),
                 CREATED, UPDATED]),
    Resource("broker_profiles", "identity.broker_profiles", T("Broker profiles", "ملفات الوسطاء", "Profilet e agjentëve"),
             "users", "users", pk=("account_id",), default_sort="-created_at", fields=[
                 ref("account_id", "accounts", required=True, create_only=True, list=True),
                 F("broker_type", "enum", options=("individual_broker", "licensed_agent", "agency", "developer",
                                                   "property_manager"), required=True, list=True, filter=True),
                 ref("agency_org_id", "organizations"),
                 F("license_number", "text", list=True, search=True, max_length=60),
                 F("license_authority", "text", max_length=120),
                 tref("license_country", "countries"),
                 F("license_status", "enum", options=("unverified", "pending", "verified_manual", "verified_registry",
                                                      "rejected", "expired"), list=True, filter=True),
                 F("license_expires_at", "date"),
                 F("areas_covered", "refs", ref="locations"),
                 F("specialties", "tags", max_length=40),
                 CREATED, UPDATED]),
    Resource("delegations", "identity.delegations", T("Delegations", "التفويضات", "Delegimet"), "users", "users", fields=[
        ID,
        ref("principal_account_id", "accounts", required=True, create_only=True, list=True, filter=True),
        ref("agent_account_id", "accounts", required=True, create_only=True, list=True, filter=True),
        F("scope", "enum", options=("listing", "account"), required=True, create_only=True, list=True),
        ref("listing_id", "listings", create_only=True),
        F("permissions", "tags", required=True, options=("create_listing", "edit_listing", "answer_messages",
                                                          "arrange_viewing", "negotiate", "manage_deal_room")),
        F("final_acceptance_by", "enum", options=("principal", "agent")),
        F("status", "enum", options=("pending", "active", "revoked", "expired"), list=True, filter=True),
        F("starts_at", "datetime"),
        F("ends_at", "datetime"),
        CREATED, UPDATED]),
    Resource("blocks", "identity.blocks", T("Blocks between users", "الحظر بين المستخدمين", "Bllokimet"), "users", "users",
             pk=("blocker_account_id", "blocked_account_id"), can_update=False, fields=[
                 ref("blocker_account_id", "accounts", required=True, create_only=True, list=True, filter=True),
                 ref("blocked_account_id", "accounts", required=True, create_only=True, list=True, filter=True),
                 CREATED]),

    # ============================== LISTINGS ==============================
    Resource("listings", "listing.listings", T("Listings", "الإعلانات", "Njoftimet"), "listings", "listings",
             label_sql="t.public_code || ' · ' || t.title", can_create=False,
             soft_delete={"deleted_at": "now()", "status": "'archived'"}, hide_deleted="deleted_at",
             actions=[A_APPROVE, A_REJECT, A_TAKEDOWN, A_RESTORE, A_REINDEX], fields=[
                 ID,
                 F("public_code", "text", readonly=True, list=True, search=True),
                 F("title", "text", required=True, list=True, search=True, sort=True, max_length=120),
                 F("description", "textarea", max_length=8000),
                 F("status", "enum", options=LISTING_STATUS, readonly=True, list=True, filter=True),
                 F("status_reason", "text", max_length=300),
                 ref("account_id", "accounts", readonly=True, list=True, filter=True),
                 ref("managed_by_account_id", "accounts"),
                 ref("created_by_user_id", "users", readonly=True),
                 F("seller_type", "enum", options=SELLER_TYPES, filter=True),
                 tref("sector_key", "sectors", readonly=True, list=True, filter=True),
                 ref("category_id", "categories", readonly=True, filter=True),
                 tref("transaction_type", "transaction_types", readonly=True, list=True, filter=True),
                 F("schema_version", "int", readonly=True),
                 tref("country_code", "countries", readonly=True, filter=True),
                 tref("original_locale", "languages", readonly=True),
                 F("price_amount", "money", list=True, sort=True, min=0),
                 tref("price_currency", "currencies"),
                 F("price_period", "enum", options=PERIODS),
                 F("price_negotiable", "bool"),
                 F("deposit_amount", "money", min=0),
                 ref("location_id", "locations", filter=True),
                 F("location_precision", "enum", options=("exact", "approximate", "area")),
                 F("attributes", "json", detail_only=True),
                 F("quality_score", "int", readonly=True, list=True, sort=True),
                 F("duplicate_risk", "int", readonly=True),
                 F("risk_level", "enum", options=("low", "medium", "high"), filter=True, list=True),
                 F("promotion_level", "int", min=0, max=5, filter=True),
                 F("published_at", "datetime", readonly=True, sort=True),
                 F("expires_at", "datetime", sort=True),
                 CREATED, UPDATED,
                 F("source_url", "text", readonly=True),
                 F("source_site", "text", readonly=True, filter=True),
                 F("imported_at", "datetime", readonly=True),
                 F("deleted_at", "datetime", readonly=True)]),
    Resource("projects", "listing.projects", T("New projects", "المشاريع الجديدة", "Projektet e reja"), "listings", "listings",
             label_sql="t.name", can_create=False, can_delete=False, default_sort="-updated_at",
             actions=[A_HIDE, A_RESTORE], fields=[
                 ID,
                 F("name", "text", required=True, list=True, search=True, sort=True, max_length=120),
                 F("slug", "text", readonly=True, list=True, search=True),
                 F("status", "enum", options=("draft", "published", "hidden"), readonly=True, list=True, filter=True),
                 F("hidden_reason", "text", readonly=True),
                 ref("account_id", "accounts", readonly=True, list=True, filter=True),
                 ref("created_by_user_id", "users", readonly=True),
                 F("summary", "text", max_length=300),
                 F("description", "textarea", max_length=8000),
                 tref("country_code", "countries", readonly=True, filter=True),
                 ref("location_id", "locations", filter=True),
                 F("address", "text", max_length=200),
                 F("stage", "enum", options=("planned", "under_construction", "completed"), list=True, filter=True),
                 F("progress", "int", min=0, max=100, list=True),
                 F("starts_on", "date"),
                 F("handover_on", "date", list=True, sort=True),
                 F("units_total", "int", min=1),
                 F("floors", "int", min=1),
                 F("amenities", "tags", max_length=40),
                 F("payment_plan", "json", detail_only=True),
                 F("video_url", "text", readonly=True),
                 F("tour_url", "text", readonly=True),
                 F("published_at", "datetime", readonly=True, sort=True),
                 CREATED, UPDATED]),
    Resource("project_updates", "listing.project_updates", T("Construction updates", "تحديثات الإنشاء", "Përditësimet e ndërtimit"),
             "listings", "listings", can_create=False, can_update=False, default_sort="-happened_on", fields=[
                 ID,
                 ref("project_id", "projects", readonly=True, list=True, filter=True),
                 F("happened_on", "date", readonly=True, list=True, sort=True),
                 F("title", "text", readonly=True, list=True, search=True),
                 F("body", "textarea", readonly=True),
                 F("progress", "int", readonly=True, list=True),
                 ref("created_by_user_id", "users", readonly=True),
                 CREATED]),
    Resource("listing_media", "listing.listing_media", T("Listing photos", "صور الإعلانات", "Fotot e njoftimeve"),
             "listings", "listings", pk=("listing_id", "asset_id"), can_create=False, default_sort="position", fields=[
                 ref("listing_id", "listings", readonly=True, list=True, filter=True),
                 F("asset_id", "uuid", readonly=True, list=True),
                 F("position", "int", list=True, sort=True, min=0),
                 F("is_cover", "bool", list=True),
                 F("tag", "text", max_length=40, list=True),
                 F("caption", "text", max_length=300)]),
    Resource("status_history", "listing.status_history", T("Listing status history", "سجل حالات الإعلانات", "Historiku i statusit"),
             "listings", "listings", can_create=False, can_update=False, can_delete=False, default_sort="-changed_at", fields=[
                 ID,
                 ref("listing_id", "listings", readonly=True, list=True, filter=True),
                 F("from_status", "text", readonly=True, list=True),
                 F("to_status", "text", readonly=True, list=True, filter=True),
                 F("reason", "text", readonly=True, list=True),
                 F("changed_by", "uuid", readonly=True),
                 F("actor_kind", "text", readonly=True, list=True),
                 F("changed_at", "datetime", readonly=True, list=True, sort=True)]),
    Resource("price_history", "listing.price_history", T("Price history", "سجل الأسعار", "Historiku i çmimeve"),
             "listings", "listings", can_create=False, can_update=False, can_delete=False, default_sort="-changed_at", fields=[
                 ID,
                 ref("listing_id", "listings", readonly=True, list=True, filter=True),
                 F("old_amount", "money", readonly=True, list=True),
                 F("new_amount", "money", readonly=True, list=True),
                 F("currency", "char", readonly=True, list=True),
                 ref("changed_by", "users", readonly=True),
                 F("changed_at", "datetime", readonly=True, list=True, sort=True)]),
    Resource("saved_searches", "search.saved_searches", T("Saved searches", "عمليات البحث المحفوظة", "Kërkimet e ruajtura"),
             "listings", "listings", can_create=False, label_sql="coalesce(t.name, t.natural_query, t.id::text)", fields=[
                 ID,
                 ref("account_id", "accounts", readonly=True, list=True, filter=True),
                 F("name", "text", list=True, search=True, max_length=80),
                 F("natural_query", "text", readonly=True, list=True, search=True),
                 F("structured_query", "json", readonly=True),
                 F("notify", "enum", options=("off", "instant", "daily", "weekly"), list=True),
                 F("is_active", "bool", list=True, filter=True),
                 F("last_match_at", "datetime", readonly=True, list=True),
                 CREATED, UPDATED]),

    # ============================== MESSAGING ==============================
    Resource("conversations", "messaging.conversations", T("Conversations", "المحادثات", "Bisedat"), "messaging", "messaging",
             label_sql="coalesce(t.title, t.id::text)", can_create=False, can_delete=False, default_sort="-last_message_at",
             fields=[
                 ID,
                 F("kind", "enum", options=("direct", "listing", "group", "deal", "support", "agent"), readonly=True,
                   list=True, filter=True),
                 ref("listing_id", "listings", readonly=True, filter=True),
                 F("title", "text", readonly=True, list=True, search=True),
                 F("last_message_at", "datetime", readonly=True, list=True, sort=True),
                 F("last_message_preview", "text", readonly=True, list=True),
                 F("is_archived", "bool", list=True, filter=True),
                 CREATED]),
    Resource("messages", "messaging.messages", T("Messages", "الرسائل", "Mesazhet"), "messaging", "messaging",
             can_create=False, can_update=False, soft_delete={"deleted_at": "now()"}, actions=[A_HIDE], fields=[
                 ID,
                 ref("conversation_id", "conversations", readonly=True, list=True, filter=True),
                 ref("sender_account_id", "accounts", readonly=True, list=True, filter=True),
                 F("sent_by", "text", readonly=True, list=True),
                 F("kind", "text", readonly=True, list=True, filter=True),
                 F("body", "textarea", readonly=True, list=True, search=True),
                 F("risk_flags", "tags", readonly=True, list=True),
                 CREATED,
                 F("deleted_at", "datetime", readonly=True, list=True)]),

    # ============================== TRUST & SAFETY ==============================
    Resource("reports", "trust.reports", T("Reports", "البلاغات", "Raportimet"), "trust", "trust",
             can_create=False, actions=[A_DISMISS, A_OPEN_CASE], fields=[
                 ID,
                 ref("reporter_account_id", "accounts", readonly=True, list=True),
                 F("subject_type", "text", readonly=True, list=True, filter=True),
                 F("subject_id", "uuid", readonly=True, list=True),
                 F("reason", "text", readonly=True, list=True, filter=True),
                 F("details", "textarea", readonly=True, search=True),
                 F("status", "enum", options=("open", "in_review", "actioned", "dismissed"), list=True, filter=True),
                 ref("case_id", "moderation_cases"),
                 CREATED]),
    Resource("moderation_cases", "trust.moderation_cases", T("Moderation cases", "قضايا الإشراف", "Rastet e moderimit"),
             "trust", "trust", label_sql="t.queue || ' · ' || left(t.id::text, 8)", default_sort="priority", fields=[
                 ID,
                 F("queue", "text", required=True, list=True, filter=True, max_length=40),
                 F("subject_type", "text", required=True, list=True, max_length=40),
                 F("subject_id", "uuid", required=True, list=True),
                 F("priority", "int", list=True, sort=True, min=1, max=5),
                 F("status", "enum", options=("open", "assigned", "resolved"), list=True, filter=True),
                 ref("assigned_to", "users", list=True, filter=True),
                 F("decision", "text", max_length=80, list=True),
                 F("decision_notes", "textarea"),
                 F("ai_recommendation", "json", readonly=True),
                 CREATED,
                 F("resolved_at", "datetime", readonly=True, list=True)]),
    Resource("risk_assessments", "trust.risk_assessments", T("Risk assessments", "تقييمات المخاطر", "Vlerësimet e rrezikut"),
             "trust", "trust", can_create=False, can_delete=False, fields=[
                 ID,
                 F("subject_type", "text", readonly=True, list=True, filter=True),
                 F("subject_id", "uuid", readonly=True, list=True),
                 F("level", "enum", options=("low", "medium", "high"), readonly=True, list=True, filter=True),
                 F("score", "int", readonly=True, list=True, sort=True),
                 F("reasons", "json", readonly=True),
                 F("action", "enum", options=("none", "require_verification", "hold_for_review", "limit_features",
                                              "suspend"), readonly=True, list=True),
                 F("model_version", "text", readonly=True),
                 ref("reviewed_by", "users", readonly=True),
                 F("review_decision", "enum", options=("confirmed", "overturned"), list=True, filter=True),
                 CREATED]),
    Resource("signals", "trust.signals", T("Trust signals", "إشارات الثقة", "Sinjalet"), "trust", "trust",
             can_update=False, default_sort="-occurred_at", fields=[
                 ID,
                 F("subject_type", "enum", options=("account", "user", "listing", "device", "contact", "message"),
                   required=True, list=True, filter=True),
                 F("subject_id", "uuid", required=True, list=True),
                 F("signal_key", "text", required=True, list=True, filter=True, search=True, max_length=80),
                 F("value", "number"),
                 F("weight", "number"),
                 F("polarity", "enum", options=("positive", "negative", "neutral"), required=True, list=True, filter=True),
                 F("source", "text", required=True, list=True, max_length=40),
                 F("evidence", "json"),
                 F("occurred_at", "datetime", readonly=True, list=True, sort=True),
                 F("expires_at", "datetime")]),
    Resource("trust_scores", "trust.scores", T("Trust scores", "درجات الثقة", "Pikët e besimit"), "trust", "trust",
             pk=("account_id",), can_create=False, can_update=False, can_delete=False, default_sort="score", fields=[
                 ref("account_id", "accounts", readonly=True, list=True),
                 F("score", "int", readonly=True, list=True, sort=True),
                 F("components", "json", readonly=True),
                 F("completed_deals", "int", readonly=True, list=True),
                 F("badges", "tags", readonly=True, list=True),
                 F("model_version", "text", readonly=True),
                 F("computed_at", "datetime", readonly=True, list=True, sort=True)]),
    Resource("duplicate_candidates", "trust.duplicate_candidates", T("Possible duplicates", "إعلانات مكررة محتملة", "Dublikatat"),
             "trust", "trust", can_create=False, default_sort="-probability", actions=[A_CONFIRM, A_DISMISS], fields=[
                 ID,
                 ref("listing_a_id", "listings", readonly=True, list=True),
                 ref("listing_b_id", "listings", readonly=True, list=True),
                 F("probability", "int", readonly=True, list=True, sort=True),
                 F("components", "json", readonly=True),
                 F("same_owner", "bool", readonly=True, list=True, filter=True),
                 F("status", "enum", options=("open", "confirmed", "dismissed", "merged"), list=True, filter=True),
                 ref("decided_by", "users", readonly=True),
                 CREATED]),

    # ============================== REVIEWS ==============================
    Resource("review_dimensions", "reputation.dimensions", T("Review criteria", "معايير التقييم", "Kriteret e vlerësimit"),
             "reputation", "reputation", pk=("role", "key"), default_sort="role", fields=[
                 F("role", "enum", options=("seller", "buyer", "broker", "host", "guest", "provider"), required=True,
                   create_only=True, list=True, filter=True),
                 F("key", "text", required=True, create_only=True, list=True, max_length=40),
                 F("label_i18n", "i18n", required=True, list=True),
                 SORT]),
    Resource("reviews", "reputation.reviews", T("Reviews", "التقييمات", "Vlerësimet"), "reputation", "reputation",
             can_create=False, actions=[A_APPROVE, A_HIDE], fields=[
                 ID,
                 ref("reviewer_account_id", "accounts", readonly=True, list=True),
                 ref("subject_account_id", "accounts", readonly=True, list=True, filter=True),
                 F("subject_role", "text", readonly=True, list=True, filter=True),
                 F("overall", "int", readonly=True, list=True, sort=True),
                 F("dimensions", "json", readonly=True),
                 F("body", "textarea", readonly=True, search=True),
                 F("status", "enum", options=("pending", "published", "hidden", "removed"), list=True, filter=True),
                 F("reply_body", "textarea", readonly=True),
                 CREATED]),

    # ============================== DEALS & BOOKINGS ==============================
    Resource("reply_agents", "messaging.reply_agents", T("Assistants", "المساعدون", "Asistentët"), "users", "users",
             pk=("account_id",), can_create=False, can_delete=False, default_sort="-updated_at",
             description=T("Personal reply agents. Switch one off here if it misbehaves; the person keeps their settings.",
                           "وكلاء الرد الشخصيون. أوقف أي مساعد من هنا عند الحاجة، وتبقى إعدادات صاحبه محفوظة.",
                           "Agjentët personalë të përgjigjeve. Mund ta fikni këtu; cilësimet ruhen."),
             fields=[
                 ref("account_id", "accounts", readonly=True, list=True),
                 F("enabled", "bool", list=True, filter=True),
                 F("mode", "enum", options=("when_away", "always"), list=True, filter=True),
                 F("name", "text", readonly=True, list=True, max_length=40),
                 F("tone", "enum", options=("friendly", "formal", "brief"), readonly=True),
                 F("talk_to_agents", "bool", list=True),
                 F("max_replies_per_conversation", "int"),
                 F("replies_sent", "int", readonly=True, list=True, sort=True),
                 UPDATED]),
    Resource("agent_sessions", "messaging.agent_sessions", T("Assistant conversations", "محادثات المساعدين", "Bisedat e asistentëve"),
             "users", "users", can_create=False, can_update=False, can_delete=False, default_sort="-created_at", fields=[
                 ID,
                 ref("started_by_account_id", "accounts", readonly=True, list=True),
                 F("goal", "textarea", readonly=True, search=True),
                 F("status", "enum", options=("running", "done", "handed_over", "stopped"), readonly=True, list=True, filter=True),
                 F("turns", "int", readonly=True, list=True),
                 F("summary", "textarea", readonly=True),
                 CREATED]),
    Resource("negotiations", "negotiation.negotiations", T("Negotiations", "المفاوضات", "Negocimet"), "deals", "deals",
             can_create=False, can_delete=False, default_sort="-opened_at",
             description=T("Offers between buyers and sellers, by people or their agents. Agents' price limits are encrypted "
                           "and never shown here.",
                           "العروض بين المشترين والبائعين، من الأشخاص أو وكلائهم. حدود الأسعار مشفّرة ولا تظهر هنا.",
                           "Ofertat midis blerësve dhe shitësve, nga njerëzit ose agjentët. Kufijtë janë të enkriptuar."),
             fields=[
                 ID,
                 ref("listing_id", "listings", readonly=True, list=True),
                 ref("buyer_account_id", "accounts", readonly=True, list=True),
                 ref("seller_account_id", "accounts", readonly=True, list=True),
                 F("status", "enum", options=("open", "agreed", "no_agreement", "cancelled", "expired", "escalated_to_humans"),
                   readonly=True, list=True, filter=True),
                 F("buyer_mode", "enum", options=("manual", "assisted", "agent"), readonly=True, list=True, filter=True),
                 F("seller_mode", "enum", options=("manual", "assisted", "agent"), readonly=True, list=True, filter=True),
                 F("list_amount", "money", readonly=True),
                 F("agreed_amount", "money", readonly=True, list=True),
                 tref("currency", "currencies", readonly=True),
                 F("round", "int", readonly=True),
                 F("buyer_confirmed_at", "datetime", readonly=True),
                 F("seller_confirmed_at", "datetime", readonly=True),
                 F("opened_at", "datetime", readonly=True, list=True),
                 F("closed_at", "datetime", readonly=True)]),
    Resource("hunts", "negotiation.hunts", T("Buyer agents", "وكلاء المشترين", "Agjentët e blerësve"), "deals", "deals",
             can_create=False, can_delete=False, fields=[
                 ID,
                 ref("account_id", "accounts", readonly=True, list=True),
                 F("strategy", "enum", options=("firm", "balanced", "flexible"), readonly=True, list=True, filter=True),
                 F("status", "enum", options=("active", "paused", "ended"), list=True, filter=True),
                 F("max_open", "int", list=True),
                 F("negotiations_started", "int", readonly=True, list=True),
                 CREATED]),
    Resource("listing_agents", "negotiation.listing_agents", T("Seller agents", "وكلاء البائعين", "Agjentët e shitësve"),
             "deals", "deals", pk=("listing_id",), can_create=False, can_delete=False, fields=[
                 ref("listing_id", "listings", readonly=True, list=True),
                 ref("account_id", "accounts", readonly=True, list=True),
                 F("strategy", "enum", options=("firm", "balanced", "flexible"), readonly=True, list=True, filter=True),
                 F("status", "enum", options=("active", "paused"), list=True, filter=True),
                 F("negotiations_started", "int", readonly=True, list=True),
                 CREATED]),
    Resource("deals", "deal.deals", T("Deals", "الصفقات", "Marrëveshjet"), "deals", "deals",
             label_sql="t.code", can_create=False, can_delete=False, fields=[
                 ID,
                 F("code", "text", readonly=True, list=True, search=True),
                 ref("listing_id", "listings", readonly=True, list=True),
                 ref("buyer_account_id", "accounts", readonly=True, list=True),
                 ref("seller_account_id", "accounts", readonly=True, list=True),
                 F("transaction_type", "text", readonly=True, filter=True),
                 F("workflow_key", "text", readonly=True, filter=True),
                 F("state", "text", readonly=True, list=True, filter=True),
                 F("agreed_amount", "money", readonly=True, list=True),
                 F("currency", "char", readonly=True),
                 F("outcome", "enum", options=("completed", "cancelled", "disputed", "expired"), readonly=True, list=True,
                   filter=True),
                 F("listing_snapshot", "json", readonly=True, detail_only=True),
                 CREATED, UPDATED]),
    Resource("disputes", "deal.disputes", T("Disputes", "النزاعات", "Mosmarrëveshjet"), "deals", "deals",
             can_create=False, can_delete=False, fields=[
                 ID,
                 ref("deal_id", "deals", readonly=True, list=True),
                 ref("opened_by_account_id", "accounts", readonly=True, list=True),
                 F("reason", "text", readonly=True, list=True),
                 F("details", "textarea", readonly=True),
                 F("status", "enum", options=("open", "in_review", "resolved", "rejected"), list=True, filter=True),
                 F("resolution", "textarea"),
                 ref("assigned_to", "users", list=True),
                 CREATED,
                 F("resolved_at", "datetime", readonly=True, list=True)]),
    Resource("bookings", "booking.bookings", T("Bookings", "الحجوزات", "Rezervimet"), "bookings", "bookings",
             label_sql="t.code", can_create=False, can_delete=False, fields=[
                 ID,
                 F("code", "text", readonly=True, list=True, search=True),
                 ref("listing_id", "listings", readonly=True, list=True),
                 ref("guest_account_id", "accounts", readonly=True, list=True),
                 ref("host_account_id", "accounts", readonly=True),
                 F("stay", "range", readonly=True, list=True),
                 F("guests", "int", readonly=True),
                 F("status", "enum", options=("requested", "awaiting_payment", "confirmed", "declined", "cancelled",
                                              "checked_in", "completed", "no_show"), list=True, filter=True),
                 F("total_amount", "money", readonly=True, list=True),
                 F("currency", "char", readonly=True),
                 CREATED]),
    # Requests to stay by the night or the month, and applications for a yearly lease. The owner answers them;
    # staff only read. An applicant's income and documents are left out on purpose.
    Resource("stay_bookings", "listing.stay_bookings", T("Stay requests", "طلبات الإقامة", "Kërkesat për qëndrim"),
             "bookings", "bookings", label_sql="t.code", can_create=False, can_update=False, can_delete=False,
             default_sort="-created_at", fields=[
                 ID,
                 F("code", "text", readonly=True, list=True, search=True),
                 ref("listing_id", "listings", readonly=True, list=True, filter=True),
                 F("mode", "enum", options=("daily", "monthly"), readonly=True, list=True, filter=True),
                 ref("guest_account_id", "accounts", readonly=True, list=True, filter=True),
                 ref("host_account_id", "accounts", readonly=True, filter=True),
                 F("stay", "range", readonly=True, list=True),
                 F("units", "int", readonly=True),
                 F("guests", "int", readonly=True),
                 F("status", "enum", options=("requested", "accepted", "declined", "cancelled", "expired", "completed"),
                   readonly=True, list=True, filter=True),
                 F("closed_reason", "enum", options=("dates_taken", "listing_closed", "no_answer", "stay_started"),
                   readonly=True, filter=True),
                 F("estimate_amount", "money", readonly=True, list=True),
                 F("price_currency", "char", readonly=True),
                 F("respond_by", "datetime", readonly=True),
                 F("responded_at", "datetime", readonly=True),
                 F("decline_reason", "text", readonly=True),
                 F("cancel_reason", "text", readonly=True),
                 CREATED, UPDATED]),
    Resource("rental_applications", "listing.rental_applications",
             T("Rental applications", "طلبات الإيجار السنوي", "Aplikimet për qira"), "bookings", "bookings",
             label_sql="t.code", can_create=False, can_update=False, can_delete=False, default_sort="-created_at",
             fields=[
                 ID,
                 F("code", "text", readonly=True, list=True, search=True),
                 ref("listing_id", "listings", readonly=True, list=True, filter=True),
                 ref("applicant_account_id", "accounts", readonly=True, list=True, filter=True),
                 ref("host_account_id", "accounts", readonly=True, filter=True),
                 F("status", "enum", options=("submitted", "shortlisted", "approved", "agreed", "declined", "withdrawn"),
                   readonly=True, list=True, filter=True),
                 F("closed_reason", "enum", options=("let_to_other", "listing_closed"), readonly=True, filter=True),
                 F("move_in", "date", readonly=True, list=True, sort=True),
                 F("term_months", "int", readonly=True),
                 F("occupants", "int", readonly=True),
                 F("decided_at", "datetime", readonly=True),
                 F("agreed_at", "datetime", readonly=True),
                 F("documents_purged_at", "datetime", readonly=True),
                 CREATED, UPDATED]),
    # What VENDII charges to mediate a sale or a yearly rental, per country. A rent fee is one fixed amount (leave
    # the band empty); sale fees go by price band (from is included, up to is not). Bands of active rules never overlap.
    Resource("mediation_fees", "listing.mediation_fees",
             T("Mediation fees", "رسوم الوساطة", "Tarifat e ndërmjetësimit"), "deals", "finance",
             label_sql="coalesce(t.country_code, '*') || ' ' || t.transaction || ' ' || CASE WHEN t.fee_kind = 'percent' "
                       "THEN t.fee_percent || '%' ELSE t.fee_amount || ' ' || t.currency END",
             default_sort="country_code", fields=[
                 ID,
                 tref("country_code", "countries", list=True, filter=True,
                      help=T("Leave empty for every country that has no rule of its own.",
                             "اتركها فارغة لتطبيق القاعدة على كل دولة ليس لها قاعدة خاصة.",
                             "Lëreni bosh për çdo vend që nuk ka rregullin e vet.")),
                 F("transaction", "enum", options=("sale", "rent"), required=True, list=True, filter=True,
                   label=T("For", "نوع العملية", "Për")),
                 tref("currency", "currencies", required=True, list=True),
                 F("min_price", "money", min=0, list=True, sort=True,
                   label=T("Price from", "السعر من", "Çmimi nga"),
                   help=T("Leave empty for a fixed fee. Included.", "اتركه فارغًا للرسوم الثابتة. داخل الشريحة.",
                          "Lëreni bosh për tarifë fikse. Përfshihet.")),
                 F("max_price", "money", min=0, list=True,
                   label=T("Price up to", "السعر حتى", "Çmimi deri"),
                   help=T("Leave empty for no upper limit. Not included.", "اتركه فارغًا بلا حد أعلى. خارج الشريحة.",
                          "Lëreni bosh pa kufi të sipërm. Nuk përfshihet.")),
                 F("fee_kind", "enum", options=("fixed", "percent"), required=True, list=True, filter=True,
                   label=T("Fee type", "نوع الرسوم", "Lloji i tarifës"),
                   help=T("A fixed amount, or a percentage of the price.", "مبلغ ثابت، أو نسبة من السعر.",
                          "Një shumë fikse, ose përqindje e çmimit.")),
                 F("fee_amount", "money", min=0, list=True,
                   label=T("Fixed fee", "الرسوم الثابتة", "Tarifa fikse"),
                   help=T("For a fixed fee only.", "للرسوم الثابتة فقط.", "Vetëm për tarifë fikse.")),
                 F("fee_percent", "number", min=0.01, max=100, list=True,
                   label=T("Fee %", "النسبة %", "Tarifa %"),
                   help=T("For a percentage only, e.g. 2.5 for 2.5% of the price (of the monthly rent for a "
                          "rental). Worked out again on the agreed price.",
                          "للنسبة فقط، مثلًا 2.5 تعني 2.5% من السعر (ومن الإيجار الشهري في الإيجار). "
                          "تُحسب من جديد على السعر المتفق عليه.",
                          "Vetëm për përqindje, p.sh. 2.5 për 2.5% të çmimit (të qirasë mujore për qira). "
                          "Rillogaritet mbi çmimin e rënë dakord.")),
                 F("min_fee", "money", min=0,
                   label=T("Lowest fee", "أقل رسوم", "Tarifa më e ulët"),
                   help=T("Optional, for a percentage.", "اختياري، للنسبة.", "Opsionale, për përqindje.")),
                 F("max_fee", "money", min=0,
                   label=T("Highest fee", "أعلى رسوم", "Tarifa më e lartë"),
                   help=T("Optional, for a percentage.", "اختياري، للنسبة.", "Opsionale, për përqindje.")),
                 F("paid_by", "enum", options=("buyer", "seller", "split"), required=True, list=True, filter=True,
                   label=T("Paid by", "يدفعها", "E paguan")),
                 F("note", "text", max_length=300, label=T("Note shown to clients", "ملاحظة تظهر للعملاء",
                                                          "Shënim për klientët")),
                 F("is_active", "bool", list=True, filter=True),
                 CREATED, UPDATED]),
    Resource("calendar_blocks", "booking.calendar_blocks", T("Calendar blocks", "حظر التقويم", "Bllokimet e kalendarit"),
             "bookings", "bookings", fields=[
                 ID,
                 ref("listing_id", "listings", required=True, create_only=True, list=True, filter=True),
                 F("period", "range", cast="daterange", required=True, list=True),
                 F("kind", "enum", options=("booking_hold", "booking", "owner_block", "maintenance", "external_ical"),
                   required=True, list=True, filter=True),
                 F("is_active", "bool", list=True, filter=True),
                 F("expires_at", "datetime"),
                 CREATED]),
    Resource("rate_rules", "booking.rate_rules", T("Nightly rates", "أسعار الليالي", "Tarifat"), "bookings", "bookings",
             default_sort="priority", fields=[
                 ID,
                 ref("listing_id", "listings", required=True, list=True, filter=True),
                 F("period", "range", cast="daterange", required=True, list=True),
                 F("nightly_amount", "money", required=True, list=True, min=0),
                 tref("currency", "currencies", required=True),
                 F("weekly_discount_bps", "int", min=0, max=10000),
                 F("monthly_discount_bps", "int", min=0, max=10000),
                 F("min_nights", "int", min=1),
                 F("priority", "int", list=True, sort=True)]),

    # ============================== FINANCE ==============================
    Resource("payments", "payment.payments", T("Payments", "المدفوعات", "Pagesat"), "finance", "finance",
             can_create=False, can_update=False, can_delete=False, fields=[
                 ID,
                 F("purpose", "text", readonly=True, list=True, filter=True),
                 ref("payer_account_id", "accounts", readonly=True, list=True),
                 F("amount", "money", readonly=True, list=True, sort=True),
                 F("currency", "char", readonly=True, list=True),
                 F("provider", "text", readonly=True, list=True, filter=True),
                 F("provider_ref", "text", readonly=True, search=True),
                 F("status", "text", readonly=True, list=True, filter=True),
                 CREATED]),
    # Every booking that moves money (car rentals now, Stays next): what the customer paid, the gateway's and
    # VENDII's fees, and what the merchant gets (card) or owes (cash). Staff record the payout or the fee received.
    Resource("payouts", "booking.payouts", T("Booking payouts", "تحويلات الحجوزات", "Pagesat e rezervimeve"), "finance",
             "finance", label_sql="t.code", can_create=False, can_update=False, can_delete=False,
             default_sort="due_on", country_column="country_code",
             actions=(Action("mark_paid", T("Mark paid out", "تسجيل التحويل", "Shëno si të paguar"), needs_reason=True),
                      Action("mark_settled", T("Mark fee received", "تسجيل استلام العمولة", "Shëno tarifën e marrë"),
                             needs_reason=True)),
             fields=[
                 ID,
                 F("code", "text", readonly=True, list=True, search=True),
                 F("source", "enum", options=("car_rental", "stay"), readonly=True, list=True, filter=True),
                 ref("merchant_account_id", "accounts", readonly=True, list=True, filter=True),
                 ref("customer_account_id", "accounts", readonly=True),
                 ref("listing_id", "listings", readonly=True),
                 F("title", "text", readonly=True, search=True),
                 F("country_code", "char", readonly=True, filter=True),
                 F("method", "enum", options=("card", "cash"), readonly=True, list=True, filter=True),
                 F("currency", "char", readonly=True, list=True),
                 F("gross", "money", readonly=True, list=True, sort=True),
                 F("gateway_fee", "money", readonly=True),
                 F("platform_fee", "money", readonly=True, list=True),
                 F("net", "money", readonly=True, list=True, sort=True),
                 F("test", "bool", readonly=True, filter=True),
                 F("status", "enum", options=("pending", "held", "due", "paid", "owed", "settled", "cancelled"),
                   readonly=True, list=True, filter=True),
                 F("due_on", "date", readonly=True, list=True, sort=True),
                 F("paid_at", "datetime", readonly=True),
                 F("reference", "text", readonly=True, search=True),
                 F("note", "textarea", readonly=True),
                 CREATED]),
    Resource("ledger_accounts", "payment.ledger_accounts", T("Chart of accounts", "دليل الحسابات", "Plani kontabël"),
             "finance", "finance", pk=("code",), label_sql="t.code", default_sort="code", fields=[
                 F("code", "text", required=True, create_only=True, list=True, search=True, sort=True, max_length=80),
                 F("name", "text", required=True, list=True, max_length=120),
                 F("kind", "enum", options=("asset", "liability", "revenue", "expense", "equity"), required=True, list=True,
                   filter=True)]),
    Resource("ledger_entries", "payment.ledger_entries", T("Ledger", "دفتر القيود", "Libri"), "finance", "finance",
             can_create=False, can_update=False, can_delete=False, default_sort="-occurred_at", fields=[
                 ID,
                 F("journal_id", "uuid", readonly=True, list=True, filter=True),
                 tref("account_code", "ledger_accounts", readonly=True, list=True, filter=True),
                 F("direction", "text", readonly=True, list=True),
                 F("amount", "money", readonly=True, list=True),
                 F("currency", "char", readonly=True, list=True),
                 F("description", "text", readonly=True, search=True),
                 F("occurred_at", "datetime", readonly=True, list=True, sort=True)]),
    Resource("commission_rules", "payment.commission_rules", T("Commission rules", "قواعد العمولة", "Rregullat e komisionit"),
             "finance", "finance", fields=[
                 ID,
                 tref("country_code", "countries", list=True, filter=True),
                 tref("sector_key", "sectors", list=True, filter=True),
                 tref("transaction_type", "transaction_types", list=True),
                 F("rate_bps", "int", list=True, min=0, max=10000),
                 F("fixed_amount", "money", min=0),
                 F("min_amount", "money", min=0),
                 F("max_amount", "money", min=0),
                 tref("currency", "currencies", required=True),
                 F("payer", "enum", options=("buyer", "seller", "split"), required=True, list=True),
                 F("active_from", "datetime", list=True),
                 F("active_to", "datetime"),
                 CREATED]),
    Resource("plans", "payment.plans", T("Subscription plans", "باقات الاشتراك", "Planet"), "finance", "finance",
             pk=("key",), label_sql="t.key", default_sort="key", soft_delete={"is_active": "false"}, fields=[
                 F("key", "text", required=True, create_only=True, list=True, max_length=40),
                 F("name_i18n", "i18n", required=True, list=True),
                 F("audience", "enum", options=("individual", "organization", "broker"), required=True, list=True),
                 F("price_amount", "money", required=True, list=True, min=0),
                 tref("currency", "currencies", required=True),
                 F("interval", "enum", options=("month", "year"), required=True, list=True),
                 F("description_i18n", "i18n"),
                 F("entitlements", "json", required=True,
                   help=T("agent_negotiations and ai_credits per month (-1 = no limit), workspace (true/false), "
                          "qpip_plan (free, business, enterprise)",
                          "agent_negotiations و ai_credits شهريًا (‎-1 = بلا حد)، workspace (true/false)، "
                          "qpip_plan (free أو business أو enterprise)",
                          "agent_negotiations dhe ai_credits në muaj (-1 = pa kufi), workspace (true/false), "
                          "qpip_plan (free, business, enterprise)")),
                 F("sort", "int", list=True, sort=True),
                 F("is_default", "bool", list=True),
                 F("is_active", "bool", list=True)]),
    Resource("subscriptions", "payment.subscriptions", T("Subscriptions", "الاشتراكات", "Abonimet"), "finance", "finance",
             can_create=False, can_delete=False, fields=[
                 ID,
                 ref("account_id", "accounts", readonly=True, list=True),
                 tref("plan_key", "plans", readonly=True, list=True, filter=True),
                 F("status", "enum", options=("trialing", "active", "past_due", "cancelled", "expired"), list=True,
                   filter=True),
                 F("public_code", "text", readonly=True, list=True),
                 F("amount", "money", readonly=True, list=True),
                 F("current_period_start", "datetime", readonly=True),
                 F("current_period_end", "datetime", list=True, sort=True),
                 F("cancel_at_period_end", "bool"),
                 CREATED]),
    Resource("usage", "payment.usage", T("Plan usage", "استهلاك الباقات", "Përdorimi i planeve"), "finance", "finance",
             pk=("account_id", "metric", "period"), can_create=False, can_delete=False, default_sort="-period",
             description=T("What each account used this month. Lower 'used' to give someone more this month.",
                           "ما استهلكه كل حساب هذا الشهر. قلّل «used» لتمنح أحدًا رصيدًا إضافيًا هذا الشهر.",
                           "Sa ka përdorur çdo llogari këtë muaj. Ulni 'used' për t'i dhënë dikujt më shumë."),
             fields=[
                 ref("account_id", "accounts", readonly=True, list=True, filter=True),
                 F("metric", "enum", options=("agent_negotiations", "ai_credits"), readonly=True, list=True, filter=True),
                 F("period", "date", readonly=True, list=True, sort=True),
                 F("used", "int", list=True, sort=True, min=0),
                 UPDATED]),
    Resource("workspaces", "integrations.qpip_workspaces", T("Team workspaces", "مساحات عمل الفرق", "Hapësirat e ekipeve"),
             "finance", "finance", pk=("account_id",), can_create=False, can_delete=False, default_sort="-created_at",
             description=T("Business workspaces on Q-pip. The plan follows the business plan; suspend the business "
                           "account to pause its workspace.",
                           "مساحات عمل الشركات على Q-pip. الباقة تتبع باقة الشركة؛ علّق حساب الشركة لإيقاف مساحتها.",
                           "Hapësirat e bizneseve në Q-pip. Plani ndjek planin e biznesit."),
             fields=[
                 ref("account_id", "accounts", readonly=True, list=True),
                 F("tenant_id", "text", readonly=True, list=True),
                 F("plan_id", "text", readonly=True, list=True, filter=True),
                 F("status", "enum", options=("active", "suspended"), readonly=True, list=True, filter=True),
                 F("last_synced_at", "datetime", readonly=True, list=True),
                 F("last_error", "text", readonly=True),
                 CREATED]),

    # ============================== ADS & PROMOTIONS ==============================
    Resource("ad_products", "ads.products", T("Promotion options", "خيارات الترويج", "Opsionet e promovimit"), "ads", "ads",
             pk=("key",), label_sql="t.key", default_sort="sort_order", soft_delete={"is_active": "false"},
             description=T("Levels (Featured, Premium, Top, Halo), ribbons and flash deals a seller can buy.",
                           "المستويات (مميّز، بريميوم، توب، هالة) والشرائط وعروض الفلاش اللي البائع يقدر يشتريها."),
             fields=[
                 F("key", "text", required=True, create_only=True, list=True, max_length=40),
                 F("kind", "enum", options=("tier", "ribbon", "flash", "social"), required=True, create_only=True, list=True,
                   filter=True),
                 F("level", "int", min=1, max=4, list=True),
                 F("name_i18n", "i18n", required=True, list=True),
                 F("description_i18n", "i18n"),
                 F("ribbon_i18n", "i18n", help=T("The words printed on the strip.", "الكلام المكتوب على الشريط.")),
                 F("tone", "enum", options=("blue", "orange", "red", "halo", "ink", "signal", "violet", "teal", "rose"),
                   required=True, list=True),
                 F("benefits", "tags", options=("rank_boost", "ribbon", "highlight", "homepage", "pinned", "spotlight",
                                                "double_width", "saved_search_push", "countdown")),
                 F("allowed_durations", "tags", options=("1d", "3d", "7d", "14d", "30d"),
                   help=T("Empty = every duration.", "فاضي = كل المدد.")),
                 F("channels", "tags", options=("facebook", "instagram", "tiktok"),
                   help=T("Social options: where the listing is published.", "خيارات السوشيال: المنصات اللي الإعلان بيتنشر عليها.")),
                 F("includes_i18n", "json", help=T("Social options: bullet points per language.", "خيارات السوشيال: نقاط المميزات لكل لغة.")),
                 F("sort_order", "int", list=True, sort=True),
                 F("is_active", "bool", list=True)]),
    Resource("ad_durations", "ads.durations", T("Promotion durations", "مدد الترويج", "Kohëzgjatjet"), "ads", "ads",
             pk=("key",), label_sql="t.key", default_sort="sort_order", soft_delete={"is_active": "false"}, fields=[
                 F("key", "text", required=True, create_only=True, list=True, max_length=6),
                 F("hours", "int", required=True, list=True, min=1),
                 F("label_i18n", "i18n", required=True, list=True),
                 F("sort_order", "int", list=True),
                 F("is_active", "bool", list=True)]),
    Resource("ad_product_prices", "ads.product_prices", T("Promotion prices", "أسعار الترويج", "Çmimet e promovimit"),
             "ads", "ads", default_sort="product_key",
             description=T("One price per option, duration and country (optionally per sector).",
                           "سعر لكل خيار ومدة ودولة (وممكن لكل قسم)."),
             fields=[
                 ID,
                 tref("product_key", "ad_products", required=True, list=True, filter=True),
                 tref("duration_key", "ad_durations", required=True, list=True, filter=True),
                 tref("country_code", "countries", required=True, list=True, filter=True),
                 tref("sector_key", "sectors", list=True, filter=True),
                 F("amount", "money", required=True, list=True, min=0),
                 tref("currency", "currencies", required=True, list=True),
                 F("active_from", "datetime"),
                 F("active_to", "datetime"),
                 CREATED]),
    Resource("ad_orders", "ads.orders", T("Promotion orders", "طلبات الترويج", "Porositë e promovimit"), "ads", "ads",
             label_sql="t.public_code", can_create=False, can_delete=False, fields=[
                 ID,
                 F("public_code", "text", readonly=True, list=True, search=True),
                 ref("account_id", "accounts", readonly=True, list=True),
                 ref("listing_id", "listings", readonly=True, list=True),
                 tref("country_code", "countries", readonly=True, list=True, filter=True),
                 F("status", "enum", options=("pending_payment", "paid", "cancelled", "expired", "refunded"),
                   list=True, filter=True),
                 F("subtotal", "money", readonly=True),
                 F("discount", "money", readonly=True),
                 F("total", "money", readonly=True, list=True),
                 tref("currency", "currencies", readonly=True, list=True),
                 F("paid_at", "datetime", readonly=True, list=True),
                 CREATED]),
    Resource("ad_boosts", "ads.boosts", T("Running promotions", "الترويجات الشغّالة", "Promovimet aktive"), "ads", "ads",
             can_create=False, can_delete=False, default_sort="-created_at", fields=[
                 ID,
                 ref("listing_id", "listings", readonly=True, list=True),
                 tref("product_key", "ad_products", readonly=True, list=True, filter=True),
                 F("kind", "enum", options=("tier", "ribbon", "flash", "social"), readonly=True, list=True, filter=True),
                 F("level", "int", readonly=True, list=True),
                 F("period", "range", readonly=True, list=True),
                 F("options", "json", readonly=True),
                 F("status", "enum", options=("active", "cancelled", "refunded"), list=True, filter=True),
                 CREATED]),
    Resource("ad_placements", "ads.placements", T("Ad placements", "أماكن الإعلانات", "Vendet e reklamave"), "ads", "ads",
             label_sql="t.key", default_sort="key", soft_delete={"is_active": "false"}, fields=[
                 ID,
                 F("key", "text", required=True, create_only=True, list=True, max_length=60),
                 F("page", "enum", options=("home", "category", "subcategory", "search", "listing_detail", "content"),
                   required=True, list=True, filter=True),
                 tref("sector_key", "sectors"),
                 F("format", "enum", options=("listing_card", "banner_wide", "banner_square", "native_card"),
                   required=True, list=True),
                 F("sizes", "json", required=True),
                 F("max_items", "int", min=1),
                 F("frequency_cap_per_day", "int", min=0),
                 F("source", "enum", options=("off", "house", "google", "house_then_google"), required=True, list=True,
                   help=T("house = your own banners, google = AdSense, house_then_google = yours first, AdSense when none.",
                          "house = بنراتك، google = إعلانات جوجل، house_then_google = بنراتك الأول ولو مفيش يبقى جوجل.")),
                 F("google_client", "text", max_length=40, help=T("ca-pub-…", "ca-pub-…")),
                 F("google_slot", "text", max_length=12),
                 F("every_n", "int", min=3, max=50, help=T("Search: one ad per N cards.", "البحث: إعلان كل N كارت.")),
                 F("countries", "tags"),
                 F("is_active", "bool", list=True)]),
    Resource("house_banners", "ads.house_banners", T("Site banners", "بنرات الموقع", "Banerat e faqes"), "ads", "ads",
             label_sql="t.name", default_sort="-created_at", soft_delete={"is_active": "false"},
             description=T("Your own banners in the ad slots: schedule, target and track them.",
                           "بنراتك الخاصة في أماكن الإعلانات: جدولها واستهدفها وتابع نتايجها."),
             fields=[
                 ID,
                 F("name", "text", required=True, list=True, search=True, max_length=80),
                 tref("placement_key", "ad_placements", required=True, list=True, filter=True),
                 F("title_i18n", "i18n", required=True),
                 F("body_i18n", "i18n"),
                 F("cta_i18n", "i18n"),
                 F("image_url", "image", max_length=1000),
                 F("link_url", "text", required=True, max_length=500,
                   help=T("A page on the site (/sell) or https://…", "صفحة في الموقع (/sell) أو https://…")),
                 F("tone", "enum", options=("cobalt", "night", "signal", "violet", "teal", "rose"), required=True),
                 F("sponsor", "text", max_length=80),
                 F("countries", "tags"),
                 F("locales", "tags", options=("sq", "en", "it", "ar")),
                 F("sectors", "tags", options=("real_estate", "vehicles")),
                 F("weight", "int", min=1, max=100),
                 F("starts_at", "datetime", list=True),
                 F("ends_at", "datetime", list=True),
                 F("impressions", "int", readonly=True, list=True),
                 F("clicks", "int", readonly=True, list=True),
                 F("is_active", "bool", list=True),
                 CREATED]),
    Resource("mailboxes", "admin.mailboxes", T("Email addresses", "عناوين البريد", "Adresat e emailit"), "site", "inbox",
             pk=("address",), label_sql="t.address", default_sort="sort", soft_delete={"is_active": "false"},
             description=T("VENDII's own addresses read in Dashboard → Inbox. Mail to an unknown address lands in the catch-all. "
                           "People in 'notify' get a short email when something new arrives.",
                           "عناوين VENDII التي تُقرأ في الداشبورد ← البريد. أي بريد لعنوان غير معروف يذهب للعنوان الشامل. "
                           "من في 'notify' يصله تنبيه قصير عند وصول رسالة."),
             fields=[
                 F("address", "text", required=True, create_only=True, list=True, max_length=200),
                 F("name", "text", required=True, list=True, max_length=80,
                   help=T("Shown as the sender, e.g. VENDII Support.", "يظهر كاسم المرسل، مثل VENDII Support.")),
                 F("description", "text"),
                 F("signature", "textarea", help=T("Added under every reply.", "يُضاف تحت كل رد.")),
                 F("notify_emails", "tags", help=T("Personal emails told about new mail.", "إيميلات شخصية يصلها تنبيه بالبريد الجديد.")),
                 F("is_catch_all", "bool", list=True),
                 F("sort", "int", sort=True),
                 F("is_active", "bool", list=True)]),
    Resource("banner_plans", "ads.banner_plans", T("Banner prices", "أسعار البنرات", "Çmimet e banerëve"), "ads", "ads",
             pk=("key",), label_sql="t.key", default_sort="sort", soft_delete={"is_active": "false"},
             description=T("What a business pays for a banner slot, per duration. The launch discount is applied on top "
                           "(Settings → marketing.launch_discount_pct).",
                           "سعر مكان البنر لكل مدة للشركات. خصم الإطلاق بيتطبق عليه (الإعدادات ← marketing.launch_discount_pct)."),
             fields=[
                 F("key", "text", required=True, create_only=True, list=True, max_length=60),
                 tref("placement_key", "ad_placements", required=True, list=True, filter=True),
                 F("days", "int", required=True, min=1, max=365, list=True),
                 F("price_amount", "money", required=True, min=0, list=True),
                 tref("currency", "currencies", required=True, list=True),
                 F("max_live", "int", min=1, max=20, help=T("Campaigns rotating in the slot at once.", "عدد الحملات اللي بتتناوب في المكان.")),
                 F("sort", "int", list=True, sort=True),
                 F("is_active", "bool", list=True)]),
    Resource("marketing_services", "ads.marketing_services", T("Marketing packages", "باقات التسويق", "Paketat e marketingut"),
             "ads", "ads", pk=("key",), label_sql="t.key", default_sort="sort", soft_delete={"is_active": "false"},
             description=T("Banner design and social media packages for businesses. Packages with duration prices "
                           "use those; the price here is for single services such as design.",
                           "تصميم البنر وباقات السوشيال للشركات. الباقات اللي ليها أسعار حسب المدة بتستخدمها، والسعر هنا للخدمات الثابتة زي التصميم."),
             fields=[
                 F("key", "text", required=True, create_only=True, list=True, max_length=40),
                 F("kind", "enum", options=("design", "social"), required=True, list=True, filter=True),
                 F("name_i18n", "i18n", required=True, list=True),
                 F("description_i18n", "i18n"),
                 F("includes_i18n", "json"),
                 F("channels", "tags", options=("facebook", "instagram", "tiktok")),
                 F("price_amount", "money", required=True, min=0, list=True),
                 tref("currency", "currencies", required=True),
                 F("delivery_hours", "int", min=1, max=2160, list=True),
                 F("sort", "int", list=True, sort=True),
                 F("is_active", "bool", list=True)]),
    Resource("marketing_service_prices", "ads.marketing_service_prices",
             T("Marketing package prices", "أسعار باقات التسويق", "Çmimet e paketave"), "ads", "ads",
             pk=("service_key", "days"), label_sql="t.service_key || ' · ' || t.days", default_sort="service_key",
             soft_delete={"is_active": "false"}, fields=[
                 tref("service_key", "marketing_services", required=True, create_only=True, list=True, filter=True),
                 F("days", "int", required=True, create_only=True, min=1, max=365, list=True),
                 F("price_amount", "money", required=True, min=0, list=True),
                 tref("currency", "currencies", required=True, list=True),
                 F("is_active", "bool", list=True)]),
    Resource("ad_campaigns", "ads.campaigns", T("Ad campaigns", "الحملات الإعلانية", "Fushatat"), "ads", "ads",
             label_sql="t.name", can_create=False, actions=[A_APPROVE, A_REJECT], fields=[
                 ID,
                 ref("advertiser_account_id", "accounts", readonly=True, list=True),
                 F("name", "text", readonly=True, list=True, search=True),
                 F("objective", "text", readonly=True, list=True),
                 F("status", "enum", options=("draft", "in_review", "approved", "rejected", "active", "paused", "ended"),
                   list=True, filter=True),
                 F("targeting", "json", readonly=True),
                 F("budget_amount", "money", readonly=True, list=True),
                 F("review", "json"),
                 CREATED, UPDATED]),

    # ============================== WEBSITE ==============================
    Resource("homepage_sections", "admin.homepage_sections", T("Homepage sections", "أقسام الصفحة الرئيسية", "Seksionet e faqes"),
             "site", "homepage", default_sort="sort_order",
             description=T("What the homepage shows, in order. kind decides the block; config holds its options.",
                           "ما تعرضه الصفحة الرئيسية بالترتيب. النوع يحدد شكل القسم، والإعدادات تحمل خياراته."),
             fields=[
                 ID,
                 F("key", "text", required=True, list=True, max_length=60),
                 F("kind", "enum", options=("hero", "listing_rail", "category_grid", "location_grid", "banner_slot",
                                            "search_suggestions", "ai_recommendations"), required=True, list=True,
                   filter=True),
                 F("config", "json"),
                 tref("country_code", "countries", list=True, filter=True),
                 tref("locale", "languages", list=True),
                 F("audience", "text", max_length=40),
                 SORT,
                 F("visible_from", "datetime"),
                 F("visible_to", "datetime"),
                 F("is_active", "bool", list=True, filter=True),
                 UPDATED]),
    Resource("settings", "admin.settings", T("Platform settings", "إعدادات المنصة", "Cilësimet"), "site", "settings",
             pk=("key",), default_sort="key", fields=[
                 F("key", "text", required=True, create_only=True, list=True, search=True, sort=True, max_length=80),
                 F("value", "json", required=True, list=True),
                 F("description", "text", list=True, max_length=300),
                 ref("updated_by", "users", readonly=True),
                 UPDATED]),
    Resource("feature_flags", "admin.feature_flags", T("Feature switches", "مفاتيح المزايا", "Çelësat e veçorive"),
             "site", "settings", pk=("key",), default_sort="key", fields=[
                 F("key", "text", required=True, create_only=True, list=True, search=True, max_length=80),
                 F("enabled", "bool", list=True, filter=True),
                 F("rules", "json", list=True),
                 UPDATED]),
    Resource("notifications", "notify.notifications", T("Notifications sent", "الإشعارات المرسلة", "Njoftimet"),
             "site", "system", can_create=False, can_update=False, fields=[
                 ID,
                 ref("account_id", "accounts", readonly=True, list=True, filter=True),
                 F("kind", "text", readonly=True, list=True, filter=True),
                 F("title_key", "text", readonly=True),
                 F("params", "json", readonly=True),
                 F("read_at", "datetime", readonly=True, list=True),
                 CREATED]),

    # ============================== TEAM ==============================
    Resource("staff_roles", "admin.staff_roles", T("Staff roles", "أدوار الفريق", "Rolet e stafit"), "team", "staff",
             pk=("key",), label_sql="t.key", default_sort="key", fields=[
                 F("key", "text", required=True, create_only=True, list=True, max_length=40),
                 F("name", "text", required=True, list=True, max_length=80),
                 F("permissions", "tags", required=True, list=True, max_length=60)]),
    Resource("staff_members", "admin.staff_members", T("Staff members", "أعضاء الفريق", "Anëtarët e stafit"), "team", "staff",
             pk=("user_id", "role_key"), default_sort="-granted_at", can_update=True, fields=[
                 ref("user_id", "users", required=True, create_only=True, list=True, filter=True),
                 tref("role_key", "staff_roles", required=True, create_only=True, list=True, filter=True),
                 F("country_scope", "tags", max_length=2, list=True),
                 ref("granted_by", "users", readonly=True, list=True),
                 F("granted_at", "datetime", readonly=True, list=True, sort=True)]),

    # ============================== AI ==============================
    Resource("prompt_templates", "ai.prompt_templates", T("AI prompts", "قوالب الذكاء الاصطناعي", "Shabllonet AI"), "ai", "ai",
             pk=("key", "version"), default_sort="key", fields=[
                 F("key", "text", required=True, create_only=True, list=True, search=True, max_length=60),
                 F("version", "int", required=True, create_only=True, list=True, min=1),
                 F("template", "textarea", required=True, max_length=50_000),
                 F("output_schema", "json"),
                 F("model_key", "text", required=True, list=True, max_length=80),
                 F("is_active", "bool", list=True, filter=True),
                 CREATED]),
    Resource("ai_usage", "ai.usage", T("AI usage", "استهلاك الذكاء الاصطناعي", "Përdorimi AI"), "ai", "ai",
             can_create=False, can_update=False, can_delete=False, fields=[
                 ID,
                 ref("account_id", "accounts", readonly=True, list=True),
                 F("task_key", "text", readonly=True, list=True, filter=True),
                 F("model_key", "text", readonly=True, list=True, filter=True),
                 F("input_tokens", "int", readonly=True, list=True),
                 F("output_tokens", "int", readonly=True, list=True),
                 F("cost_micros", "money", readonly=True, list=True, sort=True),
                 F("latency_ms", "int", readonly=True),
                 F("status", "text", readonly=True, list=True, filter=True),
                 CREATED]),

    # ============================== SYSTEM ==============================
    Resource("audit_log", "core.audit_log", T("Audit log", "سجل التدقيق", "Regjistri i auditimit"), "system", "system",
             can_create=False, can_update=False, can_delete=False, default_sort="-occurred_at", fields=[
                 ID,
                 F("occurred_at", "datetime", readonly=True, list=True, sort=True),
                 ref("actor_user_id", "users", readonly=True, list=True, filter=True),
                 F("actor_kind", "text", readonly=True, list=True, filter=True),
                 F("action", "text", readonly=True, list=True, filter=True, search=True),
                 F("target_type", "text", readonly=True, list=True, filter=True),
                 F("target_id", "uuid", readonly=True, list=True),
                 F("before", "json", readonly=True),
                 F("after", "json", readonly=True),
                 F("trace_id", "text", readonly=True, search=True)]),
    Resource("outbox_events", "core.outbox_events", T("Event queue", "طابور الأحداث", "Radha e ngjarjeve"), "system", "system",
             can_create=False, can_update=False, can_delete=False, default_sort="-occurred_at", actions=[A_RETRY], fields=[
                 ID,
                 F("event_type", "text", readonly=True, list=True, filter=True, search=True),
                 F("aggregate_type", "text", readonly=True, list=True, filter=True),
                 F("aggregate_id", "uuid", readonly=True, list=True),
                 F("actor_kind", "text", readonly=True),
                 F("payload", "json", readonly=True),
                 F("occurred_at", "datetime", readonly=True, list=True, sort=True),
                 F("published_at", "datetime", readonly=True, list=True),
                 F("attempts", "int", readonly=True, list=True),
                 F("last_error", "text", readonly=True, list=True)]),
]


COUNTRY_COLUMNS = {"countries": "code"}
NOT_SCOPED = {"users", "accounts"}  # people move between countries; scoped staff still see them (read) via listings


# --- navigation -------------------------------------------------------------------------------------------
# Where each table shows in the dashboard. The section above in each declaration is the domain the table belongs to;
# this map is how staff find it: by the job they are doing, not by the database schema. Every table must be listed
# here (check_registry says so), and a section only shows to staff who can read at least one of its tables.

def _sec(en: str, ar: str, sq: str, it: str) -> dict[str, str]:
    return {"en": en, "ar": ar, "sq": sq, "it": it}


SECTIONS: list[tuple[str, dict[str, str]]] = [
    # Everyday work
    ("people", _sec("People & accounts", "الناس والحسابات", "Njerëzit dhe llogaritë", "Persone e account")),
    ("listings", _sec("Listings & projects", "الإعلانات والمشروعات", "Njoftimet dhe projektet", "Annunci e progetti")),
    ("deals", _sec("Deals & mediation", "الصفقات والوساطة", "Marrëveshjet dhe ndërmjetësimi", "Trattative e mediazione")),
    ("bookings", _sec("Bookings & rentals", "الحجوزات والإيجار", "Rezervimet dhe qiratë", "Prenotazioni e affitti")),
    ("safety", _sec("Safety & reviews", "الأمان والتقييمات", "Siguria dhe vlerësimet", "Sicurezza e recensioni")),
    ("messages", _sec("Messages & notifications", "الرسائل والإشعارات", "Mesazhet dhe njoftimet", "Messaggi e notifiche")),
    # Money
    ("money", _sec("Payments & subscriptions", "المدفوعات والاشتراكات", "Pagesat dhe abonimet", "Pagamenti e abbonamenti")),
    ("promotion", _sec("Promotion & marketing", "الترويج والتسويق", "Promovimi dhe marketingu", "Promozione e marketing")),
    # Setting the platform up
    ("catalog", _sec("Categories & attributes", "الأقسام والخصائص", "Kategoritë dhe atributet", "Categorie e caratteristiche")),
    ("places", _sec("Countries, currencies & places", "الدول والعملات والمناطق", "Vendet, monedhat dhe zonat",
                    "Paesi, valute e luoghi")),
    ("site", _sec("Website & languages", "الموقع واللغات", "Faqja dhe gjuhët", "Sito e lingue")),
    ("team", _sec("Team & permissions", "الفريق والصلاحيات", "Ekipi dhe lejet", "Team e permessi")),
    ("tech", _sec("AI & system", "الذكاء الاصطناعي والنظام", "AI dhe sistemi", "IA e sistema")),
]

NAV_SECTION: dict[str, str] = {
    # People & accounts
    "users": "people", "accounts": "people", "organizations": "people", "organization_members": "people",
    "organization_invites": "people", "organization_groups": "people",
    "broker_profiles": "people", "delegations": "people", "verifications": "people", "blocks": "people",
    # Listings & projects
    "listings": "listings", "projects": "listings", "project_updates": "listings", "listing_media": "listings",
    "status_history": "listings", "price_history": "listings", "saved_searches": "listings",
    # Deals & mediation
    "deals": "deals", "negotiations": "deals", "disputes": "deals", "hunts": "deals", "listing_agents": "deals",
    "mediation_fees": "deals",
    # Bookings & rentals
    "bookings": "bookings", "stay_bookings": "bookings", "rental_applications": "bookings",
    "calendar_blocks": "bookings", "rate_rules": "bookings",
    # Safety & reviews
    "reports": "safety", "moderation_cases": "safety", "risk_assessments": "safety", "signals": "safety",
    "trust_scores": "safety", "duplicate_candidates": "safety", "reviews": "safety", "review_dimensions": "safety",
    # Messages & notifications
    "conversations": "messages", "messages": "messages", "notifications": "messages", "mailboxes": "messages",
    # Payments & subscriptions
    "payments": "money", "plans": "money", "subscriptions": "money", "usage": "money", "workspaces": "money",
    "commission_rules": "money", "ledger_accounts": "money", "ledger_entries": "money", "payouts": "money",
    # Promotion & marketing
    "ad_products": "promotion", "ad_durations": "promotion", "ad_product_prices": "promotion",
    "ad_orders": "promotion", "ad_boosts": "promotion", "ad_placements": "promotion", "house_banners": "promotion",
    "banner_plans": "promotion", "marketing_services": "promotion", "marketing_service_prices": "promotion",
    "ad_campaigns": "promotion",
    # Categories & attributes
    "sectors": "catalog", "categories": "catalog", "attribute_definitions": "catalog", "attribute_options": "catalog",
    "category_attributes": "catalog", "transaction_types": "catalog", "category_transaction_types": "catalog",
    "workflow_definitions": "catalog", "category_schemas": "catalog",
    # Countries, currencies & places
    "countries": "places", "currencies": "places", "fx_rates": "places", "locations": "places",
    "points_of_interest": "places",
    # Website & languages
    "homepage_sections": "site", "settings": "site", "feature_flags": "site", "languages": "site",
    "ui_strings": "site", "glossary_terms": "site", "content_translations": "site",
    # Team & permissions
    "staff_members": "team", "staff_roles": "team", "audit_log": "team",
    # AI & system
    "reply_agents": "tech", "agent_sessions": "tech", "prompt_templates": "tech", "ai_usage": "tech",
    "outbox_events": "tech",
}

# Italian names for the tables (the declarations carry English, Arabic and Albanian).
IT_TITLES: dict[str, str] = {
    "users": "Utenti", "accounts": "Account", "organizations": "Organizzazioni",
    "organization_members": "Membri delle organizzazioni", "organization_invites": "Inviti ai team",
    "organization_groups": "Gruppi aziendali", "broker_profiles": "Profili degli agenti",
    "delegations": "Deleghe", "verifications": "Verifiche", "blocks": "Blocchi tra utenti",
    "listings": "Annunci", "projects": "Nuovi progetti", "project_updates": "Aggiornamenti dei lavori",
    "listing_media": "Foto degli annunci", "status_history": "Storico degli stati", "price_history": "Storico dei prezzi",
    "saved_searches": "Ricerche salvate",
    "deals": "Trattative concluse", "negotiations": "Negoziazioni", "disputes": "Controversie",
    "hunts": "Agenti degli acquirenti", "listing_agents": "Agenti dei venditori", "mediation_fees": "Commissioni di mediazione",
    "bookings": "Prenotazioni", "stay_bookings": "Richieste di soggiorno", "rental_applications": "Richieste di affitto annuale",
    "calendar_blocks": "Blocchi del calendario", "rate_rules": "Tariffe per notte",
    "reports": "Segnalazioni", "moderation_cases": "Casi di moderazione", "risk_assessments": "Valutazioni del rischio",
    "signals": "Segnali di fiducia", "trust_scores": "Punteggi di fiducia", "duplicate_candidates": "Possibili duplicati",
    "reviews": "Recensioni", "review_dimensions": "Criteri delle recensioni",
    "conversations": "Conversazioni", "messages": "Messaggi", "notifications": "Notifiche inviate",
    "mailboxes": "Indirizzi email",
    "payments": "Pagamenti", "plans": "Piani di abbonamento", "subscriptions": "Abbonamenti", "usage": "Utilizzo dei piani",
    "workspaces": "Spazi di lavoro dei team", "commission_rules": "Regole di commissione",
    "ledger_accounts": "Piano dei conti", "ledger_entries": "Libro contabile", "payouts": "Pagamenti delle prenotazioni",
    "ad_products": "Opzioni di promozione", "ad_durations": "Durate delle promozioni", "ad_product_prices": "Prezzi delle promozioni",
    "ad_orders": "Ordini di promozione", "ad_boosts": "Promozioni attive", "ad_placements": "Spazi pubblicitari",
    "house_banners": "Banner del sito", "banner_plans": "Prezzi dei banner", "marketing_services": "Pacchetti di marketing",
    "marketing_service_prices": "Prezzi dei pacchetti di marketing", "ad_campaigns": "Campagne pubblicitarie",
    "sectors": "Settori", "categories": "Categorie", "attribute_definitions": "Caratteristiche",
    "attribute_options": "Opzioni delle caratteristiche", "category_attributes": "Caratteristiche per categoria",
    "transaction_types": "Tipi di transazione", "category_transaction_types": "Transazioni per categoria",
    "workflow_definitions": "Fasi delle trattative", "category_schemas": "Schemi pubblicati",
    "countries": "Paesi", "currencies": "Valute", "fx_rates": "Tassi di cambio", "locations": "Zone",
    "points_of_interest": "Punti di interesse",
    "homepage_sections": "Sezioni della home", "settings": "Impostazioni della piattaforma",
    "feature_flags": "Interruttori delle funzioni", "languages": "Lingue", "ui_strings": "Testi del sito",
    "glossary_terms": "Glossario", "content_translations": "Traduzioni dei contenuti",
    "staff_members": "Membri del team", "staff_roles": "Ruoli del team", "audit_log": "Registro delle attività",
    "reply_agents": "Assistenti", "agent_sessions": "Conversazioni degli assistenti", "prompt_templates": "Prompt IA",
    "ai_usage": "Consumo IA", "outbox_events": "Coda degli eventi",
}


def _with_labels(res: Resource) -> Resource:
    names = {f.name for f in res.fields}
    col = COUNTRY_COLUMNS.get(res.key) or ("country_code" if "country_code" in names and res.key not in NOT_SCOPED else None)
    return replace(res, country_column=col, section=NAV_SECTION.get(res.key, res.section),
                   title={**res.title, "it": IT_TITLES.get(res.key, res.title.get("en", res.key))},
                   fields=[f if f.label else replace(f, label=label_for(f.name)) for f in res.fields])


RESOURCES: dict[str, Resource] = {r.key: _with_labels(r) for r in RESOURCES_RAW}

PERMISSION_AREAS = sorted({r.area for r in RESOURCES.values()} | {"deals", "mediation"})


def check_registry() -> list[str]:
    """Static consistency checks (run in tests and at startup)."""
    problems = []
    sections = {k for k, _ in SECTIONS}
    for key in RESOURCES:
        if key not in NAV_SECTION:
            problems.append(f"{key}: not placed in a dashboard section (NAV_SECTION)")
        if key not in IT_TITLES:
            problems.append(f"{key}: no Italian title (IT_TITLES)")
    for key in NAV_SECTION:
        if key not in RESOURCES:
            problems.append(f"NAV_SECTION: unknown table {key}")
    used = {r.section for r in RESOURCES.values()}
    for key in sections - used:
        problems.append(f"section {key} has no tables")
    for r in RESOURCES.values():
        names = [f.name for f in r.fields]
        if len(names) != len(set(names)):
            problems.append(f"{r.key}: duplicate field")
        if r.section not in sections:
            problems.append(f"{r.key}: unknown section {r.section}")
        for pk in r.pk:
            if pk not in names:
                problems.append(f"{r.key}: pk {pk} is not a field")
        for f in r.fields:
            if f.ref and f.ref not in RESOURCES:
                problems.append(f"{r.key}.{f.name}: ref to unknown resource {f.ref}")
            if f.ref and f.kind == "ref" and RESOURCES.get(f.ref) and len(RESOURCES[f.ref].pk) != 1:
                problems.append(f"{r.key}.{f.name}: ref target has a composite key")
        if r.default_sort.lstrip("-") not in names:
            problems.append(f"{r.key}: default_sort {r.default_sort} is not a field")
        if r.hide_deleted and r.hide_deleted not in names:
            problems.append(f"{r.key}: hide_deleted column missing")
    return problems
