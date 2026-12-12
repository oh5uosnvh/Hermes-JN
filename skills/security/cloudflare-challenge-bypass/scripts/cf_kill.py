#!/usr/bin/env python3
"""
CF Shield Killer — 通杀版（全屏挑战 / 内嵌 Turnstile 一把梭）
================================================================
用法:
  xvfb-run -a python3 cf_kill.py <url> [options]

  --success-xpath XPATH   过盾后才出现的业务元素（全屏站如 "@name=username"）
                          不传则自动判定：token 出现 / title 脱离盾页文案
  --timeout N             总超时（默认 90）
  --click-max N           最大点击次数（默认 3）
  --proxy URL             代理（默认 http://127.0.0.1:7890）
  --skip-ip-check         跳过家宽 IP 预检
  --json                  结束输出 JSON 结果
  --quiet                 只输出结果行

退出码: 0=过盾成功  1=失败  2=环境问题(IP/浏览器)

整合的实践要点（全部实测验证）:
  1. 家宽 IP 是前置条件，机房 IP 100% 失败
  2. Linux 指纹自洽：TZ=Asia/Shanghai + swiftshader WebGL + 不伪装 UA
  3. 探状态只用 DOM 查询，绝不 run_js（会重置 challenge）
  4. 2s 首次点击，8s 冷却；组件重置后 4s 补点
  5. 容器取最小高度（896x69 复选框行，不是 960x176 面板）
  6. token 读 .value（property），不是 .attr('value')
  7. page.actions.move_to + sleep(0.1~0.3) + click（不能删那句 sleep）
"""
import sys, os, time, random, json, argparse, subprocess

os.environ["TZ"] = "Asia/Shanghai"
try:
    time.tzset()
except Exception:
    pass

from DrissionPage import ChromiumPage, ChromiumOptions
from pyvirtualdisplay import Display

SHIELD_WORDS = ["just a moment", "请稍候", "checking your browser", "attention required", "正在检查"]
UA_LINUX = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def log(quiet, msg):
    if not quiet:
        print(msg, flush=True)


# ---------------------------------------------------------------- IP 预检
def ip_precheck(proxy):
    """返回 (ok, info)。机房 IP 直接告警。"""
    try:
        out = subprocess.run(
            ["curl", "-s", "-m", "12", "-x", proxy,
             "http://ip-api.com/json/?fields=query,isp,as,type"],
            capture_output=True, text=True, timeout=20).stdout
        d = json.loads(out)
    except Exception as e:
        return None, {"error": str(e)[:60]}
    isp = (d.get("isp") or "").lower()
    residential = d.get("type") == "residential" or any(
        k in isp for k in ["hkt", "chunghwa", "broadband", "telecom", "comcast",
                           "verizon", "cable", "fiber", "mobile", "unicom"])
    return residential, d


# ---------------------------------------------------------------- 浏览器
def build_browser(proxy, profile):
    co = ChromiumOptions()
    co.headless(False)
    if proxy:
        co.set_proxy(proxy)
    co.set_user_data_path(os.path.abspath(profile))
    for arg in [
        '--no-sandbox', '--disable-dev-shm-usage',
        '--disable-blink-features=AutomationControlled',
        '--window-size=1280,900', '--lang=zh-CN',
        '--disable-background-timer-throttling',
        '--disable-renderer-backgrounding',
        '--use-angle=swiftshader', '--enable-unsafe-swiftshader',
        '--force-color-profile=srgb',
    ]:
        co.set_argument(arg)
    return ChromiumPage(co)


# ---------------------------------------------------------------- 状态探测
def probe(page):
    """纯 DOM 查询，零 JS 注入。返回 (state, data)"""
    try:
        inp = page.ele('@name=cf-turnstile-response', timeout=0.08)
    except Exception:
        return "NO_WIDGET", {}
    if not inp:
        return "NO_WIDGET", {}
    try:
        tok = inp.value or ""          # ★ property，能读到 JS 填的值
    except Exception:
        tok = ""
    if len(tok) > 10:
        return "TOKEN", {"len": len(tok), "token": tok}
    # 找最小高度候选容器（复选框行）
    cands, cur = [], inp.parent()
    for _ in range(6):
        if not cur:
            break
        try:
            w, h = cur.rect.size
            loc = cur.rect.location
        except Exception:
            cur = cur.parent()
            continue
        if w > 50 and h > 20 and h < 200:
            cands.append({"x": int(loc[0]), "y": int(loc[1]), "w": int(w), "h": int(h)})
        cur = cur.parent()
    if not cands:
        return "NO_BOX", {"len": len(tok)}
    cands.sort(key=lambda c: c["h"])
    return "BOX", {"box": cands[0], "n": len(cands)}


def title_is_shield(page):
    try:
        t = (page.title or "").lower()
    except Exception:
        return True
    return any(w in t for w in SHIELD_WORDS)


# ---------------------------------------------------------------- 主循环
def pass_shield(page, success_xpath=None, timeout=90, click_max=5, quiet=False):
    t0 = time.time()
    clicks = 0
    last_click = 0.0
    was_reset = False
    last_state = None
    events = []

    def el():
        return round(time.time() - t0, 1)

    def evt(tag, msg):
        events.append({"t": el(), "tag": tag, "msg": msg})
        log(quiet, f"[{el():05.1f}s] {tag} {msg}")

    while time.time() - t0 < timeout:
        # ① 业务元素出现 = 过盾
        if success_xpath:
            try:
                if page.ele(success_xpath, timeout=0.08):
                    return True, {"path": "business_element", "time": el(), "clicks": clicks, "events": events}
            except Exception:
                pass

        state, data = probe(page)

        # ② token 出现 = 过盾
        if state == "TOKEN":
            return True, {"path": "token", "time": el(), "clicks": clicks,
                          "token_len": data["len"], "events": events}

        # ③ 没有 widget 且 title 已脱离盾页 = 过盾（全屏自动跳转）
        if state == "NO_WIDGET" and clicks == 0:
            try:
                t = page.title or ""
            except Exception:
                t = ""
            if t and not any(w in t.lower() for w in SHIELD_WORDS):
                # 再确认一次不是瞬时状态
                time.sleep(0.6)
                if not title_is_shield(page):
                    return True, {"path": "title_changed", "time": el(), "clicks": clicks,
                                  "title": t[:60], "events": events}

        # ④ 状态变化日志
        if state != last_state:
            last_state = state
            if state == "BOX":
                b = data["box"]
                evt("📦", f"可点击 {b['w']}x{b['h']} @({b['x']},{b['y']}) 候选{data['n']}个")
            elif state in ("NO_WIDGET", "NO_BOX"):
                evt("⏳", f"{state}")
            elif state == "TOKEN":
                evt("🔑", "token")

        # ⑤ 点击逻辑
        if state == "BOX" and clicks < click_max:
            b = data["box"]
            if clicks == 0:
                ready = el() >= 2.0
            else:
                gap = time.time() - last_click
                ready = gap >= (10.0 if was_reset else 8.0)
            if ready:
                cx = int(b["x"] + 30 + random.randint(-2, 2))
                cy = int(b["y"] + int(b["h"] / 2) + random.randint(-2, 2))
                clicks += 1
                last_click = time.time()
                was_reset = False
                evt("🖱️", f"点击#{clicks} @({cx},{cy}) 容器{b['w']}x{b['h']}")
                try:
                    page.actions.move_to((cx, cy))
                    time.sleep(random.uniform(0.1, 0.3))   # ★ 不能删
                    page.actions.click()
                except Exception as e:
                    evt("⚠️", f"点击异常 {str(e)[:50]}")
        elif state == "NO_WIDGET" and clicks > 0:
            was_reset = True

        time.sleep(0.5)

    return False, {"path": "timeout", "time": el(), "clicks": clicks,
                   "last_state": last_state, "events": events}


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--success-xpath", default=None)
    ap.add_argument("--proxy", default="http://127.0.0.1:7890")
    ap.add_argument("--timeout", type=int, default=90)
    ap.add_argument("--click-max", type=int, default=5)
    ap.add_argument("--profile", default="./dp_profile")
    ap.add_argument("--skip-ip-check", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()

    result = {"url": a.url, "ok": False, "path": None, "ip": None, "title": None, "elapsed": None}

    # IP 预检
    if not a.skip_ip_check:
        res_ok, ipinfo = ip_precheck(a.proxy)
        result["ip"] = ipinfo
        if res_ok is False:
            log(a.quiet, f"[!] IP 类型非家宽: {ipinfo.get('type')} / {ipinfo.get('isp','')[:40]}")
            log(a.quiet, "[!] 机房 IP 在 Under Attack 模式下无法过盾，仍会尝试...")

    disp = Display(visible=0, size=(1280, 900))
    disp.start()
    t0 = time.time()
    try:
        page = build_browser(a.proxy, a.profile)
        page.get(a.url)
        if not a.quiet:
            print(f"[*] 初始: {(page.title or '')[:50]}", flush=True)

        ok, info = pass_shield(page, a.success_xpath, a.timeout, a.click_max, a.quiet)
        result.update({"ok": ok, "path": info.get("path"), "clicks": info.get("clicks"),
                       "token_len": info.get("token_len"),
                       "elapsed": round(time.time() - t0, 1),
                       "title": (page.title or "")[:80], "final_url": page.url})
        if ok:
            log(a.quiet, f"\n[✅ 过盾] {info.get('path')}  {result['elapsed']}s  点击{info.get('clicks')}次")
            log(a.quiet, f"[TITLE] {result['title']}")
            log(a.quiet, f"[URL]   {result['final_url']}")
        else:
            log(a.quiet, f"\n[❌ 失败] {info.get('path')}  {result['elapsed']}s  点击{info.get('clicks')}次 末状态{info.get('last_state')}")

        if a.json or not a.quiet:
            result["events"] = info.get("events", [])
            print(json.dumps(result, ensure_ascii=False, indent=1))
    finally:
        try:
            disp.stop()
        except Exception:
            pass

    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
