"""批量异步 ASR 入口"""

import argparse
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from volc_asr.core import (
    load_config, prepare_audio_url, submit_task,
    query_result, format_result,
)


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
        time.sleep(0.5)  # 避免并发超限

        if code == "20000000":
            task["status"] = "completed"
            task["result"] = body
            # 写入输出文件
            src = Path(task["file"])
            ext = {"srt": ".srt", "txt": ".txt", "json": ".json", "lrc": ".lrc"}[fmt]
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


def cmd_retry(args):
    """重置失败任务为 pending 状态"""
    task_path = Path(args.task_file)
    if not task_path.exists():
        print(f"错误: 任务文件不存在 {args.task_file}", file=sys.stderr)
        sys.exit(1)

    data = json.loads(task_path.read_text())
    failed = [t for t in data["tasks"] if t["status"] == "failed"]

    if not failed:
        print("没有失败的任务", file=sys.stderr)
        return

    for task in failed:
        task["status"] = "pending"
        task["error"] = None
        print(f"重置: {Path(task['file']).name}", file=sys.stderr)

    task_path.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    print(f"\n已重置 {len(failed)} 个任务为 pending", file=sys.stderr)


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
    p_submit.add_argument("--lrc", action="store_true", help="输出LRC歌词")

    # query
    p_query = sub.add_parser("query", help="查询任务状态")
    p_query.add_argument("task_file", help="任务 JSON 文件路径")

    # retry
    p_retry = sub.add_parser("retry", help="重置失败任务")
    p_retry.add_argument("task_file", help="任务 JSON 文件路径")

    args = parser.parse_args()
    if args.command == "submit":
        cmd_submit(args)
    elif args.command == "query":
        cmd_query(args)
    elif args.command == "retry":
        cmd_retry(args)


if __name__ == "__main__":
    main()

