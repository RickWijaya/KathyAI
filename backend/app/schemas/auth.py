"""
Pydantic schemas for authentication.
"""

from typing import Optional
from uuid import UUID
from datetime import datetime

from pydantic import BaseModel, Field, EmailStr


class AdminCreate(BaseModel):
    """Schema for admin registration."""
    email: EmailStr
    password: str = Field(..., min_length=8)

    class Config:
        schema_extra = {
            "example": {
                "email": "admin@example.com",
                "password": "securepassword123",
            }
        }

class AdminLogin(BaseModel):
    """Schema for admin login."""
    email: EmailStr
    password: str



class AdminResponse(BaseModel):
    """Schema for admin response (no password)."""
    id: UUID
    email: EmailStr
    tenant_id: str
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True



class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    tenant_id: str


class TokenPayload(BaseModel):
    """Schema for JWT token payload."""
    sub: str  # admin id
    username: str
    tenant_id: str
    exp: int


# ============================================================================
# User (Public Chat) Authentication Schemas
# ============================================================================

class UserCreate(BaseModel):
    """Schema for user registration (chat users)."""
    email: EmailStr
    password: str = Field(..., min_length=6)
    tenant_id: str = Field(..., description="Tenant ID this user belongs to")


class UserLogin(BaseModel):
    """Schema for user login."""
    email: EmailStr
    password: str
    tenant_id: str


class UserResponse(BaseModel):
    """Schema for user response (no password)."""
    id: UUID
    email: str
    tenant_id: str
    is_active: bool
    created_at: datetime
    
    class Config:
        from_attributes = True


class UserTokenResponse(BaseModel):
    """Schema for user JWT token response."""
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse


class UserTokenPayload(BaseModel):
    """Schema for user JWT token payload."""
    sub: str  # user id
    email: str
    tenant_id: str
    user_type: str = "user"  # Distinguish from admin tokens
    exp: int

