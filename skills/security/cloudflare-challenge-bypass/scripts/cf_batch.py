#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cf_batch.py — 通杀 CF 盾 · 批量过盾框架
========================================
一号一盾一节点，适合批量签到/登录场景。

核心能力：
  · 点原生 Turnstile widget（closed shadow DOM，从隐藏 input 祖先链算坐标）
  · 节点池轮换（每号不同节点）
  · 页面类型判定（拦截 403/522 中文错误页，防误判）
  · 失败收集 → 全部跑完再统一重试
  · 纯文本报告

用法：
    from cf_batch import CfBatch, NodePool

    pool = NodePool(api="http://127.0.0.1:9090", group="🚀 节点选择")
    pool.load()

    batch = CfBatch(
        base_url="https://beizhi.dedyn.io",
        proxy="http://127.0.0.1:7890",
        entry_path="/sign-in",          # 有原生 widget 的页面
        sitekey="0x4AAAAAAFLXuS7bOlCEVI9e",
        fallback_xy=(785, 537),         # 容器高度为 0 时的兜底坐标
    )
    tok = batch.get_token()             # 内部会自动换节点 + 起浏览器
"""
import os
import re
import time
import json
import random
import shutil
import glob
import subprocess
import urllib.parse
import urllib.request

# ============================================================ 默认参数
XVFB_DISPLAY = ":99"
DEFAULT_API = "http://127.0.0.1:9090"
DEFAULT_GROUP = "🚀 节点选择"
NODE_MAX_DELAY = 1500

# 页面类型判定用的标记
ERROR_MARKS = (
    "禁止访问", "connection timed out", "error 522", "error 502",
    "error 504", "error 520", "error 503", "web server is down",
    "origin is unreachable", "bad gateway", "host error",
    "attention required", "error code: 1020", "error code: 1022",
)
SHIELD_MARKS = ("just a moment", "请稍候", "checking your browser",
                "challenge-platform", "cf-chl-widget")


# ============================================================ 工具
def ensure_xvfb(display=XVFB_DISPLAY, size="1920x1080x24"):
    if subprocess.run(["pgrep", "-f", f"Xvfb {display}"],
                      capture_output=True).returncode == 0:
        return True
    subprocess.Popen(["Xvfb", display, "-screen", "0", size, "-nolisten", "tcp"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
    time.sleep(2)
    return True


def clean_chrome_cache():
    """清 Chrome 组件扩展缓存（每个 9.2MB，跑几天能堆几百 MB 吃光内存）"""
    n = 0
    for d in glob.glob("/tmp/com.google.Chrome.*"):
        try:
            if os.path.exists(os.path.join(d, "SingletonSocket")):
                continue          # 正在用的 Chrome
            if os.path.isdir(d):
                shutil.rmtree(d, ignore_errors=True)
            else:
                os.unlink(d)
            n += 1
        except Exception:
            pass
    return n


def mem_available_mb():
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except Exception:
        pass
    return 0


# ============================================================ 节点池
class NodePool:
    """轮换节点，保证每个账号用不同出口"""

    def __init__(self, api=DEFAULT_API, group=DEFAULT_GROUP,
                 max_delay=NODE_MAX_DELAY, keep_recent=5):
        self.api = api
        self.group = group
        self.max_delay = max_delay
        self.keep_recent = keep_recent
        self.nodes = []
        self.used = set()

    def load(self, log=print):
        try:
            url = (f"{self.api}/group/{urllib.parse.quote(self.group)}/delay"
                   f"?timeout=5000&url=http%3A%2F%2Fwww.gstatic.com%2Fgenerate_204")
            with urllib.request.urlopen(url, timeout=120) as r:
                d = json.loads(r.read().decode("utf-8", "ignore"))
            ok = [(n, v) for n, v in d.items()
                  if isinstance(v, int) and 0 < v <= self.max_delay]
            ok.sort(key=lambda x: x[1])
            self.nodes = [n for n, _ in ok]
            log(f"  节点池 {len(self.nodes)} 个可用")
            return len(self.nodes) > 0
        except Exception as e:
            log(f"  节点测速失败: {str(e)[:60]}")
            return False

    def switch(self, log=print):
        """切到未用过的节点，返回节点名或 None"""
        if not self.nodes and not self.load(log):
            return None
        avail = [n for n in self.nodes if n not in self.used]
        if not avail:
            self.used = set(self.nodes[-self.keep_recent:])
            avail = [n for n in self.nodes if n not in self.used] or self.nodes
        # 前 40% 里随机：兼顾速度与分散
        top = avail[:max(1, int(len(avail) * 0.4))]
        node = random.choice(top)
        try:
            data = json.dumps({"name": node}).encode()
            req = urllib.request.Request(
                f"{self.api}/proxies/{urllib.parse.quote(self.group)}",
                data=data, method="PUT",
                headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=15).read()
            self.used.add(node)
            return node
        except Exception as e:
            log(f"    切节点失败: {str(e)[:50]}")
            self.used.add(node)
            return None

    def mark_bad(self, node):
        """节点不可用，移出池子"""
        if node in self.nodes:
            self.nodes.remove(node)


# ============================================================ 浏览器
def make_browser(port, proxy, extra_args=None):
    from DrissionPage import ChromiumPage, ChromiumOptions
    co = ChromiumOptions()
    for p in ("/usr/bin/chromium", "/opt/google/chrome/chrome",
              "/usr/bin/google-chrome", "/usr/bin/chromium-browser"):
        if os.path.exists(p):
            co.set_browser_path(p)
            break
    co.set_local_port(port)
    args = [
        "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
        "--disable-blink-features=AutomationControlled",
        "--window-size=1920,1080", "--mute-audio",
        "--disable-extensions", "--no-first-run",
        "--disable-background-networking", "--disable-component-update",
        "--disable-features=TranslateUI,ChromeWhatsNewUI",
        "--renderer-process-limit=1",
        "--js-flags=--max-old-space-size=256",
    ]
    if extra_args:
        args.extend(extra_args)
    for a in args:
        co.set_argument(a)
    if proxy:
        co.set_proxy(proxy)
    return ChromiumPage(co)


# ============================================================ 页面判定
def _page_kind(page):
    """返回 'challenge' / 'error' / 'blank' / 'other' / 'dead'"""
    try:
        d = page.run_js("""
            (function(){
                var el = document.querySelector('[name=cf-turnstile-response]');
                var ifr = document.querySelectorAll('iframe').length;
                var body = document.body ? document.body.innerText : '';
                return {t: document.title || '',
                        len: body.length,
                        body: body.slice(0, 300),
                        ts: !!el,
                        chal: ifr > 0};
            })()
        """)
    except Exception:
        return "dead"
    if not d:
        return "dead"
    if d.get("ts") or d.get("chal"):
        return "challenge"
    low = ((d.get("t") or "") + " " + (d.get("body") or "")).lower()
    for m in SHIELD_MARKS:
        if m in low:
            return "challenge"
    for m in ERROR_MARKS:
        if m in low:
            return "error"
    if (d.get("len") or 0) < 200:
        return "blank"
    return "other"


def page_title(page):
    try:
        return page.title or ""
    except Exception:
        return ""


# ============================================================ token 读写
def tok_len(page):
    try:
        v = page.run_js("""
            (function(){
                var el = document.querySelector('[name=cf-turnstile-response]');
                return el ? (el.value||'').length : -1;
            })()
        """)
        return int(v or 0)
    except Exception:
        return -1


def tok_val(page):
    try:
        return page.run_js("""
            (function(){
                var el = document.querySelector('[name=cf-turnstile-response]');
                return el ? (el.value||'') : '';
            })()
        """) or ""
    except Exception:
        return ""


def widget_box(page):
    """从隐藏 input 的祖先链定位 widget 容器（closed shadow DOM 也能定位）"""
    try:
        boxes = page.run_js("""
            (function(){
                var el = document.querySelector('[name=cf-turnstile-response]');
                if (!el) return null;
                var out = [], cur = el;
                for (var i = 0; i < 10 && cur; i++) {
                    var b = cur.getBoundingClientRect();
                    out.push({x: Math.round(b.left), y: Math.round(b.top),
                              w: Math.round(b.width), h: Math.round(b.height)});
                    cur = cur.parentElement;
                }
                return out;
            })()
        """)
        for b in (boxes or []):
            if 200 < b["w"] < 450 and 45 < b["h"] < 110:
                return b
    except Exception:
        pass
    return None


# ============================================================ 批量过盾
class CfBatch:
    """单账号过盾：换节点 → 起浏览器 → 拿 token → 关浏览器"""

    def __init__(self, base_url, proxy="http://127.0.0.1:7890",
                 entry_path="/sign-in", sitekey="",
                 fallback_xy=(785, 537), pool=None,
                 click_gap=0.8, max_wait=30, log=print):
        self.base_url = base_url.rstrip("/")
        self.proxy = proxy
        self.entry_path = entry_path
        self.sitekey = sitekey
        self.fallback_xy = fallback_xy
        self.pool = pool
        self.click_gap = click_gap
        self.max_wait = max_wait
        self.log = log
        ensure_xvfb()

    def get_token(self):
        """完整流程，返回 token 或 ''"""
        node = None
        if self.pool:
            node = self.pool.switch(self.log)
            if node:
                self.log(f"    节点 {node[:28]}")
            time.sleep(0.8)

        port = random.randint(9600, 9899)
        page = None
        try:
            page = make_browser(port, self.proxy)
            page.get(f"{self.base_url}{self.entry_path}", timeout=45)

            # 页面类型判定：403/522 直接放弃，别空转
            kind = _page_kind(page)
            if kind == "error":
                self.log(f"    错误页（{page_title(page)[:30]}）→ 放弃")
                if self.pool and node:
                    self.pool.mark_bad(node)
                return ""

            tok = self._wait_token(page)
            return tok
        except Exception as e:
            self.log(f"    浏览器异常 {str(e)[:50]}")
            return ""
        finally:
            if page:
                try:
                    page.quit()
                except Exception:
                    pass
            try:
                pdir = f"/tmp/DrissionPage/userData/{port}"
                if os.path.isdir(pdir):
                    shutil.rmtree(pdir, ignore_errors=True)
            except Exception:
                pass

    def _wait_token(self, page):
        """高频点击拿 token（实测 0.8s 间隔最快）"""
        t0 = time.time()
        last_click = 0.0
        while time.time() - t0 < self.max_wait:
            if tok_len(page) > 100:
                return tok_val(page)

            now = time.time() - t0
            if now >= 0.3 and (now - last_click) >= self.click_gap:
                box = widget_box(page)
                if box:
                    cx = int(box["x"] + 33)
                    cy = int(box["y"] + box["h"] // 2)
                else:
                    cx, cy = self.fallback_xy
                try:
                    page.actions.move_to((cx + random.randint(-2, 2),
                                          cy + random.randint(-2, 2)))
                    time.sleep(0.1)
                    page.actions.click()
                    last_click = now
                except Exception:
                    pass
            time.sleep(0.2)

        return tok_val(page) if tok_len(page) > 100 else ""


# ============================================================ 报告
def build_report(rows, quota_div=1, elapsed=0):
    """纯文本报告（不带 HTML 标签）
       rows: [{email, ok, award, quota, msg}]
    """
    lines = []
    for r in rows:
        mark = "✅" if r["ok"] else "❌"
        lines.append(f"{mark}{r['email']}")
        if r["ok"]:
            lines.append(f"     本次签到增加: {r['award']/quota_div:.2f}")
        else:
            lines.append(f"     失败原因: {r.get('msg','')}")
        q = r.get("quota")
        lines.append(f"     账户总额度: {q/quota_div:.2f}" if q is not None
                     else "     账户总额度: —")
        lines.append("")

    okc = sum(1 for r in rows if r["ok"])
    total_award = sum(r.get("award") or 0 for r in rows)
    total_quota = sum(r.get("quota") or 0 for r in rows if r.get("quota") is not None)

    lines.append("─" * 22)
    lines.append(f"账户总量: {len(rows)}")
    lines.append(f"签到成功: {okc}   失败: {len(rows)-okc}")
    lines.append(f"本次签到总增加: {total_award/quota_div:.2f}")
    lines.append(f"全部账户总额度: {total_quota/quota_div:.2f}")
    if elapsed:
        lines.append(f"耗时: {elapsed:.0f}s")
    return "\n".join(lines)


if __name__ == "__main__":
    print("cf_batch 是库模块，用法见文件头注释")
    print(f"当前可用内存 {mem_available_mb()} MB")
    print(f"清理 Chrome 缓存 {clean_chrome_cache()} 个")
