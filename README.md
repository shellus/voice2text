# volc-asr

火山引擎豆包语音识别 CLI 工具，调用官方录音文件识别大模型 API，支持本地文件和远程 URL。

## 使用

```bash
# 本地文件 → SRT 字幕（默认）
python3 volc_asr.py /path/to/audio.mp3

# 本地文件 → 纯文本
python3 volc_asr.py /path/to/audio.mp3 --txt

# 本地文件 → 原始 JSON
python3 volc_asr.py /path/to/audio.mp3 --json

# 远程 URL
python3 volc_asr.py https://example.com/audio.mp3

# 输出到文件
python3 volc_asr.py audio.mp3 > output.srt

# 批量提交
python3 -m volc_asr.batch submit 待处理/*.mp3

# 查询结果（完成的自动生成 .srt 文件）
python3 -m volc_asr.batch query tasks-20260316-143000.json

# 输出纯文本格式
python3 -m volc_asr.batch submit 待处理/*.mp3 --txt
```

参数：

| 参数 | 说明 |
|------|------|
| `audio` | 音频文件路径或公网 URL |
| `--srt` | 输出 SRT 字幕（默认） |
| `--txt` | 输出纯文本 |
| `--json` | 输出原始 JSON（含分词、时间戳） |
| `--poll N` | 轮询间隔秒数，默认 3 |

## 配置

复制 `.env.example` 为 `.env` 并填写：

```bash
cp .env.example .env
```

| 变量 | 必填 | 说明 |
|------|------|------|
| `VOLC_APP_KEY` | 是 | 火山引擎控制台 APP ID |
| `VOLC_ACCESS_KEY` | 是 | 火山引擎控制台 Access Token |
| `VOLC_RESOURCE_ID` | 否 | 模型 ID，默认 `volc.seedasr.auc`（模型 2.0） |
| `S3_ENDPOINT` | 否* | 对象存储 endpoint，本地文件时必填 |
| `S3_BUCKET` | 否* | 对象存储 bucket 名称，本地文件时必填 |
| `S3_ACCESS_KEY` | 否* | 对象存储 Access Key，本地文件时必填 |
| `S3_SECRET_KEY` | 否* | 对象存储 Secret Key，本地文件时必填 |

可用模型：

- `volc.bigasr.auc` — 豆包录音文件识别模型 1.0
- `volc.seedasr.auc` — 豆包录音文件识别模型 2.0（需单独开通）

## 本地文件处理

火山引擎 API 要求通过 URL 下载音频，不支持直接上传文件。本工具通过对象存储解决：

1. 将本地文件上传到火山引擎 TOS 对象存储（随机文件名）
2. 生成公网访问 URL
3. 提交该 URL 给火山引擎 API

## 依赖

```bash
pip install requests python-dotenv boto3
```

## API 文档

- [大模型录音文件识别标准版 API](https://www.volcengine.com/docs/6561/1354868)
- [火山引擎控制台](https://console.volcengine.com/speech/service/8)
