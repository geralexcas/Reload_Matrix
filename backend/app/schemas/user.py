from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator
from typing import Optional, List
from datetime import datetime


class UserBase(BaseModel):
    email: EmailStr
    username: str = Field(..., max_length=100)
    full_name: Optional[str] = Field(None, max_length=255)
    role: str = Field(default="VENDEDOR")

    @field_validator("role")
    @classmethod
    def role_must_be_valid(cls, v):
        allowed = [
            "ADMINISTRADOR",
            "CONTADOR",
            "TECNICO",
            "VENDEDOR",
            "BODEGUERO",
            "FACTURADOR",
        ]
        if v not in allowed:
            raise ValueError(f"Role must be one of {allowed}")
        return v

    model_config = {"from_attributes": True}


class UserCreate(UserBase):
    password: str = Field(..., min_length=8)

    @field_validator("password")
    @classmethod
    def password_must_be_strong(cls, v):
        from app.core.security import validate_password_strength

        is_valid, message = validate_password_strength(v)
        if not is_valid:
            raise ValueError(message)
        return v


class UserResponse(UserBase):
    id: int
    is_active: bool
    is_superuser: bool
    company_id: Optional[int] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class UserMeResponse(UserResponse):
    estado_configuracion: str | None = None
    permissions: List[str] = []
    last_login: Optional[datetime] = None

    @model_validator(mode="before")
    @classmethod
    def populate_additional_fields(cls, data):
        # Si recibimos una instancia ORM (User), mapear a dict sin mutar el
        # objeto persistente (mutar user.permissions con strings dispara el
        # append del relationship de SQLAlchemy y rompe la sesion).
        if not isinstance(data, dict):
            obj = data
            data = {col.name: getattr(obj, col.name) for col in obj.__table__.columns}
            data["estado_configuracion"] = obj.company.estado_configuracion if obj.company else None
            if hasattr(obj, "permissions"):
                data["permissions"] = [p.name for p in obj.permissions]
            if getattr(obj, "updated_at", None):
                data["last_login"] = obj.updated_at
        return data

    model_config = {"from_attributes": True}


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=8)

    @field_validator("new_password")
    @classmethod
    def _strong(cls, v):
        from app.core.security import validate_password_strength

        is_valid, message = validate_password_strength(v)
        if not is_valid:
            raise ValueError(message)
        return v

    model_config = {"from_attributes": True}


class Token(BaseModel):
    access_token: str
    refresh_token: Optional[str] = None
    token_type: str

    model_config = {"from_attributes": True}


class TokenData(BaseModel):
    username: Optional[str] = None

    model_config = {"from_attributes": True}


class RefreshToken(BaseModel):
    refresh_token: str
    access_token: Optional[str] = None

    model_config = {"from_attributes": True}
