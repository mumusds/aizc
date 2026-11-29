"""参考连接器对进程内的假服务器与假模型做端到端验证。

验证的是连接器这一侧的行为（出站轮询、只调固定模型地址、不跟随重定向、租约、不记录内容）。
服务端那一侧的协议实现属于产品代码，由 T052 的集成测试覆盖。
"""
import importlib.util
import json
import logging
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

R = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('zhicang_connector', R / 'connector/zhicang_connector.py')
zc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(zc)
O = json.loads((R / 'contracts/openapi.json').read_text(encoding='utf-8'))
SECRET_TEXT = '内网私有内容-不得出现在日志里-7f3a'


def validate(name, value):
    from jsonschema import Draft202012Validator, FormatChecker
    schema = {'$ref': f'#/components/schemas/{name}', 'components': O['components']}
    errors = list(Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(value))
    assert not errors, [e.message for e in errors]


class Fake:
    """一个端口同时扮演知藏服务器与模型；按路径区分。"""

    def __init__(self):
        self.token = 'tok_' + uuid.uuid4().hex * 2
        self.queue, self.results, self.model_calls, self.extends, self.polls = [], [], [], [], []
        self.model_delay = 0.0
        self.model_mode = 'ok'
        self.server_status = 200
        self.strict = True  # 置为 False 可模拟一个不守合同的服务器
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, status, obj, headers=None):
                raw = json.dumps(obj).encode()
                self.send_response(status)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))) or b'{}')
                auth = self.headers.get('Authorization', '')
                if self.path.startswith('/v1/'):
                    fake.model_calls.append({'path': self.path, 'body': body, 'auth': auth})
                    time.sleep(fake.model_delay)
                    if fake.model_mode == 'redirect':
                        return self._json(302, {}, {'Location': f'http://127.0.0.1:{fake.other_port}/v1/chat/completions'})
                    if fake.model_mode == 'broken':
                        return self._json(200, {'unexpected': True})
                    if fake.model_mode == 'filtered':
                        return self._json(200, {'choices': [{'message': {'role': 'assistant', 'content': ''}, 'finish_reason': 'content_filter'}]})
                    if fake.model_mode == 'error':
                        return self._json(500, {'error': 'boom'})
                    return self._json(200, {'choices': [{'message': {'role': 'assistant', 'content': '{"summary":"好"}'}, 'finish_reason': 'stop'}],
                                            'usage': {'prompt_tokens': 12, 'completion_tokens': 5}})
                if fake.server_status != 200 or auth != 'Bearer ' + fake.token:
                    return self._json(401 if fake.server_status == 200 else fake.server_status, {})
                if self.path == '/api/v1/connector/poll':
                    validate('ConnectorPollRequest', body)
                    fake.polls.append(body)
                    work = fake.queue.pop(0) if fake.queue else None
                    out = {'work': work}
                    if fake.strict:
                        validate('ConnectorPollResult', out)
                    return self._json(200, out)
                if self.path.endswith('/result'):
                    validate('ConnectorResult', body)
                    fake.results.append((self.path.split('/')[-2], body))
                    return self._json(200, {'ok': True})
                if self.path.endswith('/extend'):
                    validate('ConnectorLease', body)
                    fake.extends.append(body)
                    out = {'lease_expires_at': '2026-11-23T10:04:00Z'}
                    validate('ConnectorLeaseInfo', out)
                    return self._json(200, out)
                return self._json(404, {})

        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def work(self, **chat):
        item = {'id': str(uuid.uuid4()), 'capability': 'chat', 'lease_token': str(uuid.uuid4()),
                'lease_expires_at': '2026-11-23T10:02:00Z',
                'chat': {'messages': [{'role': 'system', 'content': '只输出 JSON'}, {'role': 'user', 'content': SECRET_TEXT}],
                         'max_tokens': 256, **chat}}
        validate('ConnectorWork', item)
        self.queue.append(item)
        return item

    def connector(self, **over):
        env = {'ZHICANG_SERVER_URL': f'http://127.0.0.1:{self.port}', 'ZHICANG_CONNECTOR_TOKEN': self.token,
               'ZHICANG_MODEL_URL': f'http://127.0.0.1:{self.port}/v1', 'ZHICANG_MODEL_NAME': 'local-test', 'ZHICANG_WAIT_SECONDS': '0', **over}
        return zc.Connector(zc.load_config(None, env))


@pytest.fixture
def fake():
    f = Fake()
    yield f
    f.httpd.shutdown()


def test_work_is_forwarded_to_the_model_and_result_returned(fake, caplog):
    work = fake.work(temperature=0.2, response_format='json')
    with caplog.at_level(logging.DEBUG):
        fake.connector().run(once=True)
    call = fake.model_calls[0]
    assert call['path'] == '/v1/chat/completions'
    assert call['body']['model'] == 'local-test' and call['body']['messages'] == work['chat']['messages']
    assert call['body']['response_format'] == {'type': 'json_object'} and call['body']['stream'] is False
    assert call['auth'] == ''  # 知藏的令牌不会被带给模型
    request_id, result = fake.results[0]
    assert request_id == work['id'] and result['lease_token'] == work['lease_token']
    assert result['status'] == 'ok' and result['content'] == '{"summary":"好"}'
    assert result['usage'] == {'prompt_tokens': 12, 'completion_tokens': 5}
    assert SECRET_TEXT not in caplog.text and '好' not in caplog.text  # 日志里没有请求与回答的内容
    assert fake.polls[0]['capabilities']['chat']['model'] == 'local-test'


def test_no_work_means_no_model_call(fake):
    fake.connector().run(once=True)
    assert fake.model_calls == [] and fake.results == []


@pytest.mark.parametrize('mode,code', [('error', 'model_error'), ('broken', 'model_error'), ('filtered', 'model_error')])
def test_model_failures_are_reported_not_hidden(fake, mode, code):
    fake.work()
    fake.model_mode = mode
    fake.connector().run(once=True)
    assert fake.results[0][1] == {'lease_token': fake.results[0][1]['lease_token'], 'status': 'error', 'error_code': code}


def test_unreachable_model_reports_model_unreachable(fake):
    fake.work()
    fake.connector(ZHICANG_MODEL_URL='http://127.0.0.1:1/v1').run(once=True)
    assert fake.results[0][1]['error_code'] == 'model_unreachable'


def test_redirect_from_model_is_not_followed(fake):
    other = Fake()
    try:
        fake.other_port = other.port
        fake.model_mode = 'redirect'
        fake.work()
        fake.connector().run(once=True)
        assert other.model_calls == []  # 没有被引到另一个地址
        assert fake.results[0][1]['status'] == 'error'
    finally:
        other.httpd.shutdown()


def test_revoked_token_stops_the_connector(fake):
    c = fake.connector(ZHICANG_CONNECTOR_TOKEN='tok_wrong_' + 'x' * 40)  # 格式合法、服务器不认的令牌
    with pytest.raises(zc.Fatal):
        c.run(once=True)
    assert fake.model_calls == []


def test_lease_is_extended_while_the_model_is_slow(fake, monkeypatch):
    real_event = threading.Event

    class FastEvent(real_event):  # 把 20 秒的续租间隔缩短，测试不用真的等
        def wait(self, timeout=None):
            return super().wait(0.05 if timeout == 20 else timeout)

    monkeypatch.setattr(zc.threading, 'Event', FastEvent)
    work = fake.work()
    fake.model_delay = 0.3
    fake.connector().run(once=True)
    assert fake.extends and fake.extends[0] == {'lease_token': work['lease_token']}
    assert fake.results[0][1]['status'] == 'ok'


def test_unknown_capability_is_rejected_without_calling_the_model(fake):
    item = fake.work()
    item['capability'] = 'shell'
    fake.strict = False
    fake.connector().run(once=True)
    assert fake.model_calls == [] and fake.results[0][1]['error_code'] == 'bad_request'


@pytest.mark.parametrize('env,message', [
    ({'ZHICANG_SERVER_URL': 'http://zhicang.example.com'}, 'https'),
    ({'ZHICANG_SERVER_URL': 'https://user:pw@zhicang.example.com'}, '用户名'),
    ({'ZHICANG_MODEL_URL': 'file:///etc/passwd'}, 'model_url'),
    ({'ZHICANG_CONNECTOR_TOKEN': ''}, 'connector_token'),
    ({'ZHICANG_CONNECTOR_TOKEN': 't' * 39}, 'connector_token'),
    ({'ZHICANG_SERVER_URL': 'https://zhicang.example.com/sub'}, '路径'),
    ({'ZHICANG_SERVER_URL': 'http://[::1]:8080'}, 'https'),
    ({'ZHICANG_MODEL_TIMEOUT_SECONDS': '3601'}, 'model_timeout_seconds'),
    ({'ZHICANG_CONTEXT_WINDOW': '512'}, 'context_window'),
    ({'ZHICANG_WAIT_SECONDS': '31'}, 'wait_seconds'),
])
def test_unsafe_or_incomplete_config_is_refused(env, message):
    base = {'ZHICANG_SERVER_URL': 'https://zhicang.example.com', 'ZHICANG_CONNECTOR_TOKEN': 't' * 40,
            'ZHICANG_MODEL_URL': 'http://127.0.0.1:11434/v1', 'ZHICANG_MODEL_NAME': 'm'}
    with pytest.raises(zc.Fatal, match=message):
        zc.load_config(None, {**base, **env})


def test_environment_proxy_is_ignored_and_explicit_proxy_is_used_only_for_the_server(fake, monkeypatch):
    # 环境变量指向一个不存在的代理：如果连接器理会它，下面的调用会全部失败。
    for name in ('NO_PROXY', 'no_proxy'):          # 测试环境可能把本机地址列为不走代理，这里去掉以便观察真实行为
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('HTTP_PROXY', 'http://127.0.0.1:1')
    monkeypatch.setenv('http_proxy', 'http://127.0.0.1:1')
    fake.work()
    fake.connector().run(once=True)
    assert fake.results and fake.results[0][1]['status'] == 'ok'
    # 显式配置的 server_proxy 只用于访问服务器：代理不可达时服务器这一侧失败，模型没有被调用。
    with pytest.raises(Exception):
        fake.connector(ZHICANG_SERVER_PROXY='http://127.0.0.1:1').run(once=True)
    assert len(fake.model_calls) == 1
    with pytest.raises(zc.Fatal, match='server_proxy'):
        zc.load_config(None, {'ZHICANG_SERVER_URL': 'https://z.example.com', 'ZHICANG_CONNECTOR_TOKEN': 't' * 40,
                              'ZHICANG_MODEL_URL': 'http://127.0.0.1:1/v1', 'ZHICANG_MODEL_NAME': 'm', 'ZHICANG_SERVER_PROXY': 'socks5://x:1'})


def test_connector_source_has_no_listening_socket_or_shell():
    src = (R / 'connector/zhicang_connector.py').read_text(encoding='utf-8')
    for banned in ('subprocess', 'os.system', 'socketserver', 'http.server', '.bind(', '.listen(', 'eval(', 'exec(', 'verify=False', '_create_unverified_context'):
        assert banned not in src, banned


def test_check_mode_reports_both_sides(fake):
    report = fake.connector().check()
    assert report == ['模型：可用', '服务器：可连接，令牌有效']


@pytest.mark.parametrize('model_url,want', [(None, 0), ('http://127.0.0.1:1/v1', 1)])
def test_check_mode_exit_code(fake, monkeypatch, model_url, want):
    """--check 只有两边都正常时才返回 0；模型不可用时返回 1（以前“不可用”里含“可用”，被误判为成功）。"""
    env = {'ZHICANG_SERVER_URL': f'http://127.0.0.1:{fake.port}', 'ZHICANG_CONNECTOR_TOKEN': fake.token,
           'ZHICANG_MODEL_URL': model_url or f'http://127.0.0.1:{fake.port}/v1', 'ZHICANG_MODEL_NAME': 'local-test', 'ZHICANG_WAIT_SECONDS': '0'}
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    assert zc.main(['--check']) == want
