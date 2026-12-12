#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CF 分诊器：目标到底是 JS challenge 还是防火墙 block。

用法:
    python3 cf_triage.py <url> [--proxy http://127.0.0.1:7890]

输出结论:
    PASS       200 + 业务内容（没有盾，直接打）
    CHALLENGE  503 / Just a moment（真浏览器能过，走 cf_kill.py）
    BLOCK      403 Attention Required / 1022（防火墙规则，换出口 IP，过盾无效）

退出码: 0=PASS 1=CHALLENGE 2=BLOCK 3=不确定

阶梯顺序（某层出结论就停）：
  1) 裸 curl
  2) 全套 Chrome header + HTTP/2 + 压缩
  3) curl_cffi 多指纹（chrome131/124/120, safari17_0）—— 覆盖 TLS/JA3 层
四层全 BLOCK 才判死。判 BLOCK 时不要再起浏览器，浪费时间且会拿到 Chrome 错误页误判。
"""
import argparse
import subprocess
import sys

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

FULL_HEADERS = [
    "-H", "User-Agent: " + UA,
    "-H", "Accept: application/json, text/plain, */*",
    "-H", "Accept-Language: zh-CN,zh;q=0.9,en;q=0.8",
    "-H", 'sec-ch-ua: "Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"',
    "-H", "sec-ch-ua-mobile: ?0",
    "-H", 'sec-ch-ua-platform: "Windows"',
    "-H", "Sec-Fetch-Dest: empty",
    "-H", "Sec-Fetch-Mode: cors",
    "-H", "Sec-Fetch-Site: same-origin",
]


def classify(code, body):
    """返回 PASS / CHALLENGE / BLOCK / UNKNOWN"""
    low = (body or "").lower()
    if code == "200" and not any(k in low for k in
                                 ("just a moment", "attention required", "cf.errors", "challenge-platform")):
        return "PASS"
    if "just a moment" in low or "请稍候" in low or "checking your browser" in low or code in ("503", "429"):
        return "CHALLENGE"
    if "attention required" in low or "error code: 1022" in low or "1020" in low:
        return "BLOCK"
    if code in ("403", "1020", "1022"):
        return "BLOCK"
    return "UNKNOWN"


def run_curl(url, proxy, extra=None):
    cmd = ["curl", "-sk", "--max-time", "20", "-o", "-", "-w", "\n@@%{http_code}"]
    if proxy:
        cmd += ["-x", proxy]
    if extra:
        cmd += extra
    cmd.append(url)
    r = subprocess.run(cmd, capture_output=True, text=True)
    body, _, code = (r.stdout or "").rpartition("@@")
    return code.strip(), body


def run_cffi(url, proxy):
    try:
        from curl_cffi import requests as creq
    except Exception:
        return None, ""
    proxies = {"http": proxy, "https": proxy} if proxy else None
    for imp in ("chrome131", "chrome124", "chrome120", "safari17_0"):
        try:
            s = creq.Session(impersonate=imp, proxies=proxies)
            r = s.get(url, timeout=20, verify=False)
            v = classify(str(r.status_code), r.text)
            print("  [curl_cffi %-11s] HTTP %s -> %s" % (imp, r.status_code, v))
            if v in ("PASS", "CHALLENGE"):
                return v, r.text
        except Exception as e:
            print("  [curl_cffi %-11s] ERR %s" % (imp, str(e)[:60]))
    return "BLOCK", ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--proxy", default="http://127.0.0.1:7890")
    a = ap.parse_args()

    print("=== 1) 裸 curl ===")
    code, body = run_curl(a.url, a.proxy)
    v1 = classify(code, body)
    print("  HTTP %s -> %s" % (code, v1))
    if v1 in ("PASS", "CHALLENGE"):
        print("\n结论: %s" % v1)
        return {"PASS": 0, "CHALLENGE": 1}.get(v1, 3)

    print("=== 2) 全套 Chrome header + HTTP/2 ===")
    code, body = run_curl(a.url, a.proxy, ["--http2", "--compressed"] + FULL_HEADERS)
    v2 = classify(code, body)
    print("  HTTP %s -> %s" % (code, v2))
    if v2 in ("PASS", "CHALLENGE"):
        print("\n结论: %s" % v2)
        return {"PASS": 0, "CHALLENGE": 1}.get(v2, 3)

    print("=== 3) curl_cffi 多指纹（TLS/JA3 层）===")
    v3, _ = run_cffi(a.url, a.proxy)

    print("\n=== 出口信息 ===")
    code, body = run_curl("http://ip-api.com/json/?fields=query,isp,as,type,countryCode", a.proxy)
    print("  " + (body.strip().replace("\n", " ") or "查询失败"))
    if "Cloudflare" in body:
        print("  ⚠️ 出口是 Cloudflare WARP 段：对 CF 保护的站必被 403，换节点/换订阅")

    if v3 == "PASS":
        print("\n结论: PASS（浏览器层可过，但 curl 层过不去 —— 用真浏览器或直接上 cf_kill.py）")
        return 0
    if v3 == "CHALLENGE":
        print("\n结论: CHALLENGE —— 真浏览器可过，走 cf_kill.py")
        return 1
    print("\n结论: BLOCK —— 防火墙规则拦截，过盾无效，必须换出口 IP（家宽/住宅/中国 IP）")
    return 2


if __name__ == "__main__":
    sys.exit(main())
