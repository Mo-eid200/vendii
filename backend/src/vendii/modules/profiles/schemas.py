"""Public profiles of sellers and buyers: people (photo), brokers, agencies, dealerships, stores, companies (logo)."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl, field_validator

SellerType = Literal["private", "broker", "agency", "developer", "dealership", "store", "company"]
BUSINESS_TYPES = {"agency", "developer", "dealership", "store", "company"}
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_HHMM = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
SOCIAL_KEYS = ("website", "facebook", "instagram", "tiktok", "youtube", "linkedin", "x")


class Images(BaseModel):
    """Ready-to-use image URLs. `square_*` for avatars/logos, `cover_*` for the banner."""
    small: str | None = None   # 96px
    medium: str | None = None  # 256px
    large: str | None = None   # 512px


class Cover(BaseModel):
    medium: str | None = None  # 960x320
    large: str | None = None   # 1920x640


class Stats(BaseModel):
    active_listings: int = 0
    completed_deals: int = 0
    review_count: int = 0
    rating: float | None = None
    response_rate: float | None = None
    median_response_minutes: int | None = None
    member_since: datetime


class License(BaseModel):
    number: str | None = None
    authority: str | None = None
    status: str = "unverified"
    expires_at: str | None = None


class ProfileCard(BaseModel):
    """Small seller/buyer block used on listing cards, chats, deals and reviews."""
    id: uuid.UUID
    handle: str | None
    name: str
    kind: Literal["individual", "organization"]
    seller_type: SellerType
    avatar: Images                   # a person's photo, or the business logo
    trust_score: int | None = None
    badges: list[str] = []
    verified: bool = False           # identity or business verified


class Profile(ProfileCard):
    tagline: str | None = None
    bio: str | None = None
    cover: Cover
    languages: list[str] = []
    city: str | None = None
    public_address: str | None = None
    map: dict[str, float] | None = None
    opening_hours: dict[str, list[list[str]]] = {}
    open_now: bool | None = None
    social_links: dict[str, str] = {}
    contact: dict[str, bool]        # {"chat": true, "phone": true, "whatsapp": true} — numbers are revealed on request
    phone_hint: str | None = None   # masked, e.g. "+35569 ••• ••67"; the full number needs a signed-in visitor
    license: License | None = None
    organization: dict[str, object] | None = None  # trade/legal name, founded, employees range, team size
    stats: Stats
    specialties: list[str] = []
    followers: int = 0                      # people following a business page (the count only, never who)
    listing_counts: dict[str, int] = {}     # live listings by sector, for the page's tabs


class JobRow(BaseModel):
    """One open position on a company's Jobs tab, with its fields already in the reader's language."""
    id: uuid.UUID
    code: str
    title: str
    category: str | None = None
    location: str | None = None
    published_at: datetime | None = None
    salary: dict[str, object] | None = None      # {"amount", "currency", "period"}; None when not shown
    employment_type: list[str] = []
    work_mode: list[str] = []
    experience_level: str | None = None
    visa_sponsorship: bool = False                # the company hires from abroad and handles the visa
    work_permit_support: bool = False
    promoted: bool = False


class JobsPage(BaseModel):
    items: list[JobRow]
    next_cursor: str | None = None


class ProfilePatch(BaseModel):
    display_name: str | None = Field(default=None, min_length=2, max_length=80)
    handle: str | None = Field(default=None, pattern=r"^[a-z0-9](?:[a-z0-9-]{1,30}[a-z0-9])$")
    tagline: str | None = Field(default=None, max_length=120)
    bio: str | None = Field(default=None, max_length=2000)
    languages: list[str] | None = Field(default=None, max_length=10)
    avatar_media_id: uuid.UUID | None = None   # person photo (individual) or logo (organization)
    cover_media_id: uuid.UUID | None = None
    remove_avatar: bool = False
    remove_cover: bool = False
    seller_type: Literal["private", "broker"] | None = None   # individuals only; businesses follow their kind
    public_address: str | None = Field(default=None, max_length=200)
    public_lat: float | None = Field(default=None, ge=-90, le=90)
    public_lng: float | None = Field(default=None, ge=-180, le=180)
    home_location_id: uuid.UUID | None = None
    opening_hours: dict[str, list[list[str]]] | None = None
    social_links: dict[str, HttpUrl] | None = None
    show_phone: bool | None = None
    is_public: bool | None = None
    # broker licence (individual brokers) — goes to manual review
    license_number: str | None = Field(default=None, max_length=60)
    license_authority: str | None = Field(default=None, max_length=120)
    specialties: list[str] | None = Field(default=None, max_length=12)
    # organization fields
    trade_name: str | None = Field(default=None, max_length=120)
    website: HttpUrl | None = None
    founded_year: int | None = Field(default=None, ge=1800, le=2100)
    employees_range: Literal["1", "2-10", "11-50", "51-200", "201-1000", "1000+"] | None = None

    @field_validator("opening_hours")
    @classmethod
    def _hours(cls, v: dict[str, list[list[str]]] | None) -> dict[str, list[list[str]]] | None:
        if v is None:
            return v
        for day, spans in v.items():
            if day not in DAYS:
                raise ValueError(f"unknown day {day!r}; use {', '.join(DAYS)}")
            if len(spans) > 3:
                raise ValueError("at most 3 opening spans per day")
            for span in spans:
                if len(span) != 2 or not all(_HHMM.match(t) for t in span) or span[0] >= span[1]:
                    raise ValueError(f"{day}: spans look like ['09:00','18:00']")
        return v

    @field_validator("social_links")
    @classmethod
    def _social(cls, v: dict[str, HttpUrl] | None) -> dict[str, HttpUrl] | None:
        if v and (bad := set(v) - set(SOCIAL_KEYS)):
            raise ValueError(f"unsupported links: {', '.join(sorted(bad))}")
        return v


class FollowBody(BaseModel):
    notify: bool = True   # new listings and jobs from this page reach you


class Completeness(BaseModel):
    percent: int
    missing: list[str]   # keys the UI turns into a checklist ("add_photo", "add_logo", "verify_phone", ...)


class DirectoryPage(BaseModel):
    items: list[Profile]
    next_cursor: str | None = None
