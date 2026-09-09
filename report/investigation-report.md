# Investigation Report — `project.zip`

> 由 `project_diagnose.py` 自动生成于 2026-09-09 11:35:44

## 1. 执行摘要

| 指标 | 数值 |
| --- | ---: |
| 扫描文件数(已排除依赖/缓存目录) | 8 |
| 识别语言种类 | 3 |
| 依赖生态 | Node.js, Python |
| 入口数量 | 3 |
| 问题总数 | 13 |
| CRITICAL | 1 |
| HIGH | 3 |
| MEDIUM | 3 |
| LOW | 6 |

## 2. 技术栈与语言分布

| 语言 | 文件数 |
| --- | ---: |
| Python | 4 |
| Markdown | 1 |
| JavaScript | 1 |

## 3. 依赖清单

### Node.js（3 项）

| 依赖 | 版本/标记 |
| --- | --- |
| axios | ^1.7.7 |
| webpack | ^5.94.0 |
| jest | ^29.7.0 |

### Python（4 项）

| 依赖 | 版本/标记 |
| --- | --- |
| flask | unpinned |
| requests | pinned |
| pandas | unpinned |
| python-dotenv | pinned |

## 4. 入口分析

- `package.json main -> static/app.js`
- `run.py`
- `static/app.js`

## 5. 问题清单（按严重级别排序）

| 级别 | 类型 | 位置 | 证据 |
| --- | --- | --- | --- |
| CRITICAL | syntax_error | `app/broken.py` | SyntaxError: expected ':' |
| HIGH | eval_usage | `app/service.py:8` | return eval(expr) |
| HIGH | hardcoded_secret | `app/service.py:1` | API_KEY = "sk-live-1234567890abcdef"  # TODO: 上线前迁移到环境变量 |
| HIGH | hardcoded_secret | `static/app.js:2` | const token = "eyJhbGciOiJIUzI1NiJ9.hardcoded.demo"; // FIXME: 不应把 token 写死在前端 |
| MEDIUM | bare_except | `app/service.py:14` | except: |
| MEDIUM | missing_start_script | `package.json` | 未定义 scripts.start，他人难以一键启动 |
| MEDIUM | unpinned_dependency | `requirements.txt` | 2 个依赖未锁定版本: flask, pandas |
| LOW | debug_console | `static/app.js:6` | console.log("debug total =", total); |
| LOW | loose_equality | `static/app.js:7` | if (total == 0) { |
| LOW | no_lockfile | `-` | 缺少 lock 文件，依赖版本不可复现 |
| LOW | todo | `app/service.py:1` | API_KEY = "sk-live-1234567890abcdef"  # TODO: 上线前迁移到环境变量 |
| LOW | todo | `static/app.js:2` | const token = "eyJhbGciOiJIUzI1NiJ9.hardcoded.demo"; // FIXME: 不应把 token 写死在前端 |
| LOW | todo | `static/app.js:5` | // TODO: 接入真实汇率 |

## 6. 调查结论与修复顺序

1. **syntax_error**：存在无法解释/编译的源码，优先修复后项目才能运行，用解释器逐个复现。
2. **eval_usage**：eval 存在代码注入风险，改用安全的解析或显式映射。
3. **hardcoded_secret**：硬编码密钥应迁移到环境变量/密钥管理，并立即轮换已泄露的密钥。
4. **bare_except**：裸 except 会吞掉真实异常，改为捕获具体异常并记录日志。
5. **missing_start_script**：在 package.json 增加 scripts.start。
6. **unpinned_dependency**：用 == 锁定版本或生成 lock 文件，保证可复现构建。
7. **debug_console**：上线前移除调试用 console.log。
8. **loose_equality**：JS 建议使用 === 避免隐式类型转换。
9. **no_lockfile**：提交 lock 文件以固定传递依赖版本。
10. **todo**：遗留待办，确认是否需要在交付前处理。

> 建议下一步：先消除 CRITICAL/HIGH，使项目可运行；再处理依赖可复现性与代码卫生问题。
