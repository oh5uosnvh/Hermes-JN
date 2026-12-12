#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把一堆机场节点清成 mihomo 能接受的配置：预归一化 + `mihomo -t` 迭代修复。

mihomo 对 proxies 零容忍：一条坏节点 → 整份配置 fatal。本脚本负责在起实例前把它修干净。

用法:
    python3 mihomo_validate_repair.py nodes.yaml            # 原地修复，输出 repaired
    python3 mihomo_validate_repair.py nodes.yaml --out fixed.yaml
exit code 0 = 校验通过；1 = 仍有无法自动修的错误（已打印最后一条）。
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
import os

import yaml

ERR_RE = re.compile(r'proxy (\d+): (.+?)"?$')
DUP_RE = re.compile(r'proxy (.+?) is the duplicate name')
UUID_RE = re.compile(r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$')
HEX_RE = re.compile(r'^[0-9a-fA-F]+$')
SS_CIPHERS = {
    'aes-128-gcm', 'aes-192-gcm', 'aes-256-gcm', 'aes-128-cfb', 'aes-192-cfb', 'aes-256-cfb',
    'aes-128-ctr', 'aes-192-ctr', 'aes-256-ctr', 'rc4-md5', 'chacha20-ietf', 'chacha20',
    'xchacha20', 'chacha20-ietf-poly1305', 'xchacha20-ietf-poly1305', 'none',
    'aes-128-gcm-siv', 'aes-256-gcm-siv', '2022-blake3-aes-128-gcm', '2022-blake3-aes-256-gcm',
    '2022-blake3-chacha20-poly1305', 'rabbit128-poly1305', 'aegis-128l', 'aegis-256',
}
FINGERPRINTS = {'chrome', 'firefox', 'safari', 'ios', 'android', 'edge', '360', 'qq', 'random', 'randomized'}


def norm(p):
    """一次性预归一化：把已知会让 mihomo fatal 的字段修掉。返回 (node|None)。"""
    t = str(p.get('type', '')).lower()
    srv = str(p.get('server', '')).strip().strip('[]')
    if not srv or any(c.isspace() for c in srv):
        return None
    try:
        port = int(p.get('port'))
    except Exception:
        return None
    if not (0 < port < 65536):
        return None

    p = dict(p)
    p['type'], p['server'], p['port'] = t, srv, port
    p.pop('dialer-proxy', None)      # 改名后链式引用必然悬空 -> fatal
    p.pop('http-opts', None)         # headers 必须是 map[string][]string

    for key in ('ws-opts', 'grpc-opts', 'h2-opts', 'reality-opts'):
        if key in p and not isinstance(p[key], dict):
            p.pop(key)

    h2 = p.get('h2-opts')
    if isinstance(h2, dict) and 'host' in h2 and not isinstance(h2['host'], list):
        h2['host'] = [str(h2['host'])]
    ws = p.get('ws-opts')
    if isinstance(ws, dict):
        hh = ws.get('headers')
        if isinstance(hh, dict):
            ws['headers'] = {k: (v if isinstance(v, str) else str(v)) for k, v in hh.items()}
        elif hh is not None:
            ws.pop('headers', None)

    if t in ('vless', 'vmess'):
        if not UUID_RE.match(str(p.get('uuid', ''))):
            return None
        if 'alterId' in p:
            try:
                p['alterId'] = max(0, min(int(p['alterId']), 65535))
            except Exception:
                p['alterId'] = 0

    if t == 'vless':
        ro = p.get('reality-opts')
        if isinstance(ro, dict):
            sid = str(ro.get('short-id') or '')
            if sid and not (HEX_RE.match(sid) and len(sid) in (8, 16)):
                sid = ''          # mihomo 只收 ''/8/16 位；4 位会被拒
            ro['short-id'] = sid
            if not str(ro.get('public-key') or ''):
                p.pop('reality-opts')
        if p.get('client-fingerprint') and p['client-fingerprint'] not in FINGERPRINTS:
            p.pop('client-fingerprint')
        if str(p.get('flow', '')).lower() not in ('', 'xtls-rprx-vision'):
            p.pop('flow')

    if t == 'ss':
        if str(p.get('cipher', '')).lower() not in SS_CIPHERS or not p.get('password'):
            return None

    return p


def cfg_of(proxies, group='LB'):
    return {'mixed-port': 7999, 'allow-lan': False, 'mode': 'rule', 'log-level': 'warning',
            'external-controller': '127.0.0.1:9999', 'proxies': proxies,
            'proxy-groups': [{'name': group, 'type': 'select', 'proxies': [p['name'] for p in proxies]}],
            'rules': [f'MATCH,{group}']}


def validate(mihomo, proxies, tmpdir):
    """返回 (proxies, ok, last_error)。"""
    path = os.path.join(tmpdir, 'verify.yaml')
    for _ in range(300):
        with open(path, 'w') as f:
            yaml.safe_dump(cfg_of(proxies), f, allow_unicode=True, sort_keys=False, width=10 ** 6)
        r = subprocess.run([mihomo, '-t', '-d', tmpdir, '-f', path], capture_output=True, text=True)
        out = (r.stdout or '') + (r.stderr or '')
        if r.returncode == 0:
            return proxies, True, ''

        m = None
        for line in out.splitlines():
            m = ERR_RE.search(line)
            if m:
                break
        if not m:
            dm = DUP_RE.search(out)
            if dm:
                dup = dm.group(1)
                idxs = [i for i, x in enumerate(proxies) if x['name'] == dup]
                if len(idxs) > 1:
                    proxies[idxs[-1]]['name'] = f'{dup}-dup'
                    continue
            if 'dialer-proxy' in out:
                for q in proxies:
                    q.pop('dialer-proxy', None)
                continue
            return proxies, False, out.strip()[-300:]

        idx, msg = int(m.group(1)), m.group(2)
        if idx >= len(proxies):
            return proxies, False, msg
        p = proxies[idx]
        if 'short ID' in msg and isinstance(p.get('reality-opts'), dict):
            p['reality-opts']['short-id'] = ''
        elif 'http-opts' in msg:
            p.pop('http-opts', None)
        elif 'h2-opts' in msg:
            p.pop('h2-opts', None)
        elif 'ws-opts' in msg:
            p.pop('ws-opts', None)
        else:
            proxies.pop(idx)
    return proxies, False, 'not converged in 300 rounds'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('src')
    ap.add_argument('--out', default=None)
    ap.add_argument('--mihomo', default=os.environ.get('MIHOMO', '/root/.local/bin/mihomo'))
    a = ap.parse_args()

    doc = yaml.safe_load(open(a.src))
    raw = doc['proxies'] if isinstance(doc, dict) else doc

    nodes, dropped, taken = [], [], set()
    for p in raw:
        q = norm(p)
        if not q:
            dropped.append(p.get('name'))
            continue
        base = str(q.get('name') or f"{q['type']}-{q['server']}").strip()[:48] or 'node'
        name = base
        i = 2
        while name in taken:
            name = f'{base}-{i}'
            i += 1
        taken.add(name)
        q['name'] = name
        nodes.append(q)

    print(f'pre-normalized: {len(raw)} -> {len(nodes)} (dropped {len(dropped)})', flush=True)
    with tempfile.TemporaryDirectory() as td:
        nodes, ok, err = validate(a.mihomo, nodes, td)
    print(f'mihomo -t: {"OK" if ok else "FAIL"}  {len(nodes)} proxies' + (f'  last={err}' if err else ''))

    out = a.out or a.src.replace('.yaml', '.fixed.yaml')
    with open(out, 'w') as f:
        yaml.safe_dump({'proxies': nodes}, f, allow_unicode=True, sort_keys=False, width=10 ** 6)
    print(f'wrote {out}')
    json.dump({'kept': len(nodes), 'dropped': len(dropped)}, open(out + '.stat.json', 'w'))
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
