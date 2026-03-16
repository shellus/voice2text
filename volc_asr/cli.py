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
    parser.add_argument("--lrc", action="store_true", help="输出LRC歌词")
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

    fmt = "json" if args.json else "txt" if args.txt else "lrc" if args.lrc else "srt"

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
