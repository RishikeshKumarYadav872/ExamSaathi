"""What the API accepts and returns for users."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

FullName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=100,
        pattern=r"^[^\x00-\x1f\x7f]*$",  # No invisible control characters.
    ),
]


class UserResponse(BaseModel):
    """Lists the safe fields by name, so password_hash can never slip out."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    role: Literal["user", "admin"]
    allow_web_search: bool
    created_at: datetime


class UpdateProfileRequest(BaseModel):
    """Send only the fields you want to change."""

    # Unknown fields are an error. Sending {"role": "admin"} must never do anything.
    model_config = ConfigDict(extra="forbid")

    # The defaults only mark the fields as optional. Fields that were not sent are skipped.
    full_name: FullName = ""
    allow_web_search: bool = False
