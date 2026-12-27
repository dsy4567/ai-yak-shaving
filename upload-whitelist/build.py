#!/usr/bin/env python3
"""扫描工作区，按白名单规则生成单文件交互页 index.html。

用法：python3 build.py
规则改动只需改下面的 ENTRIES / GROUPS，然后重跑。
"""

import fnmatch
import json
import os
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "upload-whitelist", "index.html")

# 扫描时直接跳过的目录（第三方版本库、缓存、虚拟环境）
SKIP_DIRS = {".git", ".private", "__pycache__", "node_modules", ".venv", "venv", "frida-venv", ".backup"}

# 文件名含此标记的一律不收录（敏感信息映射表、白名单等）
PRIVATE_MARK = ".private."

GROUPS = [
    ("rev", "逆向 / 安全分析"),
    ("tech", "技术折腾 / 系统"),
    ("archive", "内容整理 / 归档"),
    ("music", "音乐 / 音频"),
    ("personal", "个人数据 / 规划"),
    ("low", "低价值 / 缓存"),
    ("meta", "仓库自身"),
]

VERDICTS = {
    "upload": "建议收录",
    "hold": "待脱敏",
    "skip": "暂不收录",
    "low": "不收录",
}


def S(key, label, patterns, default=False):
    return {"k": key, "label": label, "patterns": patterns, "def": default}


def E(eid, group, verdict, note, subs, title=None, files=None):
    return {
        "id": eid,
        "title": title or eid,
        "group": group,
        "verdict": verdict,
        "note": note,
        "subs": subs,
        "files": files,
    }


ENTRIES = [
    # ── 逆向 / 安全分析：只收结论性报告 ──────────────────────────────
    E("bios-upgrade-ub", "rev", "upload",
      "BIOS 固件静态解析与安全评估。固件本体、字符串 dump 不收录。",
      [S("data", "字符串 / 模块 dump", ["*.txt"]),
       S("script", "解析脚本", ["*.py"]),
       S("doc", "分析报告", ["*.md"], True)]),
    E("gjfzzx-fake", "rev", "upload",
      "伪造版反诈 App 的静态分析。work/ 下的 smali、dex 字符串不入库。",
      [S("data", "dump / smali 文本", ["work/*.txt"]),
       S("script", "探测脚本", ["work/*.py"]),
       S("doc", "分析报告", ["*.md"], True)]),
    E("machinarium-static-analysis", "rev", "upload",
      "《机械迷城》启动器静态分析。提取出的资源目录不收录。",
      [S("other", "提取资源", ["resources/"]),
       S("doc", "分析报告", ["*.md"], True)]),
    E("swf-analysis", "rev", "upload",
      "SWF 游戏逆向笔记。原始 tag 转储、样本与内置的反编译工具不收录。",
      [S("other", "内置 FFDec / flashlib", ["tools/", "logs/"]),
       S("data", "tag 转储", ["*.txt", "*.swf"]),
       S("doc", "分析笔记", ["*.md"], True)]),
    E("osu-analysis", "rev", "upload",
      "osu!lazer 客户端架构分析。官方仓库副本与 AppImage 解包不收录。",
      [S("other", "官方仓库 / AppImage 解包", ["osu/", "appimage/"]),
       S("doc", "技术分析", ["*.md"], True)]),
    E("osu-anticheat", "rev", "upload",
      "官方客户端反作弊与服务端校验分析。osu-web 仓库副本不收录。",
      [S("other", "osu-web 仓库副本", ["osu-web/"]),
       S("script", "IL dump 脚本", ["*.py"]),
       S("doc", "分析报告", ["*.md"], True)]),
    E("autovisor-analysis", "rev", "upload",
      "刷课工具源码分析。上游仓库副本不收录。",
      [S("other", "上游仓库副本", ["repo/"]),
       S("doc", "源码分析", ["*.md"], True)]),
    E("timing-analyzer-analysis", "rev", "upload",
      "BPM 工具逆向。反汇编转储不收录。",
      [S("data", "反汇编转储", ["*.txt"]),
       S("doc", "分析报告", ["*.md"], True)]),
    E("bu-dao-le-pao", "rev", "skip",
      "已决定整篇撤下：除隐私（出口 IP、设备指纹）外，还含厂商接口清单与绕过考勤的可行性结论。",
      [S("other", "APK 解包 / 作弊器", ["extracted/", "budaolepao-cheater/"]),
       S("data", "dex 字符串 dump", ["analysis/*.txt"]),
       S("script", "分析脚本", ["analysis/*.py", "*.sh"]),
       S("doc", "分析文档", ["*.md"])]),
    E("zyzh-apk-analysis", "rev", "hold",
      "在校赛事 App 分析，含学校侧接口与脱壳过程，需脱敏后再说。",
      [S("other", "APK / 重打包 / venv", ["frida-venv/", "*.apk", "repack*", "*.jar"]),
       S("doc", "分析文档", ["*.md"])]),
    E("zyzh-web-analysis", "rev", "hold",
      "竞赛作答页前端拆解，涉及学校系统与考试流量，需脱敏。",
      [S("data", "抓取页面 / 响应头", ["cdn/"]),
       S("doc", "分析文档", ["*.md"])]),
    E("pwn-ret2win", "rev", "upload",
      "ret2win 栈溢出练习笔记与源码。编译产物、payload.bin 不收录。",
      [S("source", "源码", ["*.c", "*.py"], True),
       S("doc", "练习笔记", ["*.md"], True)]),

    # ── 技术折腾 / 系统：文档 + 可复现脚本 ───────────────────────────
    E("随身Wi-Fi", "tech", "low",
      "随身 4G 路由器接口逆向与短信探测，本地保留，不收录。",
      [S("data", "抓包 / 路由页面快照", ["dump/", "live/", "*.html"]),
       S("script", "探测脚本", ["*.py"]),
       S("doc", "探索记录", ["*.md"])]),
    E("usb-4g-modem", "tech", "low",
      "合宙 Air780EX 模块 AT 指令探测，本地保留，不收录。",
      [S("script", "探测脚本", ["*.py"]),
       S("doc", "笔记", ["*.md"])]),
    E("android-hotspot", "tech", "low",
      "adb 控制飞行模式 / 热点的脚本与说明，本地保留，不收录。",
      [S("script", "脚本", ["*.sh"]),
       S("doc", "README", ["*.md"])]),
    E("android-as-webcam", "tech", "upload",
      "手机当作摄像头 / 麦克风的方案与启动脚本。",
      [S("script", "启动脚本", ["*.sh"], True),
       S("doc", "说明", ["*.md"], True)]),
    E("ntp-clock", "tech", "low",
      "对时精度实测与 NTP 方案（抢票场景），本地保留，不收录。",
      [S("script", "探测 / 切换脚本", ["*.py", "*.sh"]),
       S("doc", "实测笔记", ["*.md"])]),
    E("waydroid", "tech", "upload",
      "Debian + Wayland 下 Waydroid 安装与调优。系统镜像与上游脚本副本不收录。",
      [S("other", "系统镜像 / 上游脚本副本", ["images/", "waydroid_script/"]),
       S("script", "安装脚本", ["*.py", "*.sh"], True),
       S("doc", "文档", ["*.md"], True)]),
    E("osu-update", "tech", "upload",
      "osu!lazer 免交互更新脚本。本机 state.json 不收录。",
      [S("other", "本机状态", ["state.json"]),
       S("script", "更新脚本", ["*.py"], True)]),
    E("dev-sidecar-updater", "tech", "low",
      "dev-sidecar deb 重打包自更新脚本，本地自用，始终不同步。",
      [S("script", "更新脚本", ["*.mjs"])]),
    E("doc-repair", "tech", "low",
      "断流导致的 docx/pdf 损坏修复手法，本地保留，不收录。",
      [S("other", "修复产物 / 第三方报告", ["*.docx", "*.pdf", "recovered_parts/"]),
       S("script", "构建脚本", ["*.py"]),
       S("doc", "手法记录", ["*.md"])]),
    E("ustc-speedtest", "tech", "upload",
      "无头 Chrome + CDP 跑测速。浏览器 profile 不收录。",
      [S("other", "Chrome profile", ["profile/"]),
       S("script", "脚本", ["*.py"], True),
       S("doc", "结果", ["*.md"], True)]),
    E("dp-tutorial", "tech", "upload",
      "动态规划交互式讲解页，单文件 HTML，可直接托管。",
      [S("html", "交互页", ["*.html"], True),
       S("doc", "README", ["*.md"], True)]),
    E("slopstrap", "tech", "upload",
      "恶搞 CSS 框架的本地注入实验。构建产物 dist/ 不收录。",
      [S("other", "构建产物", ["dist/"]),
       S("script", "源码 / 服务脚本", ["*.py", "*.js"], True),
       S("html", "演示页", ["*.html"], True),
       S("doc", "README", ["*.md"], True)]),
    E("metered-network", "tech", "upload",
      "Linux 下按流量计费标记的机制与本机响应情况。",
      [S("doc", "笔记", ["*.md"], True)]),
    E("video-merge", "tech", "skip",
      "视频拼接与压缩的本地操作记录，含个人作业视频，不发布。",
      [S("other", "视频与中间文件", ["*.mp4", "*.txt"])]),

    # ── 严格口径：本机设备 / 个人使用习惯相关，暂不收录 ─────────────
    E("iptv", "tech", "skip",
      "严格口径：涉及家庭网络与本机顶盒，暂不收录。",
      [S("data", "分区备份镜像", ["ip108h_backup/"]),
       S("doc", "调试笔记", ["*.md"])]),
    E("MiMouse", "tech", "skip",
      "严格口径：本机外设驱动排查，暂不收录。",
      [S("script", "抓包 / 分析脚本", ["*.py"]),
       S("doc", "探索笔记", ["*.md"])]),
    E("home-luks-auto-unlock", "tech", "skip",
      "严格口径：涉及本机磁盘加密与 U 盘密钥，暂不收录。",
      [S("data", "收集的参考资料", ["refs/"]),
       S("doc", "分析与复现指南", ["*.md"])]),
    E("rime-sync", "tech", "skip",
      "严格口径：含个人词库与个人文件清单，暂不收录。",
      [S("data", "词库 / 文件清单", ["*.txt", "phone/"]),
       S("script", "同步脚本", ["*.sh"]),
       S("doc", "方案说明", ["*.md"])]),
    E("photo-compress", "tech", "skip",
      "严格口径：个人照片处理流程，暂不收录。",
      [S("script", "脚本", ["*.py"]),
       S("doc", "说明", ["*.md"])]),
    E("pc-power-diagnosis", "tech", "skip",
      "严格口径：本机硬件断电诊断，含设备信息，暂不收录。",
      [S("doc", "诊断记录", ["*.md"])]),
    E("bluetooth-dongle", "tech", "upload",
      "USB 蓝牙棒（山寨 CSR8510 克隆）连接不稳定排障记录。第三方补丁仓库副本不收录。",
      [S("doc", "排障记录", ["排障记录.md"], True)]),

    # ── 内容整理 / 归档：只留自写分析与脚本 ─────────────────────────
    E("osu-song-analysis", "music", "upload",
      "单曲分析系列（《灰色鹦鹉》《张士超…》）的谱面、声学、歌词与评论综合研究。音频、抓取数据、谱面解包与图表不收录，只留报告与脚本。",
      [S("data", "音频 / 抓取数据 / 谱面解包",
         ["*/audio/*", "*/data/*", "*/extracted/*", "*/extracted_mania/*",
          "*/extracted_standard/*", "*.mp3", "*.wav", "*.json", "*.csv",
          "*.lrc", "*.yrc", "*.osu", "*.jpg"]),
       S("figure", "分析图表", ["*/charts/*"]),
       S("script", "分析脚本", ["*/scripts/*"], True),
       S("doc", "分析报告", ["*.md"], True)]),
    E("osu-data-analysis", "music", "upload",
      "osu! 游玩数据离线分析：音乐口味、练习曲线、短时凹分与 Realm v24 解析。"
      "原始回放、谱面 dump、在线快照与 data/stats 明细不收录，只留报告与脚本。",
      [S("data", "原始回放 / 谱面 / 在线快照", ["data/"]),
       S("cache", "缓存", ["__pycache__/", "*.pyc"]),
       S("doc", "分析文档", ["docs/*.md"], True),
       S("script", "分析脚本", ["tools/*.py"], True)]),
    E("artist-style-analysis", "music", "upload",
      "歌手曲风 / 声学 / 唱功分析。2GB 音频素材一律不收录，只留 md、脚本与小体积补充材料。",
      [S("data", "音频 / 抓取数据", ["audio/", "*.mp3", "*.wav", "*.json", "*.log"]),
       S("script", "分析脚本", ["*.py", "*.sh", "*.js"], True),
       S("doc", "分析文档", ["*.md"], True),
       S("aux", "原始数据 / 图表", ["*.txt", "*.png"], True)]),
    E("netease-lyrics", "music", "upload",
      "歌词与热评抓取工具 + 自写分析。歌词原文、热评原文不收录。",
      [S("data", "歌词 / 热评原文", ["*.txt"]),
       S("script", "抓取与预览脚本", ["scripts/*.py"], True),
       S("doc", "分析文档", ["*.md"], True)]),
    E("netease-comments-analysis/netease-fandistopia", "music", "upload",
      "《反乌托邦》多版本的评论区分析。原始评论抓取与中间数据不收录。",
      [S("data", "评论抓取原文 / 中间数据", ["*.txt", "*.json", "*.log"]),
       S("script", "抓取脚本", ["*.js"], True),
       S("doc", "分析报告", ["*.md"], True)]),
    E("netease-comments-analysis/netease-huaguduo", "music", "upload",
      "《花骨朵》争议与 litterzy「欠款 / 825」溯源分析。原始评论抓取与中间数据不收录。",
      [S("data", "评论抓取原文 / 中间数据", ["*.txt", "*.json", "*.log"]),
       S("script", "抓取脚本", ["*.py", "*.js"], True),
       S("doc", "分析报告", ["*.md"], True)]),
    E("netease-comments-analysis/netease-yimengqianxiao", "music", "upload",
      "洛天依《一梦千宵》评论抓取与「洛天依×原神联动」言论分析。评论原文与全量数据不收录。",
      [S("data", "评论原文 / 全量数据", ["*.txt", "*.json"]),
       S("script", "抓取与统计脚本", ["scripts/*.js"], True),
       S("doc", "分析文档", ["*.md"], True)]),
    E("music-taste", "music", "upload",
      "个人听歌口味画像。原始流水、rpi-logs、歌单备份、歌词样本与个人候选清单不收录。",
      [S("data", "原始 / 中间数据", ["raw/", "rpi-logs/", "pi_data/", "rpi-tools_dataBackup/"]),
       S("vendor", "第三方项目浅克隆", ["Embeat/"]),
       S("lyrics", "歌词样本", ["lyrics_sample/"]),
       S("report", "对外专题页", ["对外专题.html"], True),
       S("figure", "专题配图", ["assets/*.svg"], True),
       S("html", "个人候选清单", ["*.html"]),
       S("patch", "上游补丁", ["patches/"], True),
       S("script", "分析脚本 / 配置", ["scripts/*.py", "scripts/*.js", "scripts/*.mjs", "scripts/*.cjs", "scripts/*.json", "*.js"], True),
       S("doc", "报告与笔记", ["*.md"], True)]),
    E("2026听歌总结", "music", "upload",
      "听歌口味重启研究。收录 md 文档与抓取脚本，原始数据不收录。",
      [S("data", "官方月报 / 周报 JSON", ["data/"]),
       S("script", "抓取脚本", ["scripts/"], True),
       S("doc", "文档", ["*.md"], True)]),
    E("wang-xuan-zhuan", "archive", "upload",
      "王选资料汇编。转载的媒体原文不收录，只留自写读后与 AI 整理稿。",
      [S("reprint", "转载原文 / 采访汇编", ["新华网-追忆王选/", "王选自述与专访/",
                                        "北京日报-*", "人民网-*", "来自党政机关网站的节选.md"]),
       S("script", "抓取脚本", ["王选自述与专访/*.py", "新华网-追忆王选/*.py"]),
       S("doc", "自写读后 / 整理", ["读后感/", "ai写的*", "ai整理的*"], True)]),
    E("trae-share-archive", "archive", "upload",
      "Trae 会话分享页正文抓取与归档。收录 AI 分析会话记录，原始分享链接已隐去。",
      [S("doc", "会话记录", ["*.md"], True)]),
    E("news", "archive", "low",
      "科技新闻与动态追踪笔记，本地留存，不收录。",
      [S("doc", "新闻笔记", ["*.md"])]),

    # ── 个人数据 / 规划：一律不传 ───────────────────────────────────
    E("career-planning", "personal", "low",
      "职业生涯规划大作业，含本人经历与自我评价，不收录。",
      [S("doc", "文稿 / 审查意见", ["*.md", "*.txt"]),
       S("script", "生成脚本", ["*.py", "*.js"])]),
    E("deepseek-data-analysis", "personal", "low",
      "DeepSeek 历史会话导出的画像分析，含个人对话与数据库，不收录。",
      [S("doc", "分析文档 / 知识库", ["*.md"]),
       S("script", "脚本", ["*.py"]),
       S("html", "看板", ["*.html"])]),
    E("self-taught-code-review", "personal", "low",
      "本人 2020–2025 自学项目复盘，含个人代码仓库快照，不收录。",
      [S("other", "个人仓库快照", ["repos/"]),
       S("doc", "复盘文档", ["*.md"])]),
    E("github-profile-analysis", "personal", "low",
      "GitHub 账号画像分析，含账号与仓库信息，不收录。",
      [S("other", "账号仓库数据", ["repo/"]),
       S("doc", "画像分析", ["*.md"])]),
    E("github-io-evolution", "personal", "upload",
      "GitHub 主页与仓库的演进史分析。",
      [S("doc", "分析文档", ["*.md"], True)]),
    E("travel-analysis", "personal", "low",
      "两地行程账单与导航记录分析，含消费与位置数据，不收录。",
      [S("doc", "分析文档", ["*.md"]),
       S("script", "脚本", ["scripts/*.py"]),
       S("html", "报告页", ["*.html"])]),
    E("class-schedule", "personal", "low",
      "教务课表接口调研，含学号级接口与个人课表，不收录。",
      [S("doc", "接口调研 / 课表", ["*.md"]),
       S("script", "脚本", ["*.py", "*.sh"])]),
    E("军事理论课作业", "personal", "low",
      "大学军事理论课作业，含个人信息，不收录。",
      [S("doc", "作业文稿", ["*.md", "*.txt"])]),

    # ── 低价值 / 缓存 ───────────────────────────────────────────────
    E("ai_image", "low", "low", "空目录，预留位，无内容。",
      [S("all", "全部", ["*"])]),
    E("tools", "tech", "upload",
      "本地工具脚本（Markdown 渲染服务器）可收录；chrome-devtools-mcp、jadx 等第三方副本应从上游获取，默认不勾选。",
      [S("script", "本地脚本", ["serve-md.py"], True),
       S("other", "第三方工具副本", ["chrome-devtools-mcp/", "jadx-1.5.3/"])]),
    E(".screenshots", "low", "low", "空目录（只剩子目录骨架），无可收录文件。",
      [S("all", "全部", ["*"])]),
    E(".trae-html-share-packages", "low", "low", "HTML 分享包的构建产物。",
      [S("all", "全部", ["*"])]),
    E("bili-search.json", "low", "low", "根目录残留的 B 站搜索抓取结果。",
      [S("all", "全部", ["*"])], files=["bili-search.json"]),
    E("class-schedule.zip", "low", "low", "课表目录的打包副本，与 class-schedule/ 重复。",
      [S("all", "全部", ["*"])], files=["class-schedule.zip"]),

    # ── 仓库自身 ────────────────────────────────────────────────────
    E("README.md", "meta", "upload",
      "仓库说明：定位、收录范围与目录索引，不含个人信息。",
      [S("doc", "正文", ["*"], True)], files=["README.md"]),
    E("AGENTS.md", "meta", "upload",
      "维护约定与公开仓库说明；用户画像段落为你确认可公开的内容。",
      [S("doc", "正文", ["*"], True)], files=["AGENTS.md"]),
    E("LICENSE", "meta", "upload",
      "代码许可：MIT 全文，附适用范围说明（仅覆盖脚本与代码）。",
      [S("doc", "全文", ["*"], True)], files=["LICENSE"]),
    E("LICENSE-DOCS", "meta", "upload",
      "文档许可：保留所有权利，附第三方内容与免责说明。",
      [S("doc", "全文", ["*"], True)], files=["LICENSE-DOCS"]),
    E("upload-whitelist", "meta", "upload",
      "本目录：白名单规则、生成器与勾选页，属于工具，可随仓库收录。",
      [S("script", "生成器", ["*.py"], True),
       S("html", "勾选页", ["*.html"], True),
       S("doc", "说明", ["README.md"], True)]),
]

MAX_LIST = 200


def matches(rel, patterns):
    for p in patterns:
        if p.endswith("/"):
            if rel.startswith(p):
                return True
        elif "*" in p or "?" in p:
            if fnmatch.fnmatch(rel, p):
                return True
        elif rel == p:
            return True
    return False


def scan(entry):
    subs = {s["k"]: {"files": [], "size": 0, "n": 0} for s in entry["subs"]}
    others = {"files": [], "size": 0, "n": 0}
    sub_order = entry["subs"]

    if entry["files"]:
        key = sub_order[0]["k"]
        for f in entry["files"]:
            if PRIVATE_MARK in os.path.basename(f):
                continue
            p = os.path.join(ROOT, f)
            if not os.path.isfile(p):
                continue
            sz = os.path.getsize(p)
            subs[key]["files"].append(f)
            subs[key]["size"] += sz
            subs[key]["n"] += 1
    else:
        base = os.path.join(ROOT, entry["id"])
        if os.path.isdir(base):
            for dirpath, dirnames, filenames in os.walk(base):
                dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
                for fn in filenames:
                    if PRIVATE_MARK in fn:
                        continue
                    full = os.path.join(dirpath, fn)
                    if os.path.islink(full):
                        continue
                    try:
                        sz = os.path.getsize(full)
                    except OSError:
                        continue
                    rel = os.path.relpath(full, base).replace(os.sep, "/")
                    for s in sub_order:
                        if matches(rel, s["patterns"]):
                            subs[s["k"]]["files"].append(rel)
                            subs[s["k"]]["size"] += sz
                            subs[s["k"]]["n"] += 1
                            break
                    else:
                        others["files"].append(rel)
                        others["size"] += sz
                        others["n"] += 1

    full_path = entry["files"] is not None
    out = []
    for s in sub_order:
        b = subs[s["k"]]
        if b["n"] == 0:
            continue
        truncated = b["n"] > MAX_LIST
        out.append({
            "k": s["k"],
            "label": s["label"],
            "n": b["n"],
            "size": b["size"],
            "def": s["def"],
            "files": None if truncated else [f if full_path else entry["id"] + "/" + f for f in b["files"]],
        })
    if others["n"]:
        truncated = others["n"] > MAX_LIST
        out.append({
            "k": "other",
            "label": "未归类文件",
            "n": others["n"],
            "size": others["size"],
            "def": False,
            "files": None if truncated else [entry["id"] + "/" + f for f in others["files"]],
        })
    return out


def build_data():
    entries = []
    total = 0
    for e in ENTRIES:
        subs = scan(e)
        total += len(subs)
        entries.append({
            "id": e["id"],
            "title": e["title"],
            "group": e["group"],
            "verdict": e["verdict"],
            "note": e["note"],
            "subs": subs,
        })
    return {
        "generated": date.today().isoformat(),
        "groups": [{"k": k, "label": v} for k, v in GROUPS],
        "verdicts": [{"k": k, "label": v} for k, v in VERDICTS.items()],
        "entries": entries,
    }


TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>上传白名单勾选</title>
<style>
:root{
  --bg:#f6f6f3; --card:#fff; --line:#e2e2dd; --ink:#1d211e; --muted:#6b726c;
  --accent:#2e6b52; --accent-soft:#e8f1ec;
  --upload:#1f6b45; --upload-bg:#e6f2ea;
  --hold:#8a5a12; --hold-bg:#fbf0da;
  --skip:#4a5058; --skip-bg:#eceef0;
  --low:#8a5f5f; --low-bg:#f4eded;
  --shadow:0 1px 2px rgba(20,25,22,.05),0 8px 24px rgba(20,25,22,.04);
}
@media (prefers-color-scheme:dark){
  :root{
    --bg:#141715; --card:#1b1f1c; --line:#2c322d; --ink:#e6e9e5; --muted:#98a09a;
    --accent:#6fbf95; --accent-soft:#1f2d26;
    --upload:#8dd6ae; --upload-bg:#1c2b23;
    --hold:#e0b878; --hold-bg:#2b2318;
    --skip:#a7aeb4; --skip-bg:#23272a;
    --low:#d2a1a1; --low-bg:#2a2020;
    --shadow:0 1px 2px rgba(0,0,0,.3),0 8px 24px rgba(0,0,0,.25);
  }
}
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{
  background:var(--bg); color:var(--ink);
  font:14px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
  padding-bottom:88px;
}
code,.mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.wrap{max-width:1040px;margin:0 auto;padding:0 20px}
header.top{padding:32px 0 8px}
h1{font-size:20px;margin:0 0 6px;letter-spacing:.2px}
.sub{color:var(--muted);margin:0 0 14px;max-width:70ch}
.stats{display:flex;flex-wrap:wrap;gap:8px;font-size:12.5px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:999px;padding:3px 10px;color:var(--muted)}
.stat b{color:var(--ink);font-weight:600}
.toolbar{
  position:sticky;top:0;z-index:20;background:color-mix(in srgb,var(--bg) 88%,transparent);
  backdrop-filter:blur(10px);border-bottom:1px solid var(--line);
  padding:10px 0 10px;margin-top:12px;
}
.trow{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.trow+.trow{margin-top:8px}
input[type=search]{
  flex:1 1 220px;min-width:180px;padding:7px 11px;border-radius:8px;
  border:1px solid var(--line);background:var(--card);color:var(--ink);font-size:13px;
}
input[type=search]:focus{outline:2px solid var(--accent-soft);border-color:var(--accent)}
.chips{display:flex;gap:6px;flex-wrap:wrap}
.chip{
  border:1px solid var(--line);background:var(--card);color:var(--muted);
  border-radius:999px;padding:4px 11px;font-size:12.5px;cursor:pointer;user-select:none;
}
.chip[aria-pressed=true]{background:var(--accent-soft);border-color:var(--accent);color:var(--accent);font-weight:600}
.spacer{flex:1}
button{
  font:inherit;font-size:13px;border-radius:8px;padding:6px 13px;cursor:pointer;
  border:1px solid var(--line);background:var(--card);color:var(--ink);
}
button:hover{border-color:var(--muted)}
button.primary{background:var(--accent);border-color:var(--accent);color:#fff}
@media (prefers-color-scheme:dark){button.primary{color:#0f1411}}
main{padding:18px 0 40px;display:flex;flex-direction:column;gap:12px}
.entry{
  background:var(--card);border:1px solid var(--line);border-radius:12px;
  padding:14px 16px;box-shadow:var(--shadow);transition:border-color .15s;
}
.entry.on{border-left:3px solid var(--accent)}
.entry.hidden{display:none}
.ehead{display:flex;align-items:center;gap:11px}
.ehead input[type=checkbox]{width:16px;height:16px;accent-color:var(--accent);cursor:pointer;flex:none;margin:0}
.etitle{display:flex;align-items:baseline;gap:9px;flex-wrap:wrap;min-width:0}
.ename{font-weight:650;font-size:14.5px;letter-spacing:.2px}
.ename .slash{color:var(--muted);font-weight:400}
.badge{font-size:11.5px;padding:1px 8px;border-radius:999px;font-weight:600;white-space:nowrap}
.b-upload{color:var(--upload);background:var(--upload-bg)}
.b-hold{color:var(--hold);background:var(--hold-bg)}
.b-skip{color:var(--skip);background:var(--skip-bg)}
.b-low{color:var(--low);background:var(--low-bg)}
.esize{margin-left:auto;color:var(--muted);font-size:12px;white-space:nowrap;font-variant-numeric:tabular-nums}
.note{color:var(--muted);font-size:12.5px;margin:6px 0 0 27px}
.subs{margin:9px 0 0 27px;display:flex;flex-direction:column;gap:1px}
.sub{display:flex;align-items:center;gap:9px;padding:3px 6px;border-radius:6px;cursor:pointer}
.sub:hover{background:var(--accent-soft)}
.sub input{width:14px;height:14px;accent-color:var(--accent);cursor:pointer;margin:0;flex:none}
.slabel{font-size:13px}
.scount{color:var(--muted);font-size:11.5px;margin-left:auto;font-variant-numeric:tabular-nums}
.sfile{font-size:11.5px;color:var(--muted);font-family:ui-monospace,Menlo,monospace}
.empty{color:var(--muted);font-size:12.5px;margin:8px 0 0 27px}
footer.bar{
  position:fixed;left:0;right:0;bottom:0;z-index:30;
  background:color-mix(in srgb,var(--card) 92%,transparent);backdrop-filter:blur(12px);
  border-top:1px solid var(--line);padding:11px 0;
}
.bar .wrap{display:flex;align-items:center;gap:14px}
#sum{font-size:13px;color:var(--muted);font-variant-numeric:tabular-nums}
#sum b{color:var(--ink);font-size:15px}
#sum .warn{color:var(--hold)}
.modal{position:fixed;inset:0;z-index:50;background:rgba(15,18,16,.42);display:flex;align-items:center;justify-content:center;padding:20px}
.modal[hidden]{display:none}
.sheet{background:var(--card);border:1px solid var(--line);border-radius:14px;width:min(860px,100%);max-height:86vh;display:flex;flex-direction:column;box-shadow:0 24px 64px rgba(0,0,0,.28)}
.sheet header{display:flex;align-items:center;gap:8px;padding:13px 16px;border-bottom:1px solid var(--line)}
.sheet h2{font-size:15px;margin:0}
.sheet .grow{flex:1}
#out{
  flex:1;min-height:320px;resize:vertical;border:0;border-radius:0;
  padding:14px 16px;background:transparent;color:var(--ink);
  font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12.5px;line-height:1.65;
}
#out:focus{outline:none}
.sheet footer{border-top:1px solid var(--line);padding:10px 16px;color:var(--muted);font-size:12px}
</style>
</head>
<body>
<div class="wrap">
  <header class="top">
    <h1>上传白名单勾选</h1>
    <p class="sub">默认勾选即初判结论，只需改动你不同意的地方。勾完点右下角「生成清单」，复制后回传给我。</p>
    <div class="stats" id="stats"></div>
  </header>
</div>

<div class="toolbar">
  <div class="wrap">
    <div class="trow">
      <input type="search" id="q" placeholder="搜索目录、子项或文件名…">
      <div class="chips" id="gchips"></div>
    </div>
    <div class="trow">
      <div class="chips" id="vchips"></div>
      <div class="spacer"></div>
      <button id="btnReset">恢复建议</button>
      <button id="btnAll">全选</button>
      <button id="btnNone">全不选</button>
    </div>
  </div>
</div>

<div class="wrap"><main id="list"></main></div>

<footer class="bar">
  <div class="wrap">
    <div id="sum"></div>
    <div class="spacer"></div>
    <button class="primary" id="btnGen">生成清单</button>
  </div>
</footer>

<div class="modal" id="modal" hidden>
  <div class="sheet">
    <header>
      <h2>上传清单</h2>
      <div class="grow"></div>
      <button id="btnMode">切换为纯路径</button>
      <button class="primary" id="btnCopy">复制</button>
      <button id="btnClose">关闭</button>
    </header>
    <textarea id="out" readonly spellcheck="false"></textarea>
    <footer id="hint"></footer>
  </div>
</div>

<script>
const DATA = __DATA_JSON__;
const LS = "upload-whitelist-v1";

const el = (t, c, txt) => { const n = document.createElement(t); if (c) n.className = c; if (txt != null) n.textContent = txt; return n; };
const fmtSize = b => b >= 1048576 ? (b/1048576).toFixed(1) + " MB" : b >= 1024 ? Math.round(b/1024) + " KB" : b + " B";
const fmtNum = n => n.toLocaleString("zh-CN");

function defaults() {
  const s = {};
  DATA.entries.forEach(e => { s[e.id] = e.subs.filter(x => x.def).map(x => x.k); });
  return s;
}

function loadState() {
  const d = defaults();
  try {
    const raw = localStorage.getItem(LS);
    if (!raw) return d;
    const saved = JSON.parse(raw);
    DATA.entries.forEach(e => {
      const v = saved[e.id];
      if (Array.isArray(v)) d[e.id] = v.filter(k => e.subs.some(s => s.k === k));
    });
  } catch (_) {}
  return d;
}

let sel = loadState();
const persist = () => { try { localStorage.setItem(LS, JSON.stringify(sel)); } catch (_) {} };
const has = (id, k) => sel[id].includes(k);

const subIndex = {};
DATA.entries.forEach(e => { subIndex[e.id] = {}; e.subs.forEach(s => subIndex[e.id][s.k] = s); });

const nodes = {};
let filtGroup = "all", filtVerdict = "all", query = "";

function buildList() {
  const list = document.getElementById("list");
  DATA.entries.forEach(e => {
    const card = el("section", "entry");
    card.dataset.id = e.id;
    card.dataset.group = e.group;
    card.dataset.verdict = e.verdict;

    const head = el("div", "ehead");
    const master = el("input"); master.type = "checkbox"; master.title = "整条目开关";
    master.dataset.id = e.id;
    const title = el("div", "etitle");
    title.appendChild(el("span", "ename", e.id + (e.files ? "" : "/")));
    const badge = el("span", "badge b-" + e.verdict, (DATA.verdicts.find(v => v.k === e.verdict) || {}).label || e.verdict);
    title.appendChild(badge);
    const size = el("div", "esize");
    head.append(master, title, size);

    const note = el("p", "note", e.note);
    const subs = el("div", "subs");
    const subNodes = {};
    e.subs.forEach(s => {
      const lab = el("label", "sub");
      const cb = el("input"); cb.type = "checkbox";
      cb.dataset.id = e.id; cb.dataset.k = s.k;
      const nm = el("span", "slabel", s.label);
      const cnt = el("span", "scount", fmtNum(s.n) + " 个文件 · " + fmtSize(s.size));
      lab.append(cb, nm, cnt);
      subs.appendChild(lab);
      subNodes[s.k] = cb;
    });
    if (!e.subs.length) subs.appendChild(el("div", "empty", "（没有可收录的文件）"));

    card.append(head, note, subs);
    list.appendChild(card);
    nodes[e.id] = { card, master, size, subs: subNodes };
  });
  Object.values(nodes).forEach(n => {
    n.master.addEventListener("change", () => {
      const id = n.master.dataset.id;
      sel[id] = n.master.checked ? Object.keys(n.subs) : [];
      sync();
    });
    Object.entries(n.subs).forEach(([k, cb]) => {
      cb.addEventListener("change", () => {
        const id = cb.dataset.id;
        sel[id] = Object.keys(n.subs).filter(kk => nodes[id].subs[kk].checked);
        sync();
      });
    });
  });
}

function sync() {
  let nEntry = 0, nFile = 0, nSize = 0;
  DATA.entries.forEach(e => {
    const n = nodes[e.id];
    const keys = sel[e.id];
    Object.entries(n.subs).forEach(([k, cb]) => { cb.checked = keys.includes(k); });
    const allOn = e.subs.length > 0 && keys.length === e.subs.length;
    const some = keys.length > 0;
    n.master.checked = allOn;
    n.master.indeterminate = some && !allOn;
    n.card.classList.toggle("on", some);
    let f = 0, s = 0;
    keys.forEach(k => { const sub = subIndex[e.id][k]; if (sub) { f += sub.n; s += sub.size; } });
    n.size.textContent = some ? fmtNum(f) + " 文件 · " + fmtSize(s) : "未勾选";
    if (some) { nEntry++; nFile += f; nSize += s; }
  });
  const warn = nSize > 20 * 1048576 ? ' <span class="warn">（体积偏大，确认没有误勾素材）</span>' : "";
  document.getElementById("sum").innerHTML =
    "已选 <b>" + nEntry + "</b> 条目 · <b>" + fmtNum(nFile) + "</b> 文件 · <b>" + fmtSize(nSize) + "</b>" + warn;
  renderStats();
  persist();
}

function renderStats() {
  const box = document.getElementById("stats");
  box.innerHTML = "";
  const byV = {};
  DATA.entries.forEach(e => { byV[e.verdict] = (byV[e.verdict] || 0) + 1; });
  const total = el("span", "stat");
  total.innerHTML = "共 <b>" + DATA.entries.length + "</b> 个条目";
  box.appendChild(total);
  DATA.verdicts.forEach(v => {
    const s = el("span", "stat");
    s.innerHTML = v.label + " <b>" + (byV[v.k] || 0) + "</b>";
    box.appendChild(s);
  });
  const sel0 = el("span", "stat");
  const picked = DATA.entries.filter(e => (e.subs.filter(s => s.def).length) > 0).length;
  sel0.innerHTML = "默认勾选 <b>" + picked + "</b> 个";
  box.appendChild(sel0);
}

function applyFilter() {
  const q = query.trim().toLowerCase();
  let shown = 0;
  DATA.entries.forEach(e => {
    const n = nodes[e.id];
    let ok = (filtGroup === "all" || e.group === filtGroup) &&
             (filtVerdict === "all" || e.verdict === filtVerdict);
    if (ok && q) {
      const hay = [e.id, e.note].concat(e.subs.map(s => s.label)).join(" ").toLowerCase();
      ok = hay.includes(q);
    }
    n.card.classList.toggle("hidden", !ok);
    if (ok) shown++;
  });
  document.getElementById("sum").dataset.shown = shown;
}

function chipRow(container, items, cur, onPick) {
  container.innerHTML = "";
  const mk = (k, label) => {
    const b = el("button", "chip", label);
    b.dataset.k = k;
    b.setAttribute("aria-pressed", String(k === cur));
    b.addEventListener("click", () => onPick(k));
    container.appendChild(b);
  };
  mk("all", "全部");
  items.forEach(i => mk(i.k, i.label));
}

function initFilters() {
  chipRow(document.getElementById("gchips"), DATA.groups, filtGroup, k => {
    filtGroup = k;
    initFilters();
    applyFilter();
  });
  chipRow(document.getElementById("vchips"), DATA.verdicts, filtVerdict, k => {
    filtVerdict = k;
    initFilters();
    applyFilter();
  });
}

function generate() {
  const groupMode = mode === "group";
  const picked = DATA.entries.filter(e => sel[e.id].length);
  const lines = [];
  let nFile = 0, nSize = 0;
  picked.forEach(e => sel[e.id].forEach(k => { const s = subIndex[e.id][k]; nFile += s.n; nSize += s.size; }));

  if (groupMode) {
    lines.push("上传清单 · " + DATA.generated);
    lines.push("共 " + picked.length + " 条目 / " + nFile + " 文件 / " + fmtSize(nSize));
    lines.push("");
    DATA.groups.forEach(g => {
      const es = picked.filter(e => e.group === g.k);
      if (!es.length) return;
      lines.push("## " + g.label);
      es.forEach(e => {
        sel[e.id].forEach(k => {
          const s = subIndex[e.id][k];
          lines.push("### " + e.id + " — " + s.label + "（" + s.n + " 文件）");
          if (s.files) s.files.forEach(f => lines.push("- " + f));
          else lines.push("- （" + s.n + " 个文件，未展开）");
        });
      });
      lines.push("");
    });
  } else {
    picked.forEach(e => sel[e.id].forEach(k => {
      const s = subIndex[e.id][k];
      if (s.files) s.files.forEach(f => lines.push(f));
    }));
  }
  document.getElementById("out").value = lines.join("\n");
  document.getElementById("hint").textContent = groupMode
    ? "分组格式：包含条目分组与子项说明，便于我核对。"
    : "纯路径格式：每行一个文件，可直接喂给 tar -T 或 rsync --files-from。";
}

let mode = "group";
document.getElementById("btnMode").addEventListener("click", () => {
  mode = mode === "group" ? "paths" : "group";
  document.getElementById("btnMode").textContent = mode === "group" ? "切换为纯路径" : "切换为分组清单";
  generate();
});

document.getElementById("btnGen").addEventListener("click", () => {
  generate();
  document.getElementById("modal").hidden = false;
});
document.getElementById("btnClose").addEventListener("click", () => { document.getElementById("modal").hidden = true; });
document.getElementById("modal").addEventListener("click", ev => { if (ev.target.id === "modal") ev.target.hidden = true; });

document.getElementById("btnCopy").addEventListener("click", async () => {
  const ta = document.getElementById("out");
  const btn = document.getElementById("btnCopy");
  try {
    await navigator.clipboard.writeText(ta.value);
  } catch (_) {
    ta.removeAttribute("readonly"); ta.select(); document.execCommand("copy"); ta.setAttribute("readonly", "");
  }
  btn.textContent = "已复制";
  setTimeout(() => { btn.textContent = "复制"; }, 1200);
});

document.getElementById("btnReset").addEventListener("click", () => { sel = defaults(); sync(); });
document.getElementById("btnAll").addEventListener("click", () => {
  DATA.entries.forEach(e => { sel[e.id] = e.subs.map(s => s.k); });
  sync();
});
document.getElementById("btnNone").addEventListener("click", () => {
  DATA.entries.forEach(e => { sel[e.id] = []; });
  sync();
});
document.getElementById("q").addEventListener("input", ev => { query = ev.target.value; applyFilter(); });

buildList();
initFilters();
applyFilter();
sync();
</script>
</body>
</html>
"""


def main():
    data = build_data()
    html = TEMPLATE.replace("__DATA_JSON__", json.dumps(data, ensure_ascii=False))
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(html)
    n_subs = sum(len(e["subs"]) for e in data["entries"])
    print("wrote", OUT)
    print("entries=%d subs=%d size=%.1f KB" % (len(data["entries"]), n_subs, os.path.getsize(OUT) / 1024))


if __name__ == "__main__":
    main()
