"""进阶分析与模型回测 / Operations and walk-forward validation."""
from pathlib import Path
import pandas as pd, numpy as np
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import mean_absolute_error,mean_squared_error
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
root=Path(__file__).resolve().parents[1] if '__file__' in globals() else next(p for p in [Path.cwd(),*Path.cwd().parents] if (p/'data/processed').exists())
out=root/'data/processed'
def read(name):
    return pd.read_csv(out/(name+'.csv'))
def save(df,name):
    df.to_csv(out/(name+'.csv'),index=False,encoding='utf-8-sig',float_format='%.8f')
# 分层与价格带 / Segment by cumulative value and actual line price
p=read('ProductTotals')
p['Share']=p.Amount/p.Amount.sum()
p['Cum']=p.Share.cumsum()
p['ABC']=np.select([p.Cum-p.Share<.8,p.Cum-p.Share<.95],['A','B'],'C')
p['Rank']=p.Amount.rank(ascending=False,method='min').astype(int)
save(p,'ABC')
abc=p.groupby('ABC',as_index=False).agg(SKUs=('ProductKey','size'),Amount=('Amount','sum'),Lines=('Lines','sum'))
save(abc,'ABCStats')
raw=next(f for f in (root/'data/raw').rglob('kz.csv') if f.is_file())
parts=[]
for chunk in pd.read_csv(raw,dtype='string[pyarrow]',chunksize=150000):
    cash=chunk.price.fillna(chunk.category_code).astype('float64')
    mask=chunk.event_time.str.startswith('2020-') & cash.gt(0)
    parts.append(pd.DataFrame({'Date':chunk.event_time[mask].str[:10],'Price':cash[mask]}))
lines=pd.concat(parts,ignore_index=True)
labels=['(0,50)','[50,100)','[100,200)','[200,500)','[500,1000)','[1000,+)']
lines['Band']=pd.cut(lines.Price,[0,50,100,200,500,1000,np.inf],right=False,labels=labels)
pb=lines.groupby(['Date','Band'],observed=True).agg(Lines=('Price','size'),Amount=('Price','sum')).reset_index()
save(pb,'PriceDay')
bands=pb.groupby('Band',observed=True).agg(Lines=('Lines','sum'),Amount=('Amount','sum')).reset_index()
save(bands,'PriceBands')
assert abs(bands.Amount.sum()-p.Amount.sum())<.01
print(abc,bands,sep='\n')
# 商品路径矩阵 / Cohort matrix with a minimum of 100 views
ep=read('EventProducts').rename(columns={'product_id':'EventKey'})
ep['Rate']=ep.Bought/ep.Viewed
base=ep.Bought.sum()/ep.Viewed.sum()
threshold=int(np.ceil(ep.loc[ep.Viewed>=100,'Viewed'].quantile(.75)))
ep['Group']=np.select([ep.Viewed<100,(ep.Viewed>=threshold)&(ep.Rate>=base),ep.Viewed>=threshold,ep.Rate>=base],['样本不足','重点维护','优先排查','小流量试投'],'低优先级')
save(ep,'Matrix')
ms=ep.groupby('Group').agg(Count=('EventKey','size'),Viewed=('Viewed','sum'),Carted=('Carted','sum'),Bought=('Bought','sum')).reset_index()
save(ms,'MatrixSummary')
print('高流量下限',threshold,'整体完成率',base,ms,ep.query("Group=='优先排查'").head(3))
# 滚动监控和日、周、月报 / Trailing alerts and calendar summaries
d=read('DailySales')
d['Date']=pd.to_datetime(d.Date)
y=d.Amount
assert (d.Date.diff().dropna()==pd.Timedelta(days=1)).all()
roll=y.shift().rolling(28)
d['Mean28']=roll.mean()
d['Std28']=roll.std()
d['Z']=(y-d.Mean28)/d.Std28.replace(0,np.nan)
q1,q3=roll.quantile(.25),roll.quantile(.75)
d['Low']=np.maximum(0,q1-1.5*(q3-q1))
d['High']=q3+1.5*(q3-q1)
d['Flag']=np.select([d.Mean28.isna(),(d.Z>2)|(y>d.High),(d.Z< -2)|(y<d.Low)],['观察期','偏高','偏低'],'常规')
d.loc[d.index[[0,-1]],'Flag']='边界日'
d['Delta']=y.diff()
d['AOV']=d.Amount/d.Orders
save(d,'Monitor')
monthly=d.groupby(d.Date.dt.strftime('%Y-%m')).agg(Days=('Date','size'),Orders=('Orders','sum'),Lines=('Lines','sum'),Amount=('Amount','sum')).reset_index()
save(monthly,'Monthly')
print(d.Flag.value_counts(),d.iloc[1:-1].nsmallest(3,'Delta')[['Date','Delta','Amount']])
# 每个异常日与最大下降日，对比前一天 / Explain changes by category and SKU
f=read('ProductDay').merge(read('Product'),on='ProductKey',validate='many_to_one')
sel=set(d.index[d.Flag.isin(['偏高','偏低'])])|{d.iloc[1:-1].Delta.idxmin()}
for key,target in [('Category','DriverCategory'),('ProductKey','DriverSKU')]:
    table=f[f.Date.isin(d.loc[list(sel|{j-1 for j in sel}),'Date'].dt.strftime('%Y-%m-%d'))].groupby(['Date',key]).Amount.sum().unstack(fill_value=0)
    rows=[]
    for j in sorted(sel):
        t,t0=d.Date.iloc[j].strftime('%Y-%m-%d'),d.Date.iloc[j-1].strftime('%Y-%m-%d')
        delta=table.loc[t]-table.loc[t0]
        assert abs(delta.sum()-d.Delta.iloc[j])<.01
        for k in list(delta.nlargest(5).index)+list(delta.nsmallest(5).index):
            rows.append([t,k,table.loc[t0,k],table.loc[t,k],delta[k]])
    save(pd.DataFrame(rows,columns=['Date',key,'Prior','Current','Change']),target)
# 节日与此前四个周五 / Compare holidays with four prior Fridays
b=read('Behavior').set_index('Date')
group=[]
for name,t in [('黑五','2020-11-27'),('圣诞节','2020-12-25')]:
    for n in range(4,-1,-1):
        day=(pd.Timestamp(t)-pd.Timedelta(days=n*7)).strftime('%Y-%m-%d')
        group.append([name,day,'当日' if not n else '基线',*b.loc[day,['view','cart','purchase','Viewed','Carted','Bought']]])
h=pd.DataFrame(group,columns=['Holiday','Date','Window','Views','Carts','Purchases','Viewed','Carted','Bought'])
save(h,'Holidays')
print(h)
# 滚动单步回测 / Walk forward, no future features
hist=d.iloc[1:-1].copy()
def features(a,t):
    return [a[-1],a[-2],a[-7],a[-14],a[-28],np.mean(a[-7:]),np.mean(a[-28:]),*np.eye(7)[t.weekday()]]
a=hist.Amount.to_list()
days=hist.Date.to_list()
X=[features(a[:j],days[j]) for j in range(28,len(a))]
def ridge(j):
    return make_pipeline(StandardScaler(),Ridge(alpha=10)).fit(X[:j-28],a[28:j])
test=[]
for j in range(len(a)-28,len(a)):
    pred=max(0,float(ridge(j).predict([X[j-28]])[0]))
    test.append([days[j],a[j],a[j-7],np.mean(a[j-7:j]),pred])
test=pd.DataFrame(test,columns=['Date','Actual','WeekLag','Mean7','Ridge'])
save(test,'Backtest')
scores=[]
for method in ['WeekLag','Mean7','Ridge']:
    err=abs(test.Actual-test[method])
    scores.append([method,mean_absolute_error(test.Actual,test[method]),mean_squared_error(test.Actual,test[method])**.5,err.sum()/test.Actual.sum()])
scores=pd.DataFrame(scores,columns=['Model','MAE','RMSE','WAPE'])
save(scores,'Scores')
print(scores)
# 固定模型递推七日示例 / Fixed-origin seven-day illustration
m=ridge(len(a))
future=[]
ma=a.copy()
for n in range(1,8):
    t=days[-1]+pd.Timedelta(days=n)
    pred=max(0,float(m.predict([features(a,t)])[0]))
    ma.append(np.mean(ma[-7:]))
    future.append([t,ma[-1],pred])
    a.append(pred)
save(pd.DataFrame(future,columns=['Date','Mean7','Ridge']),'Forecast')
fig,ax=plt.subplots(figsize=(11,4),layout='constrained')
for col,color in [('Actual','#233b50'),('Ridge','#07817a'),('WeekLag','#bf7942')]:
    ax.plot(test.Date,test[col]/1e6,label=col,color=color,lw=2 if col=='Actual' else 1.35)
ax.set_ylabel('Daily amount (millions)')
ax.set_title('Next-day forecasts vs. observed transactions',loc='left')
ax.spines[['top','right']].set_visible(False)
ax.legend(ncol=3,frameon=False)
fig.savefig(root/'reports/backtest.png',dpi=160)
plt.close(fig)
