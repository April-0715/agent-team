# 旧版验证与配置记录

以下是 2026-12-25 至 26 日的旧版记录。当前行为和权限请以 README 及实际运行配置为准。

## 已经实测过的（2026-12-25）

| 能力 | 结果 |
|---|---|
| `teamctl.py delegate --worker cc` 新建 Claude Code 实例并拿回结果 | ✅ 返回 `2+2 等于 4`，同一会话，费用 $0.085 |
| 两个后台 Claude Code 实例并行分工 | ✅ alpha → `ahpla`，beta → `一周有7天。` |
| `teamctl.py resume` 续聊同一会话 | ✅ 在原 session 上继续，返回 `4 + 1 等于 5。` |
| 主会话里 `claude --bg --name phase1-worker …` 起后台实例 | ✅ 出现在 `claude agents --json` 与主会话的 `ListAgents` 里（测完已 stop） |
| 同机 Claude Code 实例互发消息（原生命名管道） | ✅ 本机已能同时看到两个交互会话 + 一个 bg 会话 |
| DSH 原生 Agent Teams（备选主控，已装） | ✅ `~/.dsh/profiles/team`、`team-headless`；headless 实跑两 teammate 协作成功（alpha/task-1=4，beta/task-2=9） |
| 实时看板 `console.py` | ✅ `/api/instances` 列出 9 个实例；live-demo 实例实时从 running→done，事件里有 `tool_call Read` + `tool_result` + 回答 |
| FEEDBACK 协议 | ✅ fb-test4 输出 `FEEDBACK: 无（任务简单明确，无需探索或计划）。`，`teamctl.py feedback --all` 可读 |
| 修复 | `claude.CMD` 批处理会把含换行的参数（system prompt）解析坏 → `find_claude()` 改为优先真实 `claude.exe` |
| **Codex 实例（2026-12-26 00:38 额度恢复后实测）** | ✅ `delegate --worker codex` 返回 `2+2 等于 4。` + `FEEDBACK: 无`；`resume --sender user` 续聊成功（同一 会话）；控制台能解析 Codex rollout（消息/`custom_tool_call exec`/tool_result/反馈），当前可见 3 个 codex 实例 |
| Codex 工具执行（2026-12-26 用户拍板「给权限」后实测） | ✅ `--sandbox default`（新默认）不再传 `-s`，继承用户 `~/.codex/config.toml`（`danger-full-access`）：Codex 用 shell 读到 README 第一行，并在 cwd 创建了 `codex-probe.txt`（内容 ok）；控制台事件里可见 `tool_call exec` + `tool_result`。`--sandbox read-only/workspace-write` 仍可收紧 |
| 修复 | `codex exec resume` 不接受 `--color never`（0.167 实测），resume 分支已去掉 |

## 还没实测的

- **DSH 的 `subagent-claude-code` / `subagent-codex` 提供方**：包已随 DSH 装在
  `G:\DeepSeekHarness`，但还没在 profile 里启用实跑。

## Codex 权限说明

`teamctl.py delegate/resume --worker codex` 的 `--sandbox` 默认是 `default`：不传 `-s`，
**继承 `~/.codex/config.toml`**（当前为 `approval_policy = "never"`、
`default_permissions = ":danger-full-access"`），所以 Codex 可以执行 shell、读写文件。
需要收紧时显式传 `--sandbox read-only` 或 `--sandbox workspace-write`
（注意：本机实测这两个受限档会把 shell 工具 `blocked by policy`）。Claude Code worker 仍默认只读
`--mode plan`，写入要显式 `--mode acceptEdits`。

## 路径与约定

- Claude Code：`G:\DevTools\ClaudeCode\claude.CMD`（2.1.278）。注意 VSCode 扩展里跑的是
  2.1.356 的原生二进制，两者共用 `~/.claude/settings.json`（DeepSeek 的 Anthropic 兼容接口）。
- Codex：`%LOCALAPPDATA%\OpenAI\Codex\bin\<version>\codex.exe`（0.167.0-alpha.3.2）。
  DSH 里还自带了 `@openai/codex@0.153.4`。
- 本机**没有 tmux**：依赖 tmux/iTerm2 的编排项目（claude-squad、maniple-mcp、railyard 等）不适用。
- 不要把 `~/.claude/settings.json`、`~/.codex/auth.json`、`~/.dsh/.credentials.yaml` 复制进本目录。

## 备选：DSH Agent Teams

`G:\DeepSeekHarness` 0.1.7-rc.2 自带的实验性 Agent Teams 已经调通：

```bash
node G:/DeepSeekHarness/apps/cli/lib/bin.js --profile team-headless "任务描述"
# Web UI：node G:/DeepSeekHarness/apps/cli/lib/bin.js --profile team --no-open
```

`team` / `team-headless` profile 是用 `--from-default-profile` 新建的独立 profile，
用户的 `web` profile 没动。`team-headless` 显式固定为 `workspace-write + ask`（受限预设）。


## 参考来源（2026-12-25 查阅）

- Anthropic Engineering, *How we built our multi-agent research system*（orchestrator-worker、
  子任务四要素、投入缩放规则、80% 方差来自 token、~15× token、轻量引用、并行工具调用）:
  https://www.anthropic.com/engineering/multi-agent-research-system
- Claude Cookbook, *Orchestrator pattern: big models for planning, small models for execution*:
  https://platform.claude.com/cookbook/managed-agents-cma-plan-big-execute-small
- Cemri et al., *Why Do Multi-Agent LLM Systems Fail?*（MAST 14 种失败模式，NeurIPS 2025 Spotlight）:
  https://arxiv.org/abs/2503.13657
- Claude Code Docs, *Create custom subagents*（何时委派、description 写法、上下文不继承）:
  https://code.claude.com/docs/en/sub-agents
- Subagent 实践汇总（10+ 文件或 3+ 独立块才拆、「说不出怎么验就别委派」）:
  https://stevekinney.com/courses/agentic-engineering-playbook/subagents


