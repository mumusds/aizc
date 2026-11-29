#!/usr/bin/env python3
"""知藏内网模型连接器（参考实现，只依赖 Python 3.10+ 标准库）。

在能访问内网大模型的机器上运行。它只做三件事：
  1. 向知藏服务器发起出站 HTTPS 长轮询，领取一个 chat 请求；
  2. 把请求转给配置里写定的那一个模型地址（OpenAI 兼容的 /chat/completions）；
  3. 把结果回传给知藏服务器。

它不监听任何端口，不执行命令，不读写配置之外的文件，不访问配置之外的地址，不跟随重定向，
日志里不记录请求与回答的内容。协议见 docs/34_MODEL_CONNECTOR.md 与 contracts/openapi.yaml
里 connector-protocol 标签下的三个操作。

用法：
  export ZHICANG_SERVER_URL=https://你的知藏域名
  export ZHICANG_CONNECTOR_TOKEN=创建连接器时显示的令牌
  export ZHICANG_MODEL_URL=http://127.0.0.1:11434/v1        # Ollama、vLLM、LM Studio 等的 OpenAI 兼容地址
  export ZHICANG_MODEL_NAME=qwen2.5:14b
  export ZHICANG_SERVER_PROXY=http://proxy.corp:3128        # 可选：内网必须经代理才能出网时
  python3 zhicang_connector.py --check     # 先自检
  python3 zhicang_connector.py             # 常驻运行

也可以用 --config 指向一个 JSON 文件（键名同环境变量去掉 ZHICANG_ 前缀后的小写形式）。
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import random
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

VERSION = '2.0.0'
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_CONTENT_CHARS = 400_000
LOCAL_HOSTS = {'localhost', '127.0.0.1'}  # 与 contracts/connector-config.schema.json 的 server_url 一致
log = logging.getLogger('zhicang-connector')


class Fatal(Exception):
    """无法靠重试解决的错误：配置不对、令牌被吊销。"""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # 不跟随重定向：防止被引到配置之外的地址


# 访问模型永远直连，并且不理会环境变量里的代理设置：请求只能去配置里写定的那个地址。
_opener = urllib.request.build_opener(_NoRedirect(), urllib.request.ProxyHandler({}))


def _server_opener(proxy: str | None):
    """访问知藏服务器默认直连；内网必须经代理出网时，在配置里显式写 server_proxy。"""
    handler = urllib.request.ProxyHandler({'https': proxy, 'http': proxy} if proxy else {})
    return urllib.request.build_opener(_NoRedirect(), handler)


def load_config(path: str | None, env=os.environ) -> dict:
    cfg = {}
    if path:
        with open(path, encoding='utf-8') as f:
            cfg = json.load(f)
    for key in ('server_url', 'connector_token', 'model_url', 'model_name', 'model_api_key', 'context_window', 'wait_seconds',
                'model_timeout_seconds', 'server_proxy'):
        value = env.get('ZHICANG_' + key.upper())
        if value:
            cfg[key] = value
    for key in ('server_url', 'connector_token', 'model_url', 'model_name'):
        if not cfg.get(key):
            raise Fatal(f'缺少配置 {key}（环境变量 ZHICANG_{key.upper()}）')
    cfg['server_url'] = cfg['server_url'].rstrip('/')
    cfg['model_url'] = cfg['model_url'].rstrip('/')
    # 数值与长度按 contracts/connector-config.schema.json 校验；不合法就拒绝启动，不悄悄改成别的值
    def bounded(key, default, low, high=None):
        try:
            value = int(cfg.get(key) if cfg.get(key) not in (None, '') else default)
        except (TypeError, ValueError):
            raise Fatal(f'{key} 必须是整数') from None
        if value < low or (high is not None and value > high):
            raise Fatal(f'{key} 超出范围：{low}–{high if high is not None else "∞"}')
        return value
    cfg['context_window'] = bounded('context_window', 8192, 1024)
    cfg['wait_seconds'] = bounded('wait_seconds', 25, 0, 30)
    cfg['model_timeout_seconds'] = bounded('model_timeout_seconds', 600, 5, 3600)
    if not 40 <= len(cfg['connector_token']) <= 200:
        raise Fatal('connector_token 长度应在 40 到 200 之间')
    server = urllib.parse.urlsplit(cfg['server_url'])
    if server.scheme != 'https' and not (server.scheme == 'http' and server.hostname in LOCAL_HOSTS):
        raise Fatal('server_url 必须是 https（只有本机调试地址允许 http）')
    if server.path or server.query or server.fragment:
        raise Fatal('server_url 只写协议、主机与端口，不带路径')
    model = urllib.parse.urlsplit(cfg['model_url'])
    if model.scheme not in ('http', 'https') or not model.hostname:
        raise Fatal('model_url 必须是 http 或 https 地址')
    if server.username or model.username:
        raise Fatal('地址里不要带用户名与密码')
    if cfg.get('server_proxy') and urllib.parse.urlsplit(cfg['server_proxy']).scheme not in ('http', 'https'):
        raise Fatal('server_proxy 必须是 http 或 https 代理地址')
    return cfg


def _post(url: str, body: dict, headers: dict, timeout: float, opener=None) -> tuple[int, dict]:
    data = json.dumps(body, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(url, data=data, method='POST',
                                 headers={'Content-Type': 'application/json', 'Accept': 'application/json',
                                          'User-Agent': f'zhicang-connector/{VERSION}', **headers})
    try:
        with (opener or _opener).open(req, timeout=timeout) as resp:
            raw = resp.read(MAX_RESPONSE_BYTES + 1)
            status = resp.status
    except urllib.error.HTTPError as e:
        raw, status = e.read(65536), e.code
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError('响应过大')
    try:
        return status, (json.loads(raw) if raw else {})
    except ValueError:
        return status, {}


CHECK_MODEL_OK = '模型：可用'
CHECK_SERVER_OK = '服务器：可连接，令牌有效'


class Connector:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.auth = {'Authorization': 'Bearer ' + cfg['connector_token']}
        self.server = _server_opener(cfg.get('server_proxy'))

    # ---- 知藏服务器
    def _server(self, path: str, body: dict, timeout: float) -> tuple[int, dict]:
        status, data = _post(self.cfg['server_url'] + path, body, self.auth, timeout, self.server)
        if status in (401, 403):
            raise Fatal('服务器拒绝了连接器令牌：令牌可能已被吊销或轮换')
        return status, data

    def poll(self) -> dict:
        body = {'client_version': VERSION, 'wait_seconds': self.cfg['wait_seconds'],
                'capabilities': {'chat': {'model': self.cfg['model_name'], 'context_window': self.cfg['context_window']}}}
        status, data = self._server('/api/v1/connector/poll', body, timeout=self.cfg['wait_seconds'] + 15)
        if status != 200:
            raise ConnectionError(f'poll 返回 {status}')
        return data

    def submit(self, request_id: str, result: dict) -> bool:
        status, _ = self._server(f'/api/v1/connector/requests/{request_id}/result', result, timeout=30)
        if status == 409:
            log.warning('请求 %s 的租约已失效，结果被服务器丢弃', request_id)
            return False
        if status != 200:
            raise ConnectionError(f'result 返回 {status}')
        return True

    def extend(self, request_id: str, lease_token: str) -> bool:
        status, _ = self._server(f'/api/v1/connector/requests/{request_id}/extend', {'lease_token': lease_token}, timeout=15)
        return status == 200

    # ---- 内网模型
    def call_model(self, chat: dict) -> dict:
        body = {'model': self.cfg['model_name'], 'messages': chat['messages'], 'max_tokens': chat['max_tokens'], 'stream': False}
        if 'temperature' in chat:
            body['temperature'] = chat['temperature']
        if chat.get('response_format') == 'json':
            body['response_format'] = {'type': 'json_object'}
        headers = {'Authorization': 'Bearer ' + self.cfg['model_api_key']} if self.cfg.get('model_api_key') else {}
        try:
            status, data = _post(self.cfg['model_url'] + '/chat/completions', body, headers, self.cfg['model_timeout_seconds'])
        except TimeoutError:
            return {'status': 'error', 'error_code': 'timeout'}
        except (OSError, ValueError):
            return {'status': 'error', 'error_code': 'model_unreachable'}
        if status == 400:
            return {'status': 'error', 'error_code': 'bad_request'}
        if status == 413:
            return {'status': 'error', 'error_code': 'too_large'}
        if status != 200:
            return {'status': 'error', 'error_code': 'model_unreachable' if status in (301, 302, 303, 307, 308, 404) else 'model_error'}
        try:
            choice = data['choices'][0]
            content = choice['message']['content']
            if not isinstance(content, str):
                raise TypeError
        except (KeyError, IndexError, TypeError):
            return {'status': 'error', 'error_code': 'model_error'}
        if len(content) > MAX_CONTENT_CHARS:
            return {'status': 'error', 'error_code': 'too_large'}
        finish = choice.get('finish_reason') or 'stop'  # 有的服务不回这个字段，按正常结束处理
        if finish not in ('stop', 'length'):
            # content_filter、tool_calls 等异常结束：不能当作正常结果交回去
            return {'status': 'error', 'error_code': 'model_error'}
        result = {'status': 'ok', 'content': content, 'finish_reason': finish}
        usage = data.get('usage') or {}
        if isinstance(usage.get('prompt_tokens'), int) and isinstance(usage.get('completion_tokens'), int):
            result['usage'] = {'prompt_tokens': usage['prompt_tokens'], 'completion_tokens': usage['completion_tokens']}
        return result

    # ---- 主流程
    def handle(self, work: dict) -> bool:
        if work.get('capability') != 'chat' or 'chat' not in work:
            return self.submit(work['id'], {'lease_token': work['lease_token'], 'status': 'error', 'error_code': 'bad_request'})
        stop = threading.Event()

        def keep_alive():
            while not stop.wait(20):
                try:
                    if not self.extend(work['id'], work['lease_token']):
                        return
                except Exception:  # 续租失败不影响生成；服务器会按租约到期处理
                    return

        threading.Thread(target=keep_alive, daemon=True).start()
        started = time.monotonic()
        try:
            result = self.call_model(work['chat'])
        finally:
            stop.set()
        log.info('请求 %s 完成：%s，用时 %.1f 秒', work['id'], result.get('error_code') or 'ok', time.monotonic() - started)
        return self.submit(work['id'], {'lease_token': work['lease_token'], **result})

    def run(self, once: bool = False) -> None:
        delay = 1.0
        while True:
            try:
                data = self.poll()
                delay = 1.0
                work = data.get('work')
                if work:
                    self.handle(work)
                elif data.get('retry_after_seconds'):
                    time.sleep(min(300, int(data['retry_after_seconds'])))
            except Fatal:
                raise
            except Exception as e:  # 网络抖动、服务器重启：退避后重试
                log.warning('与服务器通信失败（%s），%.0f 秒后重试', type(e).__name__, delay)
                if once:
                    raise
                time.sleep(delay + random.random())
                delay = min(60.0, delay * 2)
            if once:
                return

    def check(self) -> list[str]:
        report = []
        probe = {'messages': [{'role': 'user', 'content': 'ping'}], 'max_tokens': 8}
        result = self.call_model(probe)
        report.append(CHECK_MODEL_OK if result['status'] == 'ok' else f"模型：不可用（{result['error_code']}）")
        try:
            old, self.cfg['wait_seconds'] = self.cfg['wait_seconds'], 0
            self.poll()
            report.append(CHECK_SERVER_OK)
        except Fatal as e:
            report.append(f'服务器：{e}')
        except Exception as e:
            report.append(f'服务器：连接失败（{type(e).__name__}）')
        finally:
            self.cfg['wait_seconds'] = old
        return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='知藏内网模型连接器')
    parser.add_argument('--config', help='JSON 配置文件路径')
    parser.add_argument('--check', action='store_true', help='检查模型与服务器是否可用后退出')
    parser.add_argument('--once', action='store_true', help='只轮询一次（测试用）')
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    try:
        connector = Connector(load_config(args.config))
        if args.check:
            report = connector.check()
            print('\n'.join(report))
            # 按整行比对：子串判断会把“模型：不可用”也算成“可用”
            return 0 if report == [CHECK_MODEL_OK, CHECK_SERVER_OK] else 1
        log.info('连接器已启动：模型 %s，服务器 %s', connector.cfg['model_name'], urllib.parse.urlsplit(connector.cfg['server_url']).hostname)
        connector.run(once=args.once)
        return 0
    except Fatal as e:
        log.error('%s', e)
        return 2
    except KeyboardInterrupt:
        return 0


if __name__ == '__main__':
    sys.exit(main())
