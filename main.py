#!/usr/bin/env python
"""agent-team 单文件入口：一个 exe 同时承载 teamctl CLI 与控制台。

  agent-team console --port 8777 --open   -> 控制台
  agent-team delegate ... / sessions ...  -> teamctl 子命令
  内部 _run（后台任务子进程）              -> teamctl
"""

from __future__ import annotations

import sys


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ("console", "ui"):
        import console

        sys.argv = [sys.argv[0], *sys.argv[2:]]
        console.main()
    else:
        import teamctl

        teamctl.main()


if __name__ == "__main__":
    main()
