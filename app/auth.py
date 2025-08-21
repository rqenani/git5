import os
from fastapi import Depends, HTTPException, Request
from starlette.middleware.sessions import SessionMiddleware
from starlette.responses import RedirectResponse
from passlib.context import CryptContext
from sqlalchemy.orm import Session
from .database import SessionLocal
from .models import User

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
def get_db():
    db = SessionLocal()
    try: yield db
    finally: db.close()
def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)
def get_password_hash(password):
    return pwd_context.hash(password)
def login_required(request: Request, redirect_if_not=True, admin_only=False, db: Session = Depends(get_db)):
    user_id = request.session.get("user_id")
    if not user_id:
        if redirect_if_not: return RedirectResponse("/login", status_code=302)
        raise HTTPException(status_code=401, detail="Not authenticated")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        request.session.clear(); return RedirectResponse("/login", status_code=302)
    if admin_only and not user.is_admin: return RedirectResponse("/", status_code=302)
    return user
def add_session_middleware(app):
    secret_key = os.getenv("SECRET_KEY", "change-this-in-production")
    app.add_middleware(SessionMiddleware, secret_key=secret_key, session_cookie="taskly_session", https_only=False)
