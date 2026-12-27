# 电子产品电商运营分析

**订单少了 2,601 笔，为什么交易金额还增长了 3.0%？**

我从两份公开样本出发，用 Python 和 Pandas 检查交易数据及用户行为，用 Excel 做运营报表，再用 Power BI 展示结果。项目重点是复核数字、解释变化，并给出下一步可验证的运营建议。

[下载后双击打开离线看板](index.html) · [Excel 周报](excel/Weekly_Operations_Report.xlsx) · [分析复盘](reports/Findings.md) · [DAX 度量值](powerbi/Measures.dax)

![Power BI 运营总览](powerbi/bi-1.png)

## 先看两个完整周

| 指标 | 2020 年 11 月 2–8 日 | 11 月 9–15 日 | 环比 |
|---|---:|---:|---:|
| 去重订单数 | 16,055 | 13,454 | −16.2% |
| 每单金额 | 250.57 | 307.99 | +22.9% |
| 交易金额 | 4,022,900.15 | 4,143,660.84 | +3.0% |

每单金额的增长抵消了订单量的下降。按商品编号关联品类，智能手机贡献了 464,693.25 的增量，其他品类合计减少 343,932.56，两项相抵后净增 120,760.69。交易金额按正价明细求和，源文件未注明币种，也没有退款信息。

我会先检查头部手机的库存和成交价，再追查笔记本电脑的降幅。未分类商品的金额也减少了 105,581.45，需补齐商品映射后再判断品类结构变化。样本没有库存和投放数据，无法确认背后的运营原因。

## 三项会改变判断的数据处理

1. **字段错位。** 原始交易表有 2,633,521 行，其中 431,954 行只有 6 个字段。依据价格格式和可选用户编号推断列位，未填造品牌或品类。清除异常日期与零价后，保留下来的校正记录占有效交易金额 2.82%。
2. **购买路径。** 885,129 条独立行为事件中，按用户、会话、商品分组，要求浏览、加购和购买的时间依次递增。631,353 条浏览路径中有 48,896 条随后加购，22,920 条最终购买。3.63% 是严格路径完成率，不能代表所有访客的购买率。
3. **选品建议。** 先排除浏览路径少于 100 条的商品。对其余商品取浏览路径数的第 75 百分位并向上取整，得到 269。筛出 86 款浏览路径至少 269 条、完成率低于整体水平的商品，列入排查清单。该清单未经过运营实验验证。

## 查看作品

| 文件 | 适合查看的内容 |
|---|---|
| [销售日报](excel/Daily_Sales_Report.xlsx) | 28 天滚动预警与商品变化 |
| [运营周报](excel/Weekly_Operations_Report.xlsx) | 在“周报”第 52、53 行核对上述两个完整周 |
| [商品分析](excel/Product_Performance.xlsx) | ABC 分类、价格带与商品矩阵 |
| [节日对照](excel/Campaign_Analysis.xlsx) | 对照前四个周五的事件量。交易数据截至 11 月 21 日，不能据此估算黑五销售额 |
| [眼镜竞品](excel/Competitor_Research.xlsx) | 独立的六个市场报价快照，未与历史交易合并 |

Power BI 原图可查看[商品表现](powerbi/bi-2.png)、[购买路径](powerbi/bi-3.png)、[节日对照](powerbi/bi-4.png)和[异常监控](powerbi/bi-5.png)。交互看板由 HTML 实现，使用汇总数据。此展示版选用可直接查看的 Excel 基础表，Power Query 本机连接和 PBIX 留在本地工程。

## 复算分析

数据来自 Kaggle 上的[交易历史](https://www.kaggle.com/datasets/mkechinov/ecommerce-purchase-history-from-electronics-store)与[行为事件](https://www.kaggle.com/datasets/mkechinov/ecommerce-events-history-in-electronics-store)。两份样本分开分析。按各自的数据使用条件取得原始 CSV，将唯一一份 kz.csv 与 events.csv 放到 data/raw 下。

在项目根目录和独立 Python 3.11 环境中依次运行以下命令。

```sh
python -m pip install -r requirements.txt
python scripts/analyze.py
python scripts/advanced.py
```

结果写入 data/processed，重点检查 metrics.json、WeeklyDrivers.csv 和 MatrixSummary.csv。第二个脚本还会重新生成 [28 天滚动回测图](reports/backtest.png)。Excel 与网页展示保存时的分析结果，运行脚本不会同步改写展示文件。
