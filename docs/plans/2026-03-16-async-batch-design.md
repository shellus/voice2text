# 异步批量 ASR 设计

## 目标

将现有同步阻塞的单文件 ASR 改为异步批量模式：提交后立即返回，用户按需查询结果。

## 架构

拆分为模块 + 两个入口：

```
volc_asr/
├── __init__.py
├── core.py          # 核心逻辑：submit_task, query_result, 格式化输出
├── cli.py           # 单文件同步入口（保持原 volc_asr.py 行为）
└── batch.py         # 批量异步入口
```

原 `volc_asr.py` 保留为薄包装，调用 `volc_asr.cli.main()`。

## 批量工作流

### Step 1 — submit

```bash
python3 -m volc_asr.batch submit 待处理/*.mp3 [--txt|--json]
```

- 遍历文件，逐个 `prepare_audio_url` + `submit_task`
- 生成 `tasks-{YYYYMMDD-HHmmss}.json`

### Step 2 — query

```bash
python3 -m volc_asr.batch query tasks-20260316-143000.json
```

- 对所有 `pending` 任务调 API 查询一次
- `completed` → 自动写入同目录同名输出文件，result 存入 JSON
- `failed` → 记录错误信息
- `pending` → 保持不变
- 打印统计：`完成 6/10 | 处理中 3/10 | 失败 1/10`
- 更新 JSON 文件后退出

### Step 3 — 用户重复 query 直到全部完成

## 任务 JSON 结构

```json
{
  "created": "2026-03-16T14:30:00",
  "format": "srt",
  "tasks": [
    {
      "file": "待处理/会议01.mp3",
      "audio_url": "https://...",
      "request_id": "uuid-xxx",
      "status": "pending",
      "result": null,
      "error": null
    }
  ]
}
```

status 取值：`pending` | `completed` | `failed`

## 输出格式

submit 时通过 `--srt`（默认）/`--txt`/`--json` 指定，记录在 JSON 的 `format` 字段。query 时按此格式写入输出文件。

## 输出文件命名

与源文件同目录、同名，后缀替换为 `.srt`/`.txt`/`.json`。
