# v2.1 验证结果

- TypeScript 严格类型检查与 Vite 生产构建通过。
- FastAPI：3 项测试通过，覆盖原借还流程，以及预约排队、库存保留、取消权限、他人预约阻止续借、预约兑现、规则生效、收藏隔离、元数据保存、CSV 权限和修改密码后的会话失效。
- Edge 浏览器：工作台、卡片/列表检索、分类筛选、详情、收藏和书单、预约页、借阅规则表单通过；页面脚本错误为 0。
- 390px 手机视口无整体横向溢出，导航可横向滚动。
- 桌面与手机截图已检查：preview.png、preview-catalogue.png、preview-mobile.png。
- 真实外部模型调用未配置密钥，未验证；本地检索回退已验证。
- 参考 Koha：https://koha-community.org/manual/23.05/en/html/circulation.html
