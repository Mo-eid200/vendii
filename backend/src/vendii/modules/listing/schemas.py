from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

SellerType = Literal["owner", "private", "individual_broker", "licensed_agent", "agency", "developer",
                     "property_manager", "dealer", "business"]


class PriceIn(BaseModel):
    amount: int | None = Field(default=None, ge=0, le=10**14, description="minor units; null = price on request")
    currency: str = Field(default="EUR", pattern=r"^[A-Z]{3}$")
    period: Literal["once", "night", "day", "week", "month", "year", "hour"] | None = None
    negotiable: bool = True
    deposit_amount: int | None = Field(default=None, ge=0)


class LocationIn(BaseModel):
    location_id: uuid.UUID
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    precision: Literal["exact", "approximate", "area"] = "approximate"
    address: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _pair(self) -> LocationIn:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("give both lat and lng, or neither")
        return self


class ContactOptions(BaseModel):
    chat: bool = True
    phone: bool = False
    whatsapp: bool = False


class ScreeningQuestion(BaseModel):
    """A question applicants answer when they apply to a job (yes/no or one choice)."""
    id: str = Field(min_length=1, max_length=24, pattern=r"^[a-z0-9_-]+$")
    text: str = Field(min_length=3, max_length=200)
    kind: Literal["yes_no", "choice"] = "yes_no"
    options: list[str] = Field(default_factory=list, max_length=6)
    required: bool = True
    preferred: str | None = Field(default=None, max_length=80)   # the answer the employer hopes for; never shown to applicants
    must: bool = False   # the preferred answer is a must: anyone who answers otherwise goes to the end of the list

    @model_validator(mode="after")
    def _shape(self) -> ScreeningQuestion:
        self.options = [o.strip()[:80] for o in self.options if o.strip()]
        if self.kind == "choice" and len(self.options) < 2:
            raise ValueError("a choice question needs at least two options")
        if self.kind == "yes_no":
            self.options = []
            if self.preferred not in (None, "yes", "no"):
                raise ValueError("the preferred answer of a yes/no question is yes or no")
        elif self.preferred is not None and self.preferred not in self.options:
            raise ValueError("the preferred answer must be one of the options")
        if self.preferred is None:
            self.must = False        # a must needs an answer to be a must
        return self


class ListingCreate(BaseModel):
    category_id: uuid.UUID
    transaction_type: str = Field(max_length=20)
    title: str = Field(min_length=5, max_length=120)
    description: str = Field(default="", max_length=8000)
    summary: str = Field(default="", max_length=160)   # one line shown on the listing card
    original_locale: str = Field(default="sq", max_length=10)
    # People pick owner or broker (unset: what their profile says); a company's listing always carries its kind.
    seller_type: SellerType | None = None
    price: PriceIn = PriceIn()
    location: LocationIn | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    contact_options: ContactOptions = ContactOptions()
    screening: list[ScreeningQuestion] = Field(default_factory=list, max_length=10)   # jobs only
    on_behalf_of_account_id: uuid.UUID | None = None   # broker creating for an owner (needs delegation)
    source_url: str | None = Field(default=None, max_length=2000, pattern=r"^https?://")  # set by the import tool
    import_attested: bool = False   # seller confirmed the imported listing is their own

    @model_validator(mode="after")
    def _attest(self) -> ListingCreate:
        if self.source_url and not self.import_attested:
            raise ValueError("confirm that the imported listing is yours")
        return self


class ListingPatch(BaseModel):
    title: str | None = Field(default=None, min_length=5, max_length=120)
    description: str | None = Field(default=None, max_length=8000)
    summary: str | None = Field(default=None, max_length=160)
    price: PriceIn | None = None
    location: LocationIn | None = None
    attributes: dict[str, Any] | None = None
    contact_options: ContactOptions | None = None
    screening: list[ScreeningQuestion] | None = Field(default=None, max_length=10)
    seller_type: SellerType | None = None   # a person switching between owner and broker


class MediaAttach(BaseModel):
    asset_ids: list[uuid.UUID] = Field(min_length=1, max_length=30)
    cover_asset_id: uuid.UUID | None = None
    tags: dict[uuid.UUID, str] = Field(default_factory=dict)


class StatusChange(BaseModel):
    status: Literal["active", "paused", "sold", "rented", "archived", "draft"]
    reason: str | None = Field(default=None, max_length=300)


class ListingOut(BaseModel):
    id: uuid.UUID
    public_code: str
    status: str
    account_id: uuid.UUID
    sector_key: str
    category_id: uuid.UUID
    category_path: str
    transaction_type: str
    schema_version: int
    title: str
    description: str
    summary: str = ""
    original_locale: str
    translated: dict[str, str] | None = None
    price: dict[str, Any]
    location: dict[str, Any] | None
    attributes: dict[str, Any]
    screening: list[dict[str, Any]] = []
    media: list[dict[str, Any]]
    seller: dict[str, Any]
    seller_type: str | None = None           # owner, individual_broker, agency, developer, dealer, business, …
    seller_role: Literal["owner", "broker", "company"] | None = None   # the group buyers filter by
    contact_options: dict[str, bool]
    phone_hint: str | None = None
    quality_score: int | None
    quality_breakdown: dict[str, int] | None = None
    published_at: datetime | None
    expires_at: datetime | None
    created_at: datetime
    updated_at: datetime
    is_owner: bool = False
    can_edit: bool = False           # the viewer may change it (a business's agents: only the listings they handle)
    stats: dict[str, int] | None = None
    views: int = 0
    listing_badges: list[str] = []
    promo: dict[str, Any] = {}       # active tier, ribbons and flash deal
    price_history: dict[str, Any] | None = None   # first published price and each change since (real estate)
    breadcrumbs: list[dict[str, Any]] = []        # the property landing pages this listing belongs to
    showcase: dict[str, Any] | None = None        # video tour, 3D tour, floor plans, viewings (real estate)
