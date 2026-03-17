"""voice2text 统一批量处理入口"""

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from volc_asr.cache import compute_file_hash, get_task, save_task, get_result, save_result, CACHE_DIR
from volc_asr.core import load_config, CONFIG_FILE, prepare_audio_url, submit_task, query_result, format_result


def process_file(filepath, config, fmt, force=False):
    """处理单个文件：检查缓存 → 提交 → 轮询 → 保存结果 → 立即写入文件"""
    path = Path(filepath)
    file_hash = compute_file_hash(filepath)
    app_key = config["app_key"]
    access_key = config["access_key"]
    resource_id = config["resource_id"]

    # 检查缓存
    if not force:
        task = get_task(file_hash)
        if task and task.get("status") == "completed":
            request_id = task["request_id"]
            result = get_result(request_id)
            if result:
                print(f"[缓存] {path.name}", file=sys.stderr)
                # 立即写入文件
                ext = {"srt": ".srt", "txt": ".txt", "json": ".json", "lrc": ".lrc"}[fmt]
                out_path = path.with_suffix(ext)
                out_path.write_text(format_result(result, fmt), encoding="utf-8")
                return {"file": str(path), "status": "completed", "result": result, "from_cache": True}

        # 检查 pending 任务，继续轮询
        if task and task.get("status") == "pending" and task.get("request_id"):
            request_id = task["request_id"]
            print(f"[继续] {path.name} ({request_id[:8]}...)", file=sys.stderr)
        else:
            request_id = None
    else:
        request_id = None

    if not request_id:
        # 准备音频URL
        try:
            audio_url = prepare_audio_url(str(path), config)
        except Exception as e:
            print(f"[失败] {path.name}: {e}", file=sys.stderr)
            return {"file": str(path), "status": "failed", "error": str(e)}

        # 提交任务
        try:
            request_id = submit_task(audio_url, app_key, access_key, resource_id)
        except Exception as e:
            print(f"[失败] {path.name}: {e}", file=sys.stderr)
            return {"file": str(path), "status": "failed", "error": str(e)}

        # 保存任务状态
        save_task(file_hash, {
            "file": str(path),
            "request_id": request_id,
            "status": "pending",
        })

        label = "[重新提交]" if force else "[提交]"
        print(f"{label} {path.name} ({request_id[:8]}...)", file=sys.stderr)

    # 轮询结果
    while True:
        time.sleep(3)
        code, body = query_result(request_id, app_key, access_key, resource_id)

        if code == "20000000":
            save_result(request_id, body)
            save_task(file_hash, {
                "file": str(path),
                "request_id": request_id,
                "status": "completed",
            })
            print(f"[完成] {path.name}", file=sys.stderr)
            # 立即写入文件
            ext = {"srt": ".srt", "txt": ".txt", "json": ".json", "lrc": ".lrc"}[fmt]
            out_path = path.with_suffix(ext)
            out_path.write_text(format_result(body, fmt), encoding="utf-8")
            return {"file": str(path), "status": "completed", "result": body, "from_cache": False}
        elif code in ("20000001", "20000002"):
            continue
        else:
            error = f"[{code}] {body}"
            save_task(file_hash, {
                "file": str(path),
                "request_id": request_id,
                "status": "failed",
                "error": error,
            })
            print(f"[失败] {path.name}: {error}", file=sys.stderr)
            return {"file": str(path), "status": "failed", "error": error}


def init_config():
    """交互式初始化配置"""
    print("voice2text 配置初始化\n")

    fields = [
        ("app_key", "VOLC App Key", None),
        ("access_key", "VOLC Access Key", None),
        ("resource_id", "Resource ID", "volc.seedasr.auc"),
        ("s3_endpoint", "S3 Endpoint", "https://tos-cn-guangzhou.volces.com"),
        ("s3_bucket", "S3 Bucket", None),
        ("s3_access_key", "S3 Access Key", None),
        ("s3_secret_key", "S3 Secret Key", None),
        ("max_concurrent_tasks", "最大并发数", "3"),
    ]

    # 读取已有配置
    existing = {}
    if CONFIG_FILE.exists():
        existing = json.loads(CONFIG_FILE.read_text())

    config = {}
    for key, label, default in fields:
        current = existing.get(key, default)
        prompt = f"  {label}"
        if current:
            prompt += f" [{current}]"
        prompt += ": "
        val = input(prompt).strip()
        config[key] = val if val else (current or "")

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(config, ensure_ascii=False, indent=2))
    print(f"\n配置已保存到 {CONFIG_FILE}")


def main():
    # init 子命令单独处理
    if len(sys.argv) >= 2 and sys.argv[1] == "init":
        init_config()
        return

    parser = argparse.ArgumentParser(description="voice2text - 火山引擎语音识别工具",
                                     epilog="子命令: voice2text init  交互式初始化配置")
    parser.add_argument("files", nargs="+", help="音频文件路径")
    parser.add_argument("--srt", action="store_true", help="输出SRT字幕 (默认)")
    parser.add_argument("--txt", action="store_true", help="输出纯文本")
    parser.add_argument("--json", action="store_true", help="输出原始JSON")
    parser.add_argument("--lrc", action="store_true", help="输出LRC歌词")
    parser.add_argument("--force", action="store_true", help="忽略缓存，强制重新识别")
    parser.add_argument("--max-workers", type=int, default=None, help="最大并发数 (默认3)")
    args = parser.parse_args()

    try:
        config = load_config()
    except ValueError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(1)

    max_workers = args.max_workers or int(config.get("max_concurrent_tasks", "3"))
    fmt = "json" if args.json else "txt" if args.txt else "lrc" if args.lrc else "srt"

    # 并发处理
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(process_file, f, config, fmt, args.force): f
            for f in args.files
        }

        results = []
        for future in as_completed(futures):
            results.append(future.result())

    # 统计
    total = len(results)
    completed = sum(1 for r in results if r["status"] == "completed")
    failed = total - completed
    print(f"\n完成 {completed}/{total}" + (f" | 失败 {failed}" if failed else ""), file=sys.stderr)


if __name__ == "__main__":
    main()
