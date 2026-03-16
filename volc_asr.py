#!/usr/bin/env python3
"""
豆包录音文件识别模型 2.0 (volc.seedasr.auc)
火山引擎官方 ASR API 调用脚本。

用法:
    python volc_asr.py <音频文件或URL> [--srt] [--txt] [--json]

环境变量 (.env):
    VOLC_APP_KEY        火山引擎控制台 APP ID
    VOLC_ACCESS_KEY     火山引擎控制台 Access Token
    FILE_SERVE_PATH     本地文件服务目录 (nginx webroot)
    FILE_SERVE_URL      对应的公网访问前缀
"""

import argparse
import json
import os
import shutil
import sys
import time
import uuid
from pathlib import Path

import requests
from dotenv import load_dotenv

SUBMIT_URL = "https://openspeech.bytedance.com/api/v3/auc/bigmodel/submit"
QUERY_URL = "https://openspeech.bytedance.com/api/v3/auc/bigmodel/query"


def make_headers(app_key, access_key, resource_id, request_id):
    return {
        "Content-Type": "application/json",
        "X-Api-App-Key": app_key,
        "X-Api-Access-Key": access_key,
        "X-Api-Resource-Id": resource_id,
        "X-Api-Request-Id": request_id,
    }

def guess_format(url):
    """从URL猜测音频格式"""
    lower = url.lower()
    for fmt in ("mp3", "wav", "ogg"):
        if f".{fmt}" in lower:
            return fmt
    return "mp3"


def prepare_audio_url(audio_input):
    """处理音频输入，返回公网URL"""
    if audio_input.startswith(("http://", "https://")):
        return audio_input

    # 本地文件
    path = Path(audio_input)
    if not path.exists():
        print(f"错误: 文件不存在 {audio_input}", file=sys.stderr)
        sys.exit(1)

    serve_path = os.getenv("FILE_SERVE_PATH")
    serve_url = os.getenv("FILE_SERVE_URL")
    if not serve_path or not serve_url:
        print("错误: 本地文件需配置 FILE_SERVE_PATH 和 FILE_SERVE_URL", file=sys.stderr)
        sys.exit(1)

    filename = f"{uuid.uuid4().hex}{path.suffix}"
    dest = Path(serve_path) / filename
    shutil.copy2(path, dest)
    print(f"已复制到: {dest}", file=sys.stderr)
    return f"{serve_url.rstrip('/')}/{filename}"


def submit_task(audio_url, app_key, access_key, resource_id):
    """提交识别任务，返回 request_id"""
    request_id = str(uuid.uuid4())
    headers = make_headers(app_key, access_key, resource_id, request_id)
    headers["X-Api-Sequence"] = "-1"

    payload = {
        "user": {"uid": "volc_asr_cli"},
        "audio": {
            "format": guess_format(audio_url),
            "url": audio_url,
        },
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
        print(f"提交失败: [{status_code}] {message}", file=sys.stderr)
        sys.exit(1)

    print(f"提交成功, request_id: {request_id}", file=sys.stderr)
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


def main():
    load_dotenv()

    parser = argparse.ArgumentParser(description="火山引擎豆包录音文件识别 2.0")
    parser.add_argument("audio", help="音频文件路径或公网URL")
    parser.add_argument("--srt", action="store_true", help="输出SRT字幕 (默认)")
    parser.add_argument("--txt", action="store_true", help="输出纯文本")
    parser.add_argument("--json", action="store_true", help="输出原始JSON")
    parser.add_argument("--poll", type=int, default=3, help="轮询间隔秒数 (默认3)")
    args = parser.parse_args()

    app_key = os.getenv("VOLC_APP_KEY")
    access_key = os.getenv("VOLC_ACCESS_KEY")
    resource_id = os.getenv("VOLC_RESOURCE_ID", "volc.seedasr.auc")
    if not app_key or not access_key:
        print("错误: 请在 .env 中设置 VOLC_APP_KEY 和 VOLC_ACCESS_KEY", file=sys.stderr)
        sys.exit(1)

    audio_url = prepare_audio_url(args.audio)

    # 提交
    request_id = submit_task(audio_url, app_key, access_key, resource_id)

    # 轮询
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

    result = body.get("result", {})

    # 输出
    if args.json:
        print(json.dumps(body, ensure_ascii=False, indent=2))
    elif args.txt:
        print(result.get("text", ""))
    else:
        utterances = result.get("utterances", [])
        if utterances:
            print(to_srt(utterances))
        else:
            print(result.get("text", ""))


if __name__ == "__main__":
    main()
