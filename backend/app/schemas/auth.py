"""What the API accepts and returns for login."""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, SecretStr

from app.schemas.users import FullName

Email = Annotated[EmailStr, AfterValidator(str.lower)]


# Length matters more than special characters. The maximum stops someone from sending a huge
# password to keep the server busy.
NewPassword = Annotated[SecretStr, Field(min_length=10, max_length=128)]


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Email
    password: NewPassword
    full_name: FullName


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Email
    # No minimum here: a short password is simply a wrong one.
    password: SecretStr = Field(max_length=128)


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: SecretStr = Field(max_length=128)
    new_password: NewPassword


class DeleteAccountRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: SecretStr = Field(max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - a type name, not a secret
    expires_in: int = Field(description="Seconds until the access token expires")
