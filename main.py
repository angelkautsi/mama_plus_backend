import os

from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import text
from routes.chatbot import router as chatbot_router
from routes.users import router as users_router
from routes.clinical import router as clinical_router

from database.database import get_db

app = FastAPI(
    title="MAMA+ API",
    description="AI-Enhanced maternal care companion",
    version="1.0.0",
)

cors_origins = [
    origin.strip().rstrip("/")
    for origin in os.getenv(
        "CORS_ORIGINS",
        "https://red-moon-c31f.angelkautsi09.workers.dev",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

#regster routes
app.include_router(users_router)
app.include_router(clinical_router)
app.include_router(chatbot_router)


@app.get("/")
def home():
    return {
        "message": "Welcome to MAMA+!",
        "status": "API is running successfully."
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "application": "MAMA+ API"
    }


@app.get("/database-test")
def database_test(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))

    return {
        "message": "Database connection successful!",
        "status": "connected"
    }
