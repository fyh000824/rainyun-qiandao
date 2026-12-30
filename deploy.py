#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
雨云签到 GitHub Actions 全自动部署
令牌从环境变量 GITHUB_TOKEN 读取，不写入脚本。
流程：校验令牌 -> Fork LeapYa/Rainyun-Qiandao -> 等待就绪 -> 写入 Secrets -> 启用 workflow -> 手动触发一次 -> 轮询运行状态。
"""
import os, sys, time, json, base64, urllib.request, urllib.error

import nacl.public

API = "httpsapi.github.com"  # placeholder, replaced below
API = "https://api.github.com"
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
SRC_OWNER = "LeapYa"
SRC_REPO = "Rainyun-Qiandao"
WORKFLOW = "daily-checkin.yml"

# 雨云账号（实测登录有效）
SECRETS = {
    "RAINYUN_USERNAME": "18736148470",
    "RAINYUN_PASSWORD": "fyh18736148470",
    "RAINYUN_ACCOUNT_LABELS": "雨云主号",
    # Bark 推送（复用既有 Bark 设备码）
    "WEBHOOK_URL": "https://api.day.app/5JUA4LkHRhW3gRQ85JV5t4",
    "WEBHOOK_BODY": '{"title":"$title","body":"$content"}',
}

def req(method, path, body=None, expect=(200, 201, 204)):
    url = API + path
    data = None
    headers = {
        "Authorization": f"Bearer {TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    r = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            raw = resp.read().decode("utf-8", "replace")
            code = resp.status
            return code, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        print(f"[HTTP {e.code}] {method} {path}\n{raw[:500]}", flush=True)
        raise
    except Exception as e:
        print(f"[ERR] {method} {path}: {e}", flush=True)
        raise

def enc_secret(public_key, value: str) -> str:
    box = nacl.public.SealedBox(nacl.public.PublicKey(base64.b64decode(public_key)))
    return base64.b64encode(box.encrypt(value.encode())).decode()

def main():
    if not TOKEN:
        sys.exit("缺少 GITHUB_TOKEN 环境变量")

    code, me = req("GET", "/user")
    me_login = me["login"]
    print(f"✅ 令牌有效，GitHub 账号: {me_login}", flush=True)

    # 1. Fork
    print(f"🔄 Fork {SRC_OWNER}/{SRC_REPO} ...", flush=True)
    code, fork = req("POST", f"/repos/{SRC_OWNER}/{SRC_REPO}/fork", {})
    fork_name = fork.get("name", SRC_REPO)
    dest = f"{me_login}/{fork_name}"

    # 等待 fork 仓库在 fork 账号下就绪（GitHub fork 可能异步）
    for i in range(15):
        time.sleep(3)
        code, info = req("GET", f"/repos/{dest}")
        if code == 200:
            print(f"✅ Fork 就绪: {dest}", flush=True)
            break
    else:
        sys.exit("Fork 仓库未在超时内就绪")

    # 2. 读取加密公钥并写入 Secrets
    code, pub = req("GET", f"/repos/{dest}/actions/secrets/public-key")
    public_key = pub["key"]
    for name, value in SECRETS.items():
        enc = enc_secret(public_key, value)
        req("PUT", f"/repos/{dest}/actions/secrets/{name}", {"encrypted_value": enc, "key_id": pub["key_id"]})
        print(f"🔑 Secret 已写入: {name}", flush=True)

    # 3. 启用 workflow（fork 后可能默认禁用）
    req("POST", f"/repos/{dest}/actions/workflows/{WORKFLOW}/enable")
    print("✅ workflow 已启用", flush=True)

    # 4. 手动触发一次
    req("POST", f"/repos/{dest}/actions/workflows/{WORKFLOW}/dispatches", {"ref": "main"})
    print("🚀 已触发签到，等待 Actions 运行...", flush=True)

    # 5. 轮询最近一次 run
    run_id = None
    for i in range(20):
        time.sleep(8)
        code, runs = req("GET", f"/repos/{dest}/actions/runs?per_page=1")
        items = runs.get("workflow_runs", [])
        if items:
            run_id = items[0]["id"]
            status = items[0]["status"]
            print(f"   run #{items[0]['run_number']} 状态: {status}", flush=True)
            if status == "completed":
                break
    print(f"\n仓库: https://github.com/{dest}")
    print(f"运行记录: https://github.com/{dest}/actions")
    if run_id:
        print(f"日志: https://github.com/{dest}/actions/runs/{run_id}")

if __name__ == "__main__":
    main()
