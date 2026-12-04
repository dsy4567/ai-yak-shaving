#!/usr/bin/env python3
"""Tiny CDP driver for the isolated headless Chrome on :9333.

Usage:
  python3 cdp.py goto <url>
  python3 cdp.py eval '<js expression>'
  python3 cdp.py shot <out.png>
"""
import asyncio, base64, json, sys, urllib.parse, urllib.request
import websockets

PORT = 9333


def http(path, method="GET"):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", method=method)
    with urllib.request.urlopen(req) as r:
        body = r.read().decode()
    return json.loads(body) if body.strip() else {}


async def get_session():
    pages = [p for p in http("/json/list") if p["type"] == "page"]
    page = pages[0]
    ws = await websockets.connect(http("/json/version")["webSocketDebuggerUrl"],
                                  max_size=200 * 1024 * 1024)
    await ws.send(json.dumps({"id": 1, "method": "Target.attachToTarget",
                              "params": {"targetId": page["id"], "flatten": True}}))
    while True:
        d = json.loads(await ws.recv())
        if d.get("id") == 1:
            sid = d["result"]["sessionId"]
            break
    holder = {"n": 1}

    async def cmd(method, params=None, timeout=180):
        holder["n"] += 1
        await ws.send(json.dumps({"id": holder["n"], "method": method,
                                  "params": params or {}, "sessionId": sid}))
        while True:
            d = json.loads(await asyncio.wait_for(ws.recv(), timeout=timeout))
            if d.get("id") == holder["n"]:
                if "error" in d:
                    raise RuntimeError(f"{method}: {d['error']}")
                return d.get("result", {})

    await cmd("Page.enable")
    await cmd("Runtime.enable")
    return cmd, ws


async def main():
    cmd, ws = await get_session()
    action = sys.argv[1]
    if action == "goto":
        await cmd("Page.navigate", {"url": sys.argv[2]})
        await asyncio.sleep(float(sys.argv[3]) if len(sys.argv) > 3 else 6)
        r = await cmd("Runtime.evaluate", {"expression": "JSON.stringify({url:location.href,title:document.title,text:document.body.innerText.slice(0,3000)})", "returnByValue": True})
        print(r["result"]["value"])
    elif action == "eval":
        expr = open(sys.argv[2]).read() if sys.argv[2].endswith(".js") else sys.argv[2]
        r = await cmd("Runtime.evaluate", {"expression": expr, "returnByValue": True,
                                           "awaitPromise": True, "userGesture": True})
        if "exceptionDetails" in r:
            print("EXCEPTION:", json.dumps(r["exceptionDetails"])[:1000])
        else:
            print(json.dumps(r["result"].get("value"), ensure_ascii=False, indent=1))
    elif action == "shot":
        r = await cmd("Page.captureScreenshot", {"format": "png"})
        open(sys.argv[2], "wb").write(base64.b64decode(r["data"]))
        print("saved", sys.argv[2])
    await ws.close()


asyncio.run(main())
