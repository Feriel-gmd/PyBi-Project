from typing import Any
from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from .auth import get_current_user
from .config import get_settings

settings = get_settings()

app = FastAPI(title="PyBI-Studio API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/v1/auth/me")
def me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    # Return only the minimum profile information needed by the frontend.
    return {
        "id": user["sub"],
        "email": user.get("email"),
        "role": user.get("role"),
        "email_verified": bool(user.get("email_confirmed_at")),
    }
