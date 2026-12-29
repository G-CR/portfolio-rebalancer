# 单用户登录体验优化

现有 NAS 为 Nginx Basic Auth，并且只有一个账号。保留原 htpasswd；前端不再展示浏览器挑战。认证只作访问门槛，持仓、交易、快照、配置、备份及再平衡逻辑不按用户拆分。

## 认证边界
- 正常 SPA 先 GET /api/auth/session，验证前不渲染私人业务页。A+ 登录表单支持浏览器用户名/密码自动填充。
- Nginx 仅在 POST /api/auth/login 与 /api/auth/reauthenticate 验证原 Basic 凭据，限制请求频率。错误凭据由仅监听容器 loopback 的验证器转成 403 JSON，外层反代隐藏 WWW-Authenticate，避免浏览器 Basic 对话框。代理关闭向后端转发原 Authorization，注入已验证用户名和部署专用高熵证明。其他路径清除这些头，避免客户端伪造。
- API 仅凭正确网关证明签发安全随机会话；数据库只保存令牌 SHA-256 摘要及过期/最近验证时间。独立 SQLite 放在 NAS 专用持久目录，不纳入投资数据库或备份恢复。
- 安全 Cookie 为 host-only __Host-portfolio-session、Secure、HttpOnly、SameSite=Strict，期限 7 天或记住设备 30 天。退出立即撤销。所有状态变更要求精确 HTTPS 公网 Origin；其他 API 既受 Nginx auth_request，又受 API 会话验证。认证关闭时网关校验失败，不会放行。
- 备份导出、下载、恢复、删除及敏感设置/邮件变更，需要最近十分钟内验证密码。过期不执行原操作，前端要求重新验证后手动重试。
- HTTP LAN 入口不能提交密码，提示使用 HTTPS 公网入口。现有 NAS 反向代理的 HTTPS 终止保持不变。Face ID / Passkey 留待后续。
- 旧密码不读取、不重置、不转移。原 htpasswd 为旧式散列；本阶段继续由 Nginx 验证，并增加限流。后续可选经授权升级原密码散列。

## 发布验证
1. 单测覆盖伪造 headers、不带 Cookie、CSRF、钟控过期、撤销、敏感操作。
2. 前端覆盖登录前无业务 DOM、记住设备、注销、过期回登录、原页面回归。
3. NAS 使用隔离网络和模拟账号测试实际 Nginx + API，验证错误密码不弹框、未授权接口不可读、正确密码签发Cookie、恢复操作防护及关闭认证时拒绝。不得使用真实资产或真实密码做试验。
4. 发布前备份 Compose，保留旧认证配置和容器镜像，创建独立会话目录，验证真实部署保护门槛和 HTTPS 入口；如果任一验证失败则回滚旧镜像和 Compose。真实账号由本人首次登录确认。
