import uuid
from datetime import datetime, timedelta, timezone
from typing import Callable
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Query
from starlette.concurrency import run_in_threadpool

from app.auth_scope import current_user_id

from .config import get_settings
from .context import build_authorized_context
from .schemas import CopilotRequest
from .service import OllamaError, generate_reply

router = APIRouter(prefix="/api/v1/copilot", tags=["AI Copilot"])
_database: Callable | None = None


def configure(database: Callable) -> None:
    global _database
    _database = database
    with database() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS copilot_conversations (
              id TEXT PRIMARY KEY, user_id TEXT NOT NULL, project_id TEXT,
              dataset_id TEXT, title TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS copilot_messages (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              conversation_id TEXT NOT NULL REFERENCES copilot_conversations(id) ON DELETE CASCADE,
              role TEXT NOT NULL CHECK(role IN ('user','assistant')),
              content TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_copilot_conversation_owner
              ON copilot_conversations(user_id, project_id, updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_copilot_messages_conversation
              ON copilot_messages(conversation_id, id DESC);
            """
        )


def _db() -> Callable:
    if _database is None:
        raise HTTPException(503, "Copilot conversation storage is not ready.")
    return _database


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@router.get("/status")
def status():
    settings = get_settings()
    endpoint = urlparse(settings.ollama_base_url)
    cloud = (
        endpoint.scheme == "https"
        and endpoint.hostname == "ollama.com"
        and endpoint.path.rstrip("/") == "/api"
    )
    local = (
        endpoint.scheme == "http"
        and endpoint.hostname in {"127.0.0.1", "localhost"}
        and endpoint.port == 11434
        and endpoint.path.rstrip("/") == "/api"
    )
    return {
        "provider": "Ollama Cloud" if cloud else "Local Ollama" if local else "Ollama",
        "model": settings.ollama_model,
        "configured": bool(settings.ollama_api_key.strip()) if cloud else local,
    }


@router.get("/conversations")
def list_conversations(
    project_id: str | None = Query(default=None, max_length=128),
    user_id: str = Depends(current_user_id),
):
    database = _db()
    if project_id:
        from app.auth_scope import require_project_owner
        require_project_owner(project_id, user_id)
    with database() as connection:
        rows = connection.execute(
            """SELECT id, project_id, dataset_id, title, created_at, updated_at
            FROM copilot_conversations
            WHERE user_id=? AND (? IS NULL OR project_id=?)
            ORDER BY updated_at DESC LIMIT 30""",
            (user_id, project_id, project_id),
        ).fetchall()
    return [dict(row) for row in rows]


@router.get("/conversations/{conversation_id}")
def read_conversation(conversation_id: str, user_id: str = Depends(current_user_id)):
    database = _db()
    with database() as connection:
        row = connection.execute(
            "SELECT * FROM copilot_conversations WHERE id=? AND user_id=?",
            (conversation_id, user_id),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Conversation not found.")
        messages = connection.execute(
            """SELECT role, content, created_at FROM copilot_messages
            WHERE conversation_id=? ORDER BY id""",
            (conversation_id,),
        ).fetchall()
    return {**dict(row), "messages": [dict(message) for message in messages]}


@router.post("/chat")
async def chat(
    payload: CopilotRequest,
    user_id: str = Depends(current_user_id),
):
    settings = get_settings()
    endpoint = urlparse(settings.ollama_base_url)
    cloud = endpoint.scheme == "https" and endpoint.hostname == "ollama.com" and endpoint.path.rstrip("/") == "/api"
    if cloud and not settings.ollama_api_key.strip():
        raise HTTPException(
            503,
            "Ollama Cloud is not configured. Add OLLAMA_API_KEY to the server .env file and restart PyBI.",
        )
    database = _db()
    conversation_id = payload.conversation_id
    if conversation_id:
        with database() as connection:
            conversation = connection.execute("SELECT * FROM copilot_conversations WHERE id=? AND user_id=?", (conversation_id, user_id)).fetchone()
        if conversation is None:
            raise HTTPException(404, "Conversation not found.")
        if (
            payload.project_id
            and payload.project_id != conversation["project_id"]
        ) or (
            payload.dataset_id
            and payload.dataset_id != conversation["dataset_id"]
        ):
            raise HTTPException(409, "Start a new conversation when switching projects or datasets.")
        project_id, dataset_id = conversation["project_id"], conversation["dataset_id"]
    else:
        project_id, dataset_id = payload.project_id, payload.dataset_id
    try:
        context = await run_in_threadpool(
            build_authorized_context,
            user_id=user_id,
            project_id=project_id,
            dataset_id=dataset_id,
        )
        await run_in_threadpool(_check_usage, database, user_id, settings.copilot_daily_message_limit)
        now = _now()
        history = (
            await run_in_threadpool(
                _read_history,
                database,
                conversation_id,
                settings.copilot_max_history_messages,
            )
            if conversation_id
            else []
        )
        answer = await generate_reply(
            message=payload.message,
            history=history,
            context=context,
        )
        if conversation_id is None:
            conversation_id = str(uuid.uuid4())
            title = payload.message[:80].strip() or "New conversation"
            await run_in_threadpool(
                _create_conversation,
                database,
                conversation_id,
                user_id,
                project_id,
                dataset_id,
                title,
                now,
            )
        await run_in_threadpool(_save_message, database, conversation_id, "user", payload.message, now)
        await run_in_threadpool(_save_message, database, conversation_id, "assistant", answer, _now())
        return {"reply": answer, "conversation_id": conversation_id}
    except PermissionError:
        raise HTTPException(status_code=404, detail="Project or dataset not found.") from None
    except OllamaError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


def _create_conversation(
    database: Callable,
    conversation_id: str,
    user_id: str,
    project_id: str | None,
    dataset_id: str | None,
    title: str,
    now: str,
) -> None:
    with database() as connection:
        connection.execute(
            """INSERT INTO copilot_conversations(
                id, user_id, project_id, dataset_id, title, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (conversation_id, user_id, project_id, dataset_id, title, now, now),
        )


def _save_message(
    database: Callable,
    conversation_id: str,
    role: str,
    content: str,
    now: str,
) -> None:
    with database() as connection:
        connection.execute(
            """INSERT INTO copilot_messages(
                conversation_id, role, content, created_at
            ) VALUES (?, ?, ?, ?)""",
            (conversation_id, role, content, now),
        )
        connection.execute(
            "UPDATE copilot_conversations SET updated_at=? WHERE id=?",
            (now, conversation_id),
        )


def _read_history(database: Callable, conversation_id: str, limit: int) -> list[dict]:
    with database() as connection:
        rows = connection.execute(
            """SELECT role, content FROM copilot_messages
            WHERE conversation_id=? ORDER BY id DESC LIMIT ?""",
            (conversation_id, max(0, limit)),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


def _check_usage(database: Callable, user_id: str, daily_limit: int) -> None:
    since = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds")
    with database() as connection:
        row = connection.execute(
            """SELECT COUNT(*) AS count
            FROM copilot_messages m
            JOIN copilot_conversations c ON c.id=m.conversation_id
            WHERE c.user_id=? AND m.role='user' AND m.created_at>=?""",
            (user_id, since),
        ).fetchone()
    if int(row["count"]) >= max(1, daily_limit):
        raise HTTPException(429, "Daily Copilot message limit reached. Try again later.")
