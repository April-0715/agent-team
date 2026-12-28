# Agent Team · 本机实例控制台· 多智能体协作

利用本机已有的 Claude Code CLI 和 Codex CLI 派发任务、查看工具记录、续聊与回收反馈。服务端使用 Python 3.11+ 标准库，前端直接加载本地静态文件。无需构建前端。

## 启动

### 环境准备

- Python 3.11 或以上。
- 至少安装并登录 Claude Code 或 Codex CLI；使用另一执行器时也需独立安装和登录。
- 无需安装 Python 第三方包、Node.js 或构建前端。

```powershell
git clone https://github.com/April-0715/agent-team.git
cd agent-team
```

在项目目录打开 PowerShell，运行以下命令。

```powershell
python teamctl.py doctor
python console.py --port 8777 --open
```

只监听 127.0.0.1。旧版控制台仍在运行时，先在原终端按 Ctrl+C 退出，然后启动新版并刷新页面。运行时需要保留同目录下的 console.html、console.css、console.js 和 vendor 文件夹。可用 `TEAMCTL_CLAUDE`、`TEAMCTL_CODEX` 指向本机可执行文件。Windows 请使用原生 exe。

- 按 `/` 搜索会话，按状态筛选进行中或异常任务。桌面右侧可查看权限、费用、反馈并复制会话 ID 和路径。费用仅合计执行器已上报的金额，未上报的订阅用量不折算为零美元。
- 点击「新建任务」选择执行器和权限。控制台默认创建独立工作目录。针对已有项目时在任务中说明绝对路径和允许改动的范围，或使用 CLI 指定工作目录。
- 在对话下方按 Enter 续聊，Shift+Enter 换行。草稿只保留在当前页面，按会话隔离。外部 Claude Code 会话只能查看。执行中可以写草稿，结束后再发送。
- 日志按需读取，每页最多 250 个事件，可以加载更早记录。工具输入和输出可展开，长内容有截断提示。会话文件暂不可用时使用任务记录，日志可用后自动切换。活动会话通常约每秒刷新一次，后台标签页会降低频率。

## 主实例与会话整理

在能运行本机命令的 Codex 或 Claude Code 对话中，可以直接让当前对话担任主实例。主实例使用 `teamctl.py` 派发和验收，控制台显示执行实例及其消息来源。控制台的「新建任务」选择的是执行器。直接在网页上发消息时显示为用户。

主实例在派发时给主任务起简称，为子实例拟定「对象 · 职责」名称。未填写子实例名称时程序自动提取任务目标，无需额外调用模型。左侧按主实例类型和完整会话 ID 展示可折叠的主从关系。同名的主对话各自独立，网页续聊和其他编排者接手续聊都保留首次归属。可以搜索主实例简称、子实例原名、别名和六位编号。

点击主实例名称可只读查看已连接的 Claude Code 会话，或在本机有匹配日志的 Codex 主会话。Codex 主会话按派发记录中的完整 ID 匹配，显示用户消息、进度和答复。箭头负责折叠。网页直接新建、缺少可靠主会话 ID 的任务单列为独立会话。旧版分类标签仅为兼容保留，不影响归属。

可在本机终端进入目标项目目录或本仓库目录，运行 `codex` 或 `claude` 开始交互式主会话。也可以直接在已有的本地会话中途说「接下来用 Agent Team 协作，你做主实例，按需拆分任务并验收」。主实例首次派发后，控制台才有依据显示主从关系。执行器能否派发取决于当前会话能否运行本机命令及其权限。控制台的「新建任务」用于直接派发执行任务。

- 点击标题右侧的图钉，把后续要复用的会话置顶。任务完成后仍会置顶。
- 点击铅笔修改名称和收纳位置。清空名称可以恢复原名。已归档的会话从左侧「归档」查看，可手动恢复，或直接续聊自动恢复。运行中的任务不能归档。
- 整理信息保存在首轮任务目录的 `session.json`，主实例和网页共用。整理不会修改原任务、权限或工作目录。复用依赖原执行器仍能读取对应会话，外部会话只供查看。

在项目目录运行以下命令可列出会话。续聊用返回的 `latest_job`，六位编号只用于查找。

```powershell
python teamctl.py sessions --json
python teamctl.py sessions --shelf pinned
python teamctl.py sessions --mine --json
python teamctl.py sessions --mine --worker codex
```

## 命令行

```powershell
python teamctl.py delegate --worker cc --task "只回答 2+2 的结果" --no-feedback
$job = python teamctl.py delegate --worker codex --sandbox read-only --cwd . --background --name review --task "只读检查 README.md 与代码的差异，列出证据。"
python teamctl.py wait $job
python teamctl.py feedback $job
python teamctl.py resume $job "只返回 JSON 数组" --no-feedback
python teamctl.py list --json
python teamctl.py result $job
python teamctl.py agents
```

每次续聊产生新任务 ID。使用 `resume ... --background` 获取新 ID，使用 `wait` 同时等待多个 ID。任务失败时 wait 和 result 会返回 2，wait 超时返回 3，仍在后台运行的任务不会被取消。新建默认开启反馈，续聊沿用上轮设置。

## 使用边界

- Claude Code 默认请求 plan，允许编辑用 `--mode acceptEdits`。Codex 默认 `--sandbox default`，继承本机设置，可能拥有完全访问权限。也可显式请求 read-only 或 workspace-write。界面展示的是请求模式，实际能力取决于本机 CLI、操作系统与策略。
- 使用可信本机目录。任务、回复、日志及工作产物分别存放于 jobs 和 work，可通过 `TEAMCTL_HOME` 更改数据根目录。日志可能含私密信息，避免把目录共享或提交。不要把凭据放进任务或项目。
- 控制台校验 Host、写请求来源、JSON 类型和长度，拒绝嵌入外部页面。仅供可信本机使用，没有多用户认证，不应代理到公网。消息使用本地 marked 和 DOMPurify 处理，禁用外部图片和活动内容。
- 更新前后端时一起替换。列表接口只返回摘要。事件接口支持 after 或 before 和版本游标。写请求需同源并带 `X-Team-Console: 1`，续聊同时提交当前会话 ID 和最新任务 ID。成功返回 202 与新任务 ID。
- 进程被强制终止或系统断电可能留下未完成的任务记录。确认实际进程状态后再处理，不要直接重复派发。

## 单文件打包

源码运行之外，也可以用 PyInstaller 打成单个 exe（`main.py` 是统一入口：`agent-team console` 进控制台，其余子命令走 teamctl）。打包后数据目录 `jobs/`、`work/` 默认在 exe 同级，静态资源打进 exe，`TEAMCTL_HOME` 仍可覆盖数据目录。

```powershell
pip install pyinstaller
pyinstaller --onefile --console --clean --noconfirm --name agent-team `
  --workpath build --specpath build --distpath build/dist `
  --add-data "console.html;." --add-data "console.css;." `
  --add-data "console.js;." --add-data "vendor;vendor" main.py
```

`--add-data` 的相对路径按 `.spec` 所在目录解析；不指定 `--specpath` 时相对仓库根目录即可。不要把产物提交进仓库，发布件单独放版本目录并记录 SHA256。

## 验证与协作

```powershell
python -B -m unittest -v
```

测试在临时目录执行，使用模拟执行器与本机 HTTP 服务，不需要模型额度。编排策略见 [GUIDE.md](GUIDE.md)，执行契约见 [WORKER_GUIDE.md](WORKER_GUIDE.md)。历史验证记录与旧版配置见 [HISTORY.md](HISTORY.md)，其中的版本、费用和权限只代表当时环境。

