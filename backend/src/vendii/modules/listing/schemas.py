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


class ListingCreate(BaseModel):
    category_id: uuid.UUID
    transaction_type: str = Field(max_length=20)
    title: str = Field(min_length=5, max_length=120)
    description: str = Field(default="", max_length=8000)
    summary: str = Field(default="", max_length=160)   # one line shown on the listing card
    original_locale: str = Field(default="sq", max_length=10)
    seller_type: SellerType = "owner"
    price: PriceIn = PriceIn()
    location: LocationIn | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    contact_options: ContactOptions = ContactOptions()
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
    media: list[dict[str, Any]]
    seller: dict[str, Any]
    contact_options: dict[str, bool]
    phone_hint: str | None = None
    quality_score: int | None
    quality_breakdown: dict[str, int] | None = None
    published_at: datetime | None
    expires_at: datetime | None
    created_at: datetime
    updated_at: datetime
    is_owner: bool = False
    stats: dict[str, int] | None = None
    views: int = 0
    listing_badges: list[str] = []
    promo: dict[str, Any] = {}       # active tier, ribbons and flash deal
