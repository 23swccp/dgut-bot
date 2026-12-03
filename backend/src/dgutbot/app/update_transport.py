"""更新专用 HTTP：显式系统代理、断点续传、有限等待，下载后交给原生 SDK 校验。"""
from __future__ import annotations

import json
import threading
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

import requests


# 连接与单次读取的上限。上层给的是总预算，不再把它压成几秒的死值。
CONNECT_TIMEOUT_SECONDS = 10.0
READ_TIMEOUT_SECONDS = 30.0
# 一次下载最多尝试几轮；每轮失败后按已收字节续传。
DOWNLOAD_ATTEMPTS = 3
# 完全没有新数据的容忍时长，超过就主动断开本轮，交给外层续传。
STALL_TIMEOUT_SECONDS = 45.0
_STALL_POLL_SECONDS = 1.0


class UpdateTransport:
    def __init__(self, *, check_timeout: float = 40, download_timeout: float = 1800):
        self.check_timeout = check_timeout
        self.download_timeout = download_timeout

    @staticmethod
    def proxies(url: str) -> dict[str, str]:
        host = urlsplit(url).hostname
        if host in {"127.0.0.1", "localhost", "::1"} or (host and urllib.request.proxy_bypass(host)):
            return {}
        raw = urllib.request.getproxies()
        proxies = {}
        for scheme in ("http", "https"):
            value = raw.get(scheme) or raw.get("all") or raw.get("https") or raw.get("http")
            if value:
                proxies[scheme] = value if "://" in value else "http://" + value
        return proxies

    @staticmethod
    def _timeouts(timeout: float) -> tuple[float, float]:
        """返回 (连接, 读取) 超时。总预算更小时跟随总预算。"""
        return (min(CONNECT_TIMEOUT_SECONDS, timeout), min(READ_TIMEOUT_SECONDS, timeout))

    @staticmethod
    def _open(session: requests.Session, url: str, timeout: float,
              proxies: dict[str, str], extra_headers: dict[str, str] | None = None):
        headers = {"Accept-Encoding": "identity", "User-Agent": "DgutBot-Updater"}
        if extra_headers:
            headers.update(extra_headers)
        return session.get(url, stream=True, timeout=UpdateTransport._timeouts(timeout),
                           proxies=proxies, headers=headers)

    @staticmethod
    def _remaining(deadline: float | None, timeout: float) -> float:
        """距离 deadline 还剩多少秒；没有 deadline 就用整段预算。"""
        if deadline is None:
            return timeout
        return deadline - time.monotonic()

    @contextmanager
    def response(self, url: str, timeout: float, *,
                 headers: dict[str, str] | None = None, statuses: tuple[int, ...] = (200,),
                 deadline: float | None = None):
        proxies = self.proxies(url)
        # 代理无法建立连接时尝试直连。首条路由拿大头：有代理时它才是主路径，
        # 直连只做兜底，不该平分预算。
        routes = [proxies, {}] if proxies else [{}]
        if len(routes) > 1:
            weights = [0.85] + [0.15 / (len(routes) - 1)] * (len(routes) - 1)
        else:
            weights = [1.0]
        last_error: Exception | None = None
        for index, route_proxies in enumerate(routes):
            # 按权重切剩余预算，保证整次调用不会超过 deadline。
            remaining = self._remaining(deadline, timeout)
            if remaining <= 0:
                last_error = requests.Timeout("更新请求超过总等待时间。")
                break
            route_timeout = max(1.0, remaining * weights[index] / 2)
            with requests.Session() as session:
                # 不使用 netrc 或环境代理，避免匿名更新携带账户认证。
                session.trust_env = False
                session.max_redirects = 5
                try:
                    response = self._open(session, url, route_timeout, route_proxies, headers)
                except requests.Timeout:
                    last_error = requests.Timeout("更新请求超时，请检查系统代理或网络后重试。")
                    continue
                except requests.RequestException as error:
                    # requests 异常可能包含代理认证和重定向 URL，不直接返回原始异常。
                    last_error = requests.ConnectionError(
                        f"更新请求连接失败（{type(error).__name__}），请检查系统代理或网络。")
                    continue
                try:
                    if response.status_code not in statuses:
                        raise RuntimeError(f"更新请求 HTTP {response.status_code}")
                    try:
                        yield response
                    except requests.Timeout:
                        raise requests.Timeout("更新请求超时，请检查系统代理或网络后重试。") from None
                    except requests.RequestException as error:
                        raise requests.ConnectionError(
                            f"更新请求连接失败（{type(error).__name__}），请检查系统代理或网络。") from None
                    return
                finally:
                    response.close()
        assert last_error is not None
        raise last_error

    def read(self, url: str, *, timeout: float | None = None, limit: int = 8 * 1024 * 1024) -> bytes:
        timeout = self.check_timeout if timeout is None else timeout
        deadline = time.monotonic() + timeout
        data = bytearray()
        with self.response(url, timeout, deadline=deadline) as response:
            for chunk in response.iter_content(64 * 1024):
                if time.monotonic() > deadline:
                    raise requests.Timeout("更新请求超过总等待时间。")
                data.extend(chunk)
                if len(data) > limit:
                    raise ValueError("更新说明或清单超过大小限制")
        return bytes(data)

    def release_notes(self, repository: str, version: str) -> str | None:
        from urllib.parse import quote
        url = f"https://api.github.com/repos/{repository}/releases/tags/{quote('v' + version, safe='')}"
        data = json.loads(self.read(url, timeout=3, limit=2 * 1024 * 1024))
        if data.get("tag_name") != "v" + version or data.get("draft"):
            raise ValueError("Release 版本不匹配")
        body = data.get("body")
        return body if isinstance(body, str) else None

    @contextmanager
    def _stall_guard(self, response: requests.Response, activity: list[float]):
        """长时间没有任何新数据时主动断开本轮，避免下载僵死在半途。"""
        stop = threading.Event()

        def watch() -> None:
            while not stop.wait(_STALL_POLL_SECONDS):
                if time.monotonic() - activity[0] > STALL_TIMEOUT_SECONDS:
                    try:
                        response.close()
                    except Exception:
                        pass
                    return

        thread = threading.Thread(target=watch, name="update-stall-guard", daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join(timeout=2)

    def download(self, url: str, path: Path, size: int, progress: Callable[[int], None]) -> None:
        """临时文件不进入安装目录；中断后按已收字节续传，只有完整传输才交给 SDK 校验。"""
        deadline = time.monotonic() + self.download_timeout
        received = 0
        last_error: Exception | None = None
        with path.open("wb") as output:
            for _ in range(DOWNLOAD_ATTEMPTS):
                if received >= size:
                    break
                if time.monotonic() > deadline:
                    raise requests.Timeout("更新包下载超过总等待时间。")
                extra = {"Range": f"bytes={received}-"} if received else None
                activity = [time.monotonic()]
                try:
                    with self.response(url, self.download_timeout, headers=extra,
                                       statuses=(200, 206), deadline=deadline) as response:
                        if received and response.status_code == 200:
                            # 服务端忽略了 Range，只能从头重来。
                            output.seek(0)
                            output.truncate()
                            received = 0
                        output.seek(received)
                        with self._stall_guard(response, activity):
                            for chunk in response.iter_content(64 * 1024):
                                activity[0] = time.monotonic()
                                if time.monotonic() > deadline:
                                    raise requests.Timeout("更新包下载超过总等待时间。")
                                received += len(chunk)
                                if received > size:
                                    raise ValueError("更新包大小超过清单记录，请重新检查更新。")
                                output.write(chunk)
                                progress(min(95, int(received * 95 / max(size, 1))))
                except ValueError:
                    raise
                except (requests.RequestException, OSError) as error:
                    last_error = error
                    output.flush()
                    continue
                output.flush()

        if received != size:
            raise ValueError("更新包传输不完整，请重试下载。") from last_error
