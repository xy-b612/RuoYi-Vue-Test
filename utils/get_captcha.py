# -*- coding: utf-8 -*-
"""若依登录验证码辅助脚本（Postman 接口测试前置步骤）

作用：
    1. 调用 GET /captchaImage 拿到 uuid
    2. 从 Redis 读取该 uuid 对应的验证码答案（key: captcha_codes:{uuid}）
    3. 把 uuid 和答案写入 Postman 环境文件 doc/ruoyi_env.json

用法：
    python utils/get_captcha.py
    python utils/get_captcha.py --base http://localhost:8080 --env doc/ruoyi_env.json

注意：
    - 只用标准库，不需要额外 pip 安装
    - Redis 连接信息可用环境变量覆盖：REDIS_HOST / REDIS_PORT / REDIS_PASSWORD
    - 验证码有效期 2 分钟，且登录成功后即被删除，所以生成后要尽快运行集合
"""

import argparse
import json
import os
import socket
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_ENV = os.path.join(ROOT, "doc", "ruoyi_env.json")

REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD") or None


# ------------------------------------------------ Redis（最小 RESP 协议实现）
def _send(sock, args):
    payload = b"*%d\r\n" % len(args)
    for a in args:
        b = a.encode("utf-8")
        payload += b"$%d\r\n%s\r\n" % (len(b), b)
    sock.sendall(payload)


def _read_reply(f):
    line = f.readline()
    if not line:
        raise RuntimeError("Redis 连接已断开")
    flag, rest = line[:1], line[1:-2].decode("utf-8", "replace")
    if flag == b"+":
        return rest
    if flag == b"-":
        raise RuntimeError(rest)
    if flag == b":":
        return int(rest)
    if flag == b"$":
        n = int(rest)
        if n == -1:
            return None
        return f.read(n + 2)[:-2].decode("utf-8", "replace")
    raise RuntimeError("无法解析的 Redis 响应: %r" % line[:80])


def redis_get(key):
    with socket.create_connection((REDIS_HOST, REDIS_PORT), timeout=5) as s:
        f = s.makefile("rb")
        if REDIS_PASSWORD:
            _send(s, ["AUTH", REDIS_PASSWORD])
            _read_reply(f)
        _send(s, ["GET", key])
        return _read_reply(f)


# ---------------------------------------------------------------- 主流程
def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8080", help="后端地址")
    ap.add_argument("--env", default=DEFAULT_ENV, help="Postman 环境文件路径")
    args = ap.parse_args()

    # 1. 取验证码
    url = args.base.rstrip("/") + "/captchaImage"
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        print("[FAIL] 无法访问 %s：%s" % (url, e))
        print("       请先启动后端（8080），并确认 MySQL / Redis 已连接。")
        return 1

    if data.get("code") != 200:
        print("[FAIL] /captchaImage 返回异常：%s" % data)
        return 1

    if not data.get("captchaEnabled", True):
        uuid, code = "", ""
        print("[INFO] 系统已关闭验证码（sys.account.captchaEnabled=false），登录无需 code/uuid")
    else:
        uuid = data.get("uuid", "")
        if not uuid:
            print("[FAIL] 响应中没有 uuid：%s" % str(data)[:200])
            return 1

        # 2. 从 Redis 读答案
        try:
            raw = redis_get("captcha_codes:" + uuid)
        except Exception as e:
            print("[FAIL] 读取 Redis 失败：%s" % e)
            print("       检查 Redis 是否已启动，或设置环境变量 REDIS_HOST / REDIS_PORT / REDIS_PASSWORD")
            return 1

        if raw is None:
            print("[FAIL] Redis 中找不到 captcha_codes:%s（可能已过期）" % uuid)
            return 1

        # 若依用 JSON 序列化存储，答案可能带引号
        try:
            code = json.loads(raw)
        except Exception:
            code = raw
        code = str(code)

    # 3. 写回环境文件
    if not os.path.exists(args.env):
        print("[FAIL] 环境文件不存在：%s" % args.env)
        return 1
    with open(args.env, encoding="utf-8") as f:
        env = json.load(f)
    values = {v["key"]: v for v in env.get("values", [])}
    values["baseUrl"]["value"] = args.base.rstrip("/")
    if "captchaUuid" in values:
        values["captchaUuid"]["value"] = uuid
    if "captchaCode" in values:
        values["captchaCode"]["value"] = code
    with open(args.env, "w", encoding="utf-8") as f:
        json.dump(env, f, ensure_ascii=False, indent=2)

    print("=" * 56)
    print("后端地址 : %s" % args.base)
    print("uuid     : %s" % (uuid or "(验证码已关闭)"))
    print("验证码   : %s" % (code or "(无需填写)"))
    print("已写入   : %s" % args.env)
    print("=" * 56)
    print("下一步：2 分钟内运行集合（登录成功后验证码即失效）")
    print('  postman collection run "doc/postman导出/若依管理系统.postman_collection.json" -e doc/ruoyi_env.json')
    return 0


if __name__ == "__main__":
    sys.exit(main())
