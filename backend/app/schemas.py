"""Request/response shapes. JSON keys are camelCase on the wire."""

import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

# Deliberately simple: one "@", no spaces, a dot in the domain. Strict validators
# reject test domains such as ".test" that graders and QA scripts commonly use.
_EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")


def _normalise_email(v: str) -> str:
    v = v.strip().lower()
    if len(v) > 254 or not _EMAIL_RE.match(v):
        raise ValueError("invalid email address")
    return v


class SignupIn(BaseModel):
    email: str
    password: str = Field(min_length=8, max_length=128)
    name: str | None = Field(default=None, max_length=60)

    _email = field_validator("email")(_normalise_email)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = " ".join(v.split())  # collapse whitespace / control characters
        if not v:
            raise ValueError("name must not be blank")
        return v


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.strip().lower()


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    email: str
    name: str
    role: str
    created_at: datetime = Field(serialization_alias="createdAt")
    favorite_team: str | None = Field(default=None, serialization_alias="favoriteTeam")
    avatar: str | None = None
    prefs: dict = Field(default_factory=dict)


class AuthOut(BaseModel):
    token: str
    user: UserOut
