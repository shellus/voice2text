# voice2text 重构设计文档

## 目标

将 volc-asr 重构为统一的 voice2text CLI 工具并发布到 PyPI。

## 核心设计

### 统一模式
- **只有批量模式**：单文件 = 只有一个文件的批量
- **智能缓存**：基于文件路径+hash去重，避免重复API请求
- **持久化任务**：所有任务状态存储在 `~/.voice2text/tasks.json`
- **结果缓存**：API结果存储在 `~/.voice2text/results/<request_id>.json`

### 命令行接口

```bash
# 处理文件（自动检测缓存，默认生成 .srt）
voice2text audio.mp3                    # 生成 audio.srt
voice2text *.mp3 --txt                  # 生成 .txt 文件
voice2text file1.mp3 file2.mp3 -j 5     # 并发处理

# 参数
-j, --jobs N          并发数（默认3，读取 MAX_CONCURRENT_TASKS）
--txt/--srt/--lrc     输出格式（默认 srt，生成对应扩展名文件）
--json                输出原始JSON到文件
--retry               重试失败任务
--force               强制重新提交（忽略缓存）
--poll N              轮询间隔秒数（默认3）
```

### 任务去重逻辑

**任务唯一标识：** `sha256(文件绝对路径 + 文件内容hash)`

**处理流程：**
1. 计算文件标识
2. 查询 `tasks.json` 是否存在
3. 如果存在且已完成 → 从 `results/<request_id>.json` 读取结果
4. 如果不存在或失败 → 提交API请求
5. 每个任务状态变化立即更新 `tasks.json`

### 文件结构

```
~/.voice2text/
├── tasks.json              # 所有任务状态
└── results/
    ├── <request_id>.json   # API原始结果
    └── ...
```

**tasks.json 格式：**
```json
{
  "tasks": {
    "<file_hash>": {
      "file": "/absolute/path/to/audio.mp3",
      "hash": "sha256...",
      "request_id": "uuid",
      "status": "completed|pending|failed",
      "created": "2026-03-17T13:34:41",
      "updated": "2026-03-17T13:35:12",
      "error": null
    }
  }
}
```

### 输出文件

生成的字幕文件放在原音频文件旁边：
- `audio.mp3` → `audio.srt` / `audio.txt` / `audio.lrc`

### 环境变量支持

**配置加载优先级：**
1. 环境变量 `VOLC_ASR_ENV_FILE` 指定的 .env 文件
2. 当前目录的 `.env`
3. 直接从环境变量读取

### PyPI 发布

- **包名：** `shellus-voice2text`
- **命令：** `voice2text`
- **依赖：** requests, python-dotenv, boto3

## 实现要点

### 代码结构

```
volc_asr/
├── __init__.py
├── core.py          # API调用、文件上传（保持不变）
├── cache.py         # 新增：任务缓存管理
├── cli.py           # 重写：统一入口
└── __main__.py      # 入口：from cli import main
```

### 关键函数

**cache.py:**
- `compute_file_hash(filepath)` → 计算文件hash
- `get_task(file_hash)` → 从tasks.json查询任务
- `save_task(file_hash, task_data)` → 立即保存任务状态
- `get_result(request_id)` → 从results/读取缓存结果
- `save_result(request_id, result)` → 保存API结果

**cli.py:**
- `main()` → 统一入口，解析参数
- `process_files(files, fmt, jobs)` → 批量处理（复用batch.py逻辑）

### 迁移步骤

1. 创建 cache.py 实现缓存逻辑
2. 重写 cli.py 统一入口
3. 更新 core.py 的 load_config() 支持 VOLC_ASR_ENV_FILE
4. 创建 setup.py / pyproject.toml
5. 删除 batch.py、旧的 volc_asr.py
6. 更新 README.md
7. 发布到 PyPI

## 兼容性

- 保持 core.py API 不变
- 删除旧入口文件（volc_asr.py、batch.py）
- 用户需要重新安装：`pip install shellus-voice2text`
