#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
decrypt_template.py — 加密配置离线解密模板（多布局自动试 + 字符串穷举）

用法：
    python3 decrypt_template.py --file config.enc --key-b64 'xxx'
    python3 decrypt_template.py --file sub.bin --key-hex aabbcc...
    python3 decrypt_template.py --file x.bin --brute-strings libapp.so

布局（自动逐个试，命中即停）：
    cbc16 / cbc0 / ctr16 / gcm12 / gcm16 / chacha12 / chacha24 / json 信封

判定：明文含 proxies / mixed-port / proxy-groups / port:，或 base64 解出来含这些。
依赖：pip install pycryptodome
"""
import argparse
import base64
import hashlib
import json
import re
import sys

from Crypto.Cipher import AES, ChaCha20_Poly1305
from Crypto.Util.Padding import unpad

MARKERS = (b"proxies", b"mixed-port", b"proxy-groups", b"port:")


def entropy(b):
    import collections
    import math
    c = collections.Counter(b)
    n = len(b)
    return -sum((v / n) * math.log2(v / n) for v in c.values())


def looks(pt):
    """明文是否像 mihomo 配置（含内层 base64 的情况）"""
    if any(m in pt[:8000] for m in MARKERS):
        return "raw", pt
    try:
        d = base64.b64decode(pt.strip(), validate=True)
        if any(m in d[:8000] for m in MARKERS):
            return "b64", d
    except Exception:
        pass
    return None, None


def try_layouts(blob, key):
    outs = []

    def add(name, fn):
        try:
            outs.append((name, fn()))
        except Exception:
            pass

    if len(blob) > 32:
        add("cbc16", lambda: unpad(AES.new(key, AES.MODE_CBC, blob[:16]).decrypt(blob[16:]), 16))
        add("cbc0", lambda: unpad(AES.new(key, AES.MODE_CBC, b"\0" * 16).decrypt(blob[16:]), 16))
        add("ctr16", lambda: AES.new(key, AES.MODE_CTR, nonce=b"", initial_value=blob[:16]).decrypt(blob[16:]))
        add("gcm12", lambda: AES.new(key, AES.MODE_GCM, nonce=blob[:12]).decrypt_and_verify(blob[12:-16], blob[-16:]))
        add("gcm16", lambda: AES.new(key, AES.MODE_GCM, nonce=blob[:16]).decrypt_and_verify(blob[16:-16], blob[-16:]))
        k32 = key[:32].ljust(32, b"\0")
        add("chacha12", lambda: ChaCha20_Poly1305.new(key=k32, nonce=blob[:12]).decrypt_and_verify(blob[12:-16], blob[-16:]))
        add("chacha24", lambda: ChaCha20_Poly1305.new(key=k32, nonce=blob[:24]).decrypt_and_verify(blob[24:-16], blob[-16:]))

    for name, pt in outs:
        kind, out = looks(pt)
        if kind:
            return f"{name}({kind})", out
    return None, None


def try_json_envelope(raw, key):
    """{"version","iv","data","key_fp"} 信封"""
    try:
        env = json.loads(raw.decode("utf-8"))
    except Exception:
        return None, None
    if not isinstance(env, dict) or "iv" not in env or "data" not in env:
        return None, None
    fp = hashlib.sha256(key).hexdigest()[:16]
    if env.get("key_fp") and env["key_fp"] != fp:
        print(f"  [!] key_fp 不匹配: 算出 {fp} / 期望 {env['key_fp']}", file=sys.stderr)
    try:
        pt = unpad(AES.new(key, AES.MODE_CBC, base64.b64decode(env["iv"])).decrypt(
            base64.b64decode(env["data"])), 16)
    except Exception:
        return None, None
    kind, out = looks(pt)
    return (f"json-envelope({kind})", out) if kind else (None, None)


def brute_strings(so_path, blob, out_path):
    """从 so/apk 穷举 40k 字符串 × 6 种派生（PKCS7 oracle 般的强判定靠内容）"""
    data = open(so_path, "rb").read()
    strs = sorted({s.decode("latin1") for s in re.findall(rb"[\x20-\x7e]{4,200}", data)})
    print(f"[*] 候选字符串 {len(strs)}")
    for s in strs:
        b = s.encode("latin1", "ignore")
        for name, k in (
            ("md5", hashlib.md5(b).digest()),
            ("sha256", hashlib.sha256(b).digest()),
            ("sha1_16", hashlib.sha1(b).digest()[:16]),
            ("raw16", b[:16].ljust(16, b"\0")),
            ("raw32", b[:32].ljust(32, b"\0")),
            ("sha256_16", hashlib.sha256(b).digest()[:16]),
        ):
            if len(k) not in (16, 24, 32):
                continue
            lay, pt = try_layouts(blob, k)
            if lay:
                print(f"*** 命中 {name}({s[:40]!r}) -> {lay}")
                open(out_path, "wb").write(pt)
                return True
    print("[!] 未命中：密钥大概率由服务端/面板侧持有，不在 APK 内")
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True)
    ap.add_argument("--key-b64")
    ap.add_argument("--key-hex")
    ap.add_argument("--brute-strings", metavar="SO_PATH")
    ap.add_argument("-o", "--out", default="decrypted.yaml")
    a = ap.parse_args()

    blob = open(a.file, "rb").read()
    print(f"[*] 密文 {len(blob)}B  熵={entropy(blob):.2f} bit/byte")

    if a.brute_strings:
        sys.exit(0 if brute_strings(a.brute_strings, blob, a.out) else 1)

    if a.key_b64:
        key = base64.b64decode(a.key_b64)
    elif a.key_hex:
        key = bytes.fromhex(a.key_hex)
    else:
        sys.exit("需要 --key-b64 / --key-hex / --brute-strings")

    print(f"[*] key {len(key)}B  sha256[:8]={hashlib.sha256(key).hexdigest()[:16]}")

    lay, pt = try_json_envelope(blob, key)
    if not lay:
        lay, pt = try_layouts(blob, key)

    if lay:
        print(f"[+] 命中布局 {lay}，明文 {len(pt)}B")
        open(a.out, "wb").write(pt)
        print(f"[+] 已保存 {a.out}")
    else:
        print("[!] 所有布局均失败：密钥不对，或不是这些算法")
        sys.exit(1)


if __name__ == "__main__":
    main()
