# prompt-to-code

[English](README.md) | 中文

一个 Agent Skill：把治理你 coding agent 的规则——*已声明*的（CLAUDE.md、
AGENTS.md、风格指南）与从对话历史中*揭示*出的——编译成**写进项目自有工具链的
确定性 enforcement**：lint 规则、pre-commit 条目、slash 命令，
每一条都附带一份原生测试。

> 被记住的规则只是建议；被编译的检查才是墙。

## 为什么

coding agent 不会随时间自动变得更好协作：这个 session 声明的偏好，下个 session
就被违反。记忆给了 agent 对规则的*访问权*，却给不了*遵守*。每一次重复指令、
每一次纠正同样的错误，都是在为一条从未被编译的规则付息。prompt-to-code 把规则从
流动的 prompt 挪进固态的代码——一次纠正，永不重述。

## 工作原理

一条无状态流水线。两个进料口，一个共享后端。所有产物落在项目原生位置、受版本控制。

```
进料      已声明规则（CLAUDE.md/AGENTS.md，默认）
          已揭示规则（对话历史，opt-in——每次先询问）
            ▼
信号      是持久规则吗？（纠正 > 重复 > 一次性）
            ▼
分类      Tier A：native linter 可检查        → lint 规则
          Tier B：确定性工具可抽取            → ast-grep/semgrep/gitleaks/脚本
          Tier C：不可约的判断                → 诚实地留作 prompt
            ▼
编译      对照现有配置语义去重 · 按可靠性阶梯选后端（复用 > 生成 > 工具带 >
          脚本）· 生成规则 + 原生测试（≥1 pass、≥1 fail）· 自测通过才写
            ▼
落地      写进原生位置并 wire 进真实配置
          （绝不 auto-commit——工作树 diff 即交付物）
            ▼
设闸      pre-commit（主墙——git 原生、宿主无关）
          · 已有 CI 则顺带接入 · 检查失败时用规则原话 re-prompt agent
```

## 关键性质

- **skill 是编译器，不是运行时。** 它写出的一切——规则、测试、hook 接线、
  乃至执行引擎（作为你的 dev 依赖）——全部活在项目里，卸载 skill 后照常运行。
  这就是 acid test。
- **零状态。** 没有 registry、没有配置、没有 `.prompt-to-code/` 目录。真相就是
  生成的代码及其 git 历史。重跑安全性靠对照当前配置的语义去重保证。
- **对极限诚实。** 判断类规则（「保持函数内聚」）绝不伪装成脆弱的正则代理——
  它们留作 prompt。
- **每条检查附带原生测试**（≥1 pass、≥1 fail），与你其它测试放在一起。它在
  生成时验证规则，此后永久充当环境漂移探测器（linter 升级、规则改名）。
- **守护栏是代码，不靠模型自觉。** `emit.py` 确定性地拒绝：越出项目根的写入、
  静默覆盖、任何匹配密钥形态的内容。对话文本在进料边界即脱敏。
- **只在三类属于你的决策上发问**：引入项目没有的新工具依赖、与人手配置冲突的
  裁决、把挖掘出的 Tier C 追加进 CLAUDE.md（仅追加，绝不改动已有行）。

## 安装

**通过 marketplace：**

```
/plugin marketplace add nekocode/prompt-to-code-skill
/plugin install prompt-to-code
```

**本地开发 / 自用调试**（无需安装）：

```sh
cd /path/to/prompt-to-code-skill
claude --plugin-dir .
```

## 兼容性

| 要求 | 版本 | 说明 |
|---|---|---|
| `python3` | ≥ 3.9 | 仅标准库、零第三方依赖。macOS 自带的 python3 可直接运行。< 3.11（无 `tomllib`）时 pyproject.toml 探测降级为 header-only 扫描——栈检测结果一致 |
| `git` | 任意现代版本 | 产物依赖 git 做 review/回滚；脚本本身绝不碰 git |
| Claude Code | 任意 | Plugin 形态。其他 agent 宿主可直接消费生成的 enforcement（就是普通项目代码）——只有 `/prompt-to-code` 入口是 Claude Code 专属 |

## 使用

在任意项目里运行 slash 命令：

```
/prompt-to-code                          # 默认：编译已声明规则（CLAUDE.md、AGENTS.md…）
/prompt-to-code 顺便把「src/ 禁止 print」也 enforce 掉    # 本次运行的额外规则
/prompt-to-code 只挖历史                  # 范围调整
/prompt-to-code 全部用 warn 等级          # 目标约束
```

可选参数只微调单次运行——额外规则、范围（「只处理 Python」「跳过历史」）、
目标约束（「只落 pre-commit」）。不变式始终生效：绝不 auto-commit、绝不静默
覆盖、扫历史和加工具依赖前必先询问。

像 review 任何改动一样 review 产出的 diff。维护就是改代码：降级成 warn = 改
severity 值；删规则 = 删代码；「这条为什么存在？」= git blame。

**稳态**：隔段时间重跑一次 `/prompt-to-code` 即可。对照现有配置的语义去重保证
重跑安全——已 enforce 的意图直接跳过，只有新规则落地。

## 仓库布局

```
.claude-plugin/       plugin + marketplace 清单
commands/
  prompt-to-code.md     /prompt-to-code slash 命令（入口）
skills/prompt-to-code/
  SKILL.md              工作流（<200 行）
  references/           agent 按需加载的判断判据
    taxonomy.md           信号检测 + Tier A/B/C + severity/scope
    target-routing.md     收敛目标选择 + enforcement 分层
    check-patterns.md     各后端「规则 + 原生测试」成对指引
  scripts/              仅确定性步骤——零 LLM 调用、仅标准库
    intake.py             已声明文件扫描（默认）/ 历史扫描（opt-in），边界脱敏
    detect_stack.py       现场检测 linter/工具带/hooks，绝不持久化
    emit.py               manifest 驱动的写入，硬守护栏（可选 rule/test 契约）
    selftest.py           跑检查的原生测试，按退出码报告 pass/fail
    redact.py             共享密钥脱敏
  assets/patterns/      各后端可复制的规则+测试模板
tests/                脚本全量测试（强制 100% 覆盖）
```

## 开发

```bash
uv sync          # dev 依赖：pytest、pytest-cov、ruff
uv run pytest    # 99 个测试，覆盖率门槛 100%
uv run ruff check skills tests
uv run ruff format skills tests
```

改动 `commands/` 或 `SKILL.md` 后，在会话内运行 `/reload-plugins` 热重载。
运行时脚本刻意保持仅标准库；dev 依赖永不随 plugin 分发。

## License

MIT，见 `.claude-plugin/plugin.json`。
