"""
ARCH-OFFICE-OS Lightweight Telegram Site Bot (Stdlib + requests ONLY)
Allows the Principal Architect on-site to send photos, videos, voice notes, CAD/PDF files,
and text field notes directly into projects/<active_project>/00_inbox/ via Telegram.

Configuration (root .env):
  TELEGRAM_BOT_TOKEN=<token from @BotFather>
  TELEGRAM_ALLOWED_USER_ID=<numeric Telegram user ID from @userinfobot>
  TELEGRAM_ACTIVE_PROJECT=00_template_project

Usage:
  .\\.venv\\Scripts\\python.exe engines\\intake\\telegram_site_bot.py
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parent.parent.parent
PROJECTS_DIR = ROOT / "projects"
TEMPLATE_PROJECT = PROJECTS_DIR / "00_template_project"
INTAKE_SCRIPT = ROOT / "engines" / "intake" / "intake_pipeline.py"

STANDARD_PROJECT_FOLDERS = (
    "00_inbox",
    "01_analysis",
    "02_concept",
    "03_3d_bim",
    "04_renders",
    "05_working_drawings",
    "06_boq_delivery",
    "_backups",
)

POLL_TIMEOUT_SEC = 30
HTTP_TIMEOUT_SEC = 45
MAX_TG_MSG_LEN = 3900


def load_env_setting(name: str, default: str = "") -> str:
    """Read setting from os.environ (if defined) else fallback to root .env."""
    if name in os.environ:
        val = os.environ.get(name, "").strip()
        return val if val else default

    env_file = ROOT / ".env"
    if env_file.exists():
        for raw_line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[len("export "):].strip()
            key, val = line.split("=", 1)
            if key.strip() == name:
                val = val.strip()
                if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                    val = val[1:-1]
                val = val.strip()
                return val if val else default
    return default


def sanitize_project_slug(raw_slug: str) -> str:
    raw = (raw_slug or "").strip()
    if not raw or ".." in raw or "/" in raw or "\\" in raw:
        return ""
    leading_us = raw.startswith("_")
    cleaned = re.sub(r"[^a-zA-Z0-9_\-]+", "_", raw).strip("_")
    if leading_us and cleaned:
        cleaned = "_" + cleaned
    if not cleaned or cleaned in (".", ".."):
        return ""
    return cleaned[:80]


def sanitize_filename(raw_name: str, fallback: str) -> str:
    base = Path((raw_name or "").replace("\\", "/")).name.strip()
    base = re.sub(r"[\x00-\x1f<>:\"/\\|?*]+", "_", base)
    if not base or base.startswith(".") or base in (".", ".."):
        return fallback
    return base[:160]


def format_size(size_bytes: int) -> str:
    size = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024.0 or unit == "GB":
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size_bytes} B"


def ensure_project_dir(raw_slug: str) -> tuple[str, Path, bool]:
    slug = sanitize_project_slug(raw_slug)
    if not slug:
        raise ValueError("Invalid project slug. Use letters, numbers, underscores, or hyphens.")
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    target = PROJECTS_DIR / slug
    if target.exists():
        for folder in STANDARD_PROJECT_FOLDERS:
            (target / folder).mkdir(parents=True, exist_ok=True)
        return slug, target, False

    if TEMPLATE_PROJECT.exists():
        shutil.copytree(TEMPLATE_PROJECT, target)
    else:
        for folder in STANDARD_PROJECT_FOLDERS:
            d = target / folder
            d.mkdir(parents=True, exist_ok=True)
            (d / ".gitkeep").write_text("", encoding="utf-8")
    for folder in STANDARD_PROJECT_FOLDERS:
        (target / folder).mkdir(parents=True, exist_ok=True)
    return slug, target, True


def append_architect_note(project_dir: Path, text: str) -> Path:
    inbox = project_dir / "00_inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    notes_path = inbox / "architect_notes.md"
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"- [{ts}] (Telegram) {text.strip()}\n"
    if not notes_path.exists():
        header = f"# ملاحظات المهندس المشرف — {project_dir.name}\n\n"
        notes_path.write_text(header + line, encoding="utf-8")
    else:
        existing = notes_path.read_text(encoding="utf-8", errors="ignore")
        prefix = "" if (not existing or existing.endswith("\n")) else "\n"
        with notes_path.open("a", encoding="utf-8") as fh:
            fh.write(prefix + line)
    return notes_path


def count_real_files(folder: Path) -> list[Path]:
    if not folder.exists():
        return []
    return sorted(
        p for p in folder.iterdir()
        if p.is_file() and not p.name.startswith(".")
    )


def parse_allowed_user_ids(raw: str) -> set[str]:
    return {part.strip() for part in (raw or "").split(",") if part.strip()}


def is_user_authorized(user_id: Any, allowed_ids: set[str]) -> bool:
    if not allowed_ids:
        return True
    if user_id is None:
        return False
    return str(user_id).strip() in allowed_ids


def print_setup_instructions() -> None:
    print(
        "\n====================================================================\n"
        "  ARCH-OFFICE-OS Telegram Site Bot — Not Configured\n"
        "====================================================================\n"
        "TELEGRAM_BOT_TOKEN is empty in your root .env file.\n\n"
        "Quick Setup (2 minutes, 100% Free):\n"
        "  1. Open Telegram, message @BotFather, run /newbot, and copy the Bot Token.\n"
        "  2. Message @userinfobot (or @raw_data_bot) to get your numeric User ID.\n"
        "  3. Add these lines to your root .env file (see .env.example):\n"
        "       TELEGRAM_BOT_TOKEN=123456789:AA...\n"
        "       TELEGRAM_ALLOWED_USER_ID=987654321\n"
        "       TELEGRAM_ACTIVE_PROJECT=00_template_project\n"
        "  4. Re-run:\n"
        "       .\\.venv\\Scripts\\python.exe engines\\intake\\telegram_site_bot.py\n"
        "====================================================================\n"
    )


class TelegramSiteBot:
    def __init__(
        self,
        token: str,
        allowed_user_id: str = "",
        active_project: str = "00_template_project",
    ) -> None:
        self.token = token.strip()
        self.allowed_ids = parse_allowed_user_ids(allowed_user_id)
        slug = sanitize_project_slug(active_project) or "00_template_project"
        self.active_project, self.active_dir, _ = ensure_project_dir(slug)
        self.session = requests.Session()
        self.offset = 0

    def _redact(self, text: str) -> str:
        if not self.token:
            return str(text)
        return str(text).replace(self.token, "***BOT_TOKEN***")

    def _api(self, method: str) -> str:
        return f"https://api.telegram.org/bot{self.token}/{method}"

    def _file_url(self, file_path: str) -> str:
        return f"https://api.telegram.org/file/bot{self.token}/{file_path.lstrip('/')}"

    def log(self, message: str) -> None:
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(f"[{ts}] {self._redact(message)}", flush=True)

    def send_message(self, chat_id: int | str, text: str) -> None:
        clean = (text or "").strip()
        if not clean:
            return
        if len(clean) > MAX_TG_MSG_LEN:
            clean = clean[: MAX_TG_MSG_LEN - 20] + "\n...[truncated]"
        try:
            resp = self.session.post(
                self._api("sendMessage"),
                json={"chat_id": chat_id, "text": clean},
                timeout=HTTP_TIMEOUT_SEC,
            )
            if resp.status_code >= 400:
                self.log(f"[WARN] sendMessage HTTP {resp.status_code}: {resp.text[:200]}")
        except requests.RequestException as exc:
            self.log(f"[WARN] sendMessage failed: {exc}")

    def _unique_dest_path(self, dest_dir: Path, filename: str) -> Path:
        dest_dir.mkdir(parents=True, exist_ok=True)
        target = dest_dir / filename
        if not target.exists():
            return target
        stem = target.stem
        suffix = target.suffix
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        candidate = dest_dir / f"{stem}_{stamp}{suffix}"
        counter = 1
        while candidate.exists():
            candidate = dest_dir / f"{stem}_{stamp}_{counter:02d}{suffix}"
            counter += 1
        return candidate

    def download_telegram_file(
        self,
        file_id: str,
        preferred_name: str,
        default_ext: str = "",
    ) -> tuple[Path, int]:
        meta_resp = self.session.get(
            self._api("getFile"),
            params={"file_id": file_id},
            timeout=HTTP_TIMEOUT_SEC,
        )
        meta_resp.raise_for_status()
        meta = meta_resp.json()
        if not meta.get("ok"):
            raise RuntimeError(f"Telegram getFile error: {meta.get('description', 'unknown')}")

        tg_file_path = meta["result"]["file_path"]
        tg_ext = Path(tg_file_path).suffix.lower() or default_ext
        fallback = f"tg_file_{datetime.now().strftime('%Y%m%d_%H%M%S')}{tg_ext}"
        safe_name = sanitize_filename(preferred_name, fallback)
        if not Path(safe_name).suffix and tg_ext:
            safe_name = f"{safe_name}{tg_ext}"

        dest_path = self._unique_dest_path(self.active_dir / "00_inbox", safe_name)
        dl_resp = self.session.get(self._file_url(tg_file_path), stream=True, timeout=120)
        dl_resp.raise_for_status()
        total = 0
        with dest_path.open("wb") as fh:
            for chunk in dl_resp.iter_content(chunk_size=65536):
                if chunk:
                    fh.write(chunk)
                    total += len(chunk)
        return dest_path, total

    def _help_text(self) -> str:
        return (
            "ARCH-OFFICE-OS Site Bot\n"
            f"Active project: {self.active_project}\n\n"
            "Commands:\n"
            "  /help or /start — Show commands & active project\n"
            "  /project <slug> — Switch active project (auto-creates if new)\n"
            "  /status — File counts in 00_inbox/ and 06_boq_delivery/\n"
            "  /intake — Run intake_pipeline.py on the active project\n\n"
            "Direct Capture (saved to 00_inbox/):\n"
            "  • Photos (highest resolution)\n"
            "  • Videos & Voice Notes (.ogg) & Audio\n"
            "  • Documents (.dxf, .pdf, .dwg, images)\n"
            "  • Plain text messages -> appended to architect_notes.md"
        )

    def _handle_status(self) -> str:
        inbox_files = count_real_files(self.active_dir / "00_inbox")
        deliv_files = count_real_files(self.active_dir / "06_boq_delivery")
        lines = [
            f"Project Status: {self.active_project}",
            f"- 00_inbox/: {len(inbox_files)} file(s)",
        ]
        for f in inbox_files[:10]:
            lines.append(f"    • {f.name} ({format_size(f.stat().st_size)})")
        if len(inbox_files) > 10:
            lines.append(f"    ... +{len(inbox_files) - 10} more")

        lines.append(f"- 06_boq_delivery/: {len(deliv_files)} file(s)")
        for f in deliv_files[:10]:
            lines.append(f"    • {f.name} ({format_size(f.stat().st_size)})")
        if len(deliv_files) > 10:
            lines.append(f"    ... +{len(deliv_files) - 10} more")
        return "\n".join(lines)

    def _handle_intake(self) -> str:
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        try:
            res = subprocess.run(
                [sys.executable, str(INTAKE_SCRIPT), str(self.active_dir)],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                timeout=300,
            )
        except subprocess.TimeoutExpired:
            return f"Intake timed out for '{self.active_project}'."
        except Exception as exc:
            return f"Failed to execute intake_pipeline.py: {exc}"

        if res.returncode != 0:
            err = (res.stderr or res.stdout or "").strip()[:800]
            return f"Intake FAILED (rc={res.returncode}) for '{self.active_project}':\n{err}"

        plan_json = self.active_dir / "01_analysis" / "plan_data.json"
        if plan_json.exists():
            try:
                data = json.loads(plan_json.read_text(encoding="utf-8"))
                summary_lines = [
                    f"Intake complete for '{self.active_project}':",
                    f"- CAD: {len(data.get('cad_files', []))} | PDF: {len(data.get('pdfs', []))} | Images: {len(data.get('images', []))}",
                    f"- Audio: {len(data.get('audio_files', []))} | Videos: {len(data.get('videos', []))} | Notes: {len(data.get('notes', []))}",
                ]
                warnings = data.get("warnings") or []
                if warnings:
                    summary_lines.append(f"- Warnings: {len(warnings)} ({warnings[0][:120]})")
                summary_lines.append("Report saved: 01_analysis/intake_report.md")
                return "\n".join(summary_lines)
            except Exception:
                pass

        out = (res.stdout or "OK").strip()[:1000]
        return f"Intake complete for '{self.active_project}':\n{out}"

    def handle_command(self, chat_id: int | str, raw_text: str) -> None:
        parts = raw_text.strip().split(maxsplit=1)
        cmd_raw = parts[0].lower()
        cmd = cmd_raw.split("@", 1)[0]
        arg = parts[1].strip() if len(parts) > 1 else ""

        if cmd in ("/start", "/help"):
            self.send_message(chat_id, self._help_text())
            return

        if cmd == "/project":
            if not arg:
                existing = sorted(
                    p.name for p in PROJECTS_DIR.iterdir()
                    if p.is_dir() and not p.name.startswith(".")
                ) if PROJECTS_DIR.exists() else []
                proj_list = ", ".join(existing) if existing else "(none)"
                self.send_message(
                    chat_id,
                    f"Active project: {self.active_project}\nUsage: /project <slug>\nExisting: {proj_list}",
                )
                return
            try:
                slug, pdir, created = ensure_project_dir(arg)
                self.active_project = slug
                self.active_dir = pdir
                action = "Created new project from template & switched" if created else "Switched active project"
                self.log(f"{action}: {slug}")
                self.send_message(chat_id, f"{action}: {slug}\nInbox: projects/{slug}/00_inbox/")
            except ValueError as exc:
                self.send_message(chat_id, f"Invalid project name: {exc}")
            return

        if cmd == "/status":
            self.send_message(chat_id, self._handle_status())
            return

        if cmd == "/intake":
            self.send_message(chat_id, f"Running intake_pipeline.py on '{self.active_project}'...")
            summary = self._handle_intake()
            self.send_message(chat_id, summary)
            return

        self.send_message(chat_id, f"Unknown command: {cmd}\nSend /help for available commands.")

    def handle_message(self, msg: dict[str, Any]) -> None:
        sender = msg.get("from") or {}
        user_id = sender.get("id")
        username = sender.get("username") or sender.get("first_name") or "unknown"
        chat_id = (msg.get("chat") or {}).get("id")
        if chat_id is None:
            return

        # Strict security enforcement
        if not is_user_authorized(user_id, self.allowed_ids):
            self.log(
                f"[SECURITY] Ignored unauthorized message from user_id={user_id} "
                f"username={username} chat_id={chat_id}"
            )
            return

        caption = (msg.get("caption") or "").strip()
        ts_stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        try:
            # 1. Text / Commands
            if "text" in msg and msg["text"]:
                text = str(msg["text"]).strip()
                if text.startswith("/"):
                    self.handle_command(chat_id, text)
                else:
                    append_architect_note(self.active_dir, text)
                    self.log(f"Saved text note to {self.active_project}/00_inbox/architect_notes.md")
                    self.send_message(
                        chat_id,
                        f"Saved note to {self.active_project}/00_inbox/architect_notes.md",
                    )
                return

            saved_path: Path | None = None
            saved_size = 0
            kind_label = ""

            # 2. Photos (highest resolution)
            if msg.get("photo"):
                photos = msg["photo"]
                best = max(
                    photos,
                    key=lambda p: p.get("file_size") or (p.get("width", 0) * p.get("height", 0)),
                )
                saved_path, saved_size = self.download_telegram_file(
                    best["file_id"], f"tg_photo_{ts_stamp}.jpg", default_ext=".jpg"
                )
                kind_label = "Photo"

            # 3. Videos
            elif msg.get("video"):
                vid = msg["video"]
                orig = vid.get("file_name") or f"tg_video_{ts_stamp}.mp4"
                saved_path, saved_size = self.download_telegram_file(
                    vid["file_id"], orig, default_ext=".mp4"
                )
                kind_label = "Video"

            # 4. Voice notes (.ogg)
            elif msg.get("voice"):
                voice = msg["voice"]
                saved_path, saved_size = self.download_telegram_file(
                    voice["file_id"], f"tg_voice_{ts_stamp}.ogg", default_ext=".ogg"
                )
                kind_label = "Voice Note"

            # 5. Audio files
            elif msg.get("audio"):
                aud = msg["audio"]
                orig = aud.get("file_name") or f"tg_audio_{ts_stamp}.mp3"
                saved_path, saved_size = self.download_telegram_file(
                    aud["file_id"], orig, default_ext=".mp3"
                )
                kind_label = "Audio"

            # 6. Documents (.dxf, .pdf, .dwg, images, etc.)
            elif msg.get("document"):
                doc = msg["document"]
                orig = doc.get("file_name") or f"tg_doc_{ts_stamp}"
                saved_path, saved_size = self.download_telegram_file(doc["file_id"], orig)
                kind_label = "Document"

            if saved_path is not None:
                if caption:
                    append_architect_note(self.active_dir, f"[{saved_path.name}] {caption}")
                self.log(
                    f"Saved {kind_label} -> {self.active_project}/00_inbox/{saved_path.name} "
                    f"({format_size(saved_size)})"
                )
                extra = "\nCaption appended to architect_notes.md" if caption else ""
                self.send_message(
                    chat_id,
                    f"Saved {kind_label}: {saved_path.name} ({format_size(saved_size)})\n"
                    f"Project: {self.active_project}/00_inbox/{extra}",
                )
            else:
                self.send_message(
                    chat_id,
                    "Unsupported message type. Send text, photo, video, voice note, audio, or document (.dxf/.pdf/.dwg).",
                )
        except Exception as exc:
            self.log(f"[ERROR] Failed handling message: {exc}")
            self.send_message(chat_id, f"Error processing message: {self._redact(str(exc))[:200]}")

    def run_polling(self) -> None:
        self.log(
            f"Telegram Site Bot started | active_project={self.active_project} | "
            f"security={'RESTRICTED (' + str(len(self.allowed_ids)) + ' ID)' if self.allowed_ids else 'OPEN (set TELEGRAM_ALLOWED_USER_ID!)'}"
        )
        backoff = 2
        while True:
            try:
                resp = self.session.get(
                    self._api("getUpdates"),
                    params={
                        "offset": self.offset,
                        "timeout": POLL_TIMEOUT_SEC,
                        "allowed_updates": json.dumps(["message"]),
                    },
                    timeout=POLL_TIMEOUT_SEC + 15,
                )
                resp.raise_for_status()
                payload = resp.json()
                if not payload.get("ok"):
                    self.log(f"[WARN] getUpdates returned not ok: {payload.get('description')}")
                    time.sleep(backoff)
                    continue

                backoff = 2
                for update in payload.get("result") or []:
                    upd_id = update.get("update_id")
                    if isinstance(upd_id, int):
                        self.offset = max(self.offset, upd_id + 1)
                    msg = update.get("message")
                    if isinstance(msg, dict):
                        self.handle_message(msg)
            except KeyboardInterrupt:
                self.log("Telegram Site Bot stopped by user.")
                break
            except requests.RequestException as exc:
                self.log(f"[WARN] Polling network error (retrying in {backoff}s): {exc}")
                time.sleep(backoff)
                backoff = min(backoff * 2, 30)
            except Exception as exc:
                self.log(f"[ERROR] Unexpected polling error (retrying in {backoff}s): {exc}")
                time.sleep(backoff)
                backoff = min(backoff * 2, 30)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    token = load_env_setting("TELEGRAM_BOT_TOKEN", "")
    if not token:
        print_setup_instructions()
        return 0

    allowed_user_id = load_env_setting("TELEGRAM_ALLOWED_USER_ID", "")
    active_project = load_env_setting("TELEGRAM_ACTIVE_PROJECT", "00_template_project")
    if not allowed_user_id:
        print(
            "[WARNING] TELEGRAM_ALLOWED_USER_ID is not set in .env! "
            "Set it to your numeric Telegram user ID to restrict bot access."
        )

    bot = TelegramSiteBot(
        token=token,
        allowed_user_id=allowed_user_id,
        active_project=active_project,
    )
    bot.run_polling()
    return 0


if __name__ == "__main__":
    sys.exit(main())
