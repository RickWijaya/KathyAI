"""
Authentication router for admin and user login/registration.
"""

from datetime import timedelta
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_

from app.database import get_db
from app.models.document import Admin, TenantSettings
from app.schemas.auth import (
    AdminCreate, AdminLogin, AdminResponse, TokenResponse,
)
from app.auth.jwt_handler import create_access_token, get_password_hash, verify_password
from app.config import get_settings

settings = get_settings()

router = APIRouter(prefix="/auth", tags=["Authentication"])


# ============================================================================
# Admin Authentication
# ============================================================================
@router.post("/register", response_model=AdminResponse, status_code=status.HTTP_201_CREATED)
async def register_admin(admin_data: AdminCreate, db: AsyncSession = Depends(get_db)):
    """Register a new admin account."""
    result = await db.execute(
        select(Admin).where(Admin.email == admin_data.email)
    )
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )
    tenant_id = str(uuid4()) 
    hashed_password = get_password_hash(admin_data.password)
    admin_id = str(uuid4())
    
    admin = Admin(
        id=admin_id,
        email=admin_data.email,
        hashed_password=hashed_password,
        tenant_id=tenant_id
    )

    db.add(admin)
    await db.commit()
    await db.refresh(admin)
    return admin



@router.post("/login", response_model=TokenResponse)
async def login(login_data: AdminLogin, db: AsyncSession = Depends(get_db)):
    """Authenticate admin and return JWT token."""
    # Check if the admin exists in the database
    result = await db.execute(
        select(Admin).where(Admin.email == login_data.email)
    )
    admin = result.scalar_one_or_none()

    if not admin or not verify_password(login_data.password, admin.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password"
        )
    
    # Create access token with admin ID and tenant ID
    token_data = {
        "sub": admin.id,  # Use the UUID as the unique identifier
        "email": admin.email,
        "tenant_id": admin.tenant_id  # Include tenant_id in the payload
    }

    # Set token expiry time (e.g., 15 minutes)
    expires_delta = timedelta(minutes=settings.jwt_expiry_minutes)

    access_token = create_access_token(token_data, expires_delta=expires_delta)
    
    # Calculate the expiration time in seconds
    expires_in = int(expires_delta.total_seconds())

    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in=expires_in,  # Add the expires_in value here
        tenant_id=admin.tenant_id  # Return tenant_id as part of the response
    )


@router.get("/tenant/{tenant_id}/info")
async def get_tenant_info(
    tenant_id: str,
    db: AsyncSession = Depends(get_db)
):
    """
    Get public tenant information for chat UI.
    """
    result = await db.execute(
        select(Admin).where(Admin.tenant_id == tenant_id)
    )
    admin = result.scalar_one_or_none()
    
    if not admin:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tenant not found"
        )
    
    return {
        "tenant_id": admin.tenant_id,
        "business_name": admin.business_name or admin.tenant_id,
        "is_active": admin.is_active
    }

