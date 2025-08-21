import os
from datetime import datetime, date
from typing import Optional
from fastapi import FastAPI, Request, Form, Depends, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from .database import init_db, SessionLocal
from .models import User, Task, Priority, Status
from .auth import get_db, get_password_hash, verify_password, login_required, add_session_middleware

app = FastAPI(title="Taskly Qenani")
add_session_middleware(app)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")

@app.on_event("startup")
def on_startup():
    init_db()
    db = SessionLocal()
    try:
        admin_username = os.getenv("ADMIN_USERNAME", "rubin")
        admin_password = os.getenv("ADMIN_PASSWORD", "rubin123")
        existing = db.query(User).filter(User.username == admin_username).first()
        if not existing:
            admin = User(username=admin_username, password_hash=get_password_hash(admin_password), is_admin=True)
            db.add(admin); db.commit()
    finally:
        db.close()

@app.get("/", response_class=HTMLResponse)
def root(request: Request, db: Session = Depends(get_db)):
    if request.session.get("user_id"): return RedirectResponse("/tasks", status_code=302)
    return RedirectResponse("/login", status_code=302)

@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request, "error": None})

@app.post("/login", response_class=HTMLResponse)
def login(request: Request, username: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == username).first()
    if not user or not verify_password(password, user.password_hash):
        return templates.TemplateResponse("login.html", {"request": request, "error": "Kredenciale të pavlefshme."})
    request.session["user_id"] = user.id; request.session["is_admin"] = bool(user.is_admin)
    return RedirectResponse("/tasks", status_code=302)

@app.get("/logout")
def logout(request: Request):
    request.session.clear(); return RedirectResponse("/login", status_code=302)

@app.get("/tasks", response_class=HTMLResponse)
def tasks_page(request: Request, q: Optional[str] = None, status: Optional[str] = None, priority: Optional[str] = None, due: Optional[str] = None, db: Session = Depends(get_db), user: User = Depends(login_required)):
    query = db.query(Task).filter(Task.user_id == user.id)
    if q:
        like = f"%{q.strip()}%"; query = query.filter((Task.title.ilike(like)) | (Task.description.ilike(like)) | (Task.tags.ilike(like)))
    if status:
        try: query = query.filter(Task.status == Status(status))
        except: pass
    if priority:
        try: query = query.filter(Task.priority == Priority(priority))
        except: pass
    if due:
        today = date.today()
        if due == "overdue": query = query.filter(Task.due_date != None, Task.due_date < today)  # noqa
        elif due == "today": query = query.filter(Task.due_date == today)
        elif due == "upcoming": query = query.filter(Task.due_date != None, Task.due_date > today)  # noqa
    tasks = query.order_by(Task.status.asc(), Task.priority.desc(), Task.due_date.asc().nulls_last(), Task.created_at.desc()).all()
    return templates.TemplateResponse("tasks.html", {"request": request, "user": user, "tasks": tasks, "q": q or "", "status": status or "", "priority": priority or "", "due": due or ""})

@app.post("/tasks/new")
def create_task(request: Request, title: str = Form(...), description: str = Form(""), due_date: Optional[str] = Form(None), priority: str = Form("Normal"), tags: str = Form(""), db: Session = Depends(get_db), user: User = Depends(login_required)):
    due = None
    if due_date:
        try: due = datetime.strptime(due_date, "%Y-%m-%d").date()
        except ValueError: due = None
    task = Task(user_id=user.id, title=title.strip(), description=description.strip(), due_date=due, priority=Priority(priority) if priority in [p.value for p in Priority] else Priority.normal, status=Status.todo, tags=tags.strip())
    db.add(task); db.commit()
    return RedirectResponse("/tasks", status_code=302)

@app.post("/tasks/{task_id}/toggle")
def toggle_task(task_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(login_required)):
    task = db.query(Task).filter(Task.id == task_id, Task.user_id == user.id).first()
    if not task: raise HTTPException(status_code=404, detail="Task not found")
    task.status = Status.done if task.status != Status.done else Status.todo; db.commit()
    return RedirectResponse("/tasks", status_code=302)

@app.post("/tasks/{task_id}/delete")
def delete_task(task_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(login_required)):
    task = db.query(Task).filter(Task.id == task_id, Task.user_id == user.id).first()
    if task: db.delete(task); db.commit()
    return RedirectResponse("/tasks", status_code=302)

@app.post("/tasks/{task_id}/update")
def update_task(task_id: int, request: Request, title: str = Form(...), description: str = Form(""), due_date: Optional[str] = Form(None), priority: str = Form("Normal"), status: str = Form("To Do"), tags: str = Form(""), db: Session = Depends(get_db), user: User = Depends(login_required)):
    task = db.query(Task).filter(Task.id == task_id, Task.user_id == user.id).first()
    if not task: raise HTTPException(status_code=404, detail="Task not found")
    task.title = title.strip(); task.description = description.strip(); task.tags = tags.strip()
    try: task.priority = Priority(priority)
    except: pass
    try: task.status = Status(status)
    except: pass
    if due_date:
        try: task.due_date = datetime.strptime(due_date, "%Y-%m-%d").date()
        except ValueError: pass
    else: task.due_date = None
    db.commit(); return RedirectResponse("/tasks", status_code=302)

@app.get("/admin", response_class=HTMLResponse)
def admin_home(request: Request, user: User = Depends(lambda request: login_required(request, admin_only=True))):
    return RedirectResponse("/admin/users", status_code=302)

@app.get("/admin/users", response_class=HTMLResponse)
def admin_users(request: Request, db: Session = Depends(get_db), user: User = Depends(lambda request: login_required(request, admin_only=True))):
    users = db.query(User).order_by(User.is_admin.desc(), User.created_at.desc()).all()
    return templates.TemplateResponse("admin_users.html", {"request": request, "user": user, "users": users, "error": None})

@app.post("/admin/users/new", response_class=HTMLResponse)
def admin_users_new(request: Request, username: str = Form(...), password: str = Form(...), is_admin: Optional[str] = Form(None), db: Session = Depends(get_db), user: User = Depends(lambda request: login_required(request, admin_only=True))):
    username = username.strip()
    if not username or not password or len(password) < 6:
        users = db.query(User).order_by(User.is_admin.desc(), User.created_at.desc()).all()
        return templates.TemplateResponse("admin_users.html", {"request": request, "user": user, "users": users, "error": "Fjalëkalimi duhet të ketë të paktën 6 karaktere."})
    exists = db.query(User).filter(User.username == username).first()
    if exists:
        users = db.query(User).order_by(User.is_admin.desc(), User.created_at.desc()).all()
        return templates.TemplateResponse("admin_users.html", {"request": request, "user": user, "users": users, "error": "Ky username ekziston."})
    new_user = User(username=username, password_hash=get_password_hash(password), is_admin=bool(is_admin))
    db.add(new_user); db.commit()
    return RedirectResponse("/admin/users", status_code=302)

@app.post("/admin/users/{uid}/reset", response_class=HTMLResponse)
def admin_users_reset(uid: int, request: Request, new_password: str = Form(...), db: Session = Depends(get_db), user: User = Depends(lambda request: login_required(request, admin_only=True))):
    u = db.query(User).filter(User.id == uid).first()
    if u: u.password_hash = get_password_hash(new_password); db.commit()
    return RedirectResponse("/admin/users", status_code=302)

@app.post("/admin/users/{uid}/delete", response_class=HTMLResponse)
def admin_users_delete(uid: int, request: Request, db: Session = Depends(get_db), user: User = Depends(lambda request: login_required(request, admin_only=True))):
    u = db.query(User).filter(User.id == uid).first()
    if u: db.delete(u); db.commit()
    return RedirectResponse("/admin/users", status_code=302)

@app.get("/favicon.ico")
def favicon():
    return RedirectResponse("/static/favicon.ico")
