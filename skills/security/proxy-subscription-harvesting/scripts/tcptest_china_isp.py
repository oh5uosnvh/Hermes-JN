#!/usr/bin/env python3
"""tcptest.cn 批量 ping —— 中国大陆三大运营商可达性 + 延迟
用法: python3 tcptest_china_isp.py ip_list.txt
输出: 控制台表格 + ip_cn_latency.csv + ip_cn_ok.txt
"""
import concurrent.futures
import csv
import json
import sys
import time

import requests

BASE = 'https://www.tcptest.cn'
UA = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36',
    'Referer': 'https://www.tcptest.cn/ping/',
}
OPS = ('电信', '联通', '移动', '海外')


def load_nodes():
    r = requests.get(f'{BASE}/api/v1/nodes?after=0&limit=500', headers=UA, timeout=20)
    j = r.json()
    items = j.get('nodes') or j.get('items') or []
    return {
        n['uuid']: {
            'name': n.get('display_location') or n.get('name'),
            'op': n.get('operator', 'other'),
            'region': n.get('region', '?'),
        }
        for n in items
        if n.get('enabled')
    }


def create_task(ip):
    r = requests.post(
        f'{BASE}/api/v2/tasks',
        json={'type': 'ping', 'target': ip, 'ip_family': 'ipv4'},
        headers=UA,
        timeout=20,
    )
    # 202 Accepted 是正常返回，只认 200 会让每个 IP 都判失败
    if r.status_code not in (200, 201, 202):
        return None, f'HTTP {r.status_code}'
    return r.json().get('id'), None


def poll_results(tid, max_wait=70):
    t0 = time.time()
    res = []
    while time.time() - t0 < max_wait:
        time.sleep(2)
        try:
            meta = requests.get(f'{BASE}/api/v2/tasks/{tid}', headers=UA, timeout=20).json()
            exp = meta.get('expected_results', 0)
            got = meta.get('received_results', 0)
            res = requests.get(f'{BASE}/api/v2/tasks/{tid}/results', headers=UA, timeout=20).json().get('results', [])
            # 用 received>=expected 判完成，不要用「计数两次没变」
            if exp and got >= exp:
                return res
            if not exp and len(res) > 50:
                return res
        except Exception:
            continue
    return res


def test_ip(ip, nodes):
    tid, err = create_task(ip)
    if not tid:
        return ip, {'error': err}
    res = poll_results(tid)
    if not res:
        return ip, {'error': 'no_results'}

    buckets = {k: [] for k in OPS}
    other = []
    timeout = 0
    ok = 0
    for r in res:
        op = nodes.get(r.get('node_uuid'), {}).get('op', 'other')
        bucket = buckets.get(op)
        if r.get('success') and r.get('latency_ms') is not None:
            (bucket if bucket is not None else other).append(float(r['latency_ms']))
            ok += 1
        else:
            timeout += 1

    out = {'ok': ok, 'timeout': timeout, 'total': len(res)}  # total 用实际返回行数，不是 177
    for k in OPS:
        v = buckets[k]
        out[k] = {'n': len(v), 'avg': round(sum(v) / len(v), 1), 'min': round(min(v), 1), 'max': round(max(v), 1)} if v else {'n': 0}
    return ip, out


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else 'ip_list.txt'
    ips = [l.strip() for l in open(path) if l.strip() and not l.startswith('#')]
    print(f'[*] 加载节点列表...', flush=True)
    nodes = load_nodes()
    print(f'[*] {len(nodes)} 个节点，测试 {len(ips)} 个 IP\n', flush=True)

    results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(test_ip, ip, nodes): ip for ip in ips}
        for i, f in enumerate(concurrent.futures.as_completed(futs), 1):
            ip, out = f.result()
            results[ip] = out
            if 'error' in out:
                print(f'  [{i}/{len(ips)}] {ip:18s} ERROR {out["error"]}', flush=True)
                continue
            def a(k):
                d = out.get(k, {})
                return d.get('avg', '-')
            print(
                f'  [{i}/{len(ips)}] {ip:18s} 通{out["ok"]}/{out["total"]} 超时{out["timeout"]} '
                f'| 电信 {a("电信")} 联通 {a("联通")} 移动 {a("移动")}',
                flush=True,
            )

    json.dump(results, open('tcptest_results.json', 'w'), ensure_ascii=False, indent=1)

    rows = []
    for ip, o in results.items():
        if 'error' in o:
            continue
        def g(k):
            d = o.get(k, {})
            return d.get('avg', '') if d.get('n') else ''
        vals = [x for x in (g('电信'), g('联通'), g('移动')) if x != '']
        rows.append({
            'ip': ip, 'ok': o['ok'], 'total': o['total'], 'timeout': o['timeout'],
            '电信ms': g('电信'), '联通ms': g('联通'), '移动ms': g('移动'), '海外ms': g('海外'),
            '三网均值': round(sum(vals) / len(vals), 1) if vals else '',
        })
    rows.sort(key=lambda r: r['三网均值'] if r['三网均值'] != '' else 9999)

    with open('ip_cn_latency.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['ip', 'ok', 'total', 'timeout', '电信ms', '联通ms', '移动ms', '海外ms', '三网均值'])
        w.writeheader()
        w.writerows(rows)

    print('\n' + '=' * 92)
    print(f'{"IP":18s} {"通/总":10s} {"电信":10s} {"联通":10s} {"移动":10s} 判定')
    print('=' * 92)
    good = []
    for r in rows:
        rate = r['ok'] / r['total'] if r['total'] else 0
        verdict = '★可用' if rate >= 0.8 else ('△勉强' if rate >= 0.5 else '✗不可用')
        if rate >= 0.8:
            good.append(r['ip'])
        dx, lx, yd = str(r['电信ms']), str(r['联通ms']), str(r['移动ms'])
        print(f'{r["ip"]:18s} {r["ok"]}/{r["total"]:<6} {dx:10s} {lx:10s} {yd:10s} {verdict}')

    open('ip_cn_ok.txt', 'w').write('\n'.join(good) + '\n')
    print(f'\n可用 IP ({len(good)}/{len(rows)}): {", ".join(good)}')


if __name__ == '__main__':
    main()
