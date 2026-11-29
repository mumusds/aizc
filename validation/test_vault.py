"""保险箱信封：用参考实现验证测试向量与数据库、接口合同的尺寸约束一致。"""
import json
from pathlib import Path

import pytest

nacl = pytest.importorskip('nacl')
from validation import vault_reference as v  # noqa: E402

R = Path(__file__).resolve().parents[1]
VEC = json.loads((R / 'contracts/vectors/vault_envelope.json').read_text(encoding='utf-8'))
O = json.loads((R / 'contracts/openapi.json').read_text(encoding='utf-8'))


def test_kdf_reproduces_kek():
    k = VEC['kdf']
    assert k['alg'] == 'argon2id'
    assert v.derive_kek(VEC['passphrase'], v.b64d(k['salt']), k['opslimit'], k['memlimit']).hex() == VEC['kek_hex']


def test_wrong_passphrase_cannot_unwrap():
    k = VEC['kdf']
    bad = v.derive_kek(VEC['passphrase'] + '!', v.b64d(k['salt']), k['opslimit'], k['memlimit'])
    with pytest.raises(Exception):
        v.unwrap_private_key(v.b64d(VEC['wrapped_private_key']), bad)


def test_unwrap_with_passphrase_and_with_recovery_key():
    sk = v.unwrap_private_key(v.b64d(VEC['wrapped_private_key']), bytes.fromhex(VEC['kek_hex']))
    assert sk.hex() == VEC['private_key_hex']
    recovery = v.parse_recovery_key(VEC['recovery_key'])
    assert recovery.hex() == VEC['recovery_key_hex']
    assert v.format_recovery_key(recovery) == VEC['recovery_key']
    assert v.unwrap_private_key(v.b64d(VEC['recovery_wrapped_private_key']), recovery) == sk


def test_recovery_key_tolerates_spacing_and_case():
    loose = VEC['recovery_key'].lower().replace('-', ' ')
    assert v.parse_recovery_key(loose).hex() == VEC['recovery_key_hex']


def test_envelope_decrypts_to_plaintext():
    sk = bytes.fromhex(VEC['private_key_hex'])
    assert v.decrypt_item(VEC['envelope'], sk, VEC['owner_user_id']) == VEC['plaintext_text']
    assert v.aad(VEC['owner_user_id'].upper(), 1) == v.aad(VEC['owner_user_id'], 1)


@pytest.mark.parametrize('case', VEC['must_fail'], ids=lambda c: c['name'])
def test_tampering_is_detected(case):
    with pytest.raises(Exception):
        v.decrypt_item(case['envelope'], bytes.fromhex(VEC['private_key_hex']), case['owner_user_id'])


def test_fresh_encryption_roundtrip_and_sizes():
    import os
    sk = bytes.fromhex(VEC['private_key_hex'])
    env = v.encrypt_item('ghp_example', v.b64d(VEC['public_key']), VEC['owner_user_id'], 1, dek=os.urandom(32), nonce=os.urandom(12))
    assert v.decrypt_item(env, sk, VEC['owner_user_id']) == 'ghp_example'
    assert len(v.b64d(env['nonce'])) == 12 and len(v.b64d(env['sealed_dek'])) == 80
    assert len(v.b64d(VEC['public_key'])) == 32 and len(v.b64d(VEC['wrapped_private_key'])) == 72


def test_vector_fits_api_and_database_contracts():
    from jsonschema import Draft202012Validator
    item = {'label': '账号密码 · 公司 VPN', **VEC['envelope']}
    schema = {'$ref': '#/components/schemas/VaultItemWrite', 'components': O['components']}
    assert not list(Draft202012Validator(schema).iter_errors(item))
    keys = {'mode': 'setup', 'key_version': 1, 'public_key': VEC['public_key'], 'wrapped_private_key': VEC['wrapped_private_key'],
            'recovery_wrapped_private_key': VEC['recovery_wrapped_private_key'], 'kdf': VEC['kdf']}
    schema = {'$ref': '#/components/schemas/VaultKeysWrite', 'components': O['components']}
    assert not list(Draft202012Validator(schema).iter_errors(keys))
    sql = (R / 'database/001_initial.sql').read_text(encoding='utf-8')
    assert 'octet_length(nonce)=12' in sql and 'octet_length(sealed_dek)=80' in sql and 'octet_length(public_key)=32' in sql


def test_label_in_vector_does_not_leak_secret():
    from validation.reference_v2 import detect_secret
    found = detect_secret(VEC['plaintext_text'])
    assert found['kinds'] and 'Qw7#pLz2' not in found['label'] and 'zhangsan' not in found['label']
