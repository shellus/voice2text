# voice2text

火山引擎语音识别 CLI 工具，支持智能缓存和并发处理。

## 安装

```bash
pip install shellus-voice2text
```

## 使用

```bash
# 单文件处理
voice2text audio.mp3

# 批量处理（自动生成 .srt 文件）
voice2text *.mp3

# 输出纯文本
voice2text audio.mp3 --txt

# 输出 LRC 歌词
voice2text audio.mp3 --lrc

# 输出原始 JSON
voice2text audio.mp3 --json

# 控制并发数
voice2text *.mp3 --max-workers 5
```

## 特性

- **智能缓存**：相同文件自动跳过，避免重复识别
- **并发处理**：支持多文件并发，默认3个
- **自动输出**：完成后自动生成对应格式文件
- **断点续传**：失败任务可重新运行，已完成的直接跳过

## 配置

创建 `.env` 文件：

```bash
# 火山引擎配置（必填）
VOLC_APP_KEY=your_app_key
VOLC_ACCESS_KEY=your_access_key
VOLC_RESOURCE_ID=volc.seedasr.auc

# 对象存储配置（本地文件必填）
S3_ENDPOINT=https://tos-cn-guangzhou.volces.com
S3_BUCKET=your_bucket
S3_ACCESS_KEY=your_s3_key
S3_SECRET_KEY=your_s3_secret

# 并发控制（可选）
MAX_CONCURRENT_TASKS=3
```

环境变量 `VOLC_ASR_ENV_FILE` 可指定配置文件路径。

## API 文档

- [大模型录音文件识别 API](https://www.volcengine.com/docs/6561/1354868)
- [火山引擎控制台](https://console.volcengine.com/speech/service/8)
