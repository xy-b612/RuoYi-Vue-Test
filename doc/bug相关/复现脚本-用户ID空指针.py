# -*- coding: utf-8 -*-
"""复现若依 500 空指针缺陷：GET /system/user/{id} 传入不存在的用户 ID"""
import json
import os
import time
import requests

BASE = 'http://localhost:8080'
LOG = 'RuoYi-Vue/ruoyi-backend.log'
token = open('_token.txt', encoding='utf-8').read().strip()
H = {'Authorization': 'Bearer ' + token}


def log_size():
    return os.path.getsize(LOG) if os.path.exists(LOG) else 0


def call(path):
    r = requests.get(BASE + path, headers=H, timeout=15)
    try:
        body = r.json()
    except Exception:
        body = {'_raw': r.text[:300]}
    return r.status_code, body


print('=' * 60)
print('第 1 步：查询用户列表，取一个【存在的】用户 ID')
print('=' * 60)
s, d = call('/system/user/list?pageNum=1&pageSize=1')
rows = d.get('rows', [])
valid_id = rows[0]['userId'] if rows else 1
print('HTTP:', s, '| code:', d.get('code'))
print('取到存在的用户ID:', valid_id)

print()
print('=' * 60)
print('第 2 步：查询【存在的】用户 -> 作为对照组')
print('=' * 60)
s1, d1 = call('/system/user/%d' % valid_id)
print('HTTP:', s1, '| code:', d1.get('code'), '| msg:', d1.get('msg'))
print('data.userName:', (d1.get('data') or {}).get('userName'))

print()
print('=' * 60)
print('第 3 步：查询【不存在的】用户 ID -> 预期应返回友好提示')
print('=' * 60)
before = log_size()
t0 = time.time()
s2, d2 = call('/system/user/999999')
elapsed = time.time() - t0
print('HTTP:', s2, '(耗时 %.2fs)' % elapsed)
print('返回体:', json.dumps(d2, ensure_ascii=False)[:600])

print()
print('=' * 60)
print('第 4 步：后端日志里新增的异常堆栈')
print('=' * 60)
time.sleep(1)
size = log_size()
with open(LOG, 'rb') as f:
    f.seek(before)
    new_log = f.read(size - before).decode('utf-8', errors='replace')
lines = [l for l in new_log.splitlines() if l.strip()]
for l in lines[:40]:
    print(l)
