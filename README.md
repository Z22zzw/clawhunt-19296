# 19296 · 双门店共享补货

从可查询的库存列表出发，完成按箱发货、门店收货和调拨审计，保留原有查询。端口 4296。两个门店共用同一个中心仓。缺口是日销 × 备货天数 + 安全库存 − 门店现货 − 在途，最低为零。缺口向上取整到整箱，仓库余量向下取整到整箱，取两者较小值为建议量。每行独立预估，合计可能大于仓余。下单时按实时余量限制。允许按整箱部分调拨。出仓扣仓余加在途，确认收货减在途加门店现货，失败不应有部分写入。

GET /data 支持 shop 和 sku 精确过滤。POST /shops/:shop/:sku/dispatch 接收 ticket、units 和 version。单号为 4 到 30 位大写字母、数字或短横线，不能重复。件数为正整数、整箱、至多建议量。POST /transfers/:ticket/receive 仅可从 moving 变更为 received 一次。GET /ledger 按创建顺序显示最近调拨状态。HTTP JSON 成功 200，旧版本、重复登记 409，未知资源 404，无效参数 422。HTML 成功重定向。发货和收货均为数据库事务。样本原本的 6 件在途是历史结转，不在本期流水。


## 启动与复验

AC1 见 Original.md、Starter、Reference 及 Verify/check.py。两个 workspace 为独立 Rails 单体，起始版保留数据库、种子、列表与查询，参考版增加业务写入，无外部服务。数据为构造样本。每次验收从新副本执行，避免重用已写过的 SQLite 文件。
AC2 使用 Windows x64 Ruby 3.3.14、Bundler 2.5.22 和锁定的 Rails 7.2 组件。在目标目录执行 bundle check，缺少依赖时使用 bundle install，再执行 ruby bin/setup 和 ruby bin/server。仅绑定 127.0.0.1，本机开发模式会话密钥每次启动随机生成。页面写入含 CSRF 校验。端口由 PORT 指定。
AC3 / AC4 在另一个终端执行 python Verify/check.py 端口号。初始工程仅加 --baseline 检查已有功能，全量测试必须失败。验证器通过公开 HTTP 契约和结果回读验收，不依赖具体实现类或源码字样。八次本地读取 8 秒为冒烟阈值，无生产负载保证。AI 编写的验证器仍需独立工程师复核。数据写入会影响本机样本，验证只对专门的测试副本执行。
AC5 来源见 Rights.md 和依赖清单。未集成外部账号、生产凭据或第三方云服务。