from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).parent
DB_PATH = Path(os.environ.get("RELAYOPS_DB", ROOT / "relayops.db"))
MAX_BODY = 64 * 1024


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    with db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS workflows (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL,
          enabled INTEGER NOT NULL DEFAULT 1, steps TEXT NOT NULL,
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS runs (
          id TEXT PRIMARY KEY, workflow_id TEXT NOT NULL, status TEXT NOT NULL,
          input TEXT NOT NULL, output TEXT, trace TEXT NOT NULL,
          created_at TEXT NOT NULL, completed_at TEXT,
          FOREIGN KEY(workflow_id) REFERENCES workflows(id)
        );
        CREATE TABLE IF NOT EXISTS audit_events (
          id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL,
          action TEXT NOT NULL, subject TEXT NOT NULL, detail TEXT NOT NULL,
          created_at TEXT NOT NULL
        );
        """)
        if conn.execute("SELECT COUNT(*) FROM workflows").fetchone()[0] == 0:
            workflows = [
                ("support-triage", "Support Triage", "Classify and route incoming support requests.", json.dumps(["classify", "summarize", "route"])),
                ("incident-brief", "Incident Brief", "Create a concise operational brief from an incident note.", json.dumps(["summarize", "route"])),
            ]
            conn.executemany("INSERT INTO workflows(id,name,description,steps,created_at) VALUES (?,?,?,?,?)", [(a,b,c,d,now()) for a,b,c,d in workflows])


def parse_json(raw: bytes) -> dict[str, Any]:
    if len(raw) > MAX_BODY:
        raise ValueError("request body exceeds 64 KiB")
    value = json.loads(raw or b"{}")
    if not isinstance(value, dict):
        raise ValueError("JSON body must be an object")
    return value


def audit(request_id: str, action: str, subject: str, detail: dict[str, Any]) -> None:
    with db() as conn:
        conn.execute("INSERT INTO audit_events(request_id,action,subject,detail,created_at) VALUES (?,?,?,?,?)", (request_id, action, subject, json.dumps(detail), now()))


def workflow_rows() -> list[dict[str, Any]]:
    with db() as conn:
        rows = conn.execute("SELECT * FROM workflows ORDER BY name").fetchall()
    return [{**dict(r), "enabled": bool(r["enabled"]), "steps": json.loads(r["steps"])} for r in rows]


def execute(workflow: dict[str, Any], payload: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    text = str(payload.get("message", payload.get("text", ""))).strip()
    if not text or len(text) > 10_000:
        raise ValueError("input.message or input.text is required and must be <= 10,000 characters")
    trace: list[dict[str, Any]] = []
    result: dict[str, Any] = {"received_chars": len(text)}
    for step in workflow["steps"]:
        if step == "classify":
            lower = text.lower()
            category = "incident" if any(x in lower for x in ("error", "down", "outage", "500", "failure")) else "request"
            result["category"] = category
            trace.append({"step": step, "status": "completed", "result": {"category": category}})
        elif step == "summarize":
            words = re.findall(r"[A-Za-z0-9']+", text)
            result["summary"] = " ".join(words[:28]) + ("…" if len(words) > 28 else "")
            trace.append({"step": step, "status": "completed", "result": {"word_count": len(words)}})
        elif step == "route":
            destination = "engineering" if result.get("category") == "incident" else "customer-success"
            result["route"] = destination
            trace.append({"step": step, "status": "completed", "result": {"destination": destination}})
        else:
            raise ValueError(f"unsupported workflow step: {step}")
    return result, trace


class Handler(BaseHTTPRequestHandler):
    server_version = "RelayOps/1.0"

    def send_json(self, status: int, body: Any, request_id: str) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json; charset=utf-8")
        self.send_header("content-length", str(len(data)))
        self.send_header("x-request-id", request_id)
        self.send_header("x-content-type-options", "nosniff")
        self.send_header("x-frame-options", "DENY")
        self.send_header("cache-control", "no-store")
        self.send_header("access-control-allow-origin", os.environ.get("RELAYOPS_CORS_ORIGIN", "http://localhost:8000"))
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self) -> None:
        request_id = str(uuid.uuid4())
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("access-control-allow-origin", os.environ.get("RELAYOPS_CORS_ORIGIN", "http://localhost:8000"))
        self.send_header("access-control-allow-methods", "GET,POST,OPTIONS")
        self.send_header("access-control-allow-headers", "content-type")
        self.send_header("x-request-id", request_id)
        self.end_headers()

    def do_GET(self) -> None:
        request_id = str(uuid.uuid4())
        try:
            if self.path == "/api/health":
                self.send_json(200, {"status": "ok", "service": "relayops", "database": "sqlite"}, request_id)
            elif self.path == "/api/workflows":
                self.send_json(200, {"items": workflow_rows()}, request_id)
            elif self.path == "/api/runs":
                with db() as conn:
                    rows = conn.execute("SELECT * FROM runs ORDER BY created_at DESC LIMIT 20").fetchall()
                self.send_json(200, {"items": [{**dict(r), "input": json.loads(r["input"]), "output": json.loads(r["output"]) if r["output"] else None, "trace": json.loads(r["trace"])} for r in rows]}, request_id)
            elif self.path == "/":
                body = (ROOT / "web" / "index.html").read_bytes()
                self.send_response(200); self.send_header("content-type", "text/html; charset=utf-8"); self.send_header("content-length", str(len(body))); self.end_headers(); self.wfile.write(body)
            else:
                self.send_json(404, {"error": "not_found"}, request_id)
        except Exception as exc:
            self.send_json(500, {"error": "internal_error", "message": str(exc)}, request_id)

    def do_POST(self) -> None:
        request_id = str(uuid.uuid4())
        try:
            payload = parse_json(self.rfile.read(int(self.headers.get("content-length", "0"))))
            if self.path != "/api/runs":
                self.send_json(404, {"error": "not_found"}, request_id); return
            workflow_id = payload.get("workflow_id")
            user_input = payload.get("input", {})
            if not isinstance(workflow_id, str) or not isinstance(user_input, dict):
                raise ValueError("workflow_id and object input are required")
            with db() as conn:
                row = conn.execute("SELECT * FROM workflows WHERE id=? AND enabled=1", (workflow_id,)).fetchone()
            if not row:
                self.send_json(404, {"error": "workflow_not_found"}, request_id); return
            workflow = {**dict(row), "steps": json.loads(row["steps"])}
            output, trace = execute(workflow, user_input)
            run_id = str(uuid.uuid4())
            with db() as conn:
                conn.execute("INSERT INTO runs(id,workflow_id,status,input,output,trace,created_at,completed_at) VALUES(?,?,?,?,?,?,?,?)", (run_id, workflow_id, "completed", json.dumps(user_input), json.dumps(output), json.dumps(trace), now(), now()))
            audit(request_id, "workflow.run", run_id, {"workflow_id": workflow_id, "status": "completed"})
            self.send_json(201, {"id": run_id, "workflow_id": workflow_id, "status": "completed", "output": output, "trace": trace}, request_id)
        except ValueError as exc:
            self.send_json(400, {"error": "invalid_request", "message": str(exc)}, request_id)
        except Exception as exc:
            self.send_json(500, {"error": "internal_error", "message": str(exc)}, request_id)


if __name__ == "__main__":
    init_db()
    ThreadingHTTPServer((os.environ.get("RELAYOPS_HOST", "0.0.0.0"), int(os.environ.get("RELAYOPS_PORT", "8000"))), Handler).serve_forever()
