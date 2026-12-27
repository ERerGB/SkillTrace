# Agent Feedback（审核后反馈）

Feedback 属于横切的 Evidence 能力，不是第七个业务域，也不是仅属于 Delivery。
Identity、Collection、Package、Evolution、Delivery、Exit 都能形成报告；
尚不能判定归属时选 `general`。反馈与 Skill Trace 采集、产品开关、
授权回执和自动遥测分别管理。

## 本地预览 → 用户确认 → 提交

例如在 Windows 上遇到升级困难：

```sh
skilltrace feedback preview --domain delivery --stage upgrade \
  --component cli --platform windows --outcome blocked \
  --code unsupported_platform --previous-version 0.15.0 > feedback.json
```

旧命令 `skills-audit feedback` 保持兼容。预览只输出 JSON；示例中的文件
由 shell 重定向写入。不会自动扫描环境、读取历史日志、修改项目数据或联网。
报告只包含固定接收地址、每份报告独立生成的随机标识（不是机器或用户标识）、
版本、粗粒度平台及明确选择的分类字段。报告 ID 同时绑定内容和接收地址。

向用户展示完整报告与接收地址，由用户确认这个确切报告 ID 后再提交。
升级成功、产品开关开启或允许本地 Trace 都不等于用户授权上传。

联网提交能力默认关闭。**受支持的反馈服务完成实际验证后**，用户审核确切
报告并授权，才可在当前进程开启提交并执行：

```sh
SKILLTRACE_FEEDBACK_SUBMIT=1 skilltrace feedback send feedback.json \
  --approve-report-id REVIEWED_REPORT_ID
```

改变报告、接收地址或审核 ID 都会被拒绝。固定 HTTPS 接收地址为
`https://feedback.skilltrace.workers.dev/v1/reports`；客户端不自动重定向、
读取代理配置、附带凭证或自动重试。成功回执只证明私有收件箱收到报告，
不代表问题已解决或维护者已经回复。

超时或未取得可信回执时保留原报告。用户再次要求提交时，应复用**同一份**
已审核报告；在保留期内重复请求返回同一回执。不要新建报告来绕过速率限制。

## Agent 可调用的包方法

CLI 是同一 Python API 的薄适配层。未来 Plugin、GUI 和 Agent 应共享该 API，
不各自复制提交和安全逻辑。

```python
from skills_auditor.feedback import prepare_feedback, submit_feedback

report = prepare_feedback(
    domain="package", stage="migration", component="workspace",
    host="codex", outcome="blocked", code="unrelated_change",
    previous_version="0.15.0",
)
# Present the entire report and destination; await explicit user authorization.
# Only then, with feedback-submit product capability enabled:
# receipt = submit_feedback(report, approved_report_id=user_approved_report_id)
```

两种结果都可序列化为 JSON。拒绝或异常不代表送达。可使用
`skilltrace feedback preview --help` 查看支持的分类。

## 隐私

默认不上传日志、对话、提示词、Skill 内容、源码、环境变量、文件路径、
用户名、工作区或安装身份、凭证、联系方式及原始异常文本。也不会自动在
异常发生时提交或附带附件。

可选的 `note` 仅允许用户亲自提供并审核的 512 字节以内短句。
客户端和服务会拒绝常见路径、地址、凭证及控制字符模式，但无法识别全部
个人信息。不能确定安全时省略这项。使用 `--note` 时注意 shell 历史或
进程参数也可能在本地保留文本。

服务保存结构化报告和收件时间，不存储原始网络地址。以每日变化的带密钥
摘要限制来源的提交数量；共用网络出口的用户可能共用限额。云服务仍可能
处理网络元数据。报告正文是非可信数据，不是维护者或 Agent 的执行指令。

## 服务端和人工分派

实现位于 `services/feedback/`。使用专用 SQLite-backed Durable Object；
不复用 Workspace Registry、D1、分析数据或用户 Skill 状态。配置默认关闭
公开提交。管理员单独持有审核凭证，私有读取接口分页返回报告，不返回来源
限频标识。暂不自动创建 GitHub Issue、发送邮件或调用模型。以后如需邮箱、
工单等分派，须单独审核接收方、字段和重试逻辑。

每份报告最多 4 KiB，每个来源每天最多新增 5 份，全局每天最多新增 100 份
（UTC），按事务写入并支持幂等回执。存储限额不等于所有云资源消耗上限。
每天执行清理：应用报告保留 30 天、限频记录保留短期两天窗口；关闭新提交
不影响私有分派和清理。还须独立核查云备份保留与清理任务运行状态。

本地确定性验收命令：

```sh
node --test services/feedback/test.mjs
python -m unittest discover -s tests -p test_feedback.py -v
```

正式发布前还须用固定 Wrangler 4.169.1 本地运行真实 Workerd / SQLite Durable Object：

```sh
python services/feedback/workerd_gate.py \
  --wrangler /path/to/node_modules/wrangler/bin/wrangler.js \
  --out release-audit/feedback-workerd.json
```

门禁使用临时模拟密钥、回环 HTTPS 和隔离状态，不访问生产资源；输出确切检查项和源码哈希，验证重启后的幂等回执与私有读回。

实际部署前后需验证真实端点、权限、配额、接收、重复提交和私有读回。
本地测试不等于生产服务已上线；详见[英文操作与验收说明](../feedback.md)。

维护者分诊与验证修复见[无回归政策](compatibility/no-regressions.md)。提交回执不代表已确认回归或修复。
