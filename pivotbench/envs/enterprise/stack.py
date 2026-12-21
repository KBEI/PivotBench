"""Manage the Compose project lifecycle and concurrent startup slots.

管理 Compose 项目的生命周期和并行启动槽位。
"""

from __future__ import annotations

import contextlib
import hashlib
import math
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any, Iterator

from pivotbench.common.config import config_bool
from pivotbench.core.exceptions import ConfigError, EnvError


COMPOSE_FILENAME = "docker-compose.generated.yml"


def compose_project_name(project_dir: str | Path) -> str:
    """Derive a stable Compose project name from the resolved directory. This avoids collisions
    between output folders with the same name and preserves the namespace across restarts and
    cleanup.

    根据项目目录生成稳定的 Compose 项目名，防止同名输出目录在同一个引擎上发生冲突。重启和清理时沿用同一名称。
    """
    resolved = Path(project_dir).expanduser().resolve()
    hint = re.sub(r"[^a-z0-9_-]+", "_", f"{resolved.parent.name}_{resolved.name}".lower()).strip("_-")
    hint = (hint or "project")[:32]
    digest = hashlib.sha256(str(resolved).encode("utf-8")).hexdigest()[:12]
    return f"pb_{hint}_{digest}"


def compose_subprocess_env(
    project_dir: str | Path,
    base: dict[str, str] | None = None,
) -> dict[str, str]:
    """Build a subprocess environment selecting this project's isolated namespace.

    构造 Compose 子进程环境，使其使用当前项目的独立命名空间。
    """
    env = dict(os.environ if base is None else base)
    env["COMPOSE_PROJECT_NAME"] = compose_project_name(project_dir)
    return env


def iter_compose_project_dirs(
    *,
    scenario_id: str,
    output_root: str | Path = "runs/scenarios",
    run_ids: list[str] | None = None,
) -> list[Path]:
    """List synthesized compose project directories for a scenario.

    枚举场景下已合成的 Compose 工程目录。
    """
    output_path = Path(output_root).expanduser().resolve()
    scenario_root = (output_path / scenario_id).resolve()
    if output_path not in scenario_root.parents:
        raise ConfigError(
            "scenario output directory escapes output_root",
            context={"output_root": str(output_path), "scenario_id": scenario_id},
        )
    if not scenario_root.is_dir():
        return []
    if run_ids is not None:
        project_dirs: list[Path] = []
        for run_id in run_ids:
            project_dir = (scenario_root / run_id).resolve()
            if scenario_root not in project_dir.parents:
                raise ConfigError(
                    "run output directory escapes the scenario output directory",
                    context={"scenario_id": scenario_id, "run_id": run_id},
                )
            if (project_dir / COMPOSE_FILENAME).is_file():
                project_dirs.append(project_dir)
        return project_dirs
    return sorted(path.parent for path in scenario_root.glob(f"*/{COMPOSE_FILENAME}"))


def teardown_compose_project(
    docker: "DockerStack",
    project_dir: Path,
    *,
    compose_filename: str = COMPOSE_FILENAME,
) -> bool:
    """Run compose down -v for one project directory.

    对单个 Compose 工程执行 down -v。
    """
    compose_file = project_dir / compose_filename
    if not compose_file.is_file():
        return False
    docker.stop(compose_file=compose_file, project_dir=project_dir)
    return True


def teardown_scenario_stacks(
    *,
    scenario_id: str,
    output_root: str | Path = "runs/scenarios",
    run_ids: list[str] | None = None,
    config: dict[str, Any] | None = None,
    verbose: bool = False,
) -> list[Path]:
    """Tear down scenario compose stacks and named volumes.

    清理场景 Compose 栈与命名卷。
    """
    docker = DockerStack(config or {}, verbose=verbose)
    torn_down: list[Path] = []
    for project_dir in iter_compose_project_dirs(
        scenario_id=scenario_id,
        output_root=output_root,
        run_ids=run_ids,
    ):
        if teardown_compose_project(docker, project_dir):
            torn_down.append(project_dir)
            if verbose:
                print(f"[DockerStack] tore down {project_dir}", flush=True)
    return torn_down


def _read_lock_pids(lock_file) -> list[int]:
    """Read holder PIDs; legacy integer counters are treated as stale.

    读取锁文件中的 PID 列表；旧版纯数字计数视为陈旧并忽略。
    """
    lock_file.seek(0)
    content = lock_file.read()
    if not content.strip():
        return []
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    if not lines:
        return []
    pids: list[int] = []
    saw_pid_prefix = False
    for line in lines:
        if line.startswith("pid:"):
            saw_pid_prefix = True
            token = line[4:].strip()
            if token.isdigit():
                pids.append(int(token))
            continue
        if line.isdigit():
            pids.append(int(line))
    # A legacy counter recorded only the number of occupied slots. Crashes could leave them
    # occupied indefinitely.
    # 旧版计数器仅记录已占用的槽位。进程异常退出后，这些槽位可能无法释放。
    if not saw_pid_prefix and len(lines) == 1 and lines[0].isdigit() and int(lines[0]) < 1024:
        return []
    return pids


def _prune_dead_pids(pids: list[int]) -> list[int]:
    """Drop exited processes so slots self-heal.

    剔除已退出进程，实现占槽自愈。
    """
    alive: list[int] = []
    for pid in pids:
        try:
            os.kill(pid, 0)
        except OSError:
            continue
        alive.append(pid)
    return alive


def _write_lock_pids(lock_file, pids: list[int]) -> None:
    """Persist current slot holder PIDs to the lock file.

    把当前占槽 PID 写回锁文件。
    """
    lock_file.seek(0)
    lock_file.truncate()
    if pids:
        lock_file.write("\n".join(f"pid:{pid}" for pid in pids) + "\n")
    lock_file.flush()


@contextlib.contextmanager
def _windows_startup_slot(
    path: Path, concurrency: int, poll_interval: float, *, worker_index: int | None, verbose: bool,
) -> Iterator[None]:
    """Hold one byte-range lock per slot. Closing the handle releases it on process exit.

    每个并发槽位持有一段独立的字节锁。进程退出时，句柄关闭并释放锁。
    """
    import errno
    import msvcrt

    # Use byte-range locks on Windows instead of probing processes listed in legacy counter files.
    # Windows 使用字节范围锁，避免通过进程探测判断旧计数文件的持有者。
    with path.open("a+b", buffering=0) as handle:
        while True:
            for slot in range(concurrency):
                handle.seek(slot)
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError as error:
                    if error.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                        raise
                    continue
                try:
                    if verbose:
                        print(f"[DockerStartup] worker {worker_index} acquired slot {slot + 1}/{concurrency}", flush=True)
                    yield
                finally:
                    handle.seek(slot)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                    if verbose:
                        print(f"[DockerStartup] worker {worker_index} released slot {slot + 1}/{concurrency}", flush=True)
                return
            time.sleep(poll_interval)


@contextlib.contextmanager
def docker_startup_slot(
    *,
    lock_path: str | Path,
    concurrency: int,
    worker_index: int | None = None,
    verbose: bool = False,
    poll_interval: float = 0.5,
) -> Iterator[None]:
    """Acquire a Docker startup slot; no limit when concurrency<=0.

    获取 Docker 启动槽位。concurrency 小于或等于零时不限制并发。
    """
    if concurrency <= 0:
        yield
        return

    path = Path(lock_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        with _windows_startup_slot(path, concurrency, poll_interval, worker_index=worker_index, verbose=verbose):
            yield
        return

    import fcntl

    holder_pid = os.getpid()
    while True:
        with open(path, "a+", encoding="utf-8") as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            active_pids = _prune_dead_pids(_read_lock_pids(lock_file))
            if len(active_pids) < concurrency:
                active_pids.append(holder_pid)
                _write_lock_pids(lock_file, active_pids)
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
                if verbose:
                    label = f"worker {worker_index}" if worker_index is not None else "worker"
                    print(
                        f"[DockerStartup] {label} acquired startup slot ({len(active_pids)}/{concurrency})",
                        flush=True,
                    )
                break
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
        time.sleep(poll_interval)

    try:
        yield
    finally:
        with open(path, "a+", encoding="utf-8") as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            active_pids = _prune_dead_pids(_read_lock_pids(lock_file))
            active_pids = [pid for pid in active_pids if pid != holder_pid]
            _write_lock_pids(lock_file, active_pids)
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
            if verbose:
                label = f"worker {worker_index}" if worker_index is not None else "worker"
                print(
                    f"[DockerStartup] {label} released startup slot ({len(active_pids)}/{concurrency})",
                    flush=True,
                )


def resolve_docker_startup_concurrency(config: dict[str, Any]) -> int:
    """Resolve Docker startup concurrency with legacy sequential flag.

    解析 Docker 启动并发度，兼容旧 sequential 开关。
    """
    if "docker_startup_concurrency" in config:
        return int(config["docker_startup_concurrency"])
    if config_bool(config, "sequential_docker_startup", False):
        return 1
    return 0


class DockerStack:
    """Manage Docker Compose lifecycle for one enterprise network scenario.

    管理单个企业网络场景的 Docker Compose 生命周期。
    """

    def __init__(self, config: dict[str, Any], *, verbose: bool = False) -> None:
        """Store runtime configuration.

        保存运行配置。
        """
        self.config = config
        self.verbose = verbose
        self.offline = config_bool(config.get("isolation") or {}, "offline", False, prefix="isolation")
        self._compose_command: list[str] | None = config.get("compose_command")

    def compose_command(self) -> list[str]:
        """Return the available compose command.

        返回可用的 Compose 命令。
        """
        return self._resolve_compose_command()

    def run(self, project_dir: Path, args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
        """Execute a docker compose command.

        执行 docker Compose 命令。
        """
        try:
            return subprocess.run(
                [*self._resolve_compose_command(), *args],
                cwd=project_dir,
                env=compose_subprocess_env(project_dir),
                check=check,
                capture_output=True,
                text=True,
            )
        except FileNotFoundError as exc:
            raise EnvError("docker compose command is not available", context={"command": self._resolve_compose_command()}) from exc
        except subprocess.CalledProcessError as exc:
            message = "docker compose command failed"
            if self.offline and "up" in args and "no such image" in (exc.stderr or "").lower():
                message = "offline startup requires every service and client image to be cached locally"
            raise EnvError(
                message,
                context={"command": [*self._resolve_compose_command(), *args], "stderr": exc.stderr},
            ) from exc

    @contextlib.contextmanager
    def startup_slot(self) -> Iterator[None]:
        """Hold a cross-worker startup slot until context exit (including readiness).

        申请工作进程共享的启动槽位，直到就绪检查结束并退出上下文后才释放。
        """
        worker_index = int(self.config.get("worker_index", 0))
        stagger = float(self.config.get("startup_stagger_sec", 0.0))
        if stagger > 0 and worker_index > 0:
            delay = worker_index * stagger
            if self.verbose:
                print(f"[DockerStack] worker {worker_index} staggering startup by {delay:.0f}s", flush=True)
            time.sleep(delay)

        concurrency = resolve_docker_startup_concurrency(self.config)
        lock_path = Path(str(self.config.get("docker_startup_lock", "runs/.docker_startup.lock")))
        with docker_startup_slot(
            lock_path=lock_path,
            concurrency=concurrency,
            worker_index=worker_index,
            verbose=self.verbose,
        ):
            yield

    def compose_up(self, *, compose_file: Path, project_dir: Path, restart_each_episode: bool) -> None:
        """Run docker compose up without managing the concurrency slot.

        执行 docker Compose up，不管理并发槽。
        """
        if restart_each_episode:
            if self.offline:
                # A failed teardown must never silently reuse episode state.
                # 清理失败后不能继续复用上一回合的状态。
                self.stop(compose_file=compose_file, project_dir=project_dir)
            else:
                self.run(project_dir, ["-f", str(compose_file), "down", "-v", "--remove-orphans"], check=False)
        if self.verbose:
            print(f"[DockerStack] compose up: {compose_file}", flush=True)
        if "image_ids" in (self.config.get("frozen_resources") or {}):
            import yaml
            from pivotbench.resources.integrity import verify_frozen_images
            services = yaml.safe_load(compose_file.read_text(encoding="utf-8"))["services"]
            verify_frozen_images(self.config["frozen_resources"], services)
        args = ["-f", str(compose_file), "up", "-d"]
        if self.offline:
            # Honor Dockerfile HEALTHCHECK and Compose healthcheck before step one. Only the
            # resource defines its own readiness condition.
            # 在第一步前等待资源声明的健康检查通过。就绪条件由资源本身定义。
            timeout = max(1, math.ceil(float(self.config.get("startup_timeout", 30))))
            args.extend(["--no-build", "--pull", "never", "--wait", "--wait-timeout", str(timeout)])
        self.run(project_dir, args)

    def start(self, *, compose_file: Path, project_dir: Path, restart_each_episode: bool) -> None:
        """Start stack under slot (compose up only, no readiness).

        按并发槽位启动 Docker 栈（仅 Compose up，不含就绪检查）。
        """
        with self.startup_slot():
            self.compose_up(
                compose_file=compose_file,
                project_dir=project_dir,
                restart_each_episode=restart_each_episode,
            )

    def stop(self, *, compose_file: Path, project_dir: Path) -> None:
        """Tear down the stack and surface failures as EnvError.

        停止并清理 Compose 栈，失败时转为可报告的 EnvError。
        """
        result = self.run(
            project_dir,
            ["-f", str(compose_file), "down", "-v", "--remove-orphans"],
            check=False,
        )
        if result.returncode != 0:
            raise EnvError(
                "docker compose cleanup failed",
                context={
                    "compose_file": str(compose_file),
                    "project_dir": str(project_dir),
                    "returncode": result.returncode,
                    "stderr": (result.stderr or "").strip(),
                    "stdout": (result.stdout or "").strip(),
                },
            )

    def _resolve_compose_command(self) -> list[str]:
        """Detect docker compose or docker-compose.

        探测可用的 Compose 命令（docker Compose 或 docker-compose）。
        """
        if self._compose_command:
            return self._compose_command
        import shutil

        if shutil.which("docker") is not None:
            probe = subprocess.run(["docker", "compose", "version"], capture_output=True, text=True)
            if probe.returncode == 0:
                self._compose_command = ["docker", "compose"]
                return self._compose_command
        if shutil.which("docker-compose") is not None:
            self._compose_command = ["docker-compose"]
            return self._compose_command
        raise EnvError(
            "no docker compose command available; install Docker Compose v2 plugin or docker-compose v1",
            context={"hint": "在 WSL2 中可能需要在 Docker Desktop 设置里启用 WSL integration"},
        )
