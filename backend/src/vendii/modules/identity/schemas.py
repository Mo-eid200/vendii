from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from vendii.core.phone import E164, loose_phone, normalize_phone  # noqa: F401  (re-exported)


class RegisterIn(BaseModel):
    email: EmailStr | None = None
    phone: str | None = None
    password: str | None = Field(default=None, min_length=10, max_length=200)
    display_name: str = Field(min_length=2, max_length=80)
    locale: str = "en"
    # A company signs up as a company: the person (display_name) and the company (company_name) are made together,
    # so the account is known as a business from the first screen, not only once a later form is finished.
    account_type: Literal["individual", "business"] = "individual"
    company_name: str | None = Field(default=None, max_length=200)

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        return loose_phone(v) if v else None  # normalised with the request country in the service

    @field_validator("company_name")
    @classmethod
    def _company(cls, v: str | None) -> str | None:
        v = " ".join(v.split()) if v else None
        return v or None

    @model_validator(mode="after")
    def _one_identifier(self) -> RegisterIn:
        if not self.email and not self.phone:
            raise ValueError("give an email or a phone number")
        if self.email and not self.password:
            raise ValueError("email sign-up needs a password (phone sign-up can use a code)")
        if self.account_type == "business" and (not self.company_name or len(self.company_name) < 2):
            raise ValueError("a business account needs the company name")
        return self


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class OtpRequestIn(BaseModel):
    channel: Literal["whatsapp", "sms", "email"] = "whatsapp"
    destination: str = Field(max_length=200)
    purpose: Literal["login", "verify_phone", "verify_email", "reset_password"]

    @model_validator(mode="after")
    def _shape(self) -> OtpRequestIn:
        if self.channel == "email":
            if "@" not in self.destination:
                raise ValueError("destination must be an email for the email channel")
            self.destination = self.destination.strip().lower()
        else:
            self.destination = loose_phone(self.destination)
        return self


class OtpVerifyIn(BaseModel):
    challenge_id: uuid.UUID
    code: str = Field(pattern=r"^\d{6}$")
    display_name: str | None = Field(default=None, min_length=2, max_length=80)  # first phone login
    new_password: str | None = Field(default=None, min_length=10, max_length=200)  # reset_password


class OtpChallengeOut(BaseModel):
    challenge_id: uuid.UUID
    expires_at: datetime
    channel: str


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["Bearer"] = "Bearer"  # noqa: S105 - OAuth token type, not a secret
    expires_in: int
    account_id: uuid.UUID
    refresh_token: str | None = None  # also set as httpOnly cookie; returned for mobile apps
    # Set when the sign-up opened a business: the account the client acts as from the first screen.
    business_account_id: uuid.UUID | None = None


class RefreshIn(BaseModel):
    refresh_token: str | None = None


class AccountOut(BaseModel):
    id: uuid.UUID
    kind: str
    display_name: str
    handle: str | None
    role: str | None = None  # org role when kind = organization
    features: list[str] = []


class MeOut(BaseModel):
    user_id: uuid.UUID
    email: str | None
    email_verified: bool
    phone: str | None
    phone_verified: bool
    locale: str
    currency: str
    timezone: str
    accounts: list[AccountOut]
    staff_roles: list[str]


class MePatch(BaseModel):
    display_name: str | None = Field(default=None, min_length=2, max_length=80)
    locale: str | None = None
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    timezone: str | None = Field(default=None, max_length=64)


class OrgIn(BaseModel):
    kind: Literal["business", "real_estate_agency", "developer", "dealership", "car_rental", "hospitality", "property_manager",
                  "service_provider", "other"]
    legal_name: str = Field(min_length=2, max_length=200)
    trade_name: str | None = Field(default=None, max_length=200)
    registration_number: str | None = Field(default=None, max_length=40)  # NUIS in Albania
    vat_number: str | None = Field(default=None, max_length=40)
    country_code: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")  # defaults to the request country
    website: str | None = Field(default=None, max_length=300)

    @field_validator("registration_number")
    @classmethod
    def _nuis(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.strip().upper()
        # Albanian NUIS: letter, 8 digits, letter (e.g. L12345678A). Other countries pass through.
        return v
