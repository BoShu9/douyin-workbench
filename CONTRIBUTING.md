# 贡献指南

感谢你愿意参与。这个项目要解决的是很实际的问题：**别让做生意的人漏掉客户**。

---

## 最快的参与方式

### 1. 补充你所在行业的关键词 ⭐ 最需要

不同行业说法完全不同：

| 行业 | 问价格 | 要合作 |
|---|---|---|
| 服装批发 | 拿一手多少 / 走货什么价 | 有档口吗 / 能拿版吗 |
| 农产品 | 一箱多少 / 产地什么价 | 能代发吗 / 有代办吗 |
| 五金 | 批发价多少 / 整件几多 | 走量怎么算 |
| 母婴 | 什么价 / 拿货价 | 能贴牌吗 |

现在的默认关键词偏农产品。**你只要告诉我你们行业怎么说，我加进配置就行。**

不用写代码，开个 Issue 就行：

👉 **[提交关键词](../../issues/new?template=keywords.md)**

### 2. 报告不好用地方

用的时候觉得别扭、看不懂、找不到，都是有效反馈。

👉 **[提功能建议](../../issues/new?template=feature.md)**

### 3. 报 Bug

👉 **[报 Bug](../../issues/new?template=bug_report.md)**

---

## 想改代码

### 环境

```bash
git clone https://github.com/BoShu9/douyin-workbench.git
cd douyin-workbench
python3 server.py
```

不需要装任何依赖（这是这个项目的核心原则）。

### 流程

1. **先开 Issue 说你要做什么**，避免白干
2. Fork 仓库
3. 建分支：`git checkout -b feat/your-feature`
4. 改代码
5. 本地跑一遍检查（见下）
6. 提 PR

### 本地检查

推送前请确认这几项都过：

```bash
# 语法
python3 -m py_compile *.py

# 数据库
python3 -c "from db import init_db; init_db()"

# 分类器
python3 classify.py

# 服务
python3 server.py &
curl http://127.0.0.1:8848/api/overview
```

CI 会自动跑这些（见 `.github/workflows/check.yml`），PR 页面能看到结果。

---

## 代码约定

### 必须遵守

- **零第三方依赖**。只能用 Python 标准库。CI 会检查，加了依赖会挂。
- **中文注释**，因为主要用户是中文使用者。
- **数据只存本地**。不要加任何上报、统计、云同步。

### 建议

- 函数短小，一个函数做一件事
- 新增配置项放进 `config.py` 的 `DEFAULTS`，不要硬编码
- 涉及数据库的改动，记得加 `account_id` 维度（多账号）

---

## 特别说明：不要提交什么

`.gitignore` 已经排除，但再强调一次：

| 不要提交 | 原因 |
|---|---|
| `data/` | 含真实账号数据、客户手机号 |
| `config.json` | 你的个人配置 |
| 任何 `*.db` | 同 data/ |
| Issue/PR 里的真实昵称、open_uid | 泄露他人隐私 |

**提交前自检**：

```bash
git status --short
# 不该出现 data/ 或 config.json
```

---

## 关于 PR

会认真看每一个 PR。可能的情况：

- **直接合并**：小改动、补关键词、修 typo
- **提修改意见**：方向对但实现需调整
- **讨论后再定**：涉及架构变化

不会因为「写得不够完美」拒绝，能跑、能懂就行。

---

## 这个项目不做什么

避免白费功夫，先说清楚：

- ❌ **不绕过平台限制**。接口给不到的（播放量、私信），不要想办法硬爬。
- ❌ **不做批量操作**。批量刷评论、群发私信，这类功能不接。
- ❌ **不做云端版**。定位就是本地单机工具。

---

## 有问题

直接开 [Discussion](../../discussions) 问，或者提 Issue。
