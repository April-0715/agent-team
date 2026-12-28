#!/usr/bin/env python
"""console.py — 本机多实例的实时可视化看板（只监听 127.0.0.1）。

读两样东西：
  1. teamctl.py 的 jobs/*/job.json（每个 worker 实例的状态、任务、结果、费用）
  2. 各实例真正落盘的会话记录：
       Claude Code -> ~/.claude/projects/<cwd-slug>/<session-id>.jsonl
       Codex       -> ~/.codex/sessions/<年>/<月>/<日>/rollout-*<session-id>*.jsonl
     以及在线的 Claude Code 会话和有派发记录的 Codex 主会话（只读）。

浏览器里每个实例一个对话框：用户消息、assistant 消息、工具调用与结果、
思考摘要实时刷新；底部的输入框通过 `teamctl.py resume` 给该实例续发消息；
右上角「新建任务」通过 `teamctl.py delegate` 创建新的 Claude Code / Codex 实例。

用法：
  python G:/repos/agent-team/console.py --port 8777 --open
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import teamctl

# 打包后静态资源在 PyInstaller 的 _MEIPASS 目录；源码运行则在本文件同级。
BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

CLAUDE_PROJECTS = Path.home() / ".claude" / "projects"
CODEX_SESSIONS = Path.home() / ".codex" / "sessions"

# 事件预览的截断长度（避免把几 MB 的 Bash 输出塞进浏览器）
MAX_TOOL_RESULT = 6000
MAX_TOOL_INPUT = 3000
MAX_TEXT = 8000


def clip(s, n):
    if s is None:
        return ""
    if not isinstance(s, str):
        try:
            s = json.dumps(s, ensure_ascii=False, indent=2)
        except Exception:  # noqa: BLE001
            s = str(s)
    if len(s) > n:
        return s[:n] + f"\n…（已截断，原长 {len(s)} 字符）"
    return s


SENDER_RE = re.compile(r"^\[来自：([^\]]+)\]\s*\n?")


def split_sender(text: str) -> tuple[str | None, str]:
    """拆掉 teamctl 自动加的 [来自：…] 前缀和协作协议附言，返回 (发送者标签, 正文)。"""
    if not isinstance(text, str):
        return None, text
    sender = None
    m = SENDER_RE.match(text)
    if m and m[1].startswith(("用户（", "主实例（")):
        sender = m.group(1).strip()
        text = text[m.end() :].lstrip("\n")
    # 展示时去掉 teamctl 附在任务末尾的子实例指导 / 协作协议块
    text = re.split(r"\n\n---\n\[(?:子实例行为指导\]|协作协议 · )", text, maxsplit=1)[0]
    return sender, text


def flatten(c) -> str:
    if c is None:
        return ""
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        parts = []
        for b in c:
            if isinstance(b, dict):
                if b.get("type") == "text":
                    parts.append(b.get("text", ""))
                elif b.get("type") == "image":
                    parts.append("[image]")
                else:
                    parts.append(json.dumps(b, ensure_ascii=False))
            else:
                parts.append(str(b))
        return "\n".join(parts)
    return json.dumps(c, ensure_ascii=False)


# ---------------------------------------------------------------- transcript parsing


def parse_claude(d: dict) -> list[dict]:
    out: list[dict] = []
    ts = d.get("timestamp")
    msg = d.get("message") if isinstance(d.get("message"), dict) else {}
    role = msg.get("role") or d.get("type")
    content = msg.get("content")
    side = bool(d.get("isSidechain"))

    def add(**kw):
        kw.setdefault("ts", ts)
        if side:
            kw["sidechain"] = True
        out.append(kw)

    if isinstance(content, str):
        if content.strip():
            if role == "user":
                sender, body = split_sender(content)
                add(kind="message", role=role, text=clip(body, MAX_TEXT), sender=sender)
            else:
                add(kind="message", role=role, text=clip(content, MAX_TEXT))
    elif isinstance(content, list):
        for b in content:
            if not isinstance(b, dict):
                continue
            t = b.get("type")
            if t == "text":
                txt = b.get("text") or ""
                if txt.strip():
                    if role == "user":
                        sender, body = split_sender(txt)
                        add(kind="message", role=role, text=clip(body, MAX_TEXT), sender=sender)
                    else:
                        add(kind="message", role=role, text=clip(txt, MAX_TEXT))
            elif t == "thinking":
                th = b.get("thinking") or b.get("text") or ""
                if th.strip():
                    add(kind="thinking", text=clip(th, 1500))
            elif t == "tool_use":
                add(
                    kind="tool_call",
                    id=b.get("id"),
                    tool=b.get("name"),
                    input=clip(b.get("input"), MAX_TOOL_INPUT),
                )
            elif t == "tool_result":
                add(
                    kind="tool_result",
                    id=b.get("tool_use_id"),
                    text=clip(flatten(b.get("content")), MAX_TOOL_RESULT),
                    is_error=bool(b.get("is_error")),
                )
    return out


def parse_codex(d: dict) -> list[dict]:
    out: list[dict] = []
    ts = d.get("timestamp")
    typ = d.get("type")
    if typ == "response_item":
        pl = d.get("payload") or {}
        pt = pl.get("type")
        if pt == "message":
            role = pl.get("role")
            if role in ("user", "assistant"):
                txt = "\n".join(
                    x.get("text", "")
                    for x in (pl.get("content") or [])
                    if isinstance(x, dict)
                    and x.get("type") in ("input_text", "output_text", "text")
                )
                if role == "user" and txt.lstrip().startswith("<environment_context>"):
                    return out
                if txt.strip():
                    ev = {"kind": "message", "role": role, "text": clip(txt, MAX_TEXT), "ts": ts}
                    if role == "user":
                        sender, body = split_sender(txt)
                        ev["text"] = clip(body, MAX_TEXT)
                        if sender:
                            ev["sender"] = sender
                    out.append(ev)
        elif pt == "reasoning":
            txt = " ".join(
                x.get("text", "") for x in (pl.get("summary") or []) if isinstance(x, dict)
            )
            if txt.strip():
                out.append({"kind": "thinking", "text": clip(txt, 1500), "ts": ts})
        elif pt in ("function_call", "custom_tool_call"):
            arg = pl.get("arguments") if pt == "function_call" else pl.get("input")
            out.append(
                {
                    "kind": "tool_call",
                    "id": pl.get("call_id"),
                    "tool": pl.get("name"),
                    "input": clip(arg, MAX_TOOL_INPUT),
                    "ts": ts,
                }
            )
        elif pt in ("function_call_output", "custom_tool_call_output"):
            out.append(
                {
                    "kind": "tool_result",
                    "id": pl.get("call_id"),
                    "text": clip(flatten(pl.get("output")), MAX_TOOL_RESULT),
                    "ts": ts,
                }
            )
        elif pt == "local_shell_call":
            out.append(
                {
                    "kind": "tool_call",
                    "id": pl.get("call_id"),
                    "tool": "shell",
                    "input": clip(pl.get("action") or pl.get("command"), MAX_TOOL_INPUT),
                    "ts": ts,
                }
            )
        elif pt == "web_search_call":
            out.append(
                {
                    "kind": "tool_call",
                    "id": pl.get("id"),
                    "tool": "web_search",
                    "input": clip(pl.get("action"), MAX_TOOL_INPUT),
                    "ts": ts,
                }
            )
    elif typ == "event_msg":
        pl = d.get("payload") or {}
        pt = pl.get("type")
        if pt == "agent_message" and pl.get("message"):
            out.append(
                {
                    "kind": "message",
                    "role": "assistant",
                    "text": clip(pl["message"], MAX_TEXT),
                    "ts": ts,
                }
            )
        elif pt == "user_message" and pl.get("message"):
            sender, body = split_sender(pl["message"])
            ev = {"kind": "message", "role": "user", "text": clip(body, MAX_TEXT), "ts": ts}
            if sender:
                ev["sender"] = sender
            out.append(ev)
        elif pt == "agent_reasoning" and pl.get("text"):
            out.append({"kind": "thinking", "text": clip(pl["text"], 1500), "ts": ts})
    return out


def parse_line(d: dict) -> list[dict]:
    if d.get("type") in ("user", "assistant") and "message" in d:
        return parse_claude(d)
    if d.get("type") in ("response_item", "event_msg"):
        return parse_codex(d)
    return []


def codex_dialogue(d: dict) -> list[dict]:
    """主会话只展示用户输入、公开进度和答复，跳过环境、工具和其他内部记录。"""
    pl = d.get("payload") or {}
    kind = (d.get("type"), pl.get("type"))
    if kind == ("response_item", "message"):
        role = pl.get("role")
        if role not in ("user", "assistant") or pl.get("phase") not in (
            None,
            "commentary",
            "final_answer",
        ):
            return []
        parts = [
            part.get("text", "")
            for part in pl.get("content", [])
            if isinstance(part, dict) and part.get("type") in ("input_text", "output_text", "text")
        ]
    elif kind in (("event_msg", "user_message"), ("event_msg", "agent_message")):
        role = "user" if kind[1] == "user_message" else "assistant"
        parts = [pl.get("message", "")]
    else:
        return []
    if role == "user":
        parts = [
            s
            for s in parts
            if not s.lstrip().startswith(
                (
                    "# AGENTS.md instructions for ",
                    "<environment_context>",
                    "<turn_aborted>",
                    "<permissions instructions>",
                    "<collaboration_mode>",
                    "<subagent_notification>",
                )
            )
        ]
    text = "\n".join(parts).strip()
    if not text:
        return []
    return [
        {"kind": "message", "role": role, "text": clip(text, MAX_TEXT), "ts": d.get("timestamp")}
    ]


class Transcript:
    """增量读 JSONL（追加写），把新行解析成标准化事件。"""

    def __init__(self, path: str, dialogue_only=False):
        self.path = path
        self.parse = codex_dialogue if dialogue_only else parse_line
        self.generation = uuid.uuid4().hex
        self.stamp = None
        self.offset = 0
        self.buf = b""
        self.events: list[dict] = []
        self.lock = threading.Lock()

    def _dedupe(self, ev: dict) -> bool:
        if ev.get("kind") not in ("message", "thinking"):
            return False
        if not self.events:
            return False
        prev = self.events[-1]
        return bool(
            prev.get("kind") == ev.get("kind")
            and prev.get("role") == ev.get("role")
            and prev.get("text") == ev.get("text")
        )

    def poll(self) -> int:
        with self.lock:
            try:
                stat = Path(self.path).stat()
            except OSError:
                return 0
            size = stat.st_size
            stamp = (stat.st_ino, stat.st_mtime_ns)
            if size < self.offset or (
                self.stamp
                and (stamp[0] != self.stamp[0] or (size == self.offset and stamp != self.stamp))
            ):
                self.generation = uuid.uuid4().hex
                self.offset = 0
                self.buf = b""
                self.events = []
            self.stamp = stamp

            if size == self.offset:
                return 0
            try:
                with open(self.path, "rb") as f:
                    f.seek(self.offset)
                    chunk = f.read()
            except OSError:
                return 0
            self.offset += len(chunk)
            data = self.buf + chunk
            lines = data.split(b"\n")
            self.buf = lines.pop()
            added = 0
            for raw in lines:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    d = json.loads(raw.decode("utf-8", "replace"))
                except (ValueError, RecursionError):
                    continue
                if not isinstance(d, dict):
                    continue
                try:
                    parsed = self.parse(d)
                except (TypeError, ValueError, AttributeError, RecursionError):
                    continue
                for ev in parsed:
                    if self._dedupe(ev):
                        continue
                    ev["seq"] = len(self.events)
                    self.events.append(ev)
                    added += 1
            return added


@lru_cache(maxsize=32)
def get_transcript(path: str | None, dialogue_only=False) -> Transcript | None:
    return Transcript(path, dialogue_only) if path else None


def claude_slug(cwd: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "-", cwd)


def claude_transcript(cwd: str, sid: str | None) -> str | None:
    if not cwd or not sid or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", sid):
        return None
    p = CLAUDE_PROJECTS / claude_slug(cwd) / f"{sid}.jsonl"
    return str(p) if p.exists() else None


_rollouts = {}
_rollout_time = float("-inf")
_rollout_lock = threading.Lock()


def codex_rollout(sid: str | None) -> str | None:
    global _rollout_time
    if not sid or not CODEX_SESSIONS.exists():
        return None
    with _rollout_lock:
        if time.monotonic() - _rollout_time > 10:
            _rollouts.clear()
            for path in CODEX_SESSIONS.rglob("rollout-*.jsonl"):
                match = re.search(
                    r"([a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12})$", path.stem, re.IGNORECASE
                )
                if match:
                    _rollouts[match[1].lower()] = str(path)
            _rollout_time = time.monotonic()
        return _rollouts.get(sid.lower())


@lru_cache(maxsize=128)
def codex_header(path, inode, mtime_ns):
    with open(path, "rb") as log:
        record = json.loads(log.readline(1024 * 1024))
    meta = record.get("payload") if record.get("type") == "session_meta" else None
    if not isinstance(meta, dict):
        return None
    return {k: meta.get(k) for k in ("id", "cwd", "timestamp")}


def codex_primaries(instances):
    """仅从已知的主从关系发现主实例，按完整 ID 核验文件和首行。"""
    known = {i["id"] for i in instances}
    titles = {i["team_id"]: i["team_name"] for i in instances if i.get("team_name")}
    for child in instances:
        key = child.get("team_id") or ""
        if not key.startswith("codex:") or key in known:
            continue
        known.add(key)
        sid = key.split(":", 1)[1]
        path = codex_rollout(sid)
        if not path:
            continue
        try:
            file = Path(path)
            if file.is_symlink() or not file.resolve().is_relative_to(CODEX_SESSIONS.resolve()):
                continue
            stat = file.stat()
            meta = codex_header(path, stat.st_ino, stat.st_mtime_ns)
            if not meta or meta["id"] != sid:
                continue
        except (OSError, ValueError, AttributeError, RecursionError):
            continue
        yield {
            "id": key,
            "source": "live",
            "worker": "codex",
            "title": titles.get(key) or f"Codex 主实例 #{teamctl.team_code(key)}",
            "status": "history",
            "cwd": meta["cwd"],
            "session_id": sid,
            "transcript": path,
            "cost_usd": None,
            "created_at": meta["timestamp"],
            "updated_at": stat.st_mtime,
            "jobs": [],
            "can_send": False,
            "latest_job": None,
            "latest_event": "",
        }


_agents_cache = {"ts": 0.0, "data": []}
_agents_lock = threading.Lock()


def _refresh_agents():
    data = []
    try:
        exe = teamctl.find_claude()
        if exe:
            r = subprocess.run(
                [exe, "agents", "--json"],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=12,
            )
            raw = json.loads(r.stdout)
            if isinstance(raw, list):
                data = [a for a in raw if isinstance(a, dict)]
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    finally:
        with _agents_lock:
            _agents_cache.update(ts=time.monotonic(), data=data, busy=False)


def claude_agents() -> list[dict]:
    with _agents_lock:
        if not _agents_cache.get("busy") and time.monotonic() - _agents_cache["ts"] > 5:
            _agents_cache["busy"] = True
            threading.Thread(target=_refresh_agents, daemon=True).start()
        return _agents_cache["data"]


def live_session(job):
    sid = job.get("session_id") or job.get("resume_of")
    if sid or job["status"] != "running":
        return sid
    if job["worker"] == "cc":
        return job.get("requested_session")
    try:
        with (teamctl.job_dir(job["id"]) / "stderr.txt").open("rb") as log:
            return teamctl.codex_session_id(log.read(16384).decode("utf8", "replace"))
    except OSError:
        return None


def build_instances() -> list[dict]:
    instances: list[dict] = []
    teamctl_sids: set[str] = set()
    for key, js in teamctl.session_groups(live_session).items():
        first, last = js[0], js[-1]
        sid = None if key.startswith("job:") else key.split(":", 1)[1]
        if sid:
            teamctl_sids.add(sid)
        cwd = first.get("cwd") or ""
        if first["worker"] == "cc":
            tpath = claude_transcript(cwd, sid)
        else:
            tpath = codex_rollout(sid)
        status = last.get("status") or "queued"
        costs = [x["cost_usd"] for x in js if isinstance(x.get("cost_usd"), (int, float))]
        instances.append(
            {
                "id": key,
                "source": "teamctl",
                "worker": first["worker"],
                **teamctl.session_info(js),
                "task": first.get("task"),
                "status": status,
                "cwd": cwd,
                "session_id": sid,
                "transcript": tpath,
                "cost_usd": round(sum(costs), 4) if costs else None,
                "created_at": first.get("created_at"),
                "updated_at": last.get("ended_at")
                or last.get("started_at")
                or last.get("created_at"),
                "jobs": [
                    {
                        "id": x["id"],
                        "status": x.get("status"),
                        "task": x.get("task"),
                        "sender": x.get("sender"),
                        "orchestrator": x.get("orchestrator"),
                        "result": x.get("result"),
                        "error": x.get("error"),
                        "created_at": x.get("created_at"),
                        "ended_at": x.get("ended_at"),
                    }
                    for x in js
                ],
                "can_send": bool(sid) and status not in teamctl.ACTIVE,
                "permission": last.get("sandbox" if first["worker"] == "codex" else "mode")
                or "未知",
                "feedback_protocol": last.get("feedback_protocol", True),
                "feedback": last.get("feedback"),
                "latest_event": _latest_preview(tpath if status in teamctl.ACTIVE else None, last)
                or last["task"][:160],
            }
        )

    # 正在运行的 Claude Code 交互 / 后台会话（只读）
    for a in claude_agents():
        sid = a.get("sessionId")
        if not isinstance(sid, str) or not sid or sid in teamctl_sids:
            continue
        cwd = a.get("cwd") or ""
        tpath = claude_transcript(cwd, sid)
        instances.append(
            {
                "id": f"live:{sid}",
                "source": "live",
                "worker": "cc",
                "title": a.get("name") or "Claude Code 会话",
                "task": None,
                "status": a.get("status") or "idle",
                "cwd": cwd,
                "session_id": sid,
                "transcript": tpath,
                "cost_usd": None,
                "created_at": a.get("startedAt"),
                "updated_at": a.get("startedAt"),
                "jobs": [],
                "can_send": False,
                "latest_job": None,
                "latest_event": _latest_preview(tpath, None),
                "kind": a.get("kind"),
            }
        )

    instances.extend(list(codex_primaries(instances)))
    teamctl.annotate_teams(instances)

    def sort_key(x):
        pri = 0 if x["status"] in ("running", "queued", "busy") else 1
        if x["status"] == "history":
            pri = 2
        return (pri, -teamctl.timestamp(x.get("updated_at")), x.get("title") or "")

    instances.sort(key=sort_key)
    return instances


def _latest_preview(tpath: str | None, job: dict | None) -> str:
    tr = get_transcript(tpath)
    if tr:
        tr.poll()
        for ev in reversed(tr.events):
            if ev.get("kind") == "message" and ev.get("text"):
                text = ev["text"]
                who = ev.get("sender")
                prefix = f"[{who}] " if who else ""
                return (prefix + text)[:160].replace("\n", " ")
            if ev.get("kind") == "tool_call":
                return f"🔧 {ev.get('tool')}"
    if job:
        if job.get("result"):
            return str(job["result"])[:160].replace("\n", " ")
        if job.get("error"):
            return "错误：" + str(job["error"])[:160].replace("\n", " ")
    return ""


def synthetic_events(inst: dict) -> list[dict]:
    """没有 transcript 文件时的兜底：用 job.json 拼出 任务 / 结果 两条消息。"""
    out = []
    for j in inst.get("jobs") or []:
        ts = j.get("created_at")
        if j.get("task"):
            out.append(
                {
                    "kind": "message",
                    "role": "user",
                    "sender": teamctl.job_sender(j) if j.get("sender") else None,
                    "text": clip(j["task"], MAX_TEXT),
                    "ts": ts,
                }
            )
        if j.get("result"):
            out.append(
                {
                    "kind": "message",
                    "role": "assistant",
                    "text": clip(j["result"], MAX_TEXT),
                    "ts": j.get("ended_at"),
                }
            )
        if j.get("error"):
            out.append({"kind": "error", "text": clip(j["error"], 2000), "ts": j.get("ended_at")})
    for i, ev in enumerate(out):
        ev["seq"] = i
    return out


def event_page(inst, after=None, version=None, before=None):
    if inst.get("source") == "live" and inst.get("worker") == "codex":
        tr = get_transcript(inst.get("transcript"), dialogue_only=True)
    else:
        tr = get_transcript(inst.get("transcript"))
    if tr:
        tr.poll()
    if tr and tr.events:
        with tr.lock:
            events = list(tr.events)
            generation = tr.generation
        last = inst["jobs"][-1] if inst["jobs"] else {}
        if last.get("error"):
            events.append(
                {
                    "seq": len(events),
                    "kind": "error",
                    "text": clip(last["error"], 2000),
                    "ts": last.get("ended_at"),
                }
            )
            generation += ":" + last["id"]
    else:
        events = synthetic_events(inst)
        generation = f"jobs:{inst['latest_job']}:{inst['status']}"
    total = len(events)
    reset = (version is not None and version != generation) or (after is not None and after > total)
    if reset:
        before = after = None
    end = min(before, total) if before is not None else total
    start = max(0, end - 250) if after is None else after
    end = min(start + 250, end)
    return {
        "events": events[start:end],
        "next": end,
        "start": start,
        "total": total,
        "reset": reset,
        "version": generation,
        "status": inst["status"],
    }


def summary(inst):
    fields = (
        "id",
        "source",
        "worker",
        "title",
        "original_title",
        "short_id",
        "shelf",
        "group",
        "team_id",
        "team_name",
        "team_code",
        "is_main",
        "orchestrator",
        "status",
        "session_id",
        "cost_usd",
        "created_at",
        "updated_at",
        "can_send",
        "latest_job",
        "latest_event",
        "first_job",
        "job_count",
        "cwd",
        "permission",
        "feedback",
        "feedback_protocol",
    )
    return {**{k: inst.get(k) for k in fields}, "has_log": bool(inst.get("transcript"))}


_snapshot_lock = threading.Lock()
_snapshot = {"expires": 0, "items": []}


def instances():
    with _snapshot_lock:
        if time.monotonic() >= _snapshot["expires"]:
            _snapshot.update(items=build_instances(), expires=time.monotonic() + 0.45)
        return _snapshot["items"]


def submit(path, body):
    def field(key, default="", limit=24000):
        value = body.get(key, default)
        if not isinstance(value, str) or len(value) > limit or "\0" in value:
            raise ValueError(f"{key} 格式或长度无效")
        value.encode("utf8")
        return value.strip()

    if path == "/api/send":
        iid = field("id")
        item = next((x for x in instances() if x["id"] == iid), None)
        if not item or item["source"] != "teamctl":
            raise ValueError("未找到可续聊的任务")
        if not item["can_send"] or field("job") != item["latest_job"]:
            raise teamctl.BusyError("会话正在执行或已有更新，请等刷新后再试")
        job = teamctl.enqueue(
            parent=item["latest_job"],
            task=field("text"),
            sender="user",
            feedback=None,
            require_latest=True,
        )
    else:
        worker = field("worker", "cc")
        mode = field("mode", "plan")
        sandbox = field("sandbox", "default")
        feedback = body.get("feedback", True)
        if (
            worker not in ("cc", "codex")
            or mode not in ("plan", "acceptEdits")
            or sandbox not in ("default", "read-only", "workspace-write")
            or type(feedback) is not bool
        ):
            raise ValueError("执行器、权限或反馈选项无效")
        job = teamctl.enqueue(
            worker=worker,
            task=field("task"),
            name=field("name", limit=80),
            group=field("group", limit=32),
            sender="user",
            mode=mode,
            sandbox=sandbox,
            feedback=feedback,
        )
    jid = teamctl.launch(job)
    with _snapshot_lock:
        _snapshot["expires"] = 0
    return jid


ASSETS = {
    "/": "console.html",
    "/index.html": "console.html",
    "/console.css": "console.css",
    "/console.js": "console.js",
    "/vendor/marked.min.js": "vendor/marked.min.js",
    "/vendor/purify.min.js": "vendor/purify.min.js",
}
TYPES = {".js": "application/javascript", ".html": "text/html", ".css": "text/css"}


class Handler(BaseHTTPRequestHandler):
    server_version = "AgentTeamConsole/2.0"
    timeout = 10

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(
            code, json.dumps(obj, ensure_ascii=False).encode("utf8", "replace"), "application/json"
        )

    def _local(self, write=False):
        host = self.headers.get("Host", "")
        port = self.server.server_port
        if (
            host not in (f"127.0.0.1:{port}", f"localhost:{port}")
            or len(self.headers.get_all("Host", [])) != 1
        ):
            return False
        origin = self.headers.get("Origin")
        if (origin or write) and origin != f"http://{host}":
            return False
        return not write or self.headers.get("X-Team-Console") == "1"

    def do_GET(self):
        if not self._local():
            return self._json({"error": "只接受本机请求"}, 403)
        u = urlparse(self.path)
        if u.path in ASSETS:
            p = BASE / ASSETS[u.path]
            if p.is_file():
                return self._send(200, p.read_bytes(), TYPES[p.suffix])
        if u.path == "/favicon.ico":
            return self._send(204, b"", "image/x-icon")
        if u.path == "/api/instances":
            return self._json({"instances": [summary(i) for i in instances()]})
        if u.path == "/api/events":
            q = parse_qs(u.query)
            iid = q.get("id", [""])[0]
            inst = next((x for x in instances() if x["id"] == iid), None)
            if not inst:
                return self._json({"error": "会话已变更"}, 404)
            args = {}
            for key in ("after", "before"):
                if key in q:
                    raw = q[key][0]
                    if not re.fullmatch(r"[0-9]{1,10}", raw) or args:
                        return self._json({"error": "游标无效"}, 400)
                    args[key] = int(raw)
            return self._json(event_page(inst, version=q.get("version", [None])[0], **args))
        self._json({"error": "未找到资源"}, 404)

    def do_POST(self):
        if not self._local(write=True):
            return self._json({"error": "仅允许本机控制台发送请求"}, 403)
        if self.path not in ("/api/send", "/api/delegate", "/api/organize"):
            return self._json({"error": "未知操作"}, 404)
        if self.headers.get_content_type() != "application/json":
            return self._json({"error": "请使用 JSON"}, 415)
        length = self.headers.get("Content-Length", "")
        if (
            not re.fullmatch(r"[0-9]{1,7}", length)
            or len(self.headers.get_all("Content-Length", [])) != 1
            or "Transfer-Encoding" in self.headers
            or not 0 < int(length) <= 131072
        ):
            return self._json({"error": "请求长度无效或超过 128 KiB"}, 413)
        try:
            data = json.loads(self.rfile.read(int(length)).decode("utf8"))
            if not isinstance(data, dict):
                return self._json({"error": "需要 JSON 对象"}, 400)
            if self.path == "/api/organize":
                changes = {k: data[k] for k in ("name", "group", "shelf") if k in data}
                if not changes or any(not isinstance(v, str) for v in changes.values()):
                    raise ValueError("整理参数无效")
                job = data.get("job")
                if not isinstance(job, str) or not job:
                    raise ValueError("缺少任务 ID")
                info = teamctl.organize(job, expected=job, **changes)
                with _snapshot_lock:
                    _snapshot["expires"] = 0
                return self._json(info)
            jid = submit(self.path, data)
        except teamctl.BusyError as exc:
            return self._json({"error": str(exc)}, 409)
        except (ValueError, RecursionError) as exc:
            return self._json({"error": str(exc)[:180]}, 400)
        except OSError:
            return self._json({"error": "无法保存或启动任务，请检查本机权限和任务记录"}, 500)
        self._json({"ok": True, "job": jid}, 202)


def main():
    ap = argparse.ArgumentParser(description="agent-team 实时看板")
    ap.add_argument("--port", type=int, default=8777)
    ap.add_argument("--open", action="store_true", help="启动后打开浏览器")
    a = ap.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", a.port), Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Agent Team Console: {url}  (Ctrl+C 停止)", flush=True)
        if a.open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
