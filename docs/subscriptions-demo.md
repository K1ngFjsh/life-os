# 订阅与续费 · 本地演示

在本分支根目录使用 Python 3.12 和 uv 运行以下命令。

```sh
uv sync --locked
uv run --locked python -m app.server demo --subscriptions
```

打开[订阅页](http://127.0.0.1:8000/subscriptions)。该选项只用于本机临时演示，退出服务后清除数据。请用虚构记录试用。默认演示有七个基础模块。

1. 新增「白桦画报」，每周 SGD 1.15，从今天开始，使用云帆练习卡。搜索「白桦」，未来 30 天预计扣款 5 次，合计 SGD 5.75。
2. 编辑这项订阅，把支付方式改为电子钱包，消费方向选「阅读学习」。按扣款频率、付款方式、消费方向和续费状态筛选。切换到「下个月」查看完整自然月。
3. 在总览点击「海风听书」的取消期限提醒。试用金额指转为付费后每期的价格。若已在服务商处取消，手动将状态改为「已停续」，这项订阅会退出预测和提醒，记录仍可查询。

选择币种后，点击时间图的柱子查看当天或当月每笔预计扣款。点击环图或右侧条目，可在时间图中高亮这张卡或这类消费对应的金额。切换时段后，若所选币种的订阅本期无需扣款，页面会显示零金额和下次预计扣款日期。下方清单保留该时段内没有扣款的订阅，方便管理。消费方向由用户填写，留空归入「未分类」。

首次扣款日决定后续日期。每周、每两周分别间隔 7 天和 14 天。每月、每季度、每半年、每年按原始日期推算，短月取月末，之后恢复原日期。「未来 30 天」含今天和之后 29 天。「未来 12 个月」包括本月剩余日期和随后 11 个完整自然月，使用服务端本地日期。金额按实际落在期间内的预计扣款次数计算，币种分别汇总。

最晚取消日只记录一次，进入 7 天内时出现在总览。过期后请核对状态，更新或清空取消日期。试用按到期转付费预测。支付方式可关联本实例已有信用卡，数据库只引用其 ID。演示只记录计划，实际付款、停续和换卡需要在服务商处操作。

## Subscriptions and renewals

Run the commands above, then open [Subscriptions](http://127.0.0.1:8000/subscriptions). This local preview uses a temporary demo database. Use fictional entries. Stopping the server discards the data.

Add a weekly SGD 1.15 subscription starting today. Filter by its name to see five projected charges totalling SGD 5.75 over 30 days. Change the billing method, filter by card or frequency, and check next calendar month. Each currency has its own total. Monthly schedules return to the original billing day after a short month.

Choose a currency, then select a bar to inspect one day or month. Select a payment method or spending category in the ring or legend to highlight its share of each bar and see the charges. The 12-month view includes the rest of this month and the next 11 calendar months. If a currency has active subscriptions but no charges in a period, its total is zero and the next scheduled charge is shown. Categories are optional and default to uncategorized.

Enter a trial's first paid date, price per cycle and cancellation deadline. The dashboard flags deadlines within seven days and keeps past ones visible for review. After cancelling with the provider, set the local status to **已停续** to remove future charges and alerts. Card links reference existing local IDs. All amounts are estimates. The preview makes no payments or changes to provider accounts.
