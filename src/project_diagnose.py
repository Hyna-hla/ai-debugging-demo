#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Demo 3 / 项目问题诊断器 (Project Investigator)
----------------------------------------------
输入 : 一个项目压缩包 project.zip (或一个项目目录)
流程 : 解包 -> 扫描结构/语言 -> 解析依赖 -> 识别入口 -> 静态检查错误 -> Investigation Report
用法 :
    python project_diagnose.py <project.zip | project-dir> [-o report.md]
依赖 : 仅 Python 标准库
"""

import argparse
import json
import py_compile
import re
import sys
import tempfile
import zipfile
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

# ---------------------------------------------------------------- 规则表 ----
LANG_BY_EXT = {
    ".py": "Python", ".js": "JavaScript", ".jsx": "JavaScript", ".ts": "TypeScript",
    ".tsx": "TypeScript", ".java": "Java", ".go": "Go", ".rs": "Rust",
    ".html": "HTML", ".css": "CSS", ".sql": "SQL", ".sh": "Shell",
    ".yml": "YAML", ".yaml": "YAML", ".md": "Markdown",
}
DEP_FILES = {
    "requirements.txt": "Python", "pyproject.toml": "Python", "Pipfile": "Python",
    "package.json": "Node.js", "yarn.lock": "Node.js", "package-lock.json": "Node.js", "pnpm-lock.yaml": "Node.js",
    "pom.xml": "Java(Maven)", "build.gradle": "Java(Gradle)",
    "go.mod": "Go", "Cargo.toml": "Rust", "Gemfile": "Ruby", "composer.json": "PHP",
}
ENTRY_CANDIDATES = [
    "main.py", "app.py", "run.py", "manage.py", "__main__.py", "wsgi.py", "asgi.py",
    "index.js", "server.js", "main.js", "app.js", "bin/www",
    "Main.java", "main.go",
]
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".idea", ".mypy_cache", "target"}

SECRET_RE = re.compile(r"(?i)(api[_-]?key|secret|password|passwd|token)\s*[=:]\s*['\"][^'\"]{4,}['\"]")
TODO_RE = re.compile(r"(#|//|/\*)\s*(TODO|FIXME|HACK|XXX)\b")
CONFLICT_RE = re.compile(r"^(<<<<<<<|=======|>>>>>>>)")


def iter_source_files(root: Path):
    for p in root.rglob("*"):
        if p.is_dir():
            continue
        if any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        yield p


# ----------------------------------------------------------- 依赖解析 --------
def parse_requirements(text):
    deps = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("-"):
            continue
        name = re.split(r"[=<>!~\[]", line, maxsplit=1)[0].strip()
        pinned = bool(re.search(r"==\s*\d", line))
        deps.append((name, "pinned" if pinned else "unpinned"))
    return deps


def parse_package_json(text):
    data = json.loads(text)
    deps = {}
    for sec in ("dependencies", "devDependencies"):
        for k, v in (data.get(sec) or {}).items():
            deps[k] = v
    scripts = data.get("scripts", {}) or {}
    main = data.get("main")
    start = scripts.get("start")
    return deps, {"main": main, "start": start, "scripts": list(scripts)}


def parse_go_mod(text):
    deps = re.findall(r"^\s*([\w./-]+)\s+v[\d.]+", text, re.M)
    return [(d, "pinned") for d in dict.fromkeys(deps)]


def parse_cargo(text):
    block = re.search(r"\[dependencies\](.*?)(?:\n\[|\Z)", text, re.S)
    if not block:
        return []
    return [(l.split("=")[0].strip(), "pinned") for l in block.group(1).splitlines() if "=" in l]


def parse_pom(text):
    arts = re.findall(r"<artifactId>([^<]+)</artifactId>", text)
    # 第一个通常是项目自身
    return [(a, "declared") for a in arts[1:]]


# ----------------------------------------------------------- 静态检查 --------
def scan_python(path: Path, rel: str, issues):
    # 1) 真正用解释器做语法编译检查
    try:
        py_compile.compile(str(path), doraise=True)
    except py_compile.PyCompileError as e:
        msg = str(e).splitlines()
        issues.append(("CRITICAL", "syntax_error", rel, msg[-1] if msg else "语法错误"))
    # 2) 轻量规则
    for i, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if re.match(r"\s*except\s*:\s*($|#)", line):
            issues.append(("MEDIUM", "bare_except", f"{rel}:{i}", line.strip()))
        if re.search(r"\beval\s*\(", line):
            issues.append(("HIGH", "eval_usage", f"{rel}:{i}", line.strip()))
        if SECRET_RE.search(line):
            issues.append(("HIGH", "hardcoded_secret", f"{rel}:{i}", line.strip()[:80]))
        m = TODO_RE.search(line)
        if m:
            issues.append(("LOW", "todo", f"{rel}:{i}", line.strip()[:80]))


def scan_js_like(path: Path, rel: str, issues):
    for i, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if re.search(r"[^=!<>]==[^=]", line):
            issues.append(("LOW", "loose_equality", f"{rel}:{i}", line.strip()[:80]))
        if re.search(r"\bconsole\.log\s*\(", line):
            issues.append(("LOW", "debug_console", f"{rel}:{i}", line.strip()[:80]))
        if SECRET_RE.search(line):
            issues.append(("HIGH", "hardcoded_secret", f"{rel}:{i}", line.strip()[:80]))
        if TODO_RE.search(line):
            issues.append(("LOW", "todo", f"{rel}:{i}", line.strip()[:80]))


def scan_generic(path: Path, rel: str, issues):
    for i, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if CONFLICT_RE.match(line):
            issues.append(("HIGH", "merge_conflict", f"{rel}:{i}", line.strip()))


# ----------------------------------------------------------- 主扫描 ----------
def diagnose(root: Path):
    files = list(iter_source_files(root))
    lang_counter = Counter()
    dep_inventory = {}       # ecosystem -> list[(name, mark)]
    meta = {}
    entries = []
    issues = []
    lockfiles = []

    name_set = {p.name.lower() for p in files}

    for p in files:
        rel = str(p.relative_to(root)).replace("\\", "/")
        ext = p.suffix.lower()
        if ext in LANG_BY_EXT:
            lang_counter[LANG_BY_EXT[ext]] += 1
        base = p.name

        if base in DEP_FILES:
            eco = DEP_FILES[base]
            try:
                txt = p.read_text(encoding="utf-8", errors="replace")
                if base == "requirements.txt":
                    dep_inventory.setdefault(eco, []).extend(parse_requirements(txt))
                    unpinned = [n for n, m in parse_requirements(txt) if m == "unpinned"]
                    if unpinned:
                        issues.append(("MEDIUM", "unpinned_dependency", "requirements.txt",
                                       f"{len(unpinned)} 个依赖未锁定版本: {', '.join(unpinned[:6])}"))
                elif base == "package.json":
                    deps, pj = parse_package_json(txt)
                    dep_inventory.setdefault(eco, []).extend([(k, v) for k, v in deps.items()])
                    meta["package_json"] = pj
                    if not pj.get("start"):
                        issues.append(("MEDIUM", "missing_start_script", "package.json",
                                       "未定义 scripts.start，他人难以一键启动"))
                elif base == "go.mod":
                    dep_inventory.setdefault(eco, []).extend(parse_go_mod(txt))
                elif base == "Cargo.toml":
                    dep_inventory.setdefault(eco, []).extend(parse_cargo(txt))
                elif base == "pom.xml":
                    dep_inventory.setdefault(eco, []).extend(parse_pom(txt))
                if "lock" in base:
                    lockfiles.append(base)
            except Exception as e:  # noqa
                issues.append(("LOW", "parse_skipped", rel, f"依赖文件解析失败: {e}"))

        # 入口识别
        if base in ENTRY_CANDIDATES:
            entries.append(rel)
        low = rel.lower()
        if low.endswith("dockerfile") or base == "Dockerfile":
            for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if re.match(r"\s*(CMD|ENTRYPOINT)", line):
                    entries.append(f"{rel}:{i}  ->  {line.strip()}")

        # 静态检查
        if ext == ".py":
            scan_python(p, rel, issues)
        elif ext in (".js", ".jsx", ".ts", ".tsx"):
            scan_js_like(p, rel, issues)
        scan_generic(p, rel, issues)

    # package.json 的 main 也算入口
    pj = meta.get("package_json") or {}
    if pj.get("main"):
        entries.append(f"package.json main -> {pj['main']}")
    if pj.get("start"):
        entries.append(f"npm start -> {pj['start']}")

    if not entries:
        issues.append(("HIGH", "no_entry_point", "-", "未识别到任何常见入口文件(main/index/server/Dockerfile)"))
    if not dep_inventory:
        issues.append(("MEDIUM", "no_manifest", "-", "未发现依赖清单文件，构建方式不明确"))
    if not lockfiles and ("Node.js" in dep_inventory or "Python" in dep_inventory):
        issues.append(("LOW", "no_lockfile", "-", "缺少 lock 文件，依赖版本不可复现"))

    return {
        "files": files, "langs": lang_counter, "deps": dep_inventory,
        "entries": sorted(set(entries)), "issues": issues,
    }


SEV_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
ADVICE = {
    "syntax_error": "存在无法解释/编译的源码，优先修复后项目才能运行，用解释器逐个复现。",
    "bare_except": "裸 except 会吞掉真实异常，改为捕获具体异常并记录日志。",
    "eval_usage": "eval 存在代码注入风险，改用安全的解析或显式映射。",
    "hardcoded_secret": "硬编码密钥应迁移到环境变量/密钥管理，并立即轮换已泄露的密钥。",
    "merge_conflict": "残留 Git 合并冲突标记，解决冲突后重新提交。",
    "no_entry_point": "补充明确入口与启动说明，降低接手成本。",
    "missing_start_script": "在 package.json 增加 scripts.start。",
    "unpinned_dependency": "用 == 锁定版本或生成 lock 文件，保证可复现构建。",
    "no_manifest": "补充 requirements.txt / package.json 等依赖清单。",
    "no_lockfile": "提交 lock 文件以固定传递依赖版本。",
    "todo": "遗留待办，确认是否需要在交付前处理。",
    "loose_equality": "JS 建议使用 === 避免隐式类型转换。",
    "debug_console": "上线前移除调试用 console.log。",
    "parse_skipped": "检查该清单文件格式是否规范。",
}


def build_report(target, root, r):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    issues = sorted(r["issues"], key=lambda x: (SEV_ORDER[x[0]], x[1]))
    sev_counter = Counter(i[0] for i in issues)
    L = []
    L.append(f"# Investigation Report — `{target}`\n")
    L.append(f"> 由 `project_diagnose.py` 自动生成于 {now}\n")

    L.append("## 1. 执行摘要\n")
    L.append("| 指标 | 数值 |")
    L.append("| --- | ---: |")
    L.append(f"| 扫描文件数(已排除依赖/缓存目录) | {len(r['files'])} |")
    L.append(f"| 识别语言种类 | {len(r['langs'])} |")
    L.append(f"| 依赖生态 | {', '.join(r['deps']) or '未识别'} |")
    L.append(f"| 入口数量 | {len(r['entries'])} |")
    L.append(f"| 问题总数 | {len(issues)} |")
    for sev in ("CRITICAL", "HIGH", "MEDIUM", "LOW"):
        L.append(f"| {sev} | {sev_counter.get(sev, 0)} |")
    L.append("")

    L.append("## 2. 技术栈与语言分布\n")
    L.append("| 语言 | 文件数 |")
    L.append("| --- | ---: |")
    for lang, cnt in r["langs"].most_common():
        L.append(f"| {lang} | {cnt} |")
    L.append("")

    L.append("## 3. 依赖清单\n")
    if not r["deps"]:
        L.append("_未发现依赖清单文件。_\n")
    for eco, deps in r["deps"].items():
        L.append(f"### {eco}（{len(deps)} 项）\n")
        L.append("| 依赖 | 版本/标记 |")
        L.append("| --- | --- |")
        for name, mark in deps[:40]:
            L.append(f"| {name} | {mark} |")
        if len(deps) > 40:
            L.append(f"| … | 其余 {len(deps) - 40} 项省略 |")
        L.append("")

    L.append("## 4. 入口分析\n")
    if r["entries"]:
        for e in r["entries"]:
            L.append(f"- `{e}`")
    else:
        L.append("_未识别到入口。_")
    L.append("")

    L.append("## 5. 问题清单（按严重级别排序）\n")
    if not issues:
        L.append("未发现明显问题。\n")
    else:
        L.append("| 级别 | 类型 | 位置 | 证据 |")
        L.append("| --- | --- | --- | --- |")
        for sev, kind, loc, ev in issues:
            ev = ev.replace("|", "/").replace("\n", " ")[:100]
            L.append(f"| {sev} | {kind} | `{loc}` | {ev} |")
        L.append("")

    L.append("## 6. 调查结论与修复顺序\n")
    order = []
    for sev, kind, loc, ev in issues:
        if kind not in order:
            order.append(kind)
    if not order:
        L.append("项目结构健康，可直接进入运行验证阶段。")
    for idx, kind in enumerate(order, 1):
        L.append(f"{idx}. **{kind}**：{ADVICE.get(kind, '结合上下文人工确认。')}")
    L.append("")
    L.append("> 建议下一步：先消除 CRITICAL/HIGH，使项目可运行；再处理依赖可复现性与代码卫生问题。\n")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="项目问题诊断器：zip/目录 -> Investigation Report")
    ap.add_argument("target", help="project.zip 或项目目录")
    ap.add_argument("-o", "--output", default="report/investigation-report.md")
    args = ap.parse_args()

    target = Path(args.target)
    if not target.exists():
        sys.exit(f"[错误] 找不到目标: {target}")

    tmp = None
    if target.is_file() and zipfile.is_zipfile(target):
        tmp = tempfile.mkdtemp(prefix="projdiag_")
        with zipfile.ZipFile(target) as z:
            z.extractall(tmp)
        root = Path(tmp)
        # 若压缩包里只有一层顶层目录，进入该目录
        kids = [p for p in root.iterdir() if not p.name.startswith("__")]
        if len(kids) == 1 and kids[0].is_dir():
            root = kids[0]
        print(f"[解包] {target.name} -> {root}")
    elif target.is_dir():
        root = target
    else:
        sys.exit("[错误] 目标既不是 zip 也不是目录")

    r = diagnose(root)
    report = build_report(target.name, root, r)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report, encoding="utf-8")

    print(f"[完成] 文件 {len(r['files'])} 个，依赖生态 {len(r['deps'])} 个，"
          f"入口 {len(r['entries'])} 个，问题 {len(r['issues'])} 个")
    print(f"[输出] 报告已写入: {out.resolve()}")


if __name__ == "__main__":
    main()
