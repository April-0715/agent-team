"""标准库回归测试。临时数据目录，禁用真实执行器。"""

import http.client
import json
import os
import subprocess
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import console as web
import teamctl as ctl


class Isolated(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp)
        self.enterContext(
            patch.multiple(
                ctl, HOME=self.root, JOBS=self.root / "jobs", WORK=self.root / "work"
            )
        )
        self.enterContext(
            patch.multiple(
                web,
                CLAUDE_PROJECTS=self.root / "claude",
                CODEX_SESSIONS=self.root / "codex",
                _rollouts={},
                _rollout_time=float("-inf"),
                _snapshot={"items": [], "expires": 0},
            )
        )
        self.enterContext(patch.object(web, "claude_agents", return_value=[]))
        self.enterContext(patch.object(ctl, "find_claude", return_value="fake-cc"))
        self.enterContext(patch.object(ctl, "find_codex", return_value="fake-codex"))
        self.enterContext(
            patch.object(
                subprocess, "run", side_effect=AssertionError("禁止调用真实模型")
            )
        )
        self.launch = self.enterContext(
            patch.object(
                subprocess, "Popen", side_effect=AssertionError("禁止真实派发")
            )
        )

    def done(self, **kwargs):
        j = ctl.enqueue(task="原任务", **kwargs)
        j.update(
            session_id="s1",
            status="done",
            feedback="旧反馈",
            result="旧结果",
            pid=42,
            cost_usd=0.1,
            duration_ms=30,
            raw_json="old",
            permission_denials=["foo"],
        )
        ctl.save_job(j)
        return j


class Jobs(Isolated):
    def test_orchestrator_and_user_are_distinct(self):
        with patch.dict(
            os.environ, {"CODEX_THREAD_ID": "parent", "CLAUDE_CODE_SESSION_ID": ""}
        ):
            main = ctl.enqueue(task="测试")
            direct = ctl.enqueue(task="测试", sender="user")
        self.assertEqual(main["parent_session"], "parent")
        self.assertIn("Codex 编排者", ctl.compose_prompt(main, False))
        self.assertIsNone(direct["orchestrator"])
        self.assertIsNone(direct["parent_session"])
        self.assertIn("用户（控制台直连）", ctl.compose_prompt(direct, False))
        with patch.dict(
            os.environ, {"CODEX_THREAD_ID": "parent", "CLAUDE_CODE_SESSION_ID": "other"}
        ):
            self.assertIsNone(ctl.enqueue(task="无歧义前不猜测")["parent_session"])
            cc = ctl.enqueue(task="测试", orchestrator="cc")
            self.assertEqual(cc["parent_session"], "other")
            self.assertIn("Claude Code 编排者", ctl.compose_prompt(cc, False))

    def test_archive_resume_and_pin(self):
        first = self.done(name="原名")
        jid = first["id"]
        old = ctl.organize(jid, name="接口审查", group="项目 A", shelf="archived")
        self.assertEqual(ctl.load_job(jid), first)
        self.assertEqual(web.build_instances()[0]["shelf"], "archived")
        j = ctl.enqueue(parent=jid, task="继续")
        current = web.build_instances()[0]
        self.assertEqual(current["shelf"], "recent")
        self.assertEqual(current["short_id"], old["short_id"])
        self.assertEqual(current["title"], "接口审查")
        self.assertEqual(current["group"], "项目 A")
        with self.assertRaises(ctl.BusyError):
            ctl.organize(jid, shelf="archived")
        ctl.organize(j["id"], shelf="pinned")
        ctl.save_job({**j, "status": "done"})
        ctl.enqueue(parent=j["id"], task="再次复查")
        self.assertEqual(web.build_instances()[0]["shelf"], "pinned")
        self.assertEqual(ctl.organize(jid, name="", group="")["title"], "原名")

    def test_same_title_and_session_startup(self):
        a, b = (ctl.enqueue(task="请帮我检查登录。给出结论。") for _ in range(2))
        info = ctl.organize(a["id"], group="登录", shelf="pinned")
        ctl.save_job({**a, "session_id": "real-id", "status": "done"})
        x, y = sorted(web.build_instances(), key=lambda x: x["shelf"])
        self.assertEqual(x["title"], "登录 · 检查")
        self.assertEqual(x["short_id"], info["short_id"])
        self.assertNotEqual(x["short_id"], y["short_id"])
        self.assertEqual(y["latest_job"], b["id"])
        self.assertFalse(y["group"])

    def test_team_ownership_is_separate_from_sender(self):
        a = self.done(orchestrator="codex", main_session="one", team_name="博客")
        b = ctl.enqueue(task="修复登录。", orchestrator="codex", main_session="one")
        c = ctl.enqueue(
            task="修复登录。",
            orchestrator="codex",
            main_session="two",
            team_name="博客",
        )
        self.assertEqual(b["team_id"], a["team_id"])
        self.assertEqual(b["team_name"], "博客")
        self.assertEqual(b["name"], "登录 · 修复")
        self.assertNotEqual(c["team_id"], b["team_id"])
        for sender in ("user", "main"):
            j = ctl.enqueue(
                parent=a["id"],
                task="继续",
                sender=sender,
                orchestrator="cc",
                main_session="two",
            )
            self.assertEqual(j["team_id"], "codex:one")
            self.assertEqual(j["parent_session"], None if sender == "user" else "two")
            self.assertIn(ctl.team_code("codex:one"), ctl.guidance(j))
            ctl.save_job({**j, "status": "done"})
        args = SimpleNamespace(
            mine=True,
            orchestrator="codex",
            main_session="one",
            group=None,
            worker=None,
            shelf=None,
            json=True,
        )
        with redirect_stdout(StringIO()) as out:
            ctl.cmd_sessions(args)
        self.assertEqual(
            {row["first_job"] for row in json.loads(out.getvalue())}, {a["id"], b["id"]}
        )

    def test_legacy_parent_and_direct_session(self):
        a = self.done()
        for key in ("team_id", "orchestrator", "sender"):
            a.pop(key)
        a["parent_session"] = "host"
        ctl.save_job(a)
        direct = ctl.enqueue(task="网页直接派发", sender="user")
        direct.pop("team_id")
        direct["parent_session"] = "host"
        ctl.save_job(direct)
        with patch.object(
            web, "claude_agents", return_value=[{"name": "主对话", "sessionId": "host"}]
        ):
            rows = {r["id"]: web.summary(r) for r in web.build_instances()}
        self.assertTrue(rows["live:host"]["is_main"])
        self.assertEqual(rows["cc:s1"]["team_name"], "主对话")
        self.assertEqual(rows["cc:s1"]["team_id"], "cc:host")
        self.assertIsNone(rows["job:" + direct["id"]]["team_id"])

    def test_resume_fresh_state(self):
        old = self.done(worker="codex", sandbox="read-only", feedback=False)
        j = ctl.enqueue(parent=old["id"], task="再问", sender="user")
        self.assertFalse(j["feedback_protocol"])
        self.assertEqual(j["sandbox"], "read-only")
        self.assertEqual(j["cwd"], old["cwd"])
        self.assertEqual(j["resume_of"], old["session_id"])
        self.assertFalse(
            set(j)
            & {
                "feedback",
                "result",
                "pid",
                "duration_ms",
                "raw_json",
                "cost_usd",
                "permission_denials",
            }
        )

    def test_concurrent_resumes(self):
        old = self.done()

        def attempt(i):
            try:
                ctl.enqueue(parent=old["id"], task=str(i))
            except ctl.BusyError:
                return False
            return True

        with ThreadPoolExecutor(6) as pool:
            self.assertEqual(sum(pool.map(attempt, range(10))), 1)
        self.assertEqual(len(ctl.all_jobs()), 2)

    def test_fast_background_finish(self):
        j = ctl.enqueue(task="快任务")

        def finish(*args, **kwargs):
            ctl.save_job({**j, "status": "done"})

        self.launch.side_effect = finish
        self.assertEqual(ctl.launch(j), j["id"])
        self.assertEqual(ctl.load_job(j["id"])["status"], "done")
        with self.assertRaises(ctl.BusyError):
            ctl.run_job(j)

    def test_launch_error(self):
        j = ctl.enqueue(task="故障")
        self.launch.side_effect = OSError("模拟失败")
        with self.assertRaises(OSError):
            ctl.launch(j)
        self.assertEqual(ctl.load_job(j["id"])["status"], "error")

    def test_wait_exit(self):
        j = self.done()
        ctl.save_job({**j, "status": "error"})
        args = SimpleNamespace(timeout=1, jobs=[j["id"]], job=j["id"])
        for func in (ctl.cmd_wait, ctl.cmd_oneshot_result):
            with (
                redirect_stdout(StringIO()),
                self.assertRaises(SystemExit) as exit_info,
            ):
                func(args)
            self.assertEqual(exit_info.exception.code, 2)

    def test_timeout(self):
        j = ctl.enqueue(task="测试", timeout=1)
        with patch.object(
            subprocess, "run", side_effect=subprocess.TimeoutExpired("test", 1)
        ):
            ctl.run_job(j)
        self.assertIn("超时", j["error"])
        self.assertTrue(j["ended_at"])

    def test_reject_bad_id(self):
        for value in ("..", r"..\jobs", "C:/other", "/root", "-opt", ""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                ctl.job_dir(value)

    def test_invalid_jobs_are_isolated(self):
        self.done()
        p = ctl.JOBS / "broken"
        p.mkdir()
        for content in ("{", "[]", '{"id":"broken"}'):
            (p / "job.json").write_text(content, encoding="utf8")
            self.assertEqual(len(web.build_instances()), 1)

    def test_prompt_disabled(self):
        j = ctl.enqueue(task='{"test":1}', worker="codex", feedback=False)
        prompt = ctl.compose_prompt(j, True)
        self.assertNotIn("FEEDBACK:", prompt)
        self.assertIn("继承本机配置", prompt)
        self.assertEqual(web.split_sender(prompt)[1], j["task"])

    def test_final_feedback_only(self):
        self.assertIsNone(ctl.parse_feedback("示例\nFEEDBACK: 假\n仍有正文"))
        self.assertEqual(ctl.parse_feedback("结果\n**FEEDBACK**：无\n"), "无")
        self.assertEqual(ctl.parse_feedback("结果\n反馈: 待确认"), "待确认")

    def test_claude_stdin_and_error(self):
        j = ctl.enqueue(task="--help\n中文任务", feedback=False)

        def fake(cmd, **kwargs):
            self.assertNotIn(j["task"], cmd)
            self.assertEqual(kwargs["input"].decode(), ctl.compose_prompt(j, False))
            self.assertNotIn("FEEDBACK:", cmd[-1])
            self.assertIn("--session-id", cmd)
            kwargs["stdout"].write('{"result":"FEEDBACK: example","is_error":false}')
            return SimpleNamespace(returncode=1)

        with patch.object(subprocess, "run", side_effect=fake):
            ctl.run_job(j)
        self.assertEqual(j["status"], "error")
        self.assertIsNone(j["feedback"])

    def test_codex_resume_arguments(self):
        old = self.done(worker="codex", sandbox="workspace-write")
        j = ctl.enqueue(task="接着做", parent=old["id"])

        def fake(cmd, **kwargs):
            self.assertEqual(cmd[1:4], ["exec", "resume", "s1"])
            self.assertNotIn("--color", cmd)
            self.assertIn('sandbox_mode="workspace-write"', cmd)
            self.assertEqual(cmd[-1], "-")
            self.assertIn("接着做", kwargs["input"].decode())
            Path(cmd[-2]).write_text("已完成\nFEEDBACK: 无", encoding="utf8")
            return SimpleNamespace(returncode=0)

        with patch.object(subprocess, "run", side_effect=fake):
            ctl.run_job(j)
        self.assertEqual(j["feedback"], "无")
        self.assertEqual(j["status"], "done")


class Events(Isolated):
    def test_dates_and_missing_cost(self):
        a = self.done()
        b = ctl.enqueue(task="新版", worker="codex")
        b.update(status="done", created_at="2099-02-03T12:00:00+08:00")
        ctl.save_job(b)
        latest, previous = web.build_instances()
        self.assertEqual(previous["latest_job"], a["id"])
        self.assertIsNone(latest["cost_usd"])
        self.assertFalse(latest["can_send"])
        self.assertEqual(
            ctl.timestamp("2026-01-01T00:00:00Z"),
            ctl.timestamp("2026-01-01T08:00:00+08:00"),
        )

    def test_partial_and_replaced_log(self):
        p = self.root / "session.jsonl"
        row = json.dumps(
            {
                "type": "event_msg",
                "payload": {"type": "user_message", "message": "一条消息"},
            },
            ensure_ascii=False,
        ).encode()
        p.write_bytes(b"{oops}\n" + row[:12])
        log = web.Transcript(str(p))
        self.assertEqual(log.poll(), 0)
        with p.open("ab") as stream:
            stream.write(row[12:] + b"\n" + row + b"\n")
        self.assertEqual(log.poll(), 1)
        self.assertEqual(log.events[0]["text"], "一条消息")
        version = log.generation
        p.write_bytes(b"")
        log.poll()
        self.assertNotEqual(version, log.generation)
        self.assertFalse(log.events)

    def test_pagination_and_fallback(self):
        self.done(sender="user")
        inst = web.build_instances()[0]
        first = web.event_page(inst)
        self.assertIn("用户", first["events"][0]["sender"])
        log = self.root / "events.jsonl"
        log.write_text(
            "".join(
                json.dumps({"type": "assistant", "message": {"content": str(n)}}) + "\n"
                for n in range(305)
            ),
            encoding="utf8",
        )
        inst["transcript"] = str(log)
        latest = web.event_page(inst, after=2, version=first["version"])
        self.assertTrue(latest["reset"])
        self.assertEqual(latest["start"], 55)
        older = web.event_page(inst, before=55)
        self.assertEqual(len(older["events"]), 55)
        self.assertEqual(web.event_page(inst, after=305)["events"], [])

    def test_session_when_running(self):
        j = ctl.enqueue(task="测试", worker="codex")
        sid = "00000000-2222-4444-8888-000000000001"
        j["status"] = "running"
        (ctl.job_dir(j["id"]) / "stderr.txt").write_text(
            "session id: " + sid + "\n", encoding="utf8"
        )
        self.assertEqual(web.live_session(j), sid)


class HTTP(Isolated):
    def setUp(self):
        super().setUp()
        self.server = self.enterContext(
            web.ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
        )
        thread = threading.Thread(
            target=self.server.serve_forever, args=(0.02,), daemon=True
        )
        thread.start()
        self.addCleanup(self.server.shutdown)
        self.port = self.server.server_port
        self.headers = {
            "Origin": f"http://127.0.0.1:{self.port}",
            "Content-Type": "application/json",
            "X-Team-Console": "1",
        }

    def request(self, path="/api/delegate", payload=None, **headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        self.addCleanup(conn.close)
        method = "GET" if payload is None else "POST"
        body = None if payload is None else json.dumps(payload).encode()
        conn.request(method, path, body, headers={**self.headers, **headers})
        response = conn.getresponse()
        return response.status, json.loads(response.read())

    def test_codex_main_history(self):
        sid = "12345678-aaaa-4444-8888-000000000001"
        j = self.done(orchestrator="codex", main_session=sid, team_name="联调")
        self.done(orchestrator="codex", main_session=sid, worker="codex")
        web.CODEX_SESSIONS.mkdir()
        path = web.CODEX_SESSIONS / f"rollout-2026-12-26-{sid}.jsonl"

        def line(kind, **payload):
            return json.dumps({"type": kind, "payload": payload}) + "\n"

        def message(role, *parts):
            return line(
                "response_item",
                type="message",
                role=role,
                content=[{"type": "input_text", "text": text} for text in parts],
            )

        path.write_text(
            line("session_meta", id=sid, cwd=str(self.root))
            + message("developer", "不要显示")
            + message(
                "user",
                "# AGENTS.md instructions for example",
                "<environment_context>test",
            )
            + message("user", "用户输入")
            + line("response_item", type="custom_tool_call_output", output="工具输出")
            + message("assistant", "答复"),
            encoding="utf8",
        )
        rows = self.request("/api/instances")[1]["instances"]
        mains = [x for x in rows if x["is_main"]]
        self.assertEqual(len(mains), 1)
        main = mains[0]
        self.assertFalse(main["can_send"])
        self.assertEqual(main["title"], "联调")
        url = "/api/events?id=" + main["id"]
        page = self.request(url)[1]
        self.assertEqual([e["text"] for e in page["events"]], ["用户输入", "答复"])
        with path.open("a", encoding="utf8") as log:
            log.write(line("event_msg", type="user_message", message="后续消息"))
        more = self.request(url + f"&after={page['next']}&version={page['version']}")[1]
        self.assertEqual([e["text"] for e in more["events"]], ["后续消息"])
        self.assertEqual(
            self.request(
                "/api/send", {"id": main["id"], "job": j["id"], "text": "继续"}
            )[0],
            400,
        )
        self.launch.assert_not_called()
        path.write_text(line("session_meta", id="other"), encoding="utf8")
        self.assertFalse(any(x.get("is_main") for x in web.build_instances()))

    def test_reject_cross_site_and_oversize(self):
        for headers, code in [
            ({"Origin": "https://example.org"}, 403),
            ({"Host": "example.org"}, 403),
            ({"X-Team-Console": ""}, 403),
            ({"Content-Type": "text/plain"}, 415),
            ({"Content-Length": "999999"}, 413),
        ]:
            with self.subTest(headers=headers):
                self.assertEqual(
                    self.request(payload={"task": "123"}, **headers)[0], code
                )
        self.launch.assert_not_called()

    def test_bad_request(self):
        for payload in (
            [],
            {"task": 4},
            {"task": " "},
            {"task": "test", "mode": "bypassPermissions"},
            {"task": "test", "sandbox": "bad"},
        ):
            self.assertEqual(self.request(payload=payload)[0], 400)
        self.launch.assert_not_called()

    def test_summary_and_cursor(self):
        self.done()
        status, result = self.request("/api/instances")
        self.assertEqual(status, 200)
        item = result["instances"][0]
        self.assertFalse({"jobs", "task", "transcript"} & item.keys())
        for invalid in ("x", "-1", "1&before=2"):
            self.assertEqual(
                self.request("/api/events?id=cc:s1&after=" + invalid)[0], 400
            )

    def test_resume_returns_new_id(self):
        old = self.done()
        self.launch.side_effect = None
        body = {"id": "cc:s1", "job": old["id"], "text": "--继续"}
        status, reply = self.request("/api/send", body)
        self.assertEqual(status, 202)
        self.assertNotEqual(old["id"], reply["job"])
        self.assertEqual(ctl.load_job(reply["job"])["sender"], "user")
        self.assertEqual(self.request("/api/send", body)[0], 409)
        self.launch.assert_called_once()

    def test_organize_no_dispatch_and_stale_job(self):
        j = self.done()
        body = {
            "job": j["id"],
            "group": "界面",
            "name": "登录 · 审查",
            "shelf": "pinned",
        }
        path = "/api/organize"
        self.assertEqual(self.request(path, body, Origin="https://example.org")[0], 403)
        for invalid in [
            {"group": "x" * 33},
            {"shelf": "unknown"},
            {"name": "x\ny"},
            {"name": None},
        ]:
            self.assertEqual(self.request(path, {**body, **invalid})[0], 400)
        self.assertEqual(self.request(path, body)[0], 200)
        item = self.request("/api/instances")[1]["instances"][0]
        self.assertEqual(
            (item["group"], item["title"], item["shelf"]),
            ("界面", "登录 · 审查", "pinned"),
        )
        ctl.enqueue(parent=j["id"], task="新消息")
        self.assertEqual(self.request(path, body)[0], 409)
        self.launch.assert_not_called()

    def test_delegate(self):
        self.launch.side_effect = None
        status, r = self.request(
            payload={
                "task": "--help\n中文",
                "group": "验收",
                "worker": "codex",
                "sandbox": "read-only",
                "feedback": False,
            }
        )
        self.assertEqual(status, 202)
        j = ctl.load_job(r["job"])
        self.assertFalse(j["feedback_protocol"])
        self.assertEqual(j["group"], "验收")
        self.assertEqual(j["sandbox"], "read-only")
        self.assertEqual(j["task"], "--help\n中文")
        self.launch.assert_called_once()


if __name__ == "__main__":
    unittest.main()
