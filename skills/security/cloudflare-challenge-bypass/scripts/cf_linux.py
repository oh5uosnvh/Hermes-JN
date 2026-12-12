#!/usr/bin/env python3
"""
CF 盾过盾器 —— Linux 指纹完善版
================================================================
原则：不伪装 Windows，就把 Linux 环境做完整（风哥指示：Linux 是正常环境）
所有改动都是原生启动参数 / 环境变量，零 JS 注入（defineProperty 会被检测）

指纹完善点（相对 cf_origin）：
  1. WebGL 软件渲染 —— VPS 无 GPU 时默认 NO_WEBGL，是最大破绽
  2. 时区 Asia/Shanghai（VPS 默认 UTC，真实用户不是 UTC）
  3. 语言 zh-CN（配合启动参数 --lang）
  4. hardwareConcurrency 不伪装（2 核也是真 Linux，改了反而露馅）
  5. UA 保留 Linux Chrome（与 platform 一致，指纹自洽）
"""
import sys, time, random, argparse, os
os.environ["TZ"] = "Asia/Shanghai"     # ★ 时区必须在 Chromium 启动前设置
try:
    time.tzset()
except Exception:
    pass
from DrissionPage import ChromiumPage, ChromiumOptions
from pyvirtualdisplay import Display


def pass_cf_shield(page, success_xpath):
    """原版节奏：2s 后首次点击，冷却 8s，最多 3 次，点最小高度容器左侧 +30px"""
    print("  [*] 检测 CF 盾...")
    time.sleep(2)
    click_count = 0
    last_click = 0.0
    for wait_sec in range(45):
        try:
            if page.ele(success_xpath, timeout=0.1):
                print(f"  [+] 🟢 过盾 {wait_sec}s")
                return True
        except Exception:
            pass
        if wait_sec >= 2:
            target = None
            try:
                cf_input = page.ele('@name=cf-turnstile-response', timeout=0.2)
                if cf_input:
                    # ★ token 是 JS 设的 property，不是 attribute，必须用 .value
                    try:
                        tok = cf_input.value or ''
                    except Exception:
                        tok = cf_input.attr('value') or ''
                    if len(tok) > 10:
                        print(f"  [+] 🔑 token 已出现 len={len(tok)}")
                        return True
                    cands, curr = [], cf_input.parent()
                    for _ in range(6):
                        if not curr:
                            break
                        try:
                            w, h = curr.rect.size
                        except Exception:
                            curr = curr.parent(); continue
                        if w > 50 and h > 20 and h < 200:
                            loc = curr.rect.location
                            cands.append((int(loc[0]), int(loc[1]), int(w), int(h)))
                        curr = curr.parent()
                    if cands:
                        cands.sort(key=lambda c: c[3])     # 高度最小 = 复选框行
                        x, y, w, h = cands[0]
                        target = (x, y, w, h)
                if target and (time.time() - last_click > 8):
                    if click_count >= 3:
                        print("  [-] 🟡 3 次点击未过，撤退")
                        return False
                    x, y, w, h = target
                    cx = int(x) + 30 + random.randint(-2, 2)
                    cy = int(y) + int(h / 2) + random.randint(-2, 2)
                    print(f"  [🎯] 点击 ({cx},{cy}) 容器 {w}x{h}")
                    page.actions.move_to((cx, cy))
                    time.sleep(random.uniform(0.1, 0.3))   # ★ 原脚本这句不能删
                    page.actions.click()
                    click_count += 1
                    last_click = time.time()
                    print(f"  [*] 💥 #{click_count} 完成，等待响应")
            except Exception:
                pass
        time.sleep(1)
    print("  [-] 🔴 45 秒超时")
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--success-xpath", default="@name=username")
    ap.add_argument("--proxy", default="http://127.0.0.1:7890")
    ap.add_argument("--profile", default="./dp_profile")
    a = ap.parse_args()

    disp = Display(visible=0, size=(1280, 900))
    disp.start()
    ok = False
    try:
        co = ChromiumOptions()
        co.headless(False)
        if a.proxy:
            co.set_proxy(a.proxy)
        co.set_user_data_path(os.path.abspath(a.profile))
        # ★ Linux 完整指纹（原生参数，无 JS 注入）
        for arg in [
            '--no-sandbox',
            '--disable-dev-shm-usage',
            '--disable-blink-features=AutomationControlled',   # 去 webdriver 痕迹
            '--window-size=1280,900',
            '--lang=zh-CN',
            '--disable-background-timer-throttling',
            '--disable-renderer-backgrounding',
            '--use-angle=swiftshader',          # ★ WebGL 软件渲染（VPS 无 GPU 必须开）
            '--enable-unsafe-swiftshader',
            '--force-color-profile=srgb',
        ]:
            co.set_argument(arg)
        page = ChromiumPage(co)
        # 只做最低限度：webdriver 属性隐藏（原生支持的方式是 --disable-blink-features，
        # 这里不额外 defineProperty，保持指纹一致）
        page.get(a.url)
        print(f"[*] {page.title[:46]}", flush=True)
        print(f"[*] TZ={os.environ.get('TZ')} UA={page.ele('@name=cf-turnstile-response', 0.1) and 'has' or 'no'}")
        ok = pass_cf_shield(page, a.success_xpath)
        print(f"[结果] {'通过 ✅' if ok else '失败 ❌'}")
        if ok:
            print(f"[URL] {page.url}")
            print(f"[TITLE] {page.title}")
    finally:
        try:
            disp.stop()
        except Exception:
            pass
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
