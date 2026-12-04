# 贡献指南

## 环境要求

- Python 3.8+
- 抖音官方 CLI（`douyin-open-cli`）
- 不需要任何第三方 Python 包

## 本地开发

```bash
git clone <repo>
cd douyin-workbench
python3 server.py
```

改动后重启服务即可，没有构建步骤。

## 特别欢迎的贡献

### 1. 补充行业分类关键词 ⭐ 最有价值

不同行业的说法完全不一样。比如：

- 服装：「拿一手」「走货」「档口价」
- 食品：「拼柜」「整柜」「箱起」
- 农产品：「产地直发」「代办」「看货」

编辑 `config.json` 的 `classify.rules`，提交 PR 时说明你的行业。

### 2. 报告接口行为变化

抖音接口会变。如果你发现：

- 某个字段没了
- 返回结构变了
- 有新的限制

请提 Issue 并附上脱敏后的返回结构。

### 3. 改进分类准确率

如果你有大量真实评论样本，可以做一个标注集，帮我们验证分类效果。

## 代码风格

- Python 遵循 PEP 8，但不用太较真
- 中文注释，因为主要用户是中文使用者
- 函数保持短小，一个函数做一件事
- 不要引入第三方依赖（这是这个项目的核心优势）

## 提交前检查

```bash
# 语法
python3 -m py_compile *.py

# 接口
python3 server.py &
curl http://127.0.0.1:8848/api/overview
```

## 不要提交

- `data/`（数据库，含个人数据）
- `config.json`（个人配置）
- 任何真实的账号 ID、昵称、评论内容

`.gitignore` 已经覆盖了这些。

## 提 Issue 时

请说明：

1. 你的系统（macOS / Linux / Windows）
2. Python 版本
3. 抖音 CLI 版本（`douyin-open-cli --version`）
4. 完整错误信息（**记得脱敏掉 open_uid、昵称等个人数据**）
