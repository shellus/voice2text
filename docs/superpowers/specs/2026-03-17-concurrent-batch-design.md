# 并发批量处理设计文档

## 需求

将当前的纯异步批量处理改为并发控制模式:
1. `.env` 增加并发参数 `MAX_CONCURRENT_TASKS`
2. submit 命令改为:先提交 N 个任务,每当一个完成就立即提交下一个
3. 并发数控制的是云端执行中的任务数量,不是 HTTP 请求并发数

## 用户选择

- 默认并发数: 3
- 完成后提交间隔: 立即提交(无延迟)
- 处理模式: submit 时按并发数提交,完成一个提交一个

## 技术方案

### 架构设计

使用 `concurrent.futures.ThreadPoolExecutor` 实现线程池并发控制:
- 线程池大小 = `MAX_CONCURRENT_TASKS`
- 每个线程执行完整的"提交→轮询→完成"流程
- 主线程收集结果并保存任务文件

### 核心流程

```
1. 读取 MAX_CONCURRENT_TASKS 参数(默认 3)
2. 创建线程池(max_workers=MAX_CONCURRENT_TASKS)
3. 提交所有文件到线程池
4. 每个线程:
   a. 上传文件获取 URL
   b. 提交 ASR 任务
   c. 轮询直到完成或失败
   d. 返回结果
5. 收集所有结果,保存任务文件
```

### 代码改动

**文件 1: `.env.example`**
- 新增 `MAX_CONCURRENT_TASKS=3`

**文件 2: `volc_asr/batch.py`**
- 导入 `concurrent.futures`, `threading`
- 修改 `cmd_submit()`:
  - 读取 `MAX_CONCURRENT_TASKS` 环境变量
  - 创建 `ThreadPoolExecutor`
  - 定义 `process_file()` 函数处理单个文件
  - 使用 `executor.map()` 或 `executor.submit()` 并发处理
  - 收集结果并保存

### 关键实现细节

1. **线程安全的进度输出**: 使用 `threading.Lock` 保护 stderr 输出
2. **异常处理**: 每个线程独立捕获异常,不影响其他线程
3. **轮询间隔**: 保持 3 秒轮询间隔(与单文件模式一致)
4. **任务状态**: 完成的标记为 `completed`,失败的标记为 `failed`

## 实现计划

### Task 1: 更新 .env.example
- 新增 `MAX_CONCURRENT_TASKS=3` 配置项

### Task 2: 重构 batch.py 的 cmd_submit
- 提取 `process_single_file()` 函数
- 实现线程池并发控制
- 添加线程安全的进度输出

### Task 3: 测试验证
- 使用多个测试文件验证并发处理
- 确认并发数限制生效
- 验证错误处理正确

## 非功能需求

- **向后兼容**: 不影响 query 和 retry 子命令
- **代码简洁**: 最小化改动,保持代码可读性
- **错误处理**: 单个文件失败不影响其他文件处理
