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
