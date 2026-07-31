from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.models.sql import user as user_model
from app.schemas import user as user_schema
from app.api.v1.deps import get_current_active_user, get_current_user
from app.core.database import get_db
from app.core import security

router = APIRouter()


@router.get("/me", response_model=user_schema.UserMeResponse)
async def get_current_user_info(
    current_user: user_model.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get information about the currently authenticated user.
    """
    return current_user


@router.put("/me/password")
async def change_my_password(
    data: user_schema.PasswordChange,
    current_user: user_model.User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Cambia la contraseña del usuario autenticado (propia cuenta)."""
    if not security.verify_password(
        data.current_password, current_user.hashed_password
    ):
        raise HTTPException(
            status_code=400, detail="Current password is incorrect"
        )
    current_user.hashed_password = security.get_password_hash(data.new_password)
    db.commit()
    return {"message": "Password updated successfully"}
