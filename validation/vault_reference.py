"""保险箱信封的参考实现（只用于验证规格与生成测试向量，不是产品代码）。

产品里这些步骤在浏览器与扩展中执行：libsodium（WebAssembly）负责 Argon2id、secretbox、sealed box，
WebCrypto 负责 AES-256-GCM。服务器端没有这段逻辑，也拿不到主密码与私钥。

密钥层级（docs/32_VAULT_ENCRYPTION.md）：
  主密码 --Argon2id(salt, opslimit, memlimit)--> KEK(32)
  KEK --secretbox--> 包裹后的私钥        恢复密钥(32 随机字节) --secretbox--> 另一份包裹后的私钥
  每条内容：随机 DEK(32) --AES-256-GCM(nonce 12, AAD)--> 密文；DEK --sealed box(公钥)--> sealed_dek(80)
"""
from __future__ import annotations

import base64
import json

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from nacl import pwhash, secret
from nacl.public import PrivateKey, PublicKey, SealedBox

AAD_PREFIX = 'zhicang-vault-v1'
DEFAULT_KDF = {'alg': 'argon2id', 'opslimit': 3, 'memlimit': 67108864}


def b64e(b: bytes) -> str:
    return base64.b64encode(b).decode()


def b64d(s: str) -> bytes:
    return base64.b64decode(s, validate=True)


def derive_kek(passphrase: str, salt: bytes, opslimit: int, memlimit: int) -> bytes:
    """主密码先做 NFKC 归一化再取 UTF-8 字节，避免不同输入法产生不同字节。"""
    import unicodedata
    pw = unicodedata.normalize('NFKC', passphrase).encode('utf-8')
    return pwhash.argon2id.kdf(32, pw, salt, opslimit=opslimit, memlimit=memlimit)


def wrap_private_key(private_key: bytes, key: bytes, nonce: bytes) -> bytes:
    """返回 nonce(24) || secretbox 密文(32+16) = 72 字节。"""
    assert len(private_key) == 32 and len(key) == 32 and len(nonce) == 24
    return bytes(secret.SecretBox(key).encrypt(private_key, nonce))


def unwrap_private_key(blob: bytes, key: bytes) -> bytes:
    return bytes(secret.SecretBox(key).decrypt(blob))


def aad(owner_user_id: str, key_version: int) -> bytes:
    """把密文绑定到所有者与密钥版本：换一个用户或版本去解，认证必然失败。"""
    return f'{AAD_PREFIX}|{owner_user_id.lower()}|{key_version}'.encode('ascii')


def plaintext_bytes(text: str) -> bytes:
    """被加密的内容是一个 JSON 对象，便于以后加字段而不破坏旧数据。"""
    return json.dumps({'v': 1, 'text': text}, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def encrypt_item(text: str, public_key: bytes, owner_user_id: str, key_version: int, *, dek: bytes, nonce: bytes) -> dict:
    assert len(dek) == 32 and len(nonce) == 12
    ciphertext = AESGCM(dek).encrypt(nonce, plaintext_bytes(text), aad(owner_user_id, key_version))
    sealed = SealedBox(PublicKey(public_key)).encrypt(dek)
    assert len(sealed) == 80
    return {'envelope_version': 1, 'key_version': key_version, 'ciphertext': b64e(ciphertext), 'nonce': b64e(nonce), 'sealed_dek': b64e(sealed)}


def decrypt_item(envelope: dict, private_key: bytes, owner_user_id: str) -> str:
    dek = SealedBox(PrivateKey(private_key)).decrypt(b64d(envelope['sealed_dek']))
    plain = AESGCM(dek).decrypt(b64d(envelope['nonce']), b64d(envelope['ciphertext']), aad(owner_user_id, envelope['key_version']))
    obj = json.loads(plain)
    assert obj['v'] == 1
    return obj['text']


def format_recovery_key(raw: bytes) -> str:
    """32 字节 → 不带填充的大写 base32，每 4 个字符一组，用连字符分隔，共 13 组。"""
    assert len(raw) == 32
    s = base64.b32encode(raw).decode().rstrip('=')
    return '-'.join(s[i:i + 4] for i in range(0, len(s), 4))


def parse_recovery_key(text: str) -> bytes:
    s = ''.join(ch for ch in text.upper() if ch.isalnum())
    return base64.b32decode(s + '=' * (-len(s) % 8))
