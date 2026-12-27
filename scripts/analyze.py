"""电子产品运营分析 / Electronics operations analysis. Python 3.10+"""
# %% 文件定位与读取 / Locate and read the source files
from pathlib import Path
import pandas as pd
import numpy as np
import json, csv, re
from collections import Counter
ROOT = Path(__file__).resolve().parents[1] if '__file__' in globals() else next(p for p in [Path.cwd(), *Path.cwd().parents] if (p/'data/raw').exists())
raw = ROOT/'data/raw'
out = ROOT/'data/processed'
out.mkdir(exist_ok=True, parents=True)
def find(name):
    hits=[p for p in raw.rglob(name) if p.is_file()]
    if len(hits)!=1: raise ValueError(f'{name} 需要唯一文件，找到 {len(hits)} 个')
    return hits[0]
def save(df,name):
    df.to_csv(out/(name+'.csv'),index=False,encoding='utf-8-sig',float_format='%.2f')
def read(file):
    return pd.read_csv(find(file),dtype='string[pyarrow]',keep_default_na=False,na_values=[''])
# %% 结构核查 / Test row widths independently of pandas
widths=Counter()
with find('kz.csv').open(encoding='utf-8-sig',newline='') as f:
    rows=csv.reader(f)
    header=next(rows)
    assert header==['event_time','order_id','product_id','category_id','category_code','brand','price','user_id']
    for i,row in enumerate(rows,2):
        widths[len(row)]+=1
        if len(row)==6:
            assert not row[3] and re.fullmatch(r'\d+\.\d{2}',row[4]) and re.fullmatch(r'(\d{19})?',row[5]),i
        elif len(row)!=8 or not row[6]:
            raise ValueError(f'需人工确认第 {i} 行')
print('交易行列数分布',dict(widths))
s=read('kz.csv')
assert len(s)==sum(widths.values())
short=s.price.isna()
assert short.sum()==widths[6]
raw_nulls=s.isna().sum()
# 保留短行的尾部价格与可选用户编号，其他属性未知 / Restore tail fields, leave category and brand unknown
s['price']=s.price.fillna(s.category_code)
s['user_id']=s.user_id.fillna(s.brand.where(short))
for col in ['brand','category_code']:
    s[col]=s[col].mask(short)
assert s.user_id.dropna().str.fullmatch('[0-9]{19}').all()
assert s.price.str.fullmatch(r'[0-9]+\.[0-9]{2}').all()
s['cents']=s.price.str.replace('.','',regex=False).astype('int64')
# 时间和异常 / Check dates and flag identical records
s['day']=pd.to_datetime(s.event_time.str.slice(0,10),format='%Y-%m-%d')
s['repeat']=s.duplicated(header)
s['repaired']=short
epoch=s.day.eq('1970-01-01')
assert s.day[~epoch].dt.year.eq(2020).all()
assert s.groupby('order_id').day.nunique().max()==1
zero=s.cents.eq(0)
keep=~epoch & ~zero
assert (~epoch).sum()==int(keep.sum())+int((~epoch & zero).sum())
q=pd.DataFrame(dict(File='kz.csv',Field=header,Rows=len(s),Original=raw_nulls.values,Aligned=s[header].isna().sum().values))
a=s.loc[keep,['day','order_id','product_id','category_code','brand','cents','repeat','repaired']].copy()
# 用整数分计算金额，保留可能代表同单多件的重复行 / Sum integer cents and preserve possible multi-unit lines
a['added']=a.cents.where(a.repaired,0)
a['same']=a.cents.where(a['repeat'],0)
a['brand']=a.brand.fillna('未知品牌')
a['category_code']=a.category_code.fillna('未分类')
print('有效行数',len(a),'订单数',a.order_id.nunique(),'金额',a.cents.sum()/100)
# %% 日报、商品明细与维表 / Daily sales, product-day fact and dimension
daily=a.groupby('day').agg(Orders=('order_id','nunique'),Lines=('cents','size'),Amount=('cents','sum'),Restored=('added','sum'),Repeated=('same','sum')).rename_axis('Date').reset_index()
assert daily.Orders.sum()==a.order_id.nunique()
daily[['Amount','Restored','Repeated']]=daily[['Amount','Restored','Repeated']]/100
daily['Week']=daily.Date-pd.to_timedelta(daily.Date.dt.weekday,unit='D')
save(daily,'DailySales')
week=daily.groupby('Week').agg(Days=('Date','size'),Orders=('Orders','sum'),Lines=('Lines','sum'),Amount=('Amount','sum')).reset_index()
week['Boundary']=week.Week.le(daily.Date.min())|(week.Week+pd.Timedelta(days=6)).ge(daily.Date.max())
save(week,'WeeklySales')
a['ProductKey']='P'+a.product_id
assert a.groupby('ProductKey')[['category_code','brand']].nunique().max().max()==1
dim=a[['ProductKey','brand','category_code']].drop_duplicates().rename(columns={'brand':'Brand','category_code':'Category'})
save(dim,'Product')
fact=a.groupby(['day','ProductKey']).agg(Lines=('cents','size'),Amount=('cents','sum'),ProductOrders=('order_id','nunique')).reset_index().rename(columns={'day':'Date'})
assert fact.Amount.sum()==a.cents.sum() and fact.Lines.sum()==len(a)
fact.Amount=fact.Amount/100
save(fact,'ProductDay')
sku=fact.groupby('ProductKey')[['Amount','Lines','ProductOrders']].sum().reset_index().merge(dim,validate='one_to_one').sort_values(['Amount','ProductKey'],ascending=[False,True])
save(sku,'ProductTotals')
def totals(group,name):
    table=a.groupby(group).agg(Amount=('cents','sum'),Lines=('cents','size'),Orders=('order_id','nunique'),SKUs=('product_id','nunique')).sort_values('Amount',ascending=False).reset_index()
    table.Amount=table.Amount/100
    save(table,name)
    return table
cats=totals('category_code','Categories')
brands=totals('brand','Brands')
stats=dict(rows=len(s),short=widths[6],epoch=int(epoch.sum()),zero=int(zero.sum()),zero_after=int((zero & ~epoch).sum()),valid=len(a),restored_rows=int(a.repaired.sum()),repeats=int(a['repeat'].sum()),orders=a.order_id.nunique(),amount=int(a.cents.sum())/100,restored=int(a.added.sum())/100,repeated=int(a.same.sum())/100,sku=len(sku),missing_days=len(pd.date_range(daily.Date.min(),daily.Date.max()).difference(daily.Date)),unknown_users=int(s.loc[keep,'user_id'].isna().sum()))
print('金额前五品类',cats.head().to_string(index=False))
del s,a,fact
# %% 行为事件与同商品有序漏斗 / Raw events and strict same-product funnel
e=read('events.csv')
q=pd.concat([q,pd.DataFrame(dict(File='events.csv',Field=e.columns,Rows=len(e),Original=e.isna().sum().values,Aligned=e.isna().sum().values))],ignore_index=True)
save(q,'Fields')
stats.update(events=len(e),event_repeats=int(e.duplicated().sum()),no_session=int(e.user_session.isna().sum()),users=e.user_id.nunique(),shared=int((e.groupby('user_session').user_id.nunique()>1).sum()))
e['ts']=pd.to_datetime(e.event_time,format='%Y-%m-%d %H:%M:%S UTC')
events=pd.crosstab(e.ts.dt.normalize(),e.event_type).rename_axis('Date').reset_index()
assert events[['view','cart','purchase']].sum().sum()==len(e)
# 同用户、会话、商品先浏览再加购再购买，严格排除同秒 / Require increasing timestamps within user-session-product
keys=['user_id','user_session','product_id']
g=e.dropna(subset=keys)
def first(kind,prior=None):
    x=g.loc[g.event_type.eq(kind),keys+['ts']]
    if prior is not None:
        x=x.merge(prior.rename('prev').reset_index(),on=keys,validate='many_to_one')
        x=x.loc[x.ts>x.prev]
    return x.groupby(keys,sort=False).ts.min()
views=first('view')
carts=first('cart',views)
buys=first('purchase',carts)
funnel=pd.DataFrame({'start':views,'cartTime':carts,'buyTime':buys})
cohort=funnel.groupby(funnel.start.dt.normalize()).agg(Viewed=('start','size'),Carted=('cartTime','count'),Bought=('buyTime','count')).rename_axis('Date').reset_index()
assert (cohort.Viewed>=cohort.Carted).all() and (cohort.Carted>=cohort.Bought).all()
events=events.merge(cohort,how='outer',on='Date').fillna(0).sort_values('Date')
save(events,'Behavior')
stats.update({c:int(events[c].sum()) for c in events.columns[1:]})
print('行为漏斗',len(views),len(carts),len(buys))
# 行为商品按首访日期归组 / Profile viewed products by cohort
fp=funnel.reset_index().groupby('product_id').agg(Viewed=('start','size'),Carted=('cartTime','count'),Bought=('buyTime','count')).sort_values('Viewed',ascending=False).reset_index()
fp['product_id']='E'+fp.product_id
save(fp,'EventProducts')
# %% 日期维度与复核 / Date dimension and reconciliation
calendar=pd.DataFrame({'Date':pd.date_range(min(daily.Date.min(),events.Date.min()),max(daily.Date.max(),events.Date.max()))})
calendar['Month']=calendar.Date.dt.strftime('%Y-%m')
calendar['Week']=calendar.Date-pd.to_timedelta(calendar.Date.dt.weekday,unit='D')
save(calendar,'Calendar')
assert abs(week.Amount.sum()-stats['amount'])<.005
assert abs(sku.Amount.sum()-stats['amount'])<.005
assert stats['rows']==stats['valid']+stats['epoch']+stats['zero_after']
(out/'metrics.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2,default=int),encoding='utf-8')
print('已保存报表数据',out)
# %% 最近两个完整周的品类增减 / Category bridge for the selected weeks
driver_data=pd.read_csv(out/'ProductDay.csv')
driver_data=driver_data.query("'2020-11-02'<=Date<='2020-11-15'").merge(dim,on='ProductKey',validate='many_to_one')
bridge=driver_data.groupby(['Category',driver_data.Date.ge('2020-11-09').rename('W')]).Amount.sum().unstack(fill_value=0)
bridge.columns=['Nov02','Nov09']
bridge['Change']=bridge.Nov09-bridge.Nov02
save(bridge.sort_values('Change',ascending=False).reset_index(),'WeeklyDrivers')
