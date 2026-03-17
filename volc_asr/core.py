"""火山引擎 ASR API 核心逻辑"""

import json
import os
import uuid
from pathlib import Path

import boto3
import requests

from volc_asr.cache import CACHE_DIR

SUBMIT_URL = "https://openspeech.bytedance.com/api/v3/auc/bigmodel/submit"
QUERY_URL = "https://openspeech.bytedance.com/api/v3/auc/bigmodel/query"
CONFIG_FILE = CACHE_DIR / "config.json"


def load_config():
    """加载配置：读取 ~/.voice2text/config.json，环境变量覆盖"""
    config = {}
    if CONFIG_FILE.exists():
        config = json.loads(CONFIG_FILE.read_text())

    # 环境变量覆盖（config key → 环境变量名）
    env_map = {
        "app_key": "VOLC_APP_KEY",
        "access_key": "VOLC_ACCESS_KEY",
        "resource_id": "VOLC_RESOURCE_ID",
        "s3_endpoint": "S3_ENDPOINT",
        "s3_bucket": "S3_BUCKET",
        "s3_access_key": "S3_ACCESS_KEY",
        "s3_secret_key": "S3_SECRET_KEY",
        "max_concurrent_tasks": "MAX_CONCURRENT_TASKS",
    }
    for key, env_key in env_map.items():
        env_val = os.getenv(env_key)
        if env_val:
            config[key] = env_val

    # 默认值
    config.setdefault("resource_id", "volc.seedasr.auc")
    config.setdefault("max_concurrent_tasks", "3")

    if not config.get("app_key") or not config.get("access_key"):
        raise ValueError("请运行 voice2text init 初始化配置，或设置 VOLC_APP_KEY 和 VOLC_ACCESS_KEY 环境变量")

    return config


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


def prepare_audio_url(audio_input, config):
    """处理音频输入，返回公网 URL。本地文件不存在或缺少配置时抛异常。"""
    if audio_input.startswith(("http://", "https://")):
        return audio_input

    path = Path(audio_input)
    if not path.exists():
        raise FileNotFoundError(f"文件不存在: {audio_input}")

    endpoint = config.get("s3_endpoint")
    bucket = config.get("s3_bucket")
    access_key = config.get("s3_access_key")
    secret_key = config.get("s3_secret_key")
    if not all([endpoint, bucket, access_key, secret_key]):
        raise ValueError("本地文件需配置 s3_endpoint, s3_bucket, s3_access_key, s3_secret_key")

    s3 = boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name="cn-guangzhou",
        config=boto3.session.Config(s3={'addressing_style': 'virtual'}),
    )
    key = f"{uuid.uuid4().hex}{path.suffix}"
    s3.upload_file(str(path), bucket, key)
    return s3.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": key}, ExpiresIn=86400)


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


def to_lrc(utterances):
    lines = []
    for seg in utterances:
        start = seg["start_time"] / 1000
        m = int(start // 60)
        s = start % 60
        lines.append(f"[{m:02d}:{s:05.2f}]{seg['text']}")
    return "\n".join(lines)


def format_result(body, fmt="srt"):
    """按指定格式返回结果字符串。fmt: srt / txt / json / lrc"""
    if fmt == "json":
        return json.dumps(body, ensure_ascii=False, indent=2)
    result = body.get("result", {})
    if fmt == "txt":
        return result.get("text", "")
    utterances = result.get("utterances", [])
    if fmt == "lrc":
        return to_lrc(utterances) if utterances else result.get("text", "")
    # srt
    if utterances:
        return to_srt(utterances)
    return result.get("text", "")
