# 产品 Feature Flag

这是当前源码中的本地产品能力开关，不是远程灰度、用户偏好或授权。已经发布的旧客户端或未升级的旧缓存源码不会自动理解新开关。

## 开关清单

使用 `skills-audit feature-flags status` 查看能力生效值、默认值和来源（default/environment/invalid）。每次操作本地读取。只接受字面值 `0`（关）或 `1`（开）；不合法的显式值一律安全关闭，且不回显原值。

| Key | 环境变量 | 默认 | 关闭行为 |
| --- | --- | --- | --- |
| hosted-catalog | `SKILLTRACE_HOSTED_CATALOG` | 关闭 | 禁止远程鉴权、检索、订阅、观察和 Catalog 计划/交易写入，保留凭证和固定包；离线 UUID、lint 和审核过的本地管理继续可用。 |
| handbook-pilot | `SKILLTRACE_HANDBOOK_PILOT` | 关闭 | 不创建新试点、不自动观察；历史状态、显式暂停和已准入且有相关证据的任务报告仍可完成。保留私有 SQLite 数据。 |
| legacy-route-dedup-writes | `SKILLTRACE_LEGACY_ROUTE_DEDUP_WRITES` | 开启（兼容） | 拒绝 `route --apply`、`dedup --apply` 和直接写入 API，保留只读预览；关闭时 route 预览也不写 trace。先审计历史使用与迁移，再决定是否将默认改为关闭。 |
| skill-trace-plugin | `SKILLTRACE_PLUGIN` | 开启（兼容） | 升级后 Hook 在读取输入和写入采集前返回。保留已有用户同意和历史数据；资源隔离安全约束、普通检查与显式历史访问独立存在。 |
| feedback-submit | `SKILLTRACE_FEEDBACK_SUBMIT` | 关闭 | 禁止联网提交，保留本地显式脱敏预览；服务经验证且用户授权确切报告后才可提交，不自动上传。见 [Feedback](feedback.md)。 |

例如只关闭某个本地进程的插件能力，不修改用户设置：

```sh
SKILLTRACE_PLUGIN=0 skills-audit skill-trace status --format json
skills-audit feature-flags status
```

状态分别表示 `user_capture_enabled`（用户偏好或显式用户环境覆盖）、`product_feature_enabled` 和最终有效的 `enabled`。环境覆盖只作用于进程，实际 Hook 必须继承它或采用相应审核配置。不会远程卸载插件、修改宿主信任、关闭用户其他 Hook 或停止旧代码进程。升级对应的源/CLI 和仓库本地 Hook（Skill Trace 0.4.2），重新核对宿主授权的 Hook 入口。旧 Hook 若导入升级后的 `read_settings()["enabled"]` 也会获得有效结果，而非改写原偏好。缓存旧模块不在保证范围。重新开启产品能力不会凭空获得用户同意。

Handbook 试点还须插件能力开启、用户同意采集且显式配置本地试点才会自动观察。已准入的任务可显式补齐历史报告，但关闭时不会自动准入。

## 维护边界

产品开关不是 Runtime 路由选择、用户偏好、审批授权或资源隔离/锁的替代。旧的同名及文件哈希写入途径与当前基于身份的 Runtime 路由不同。先审计既有使用再改变兼容默认值。

稳定 key 与类型化的判断独立于调用方，将来可以替换 provider。[OpenFeature](https://openfeature.dev/docs/reference/concepts/provider/) 是候选标准接口；当前 [Python SDK](https://github.com/open-feature/python-sdk) 需要 Python 3.10+，项目仍支持 3.9。本地开关不需要附加 SDK 或云服务。

每次发版增加相关开/关/非法值/升级测试，核对已有状态及同意，参阅[迁移门禁](../releasing.md#historical-data-and-installation-migration-gate)。
