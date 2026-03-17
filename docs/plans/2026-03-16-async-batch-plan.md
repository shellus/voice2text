# 异步批量 ASR 实现计划

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 将单文件同步 ASR 拆分为模块化架构，新增批量异步提交/查询入口。

**Architecture:** 核心逻辑抽到 `volc_asr/core.py`，单文件同步入口 `volc_asr/cli.py`，批量异步入口 `volc_asr/batch.py`。原 `volc_asr.py` 保留为薄包装。

**Tech Stack:** Python 3, requests, python-dotenv

---

### Task 1: 创建 volc_asr 包，抽取 core.py

**Files:**
- Create: `volc_asr/__init__.py`
- Create: `volc_asr/core.py`

**Step 1: 创建 `volc_asr/__init__.py`**

```python
# volc_asr/__init__.py（空文件）
```

**Step 2: 创建 `volc_asr/core.py`**

从 `volc_asr.py` 中提取以下纯函数（不含 argparse、main、sys.exit 逻辑）：

```python
# volc_asr/core.py
"""火山引擎 ASR API 核心逻辑"""

import json
import os
import shutil
import uuid
from pathlib import Path

import requests
from dotenv import load_dotenv

SUBMIT_URL = "https://openspeech.bytedance.com/api/v3/auc/bigmodel/submit"
QUERY_URL = "https://openspeech.bytedance.com/api/v3/auc/bigmodel/query"


def load_config():
    """加载 .env 并返回 (app_key, access_key, resource_id)，缺失时抛 ValueError"""
    load_dotenv()
    app_key = os.getenv("VOLC_APP_KEY")
    access_key = os.getenv("VOLC_ACCESS_KEY")
    resource_id = os.getenv("VOLC_RESOURCE_ID", "volc.seedasr.auc")
    if not app_key or not access_key:
        raise ValueError("请在 .env 中设置 VOLC_APP_KEY 和 VOLC_ACCESS_KEY")
    return app_key, access_key, resource_id


def make_headers(app_key, access_key, resource_id, request_id):
    return {
        "Content-Type": "application/json",
        "X-Api-App-Key": app_key,
        "X-Api-Access-Key": access_key,
        "X-Api-Resource-Id": resource_id,
        "X-Api-Request-Id": request_id,
    }


def guess_format(url):
    lower = url.lower()
    for fmt in ("mp3", "wav", "ogg", "m4a"):
        if f".{fmt}" in lower:
            return fmt
    return "mp3"


def prepare_audio_url(audio_input):
    """处理音频输入，返回公网 URL。本地文件不存在或缺少配置时抛异常。"""
    if audio_input.startswith(("http://", "https://")):
        return audio_input

    path = Path(audio_input)
    if not path.exists():
        raise FileNotFoundError(f"文件不存在: {audio_input}")

    serve_path = os.getenv("FILE_SERVE_PATH")
    serve_url = os.getenv("FILE_SERVE_URL")
    if not serve_path or not serve_url:
        raise ValueError("本地文件需配置 FILE_SERVE_PATH 和 FILE_SERVE_URL")

    filename = f"{uuid.uuid4().hex}{path.suffix}"
    dest = Path(serve_path) / filename
    shutil.copy2(path, dest)
    return f"{serve_url.rstrip('/')}/{filename}"


def submit_task(audio_url, app_key, access_key, resource_id):
    """提交识别任务，返回 request_id。失败时抛 RuntimeError。"""
    request_id = str(uuid.uuid4())
    headers = make_headers(app_key, access_key, resource_id, request_id)
    headers["X-Api-Sequence"] = "-1"

    payload = {
        "user": {"uid": "volc_asr_cli"},
        "audio": {"format": guess_format(audio_url), "url": audio_url},
        "request": {
            "model_name": "bigmodel",
            "enable_itn": True,
            "enable_punc": True,
            "show_utterances": True,
        },
    }

    resp = requests.post(SUBMIT_URL, json=payload, headers=headers)
    status_code = resp.headers.get("X-Api-Status-Code", "")
    message = resp.headers.get("X-Api-Message", "")

    if status_code != "20000000":
        raise RuntimeError(f"提交失败: [{status_code}] {message}")

    return request_id


def query_result(request_id, app_key, access_key, resource_id):
    """查询识别结果，返回 (status_code, body)"""
    headers = make_headers(app_key, access_key, resource_id, request_id)
    resp = requests.post(QUERY_URL, json={}, headers=headers)
    status_code = resp.headers.get("X-Api-Status-Code", "")
    body = resp.json() if resp.text.strip() else {}
    return status_code, body


def format_time(seconds):
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def to_srt(utterances):
    lines = []
    for i, seg in enumerate(utterances, 1):
        start = seg["start_time"] / 1000
        end = seg["end_time"] / 1000
        lines.append(str(i))
        lines.append(f"{format_time(start)} --> {format_time(end)}")
        lines.append(seg["text"])
        lines.append("")
    return "\n".join(lines)


def format_result(body, fmt="srt"):
    """按指定格式返回结果字符串。fmt: srt / txt / json"""
    if fmt == "json":
        return json.dumps(body, ensure_ascii=False, indent=2)
    result = body.get("result", {})
    if fmt == "txt":
        return result.get("text", "")
    # srt
    utterances = result.get("utterances", [])
    if utterances:
        return to_srt(utterances)
    return result.get("text", "")
```

**注意：** `guess_format` 新增 `m4a` 支持，因为项目中存在 .m4a 文件。

**Step 3: 运行验证**

Run: `python3 -c "from volc_asr.core import load_config, submit_task, query_result, format_result; print('import ok')"`
Expected: `import ok`

**Step 4: Commit**

```bash
git add volc_asr/__init__.py volc_asr/core.py
git commit -m "refactor: 抽取 volc_asr/core.py 核心逻辑为独立模块"
```

---

### Task 2: 创建 cli.py 并让 volc_asr.py 成为薄包装

**Files:**
- Create: `volc_asr/cli.py`
- Modify: `volc_asr.py`

**Step 1: 创建 `volc_asr/cli.py`**

保持与原 `volc_asr.py` 完全相同的行为，但调用 `core` 中的函数：

```python
# volc_asr/cli.py
"""单文件同步 ASR 入口"""

import sys
import time
import argparse

from volc_asr.core import (
    load_config, prepare_audio_url, submit_task,
    query_result, format_result,
)


def main():
    parser = argparse.ArgumentParser(description="火山引擎豆包录音文件识别 2.0")
    parser.add_argument("audio", help="音频文件路径或公网URL")
    parser.add_argument("--srt", action="store_true", help="输出SRT字幕 (默认)")
    parser.add_argument("--txt", action="store_true", help="输出纯文本")
    parser.add_argument("--json", action="store_true", help="输出原始JSON")
    parser.add_argument("--poll", type=int, default=3, help="轮询间隔秒数 (默认3)")
    args = parser.parse_args()

    try:
        app_key, access_key, resource_id = load_config()
    except ValueError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(1)

    try:
        audio_url = prepare_audio_url(args.audio)
    except (FileNotFoundError, ValueError) as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(1)

    fmt = "json" if args.json else "txt" if args.txt else "srt"

    try:
        request_id = submit_task(audio_url, app_key, access_key, resource_id)
    except RuntimeError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"提交成功, request_id: {request_id}", file=sys.stderr)

    while True:
        time.sleep(args.poll)
        code, body = query_result(request_id, app_key, access_key, resource_id)
        if code == "20000000":
            break
        elif code in ("20000001", "20000002"):
            print(f"等待中... [{code}]", file=sys.stderr)
        else:
            print(f"识别失败: [{code}] {body}", file=sys.stderr)
            sys.exit(1)

    print(format_result(body, fmt))


if __name__ == "__main__":
    main()
```

**Step 2: 将 `volc_asr.py` 改为薄包装**

```python
#!/usr/bin/env python3
"""向后兼容入口，实际逻辑见 volc_asr/cli.py"""
from volc_asr.cli import main

if __name__ == "__main__":
    main()
```

**Step 3: 运行验证**

Run: `python3 volc_asr.py --help`
Expected: 显示与之前相同的帮助信息

**Step 4: Commit**

```bash
git add volc_asr/cli.py volc_asr.py
git commit -m "refactor: volc_asr.py 改为薄包装，同步入口移至 volc_asr/cli.py"
```

---

### Task 3: 创建 batch.py — submit 子命令

**Files:**
- Create: `volc_asr/batch.py`
- Create: `volc_asr/__main__.py`

**Step 1: 创建 `volc_asr/batch.py`**

```python
# volc_asr/batch.py
"""批量异步 ASR 入口"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from volc_asr.core import (
    load_config, prepare_audio_url, submit_task,
    query_result, format_result,
)


def cmd_submit(args):
    """提交批量任务"""
    try:
        app_key, access_key, resource_id = load_config()
    except ValueError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(1)

    fmt = "json" if args.json else "txt" if args.txt else "srt"
    tasks = []

    for filepath in args.files:
        path = Path(filepath)
        print(f"提交: {path.name} ...", file=sys.stderr, end=" ")
        try:
            audio_url = prepare_audio_url(str(path))
            request_id = submit_task(audio_url, app_key, access_key, resource_id)
            tasks.append({
                "file": str(path),
                "audio_url": audio_url,
                "request_id": request_id,
                "status": "pending",
                "result": None,
                "error": None,
            })
            print(f"ok ({request_id[:8]}...)", file=sys.stderr)
        except Exception as e:
            tasks.append({
                "file": str(path),
                "audio_url": None,
                "request_id": None,
                "status": "failed",
                "result": None,
                "error": str(e),
            })
            print(f"失败: {e}", file=sys.stderr)

    task_file = f"tasks-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    data = {
        "created": datetime.now().isoformat(timespec="seconds"),
        "format": fmt,
        "tasks": tasks,
    }
    Path(task_file).write_text(json.dumps(data, ensure_ascii=False, indent=2))

    total = len(tasks)
    ok = sum(1 for t in tasks if t["status"] == "pending")
    fail = total - ok
    print(f"\n任务文件: {task_file}", file=sys.stderr)
    print(f"已提交 {ok}/{total}" + (f" | 提交失败 {fail}" if fail else ""), file=sys.stderr)


def cmd_query(args):
    """查询批量任务状态"""
    task_path = Path(args.task_file)
    if not task_path.exists():
        print(f"错误: 任务文件不存在 {args.task_file}", file=sys.stderr)
        sys.exit(1)

    data = json.loads(task_path.read_text())
    fmt = data["format"]

    try:
        app_key, access_key, resource_id = load_config()
    except ValueError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(1)

    pending = [t for t in data["tasks"] if t["status"] == "pending"]
    if not pending:
        print("没有待查询的任务", file=sys.stderr)
        _print_stats(data["tasks"])
        return

    print(f"查询 {len(pending)} 个任务...", file=sys.stderr)

    for task in pending:
        request_id = task["request_id"]
        code, body = query_result(request_id, app_key, access_key, resource_id)

        if code == "20000000":
            task["status"] = "completed"
            task["result"] = body
            # 写入输出文件
            src = Path(task["file"])
            ext = {"srt": ".srt", "txt": ".txt", "json": ".json"}[fmt]
            out_path = src.with_suffix(ext)
            out_path.write_text(format_result(body, fmt), encoding="utf-8")
            print(f"  完成: {src.name} → {out_path.name}", file=sys.stderr)
        elif code not in ("20000001", "20000002"):
            task["status"] = "failed"
            task["error"] = f"[{code}] {body}"
            print(f"  失败: {Path(task['file']).name} [{code}]", file=sys.stderr)
        # pending 状态不变，不输出

    # 更新任务文件
    task_path.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    _print_stats(data["tasks"])


def _print_stats(tasks):
    """打印任务统计"""
    total = len(tasks)
    completed = sum(1 for t in tasks if t["status"] == "completed")
    pending = sum(1 for t in tasks if t["status"] == "pending")
    failed = sum(1 for t in tasks if t["status"] == "failed")
    parts = []
    if completed:
        parts.append(f"完成 {completed}")
    if pending:
        parts.append(f"处理中 {pending}")
    if failed:
        parts.append(f"失败 {failed}")
    print(f"\n{' | '.join(parts)} / 共 {total}", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(
        prog="python3 -m volc_asr.batch",
        description="火山引擎 ASR 批量异步处理",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # submit
    p_submit = sub.add_parser("submit", help="提交批量任务")
    p_submit.add_argument("files", nargs="+", help="音频文件路径列表")
    p_submit.add_argument("--srt", action="store_true", help="输出SRT字幕 (默认)")
    p_submit.add_argument("--txt", action="store_true", help="输出纯文本")
    p_submit.add_argument("--json", action="store_true", help="输出原始JSON")

    # query
    p_query = sub.add_parser("query", help="查询任务状态")
    p_query.add_argument("task_file", help="任务 JSON 文件路径")

    args = parser.parse_args()
    if args.command == "submit":
        cmd_submit(args)
    elif args.command == "query":
        cmd_query(args)


if __name__ == "__main__":
    main()
```

**Step 2: 创建 `volc_asr/__main__.py`**

使 `python3 -m volc_asr.batch` 能工作：

```python
# volc_asr/__main__.py
from volc_asr.batch import main

main()
```

**注意：** `__main__.py` 放在 `volc_asr/` 下，用 `python3 -m volc_asr` 即可运行批量模式。但设计中约定的用法是 `python3 -m volc_asr.batch`，所以 `__main__.py` 作为快捷方式，两种方式都能用。

**Step 3: 运行验证**

Run: `python3 -m volc_asr.batch submit --help`
Expected: 显示 submit 子命令帮助

Run: `python3 -m volc_asr.batch query --help`
Expected: 显示 query 子命令帮助

**Step 4: Commit**

```bash
git add volc_asr/batch.py volc_asr/__main__.py
git commit -m "feat: 新增批量异步 ASR 入口 volc_asr/batch.py (submit/query)"
```

---

### Task 4: 更新 README.md 批量用法

**Files:**
- Modify: `README.md`

**Step 1: 更新 README**

在"使用"部分，将之前的 for 循环示例替换为批量模式用法：

```markdown
# 批量提交
python3 -m volc_asr.batch submit 待处理/*.mp3

# 查询结果（完成的自动生成 .srt 文件）
python3 -m volc_asr.batch query tasks-20260316-143000.json

# 输出纯文本格式
python3 -m volc_asr.batch submit 待处理/*.mp3 --txt
```

**Step 2: Commit**

```bash
git add README.md
git commit -m "docs: 更新 README 批量用法为异步 submit/query 模式"
```

---

### Task 5: 端到端验证

**Step 1: 用 test-data 目录的文件做一次完整流程测试**

Run: `python3 -m volc_asr.batch submit test-data/*.m4a`
Expected: 生成 `tasks-*.json` 文件，显示提交统计

**Step 2: 等待几秒后查询**

Run: `python3 -m volc_asr.batch query tasks-*.json`
Expected: 显示任务状态统计，完成的自动写入 .srt 文件

**Step 3: 验证原单文件入口未被破坏**

Run: `python3 volc_asr.py --help`
Expected: 与之前相同的帮助输出

---

计划完成，已保存到 `docs/plans/2026-03-16-async-batch-plan.md`。

**两种执行方式：**

1. **Subagent-Driven（当前会话）** — 每个 Task 派一个 subagent，完成后 review，快速迭代
2. **Parallel Session（新会话）** — 开新会话用 executing-plans 批量执行

选哪种？
