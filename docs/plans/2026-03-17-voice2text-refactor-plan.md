# voice2text 重构实现计划

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 将 volc-asr 重构为统一的 voice2text CLI 工具并发布到 PyPI

**Architecture:** 统一批量模式 + 智能缓存系统

**Tech Stack:** Python 3, concurrent.futures, hashlib, json

---

## Task 1: 创建缓存管理模块

**Files:**
- Create: `volc_asr/cache.py`

**Step 1: 实现文件hash计算**

创建 `volc_asr/cache.py`:

```python
import hashlib
import json
from pathlib import Path
from datetime import datetime

CACHE_DIR = Path.home() / ".voice2text"
TASKS_FILE = CACHE_DIR / "tasks.json"
RESULTS_DIR = CACHE_DIR / "results"

def compute_file_hash(filepath):
    """计算文件唯一标识: sha256(绝对路径 + 文件内容hash)"""
    path = Path(filepath).resolve()

    # 计算文件内容hash
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    content_hash = h.hexdigest()

    # 组合路径和内容hash
    combined = f"{path}:{content_hash}"
    return hashlib.sha256(combined.encode()).hexdigest()
```

**Step 2: 实现任务存储**

在 `cache.py` 添加:

```python
def _ensure_cache_dir():
    """确保缓存目录存在"""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    RESULTS_DIR.mkdir(exist_ok=True)
    if not TASKS_FILE.exists():
        TASKS_FILE.write_text(json.dumps({"tasks": {}}, ensure_ascii=False))

def _load_tasks():
    """加载任务列表"""
    _ensure_cache_dir()
    return json.loads(TASKS_FILE.read_text())

def _save_tasks(data):
    """保存任务列表"""
    TASKS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2))

def get_task(file_hash):
    """获取任务，不存在返回 None"""
    data = _load_tasks()
    return data["tasks"].get(file_hash)

def save_task(file_hash, task_data):
    """立即保存任务状态"""
    data = _load_tasks()
    if file_hash not in data["tasks"]:
        task_data["created"] = datetime.now().isoformat(timespec="seconds")
    task_data["updated"] = datetime.now().isoformat(timespec="seconds")
    data["tasks"][file_hash] = task_data
    _save_tasks(data)
```

**Step 3: 实现结果缓存**

在 `cache.py` 添加:

```python
def get_result(request_id):
    """从缓存读取API结果，不存在返回 None"""
    result_file = RESULTS_DIR / f"{request_id}.json"
    if result_file.exists():
        return json.loads(result_file.read_text())
    return None

def save_result(request_id, result):
    """保存API结果到缓存"""
    _ensure_cache_dir()
    result_file = RESULTS_DIR / f"{request_id}.json"
    result_file.write_text(json.dumps(result, ensure_ascii=False, indent=2))
```

**Step 4: Commit**

```bash
git add volc_asr/cache.py
git commit -m "feat: 新增缓存管理模块支持任务去重"
```

---

## Task 2: 更新 core.py 支持自定义 .env 路径

**Files:**
- Modify: `volc_asr/core.py`

**Step 1: 修改 load_config 函数**

替换 `load_config()` 函数:

```python
def load_config():
    """加载配置，支持 VOLC_ASR_ENV_FILE 环境变量"""
    env_file = os.getenv("VOLC_ASR_ENV_FILE")
    if env_file:
        load_dotenv(env_file)
    else:
        load_dotenv()

    app_key = os.getenv("VOLC_APP_KEY")
    access_key = os.getenv("VOLC_ACCESS_KEY")
    resource_id = os.getenv("VOLC_RESOURCE_ID", "volc.seedasr.auc")
    if not app_key or not access_key:
        raise ValueError("请设置 VOLC_APP_KEY 和 VOLC_ACCESS_KEY")
    return app_key, access_key, resource_id
```

**Step 2: Commit**

```bash
git add volc_asr/core.py
git commit -m "feat: 支持 VOLC_ASR_ENV_FILE 环境变量指定配置文件"
```

---

## Task 3: 重写 cli.py 统一入口

**Files:**
- Modify: `volc_asr/cli.py`

**Step 1: 实现核心处理逻辑**

完全重写 `cli.py`，实现缓存检查、并发处理、输出文件生成。

**Step 2: 实现 main() 入口**

添加参数解析和批量处理入口。

**Step 3: Commit**

```bash
git add volc_asr/cli.py
git commit -m "feat: 重写 cli.py 支持缓存和统一批量处理"
```

---

## Task 4: 创建 PyPI 发布配置

**Files:**
- Create: `pyproject.toml`
- Create: `setup.py`

**Step 1: 创建 pyproject.toml**

```toml
[build-system]
requires = ["setuptools>=45", "wheel"]
build-backend = "setuptools.build_meta"

[project]
name = "shellus-voice2text"
version = "1.0.0"
description = "火山引擎语音识别 CLI 工具"
readme = "README.md"
requires-python = ">=3.7"
dependencies = [
    "requests",
    "python-dotenv",
    "boto3",
]

[project.scripts]
voice2text = "volc_asr.cli:main"
```

**Step 2: 创建 setup.py**

```python
from setuptools import setup, find_packages

setup(
    name="shellus-voice2text",
    packages=find_packages(),
)
```

**Step 3: Commit**

```bash
git add pyproject.toml setup.py
git commit -m "feat: 添加 PyPI 发布配置"
```

---

## Task 5: 更新 __main__.py 和清理旧文件

**Files:**
- Modify: `volc_asr/__main__.py`
- Delete: `volc_asr/batch.py`
- Delete: `volc_asr.py`

**Step 1: 更新 __main__.py**

```python
from volc_asr.cli import main

if __name__ == "__main__":
    main()
```

**Step 2: 删除旧文件**

```bash
git rm volc_asr/batch.py volc_asr.py
```

**Step 3: Commit**

```bash
git add volc_asr/__main__.py
git commit -m "refactor: 统一入口并删除旧文件"
```

---

## Task 6: 更新 README 和发布

**Files:**
- Modify: `README.md`
- Modify: `.env.example`

**Step 1: 更新 README**

更新安装方式、使用示例、配置说明。

**Step 2: 更新 .env.example**

添加 VOLC_ASR_ENV_FILE 说明。

**Step 3: Commit**

```bash
git add README.md .env.example
git commit -m "docs: 更新文档为 voice2text 用法"
```

**Step 4: 发布到 PyPI**

```bash
python3 -m build
python3 -m twine upload dist/*
```

---

计划完成。
