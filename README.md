# AI Debugging Demo — 项目问题诊断器

喂给它一个 `project.zip`（或项目目录），自动解包并完成 **结构扫描 → 依赖盘点 → 入口识别 → 静态错误检查**，产出一份 Investigation Report，让接手陌生项目的人 1 分钟内看清“这是什么、怎么启动、哪里有坑”。纯 Python 标准库实现。

## Problem

接手一个陌生/历史项目（或收到一份压缩包）时，通常要手工回答这些问题：用了什么技术栈？依赖有哪些、版本锁没锁？从哪个文件启动？代码里有没有语法错误、硬编码密钥、裸 `except`、合并冲突？逐个打开文件看非常耗时，且容易漏。

目标：把这套“入职体检”流程脚本化、标准化，自动生成可交付的调查报告。

## Approach

```
project.zip
   │  解压到临时目录（兼容压缩包内嵌一层根目录）
   ▼
结构扫描：按扩展名统计语言分布，自动跳过 node_modules/.git/__pycache__ 等目录
   │
   ├─► 依赖盘点：requirements.txt / package.json / go.mod / Cargo.toml / pom.xml …
   │            解析依赖项，并识别“未锁版本 / 缺 lock 文件 / 缺 start 脚本”
   ├─► 入口识别：main.py/app.py/run.py、index/server/main.js、main.go、
   │            package.json 的 main/scripts.start、Dockerfile 的 CMD/ENTRYPOINT
   └─► 错误检查：
        · Python 用解释器真实 py_compile，抓语法错误（不是简单正则）
        · 高危：eval、硬编码密钥/口令、Git 合并冲突残留
        · 中危：裸 except、依赖未锁版本、缺启动脚本、缺依赖清单
        · 低危：TODO/FIXME、console.log、JS 松散相等 ==
   ▼
Investigation Report（执行摘要 / 技术栈 / 依赖清单 / 入口 / 分级问题表 / 修复顺序）
```

## Tools

| 工具 | 用途 |
| --- | --- |
| Python 3 | 解包、依赖解析、静态检查（含 `py_compile` 真实语法校验）、报告生成 |
| Git / VS Code | 版本管理与开发 |

## Investigation

运行：

```bash
python src/project_diagnose.py samples/project.zip -o report/investigation-report.md
```

对故意埋了问题的样例工程 `samples/project.zip` 的调查：

1. **技术栈**：Python 4 文件 + JavaScript 1 文件；依赖生态 Python + Node.js。
2. **依赖**：解析出 `flask / requests / pandas / python-dotenv` 与 `axios / webpack / jest`，其中 **flask、pandas 未锁版本**，且**缺少 lock 文件**。
3. **入口**：识别出 `run.py`、`package.json main`、`static/app.js`，但 **package.json 没有 `start` 脚本**。
4. **问题共 13 个**：
   - CRITICAL：`app/broken.py` **语法错误**（函数定义漏了冒号，由 `py_compile` 真实编译发现）；
   - HIGH：`app/service.py` 使用 **eval**（注入风险）；`service.py` 与 `app.js` 各有一处**硬编码密钥/token**；
   - MEDIUM：裸 `except:`、缺 start 脚本、依赖未锁版本；
   - LOW：`console.log`、松散相等 `==`、3 处 TODO/FIXME、缺 lock 文件。
5. 报告按严重级别给出**修复顺序**：先让代码能跑（语法/高危），再治理依赖可复现性与代码卫生。完整内容见 [`report/investigation-report.md`](report/investigation-report.md)。

## Result

- 一条命令完成陌生项目的“入职体检”，输出 **执行摘要 + 依赖 + 入口 + 分级问题清单 + 修复顺序**；
- 语法错误由解释器真实编译得出，**零误报**；规则表集中在源码顶部，可按团队规范扩展；
- 同时支持 `.zip` 与目录两种输入，可直接用于代码评审前置检查或交付物质检。

## 目录结构

```
ai-debugging-demo/
├─ src/project_diagnose.py        # 诊断器主程序
├─ samples/
│  ├─ sample_project/             # 构造的问题样例工程（源文件）
│  └─ project.zip                 # 同样例工程的压缩包（主程序输入）
└─ report/investigation-report.md # 自动生成的调查报告
```
