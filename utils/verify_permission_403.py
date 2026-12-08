# -*- coding: utf-8 -*-
"""权限越权验证脚本（TC_ROLE_039 执行工具，替代 Postman GUI）

背景：
    角色「测试员」只被授权了用户查询相关权限，没有新增/删除权限。
    本脚本用该角色的账号登录，绕过前端直接调用写接口，
    验证后端 @PreAuthorize 是否真正拦截（预期 body.code = 403）。

    注意 401 和 403 的区别：
        401 = 未认证（Token 失效/未携带）
        403 = 已认证但无权限  ← 本脚本要的就是这个

用法：
    python utils/verify_permission_403.py
    python utils/verify_permission_403.py --user test_perm --password test123
    python utils/verify_permission_403.py --base http://localhost:8080

依赖：
    仅标准库；复用 get_captcha.py 的 Redis 读取逻辑从 Redis 取验证码答案
    Redis 连接信息可用环境变量覆盖：REDIS_HOST / REDIS_PORT / REDIS_PASSWORD
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from get_captcha import redis_get  # noqa: E402

DEFAULT_BASE = "http://localhost:8080"
DEFAULT_USER = "test_perm"
DEFAULT_PASSWORD = "test123"

LINES = []


def log(msg=""):
    print(msg)
    LINES.append(msg)


def http(method, base, path, token=None, body=None, timeout=15):
    """返回 (http_status, body_dict)"""
    url = base.rstrip("/") + path
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json;charset=UTF-8")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            return r.status, _parse(raw)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        return e.code, _parse(raw)
    except Exception as e:
        return 0, {"_error": str(e)}


def _parse(raw):
    try:
        return json.loads(raw)
    except Exception:
        return {"_raw": raw[:500]}


def login(base, username, password):
    """返回 (token, 说明)"""
    status, cap = http("GET", base, "/captchaImage")
    if status == 0 or cap.get("code") != 200:
        return None, "无法访问 /captchaImage：%s" % str(cap)[:200]

    if cap.get("captchaEnabled", True):
        uuid = cap.get("uuid", "")
        raw = redis_get("captcha_codes:" + uuid)
        if raw is None:
            return None, "Redis 中找不到验证码 %s（2 分钟已过期）" % uuid
        try:
            code = str(json.loads(raw))
        except Exception:
            code = str(raw)
    else:
        uuid, code = "", ""

    status, body = http("POST", base, "/login", body={
        "username": username, "password": password, "code": code, "uuid": uuid,
    })
    if body.get("code") != 200:
        return None, "登录失败：code=%s msg=%s" % (body.get("code"), body.get("msg"))
    token = body.get("token")
    if not token:
        return None, "登录响应中没有 token：%s" % str(body)[:200]
    return token, "登录成功"


def check(name, cond, detail=""):
    tag = "PASS" if cond else "FAIL"
    log("[%s] %s%s" % (tag, name, (" — " + detail) if detail else ""))
    return cond


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=os.getenv("RUOYI_BASE", DEFAULT_BASE))
    ap.add_argument("--user", default=os.getenv("RUOYI_USER", DEFAULT_USER))
    ap.add_argument("--password", default=os.getenv("RUOYI_PASSWORD", DEFAULT_PASSWORD))
    ap.add_argument("--out", default=os.path.join(
        ROOT, "reports", "权限越权验证-%s.txt" % time.strftime("%Y%m%d")))
    args = ap.parse_args()

    log("=" * 60)
    log("TC_ROLE_039 权限越权验证")
    log("执行时间：%s" % time.strftime("%Y-%m-%d %H:%M:%S"))
    log("被测地址：%s" % args.base)
    log("测试账号：%s" % args.user)
    log("=" * 60)

    token, msg = login(args.base, args.user, args.password)
    if not token:
        log("[FAIL] " + msg)
        log("       请确认后端 8080 已启动、MySQL/Redis 正常、账号密码正确。")
        _save(args.out)
        return 1
    log("[INFO] " + msg)
    log("[INFO] Token: 已获取（已脱敏）")

    ok = True

    # 0. 认证有效性对照：/getInfo 只需登录，不需接口权限
    status, info = http("GET", args.base, "/getInfo", token=token)
    perms = info.get("permissions") or []
    ok &= check("Token 有效，能取到当前用户信息", info.get("code") == 200,
                "HTTP %s / code %s" % (status, info.get("code")))
    log("[INFO] 当前账号权限集合（%d 个）：%s" % (len(perms), ", ".join(perms) or "(空)"))

    # 前置校验：账号确实不具备新增/删除权限，否则测的就不是 403
    has_add = any("system:user:add" in str(p) for p in perms)
    has_remove = any("system:user:remove" in str(p) for p in perms)
    ok &= check("账号不含 system:user:add 权限", not has_add,
                "若为 False 说明角色授权配错了，本用例不成立")
    ok &= check("账号不含 system:user:remove 权限", not has_remove)

    # 1. 绕过前端直接新增用户（预期 403）
    log("")
    log("-- 探针 1：POST /system/user（新增用户，写法完全合法）")
    payload = {
        "userName": "fp_403_test",
        "nickName": "越权验证",
        "password": "Test@1234",
        "deptId": 103,
        "phonenumber": "13800000000",
        "email": "fp403@test.com",
        "sex": "0",
        "status": "0",
        "roleIds": [2],
        "postIds": [],
        "remark": "TC_ROLE_039 权限越权验证",
    }
    status, body = http("POST", args.base, "/system/user", token=token, body=payload)
    log("   HTTP %s | body.code=%s | msg=%s" % (status, body.get("code"), body.get("msg")))
    ok &= check("新增接口返回 403（后端拦截）", body.get("code") == 403)
    ok &= check("提示信息含『没有权限』", "没有权限" in str(body.get("msg", "")))
    ok &= check("HTTP 状态码为 200（若依统一封装，看 body.code）", status == 200)
    if body.get("code") == 200:
        log("   [警告] 越权新增成功了！请立即用 admin 在用户管理中删除 fp_403_test")

    # 2. 绕过前端直接删除用户（预期 403）
    log("")
    log("-- 探针 2：DELETE /system/user/999999（删除用户）")
    status, body = http("DELETE", args.base, "/system/user/999999", token=token)
    log("   HTTP %s | body.code=%s | msg=%s" % (status, body.get("code"), body.get("msg")))
    ok &= check("删除接口返回 403（后端拦截）", body.get("code") == 403)
    ok &= check("提示信息含『没有权限』", "没有权限" in str(body.get("msg", "")))

    # 3. 反向对照：401 与 403 的区分（不带 Token 应返回 401）
    log("")
    log("-- 对照：不带 Token 调用同一接口（预期 401，非 403）")
    status, body = http("POST", args.base, "/system/user", token=None, body=payload)
    log("   HTTP %s | body.code=%s | msg=%s" % (status, body.get("code"), body.get("msg")))
    ok &= check("无 Token 时返回 401（证明与 403 可区分）", body.get("code") == 401)

    log("")
    log("=" * 60)
    log("结论：%s" % ("全部符合预期，TC_ROLE_039 结果为 Pass" if ok else
                      "存在不符合预期的项，请按上面 FAIL 行排查"))
    log("=" * 60)
    _save(args.out)
    return 0 if ok else 1


def _save(path):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(LINES) + "\n")
        print("\n日志已保存：%s" % path)
    except Exception as e:
        print("日志保存失败：%s" % e)


if __name__ == "__main__":
    sys.exit(main())
