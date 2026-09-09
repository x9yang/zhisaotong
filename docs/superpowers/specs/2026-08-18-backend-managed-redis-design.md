# 后端托管 Redis 启动设计

## 目标

在 Windows 本地开发环境中，让 FastAPI 后端自动使用 `F:\redis` 中的 Redis，而不将 Redis 注册为 Windows 服务或设为开机自启。

## 生命周期

1. 后端启动时检测 `config/redis.yml` 配置的 host/port 是否可连接。
2. 若可连接，复用现有 Redis，不管理其生命周期。
3. 若不可连接，启动 `F:\redis\redis-server.exe F:\redis\redis.windows.conf`，并等待端口可连接。
4. Redis 无法启动时记录警告，后端继续启动；缓存、限流和锁保持既有降级行为。
5. 后端关闭时，只终止第 3 步由本进程创建的 Redis 子进程。

## 结构

新增 `utils/redis_process_manager.py`：

- `ensure_running()` 负责复用或启动，并返回结果。
- `stop_owned_process()` 只关闭本实例保存的子进程。
- 可注入 socket、进程启动器和等待函数，保持单元测试离线、无真实 Redis 依赖。

`api/main.py` 使用 FastAPI lifespan 在启动和关闭阶段调用该管理器；业务层仍通过既有 `cache.redis_client.get_redis()` 连接 Redis，不改变缓存接口。

## 错误与安全边界

- 不使用 `taskkill /F` 或按进程名清理，避免误杀用户手动运行的 Redis。
- 启动命令来自固定的 `F:\redis` 目录；找不到可执行文件或配置文件时仅告警并降级。
- 端口监听但 Redis 协议不可用时视作未就绪，启动失败不会阻塞 API 服务。

## 测试

- 已运行的 Redis 被复用，且关闭时不终止任何进程。
- Redis 未运行时会创建子进程，并在关闭时终止该子进程。
- 启动 Redis 失败时返回降级结果，不抛出阻断后端的异常。
