"""管理本地 Redis 子进程；Redis 本身仍由缓存模块负责连接。"""
import logging
import socket
import subprocess
import time
from pathlib import Path
from typing import Callable

from utils.config_handler import load_agent_config
from utils.path_tool import get_abs_path


logger = logging.getLogger(__name__)


class RedisProcessManager:
    """只管理由当前后端进程创建的本地 Redis。"""

    def __init__(
        self,
        server_path: Path | None = None,
        config_path: Path | None = None,
        process_factory: Callable = subprocess.Popen,
        readiness_waiter: Callable[[], bool] | None = None,
    ):
        conf = load_agent_config(config_path=get_abs_path("config/redis.yml"))
        self.host = str(conf.get("host", "localhost"))
        self.port = int(conf.get("port", 6379))
        redis_dir = Path("F:/redis")
        self.server_path = server_path or redis_dir / "redis-server.exe"
        self.config_path = config_path or redis_dir / "redis.windows.conf"
        self._process_factory = process_factory
        self._readiness_waiter = readiness_waiter or self._wait_for_ready
        self._owned_process = None

    def ensure_running(self) -> bool:
        """复用现有 Redis，或启动并等待由本后端拥有的 Redis。"""
        if self._is_reachable():
            logger.info("[redis-process] 复用已运行的 Redis")
            return False

        if not self.server_path.is_file() or not self.config_path.is_file():
            logger.warning(
                "[redis-process] 未找到 Redis 启动文件，保持无 Redis 降级模式: %s",
                self.server_path.parent,
            )
            return False

        try:
            self._owned_process = self._process_factory(
                [str(self.server_path), str(self.config_path)],
                cwd=str(self.server_path.parent),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError as exc:
            logger.warning("[redis-process] 启动 Redis 失败，保持降级模式: %s", exc)
            return False

        if self._readiness_waiter():
            logger.info("[redis-process] 已启动本地 Redis")
            return True

        logger.warning("[redis-process] Redis 未在规定时间内就绪，保持降级模式")
        self.stop_owned_process()
        return False

    def stop_owned_process(self) -> None:
        """仅停止当前管理器创建的 Redis 子进程。"""
        process = self._owned_process
        self._owned_process = None
        if process is None or process.poll() is not None:
            return

        try:
            process.terminate()
            process.wait(timeout=5)
            logger.info("[redis-process] 已停止本后端启动的 Redis")
        except (OSError, subprocess.TimeoutExpired) as exc:
            logger.warning("[redis-process] 停止本地 Redis 失败: %s", exc)

    def _is_reachable(self) -> bool:
        try:
            with socket.create_connection((self.host, self.port), timeout=0.2):
                return True
        except OSError:
            return False

    def _wait_for_ready(self) -> bool:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if self._is_reachable():
                return True
            if self._owned_process is not None and self._owned_process.poll() is not None:
                return False
            time.sleep(0.1)
        return False
