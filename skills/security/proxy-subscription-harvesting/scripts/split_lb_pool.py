#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把一个大节点池按 N 个一份切成多个独立 mihomo 轮询配置（每份自己的端口/API，可并行起多个实例）。

用法:
    python3 split_lb_pool.py pool_alive.yaml ./lb500 --per 500 --mixed-port 7901 --api-port 9101

每份生成 lb_001_500n.yaml ... 结构为 proxies + load-balance(round-robin) + MATCH,LB。
"""
import argparse
import glob
import os
import sys

import yaml


def build_cfg(chunk, mixed_port, api_port, group='LB'):
    return {
        'mixed-port': mixed_port,
        'allow-lan': False,
        'mode': 'rule',
        'log-level': 'warning',
        'external-controller': f'127.0.0.1:{api_port}',
        'proxies': chunk,
        'proxy-groups': [{
            'name': group,
            'type': 'load-balance',
            'strategy': 'round-robin',
            'url': 'http://www.gstatic.com/generate_204',
            'interval': 300,
            'proxies': [p['name'] for p in chunk],
        }],
        'rules': [f'MATCH,{group}'],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('src', help='含 proxies 列表的 yaml（pool_alive.yaml 这类）')
    ap.add_argument('outdir')
    ap.add_argument('--per', type=int, default=500)
    ap.add_argument('--mixed-port', type=int, default=7901, dest='mixed_port')
    ap.add_argument('--api-port', type=int, default=9101, dest='api_port')
    ap.add_argument('--group', default='LB')
    ap.add_argument('--keep', action='store_true', help='不清理输出目录里已有的 *.yaml')
    a = ap.parse_args()

    doc = yaml.safe_load(open(a.src))
    proxies = (doc or {}).get('proxies') or []
    if not proxies:
        sys.exit(f'{a.src}: 没有 proxies')

    names = [p['name'] for p in proxies]
    if len(names) != len(set(names)):
        sys.exit('去重失败：节点名有重复，mihomo 会 fatal（先全局改名）')

    os.makedirs(a.outdir, exist_ok=True)
    if not a.keep:
        for f in glob.glob(os.path.join(a.outdir, '*.yaml')):
            os.remove(f)

    made = 0
    for i in range(0, len(proxies), a.per):
        chunk = proxies[i:i + a.per]
        idx = made + 1
        cfg = build_cfg(chunk, a.mixed_port + idx - 1, a.api_port + idx - 1, a.group)
        path = os.path.join(a.outdir, f'lb_{idx:03d}_{len(chunk)}n.yaml')
        with open(path, 'w') as f:
            yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False, width=10 ** 6)
        print(f'{path}  nodes={len(chunk):4d} mixed={cfg["mixed-port"]} api={cfg["external-controller"]}')
        made += 1
    print(f'total {made} files, {len(proxies)} nodes')


if __name__ == '__main__':
    main()
