# 并发批量处理实现计划

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 实现并发控制的批量 ASR 处理,支持通过环境变量配置并发数,submit 时按并发数提交任务并在完成时立即提交下一个。

**Architecture:** 使用 `concurrent.futures.ThreadPoolExecutor` 实现线程池并发,每个线程处理完整的"提交→轮询→完成"流程。

**Tech Stack:** Python 3, concurrent.futures, threading

---

## Task 1: 更新 .env.example 添加并发参数

**Files:**
- Modify: `.env.example`

**Step 1: 添加 MAX_CONCURRENT_TASKS 配置**

在 `.env.example` 末尾添加:

```bash
MAX_CONCURRENT_TASKS=3
```

**Step 2: Commit**

```bash
git add .env.example
git commit -m "feat: 新增 MAX_CONCURRENT_TASKS 并发控制参数"
```

---

## Task 2: 重构 batch.py 实现并发控制

**Files:**
- Modify: `volc_asr/batch.py`

**Step 1: 添加导入**

在文件顶部添加:

```python
import os
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
```

**Step 2: 提取单文件处理函数**

在 `cmd_submit` 之前添加新函数:

```python
def process_single_file(filepath, app_key, access_key, resource_id, lock):
    """处理单个文件:上传→提交→轮询→完成"""
    path = Path(filepath)
    task = {
        "file": str(path),
        "audio_url": None,
        "request_id": None,
        "status": "failed",
        "result": None,
        "error": None,
    }

    try:
        with lock:
            print(f"提交: {path.name} ...", file=sys.stderr, end=" ", flush=True)

        audio_url = prepare_audio_url(str(path))
        request_id = submit_task(audio_url, app_key, access_key, resource_id)

        task["audio_url"] = audio_url
        task["request_id"] = request_id
        task["status"] = "pending"

        with lock:
            print(f"ok ({request_id[:8]}...), 轮询中...", file=sys.stderr, flush=True)

        # 轮询直到完成
        while True:
            time.sleep(3)
            code, body = query_result(request_id, app_key, access_key, resource_id)

            if code == "20000000":
                task["status"] = "completed"
                task["result"] = body
                with lock:
                    print(f"  完成: {path.name}", file=sys.stderr, flush=True)
                break
            elif code not in ("20000001", "20000002"):
                task["status"] = "failed"
                task["error"] = f"[{code}] {body}"
                with lock:
                    print(f"  失败: {path.name} [{code}]", file=sys.stderr, flush=True)
                break

    except Exception as e:
        task["error"] = str(e)
        with lock:
            print(f"失败: {e}", file=sys.stderr, flush=True)

    return task
```

**Step 3: 重写 cmd_submit 使用线程池**

替换整个 `cmd_submit` 函数:

```python
def cmd_submit(args):
    """提交批量任务(并发控制)"""
    try:
        app_key, access_key, resource_id = load_config()
    except ValueError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(1)

    max_workers = int(os.getenv("MAX_CONCURRENT_TASKS", "3"))
    fmt = "json" if args.json else "txt" if args.txt else "lrc" if args.lrc else "srt"
    lock = threading.Lock()

    print(f"并发数: {max_workers}", file=sys.stderr)

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(process_single_file, f, app_key, access_key, resource_id, lock): f
            for f in args.files
        }
        tasks = [future.result() for future in as_completed(futures)]

    task_file = f"tasks-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    data = {
        "created": datetime.now().isoformat(timespec="seconds"),
        "format": fmt,
        "tasks": tasks,
    }
    Path(task_file).write_text(json.dumps(data, ensure_ascii=False, indent=2))

    total = len(tasks)
    ok = sum(1 for t in tasks if t["status"] == "completed")
    fail = sum(1 for t in tasks if t["status"] == "failed")
    print(f"\n任务文件: {task_file}", file=sys.stderr)
    print(f"完成 {ok}/{total}" + (f" | 失败 {fail}" if fail else ""), file=sys.stderr)
```

**Step 4: Commit**

```bash
git add volc_asr/batch.py
git commit -m "feat: submit 命令支持并发控制,完成一个提交一个"
```

---

## Task 3: 测试验证

**Step 1: 创建测试文件**

准备 5 个以上的测试音频文件用于验证并发。

**Step 2: 测试并发提交**

Run: `python3 -m volc_asr.batch submit test-data/*.m4a`

Expected:
- 显示"并发数: 3"
- 同时处理 3 个文件
- 完成一个后立即开始下一个
- 生成任务文件

**Step 3: 验证任务文件**

检查生成的 `tasks-*.json` 文件,确认所有任务状态正确。

---

计划完成。
