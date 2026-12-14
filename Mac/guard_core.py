"""Position protection for long ETF options. Prices are per share."""
from decimal import Decimal as D
from pathlib import Path
import json,os,math,re,time
from datetime import datetime
import sys

from zoneinfo import ZoneInfo
NY=ZoneInfo('America/New_York')
def dec(v):
    x=D(str(v))
    if not x.is_finite():raise ValueError('价格无效')
    return x

def create(cost,qty,loss=20,arm=15):
    c=dec(cost)
    if c<=0 or int(qty)!=qty or qty<1 or not 0<dec(loss)<100 or not 0<=dec(arm)<=1000:
        raise ValueError('请核对成本、数量、止损和启动盈利比例')
    return dict(cost=str(c),qty=int(qty),loss=str(loss),arm=str(arm),peak=str(c),reason='',sent=False)

def levels(p):
    cost=dec(p['cost'])
    gain=dec(p['peak'])-cost
    hard=cost*(1-dec(p['loss'])/100)
    armed=gain>0 and gain*100>=cost*dec(p['arm'])
    return hard,cost+gain*(1-dec(p.get('give',40))/100) if armed else None

def update(p,bid):
    b=dec(bid)
    if b<=0:raise ValueError('无可用买价')
    if not p['reason']:
        if b>dec(p['peak']):p['peak']=str(b)
        hard,line=levels(p)
        if b<=hard:p['reason']='固定止损'
        elif line is not None and b<=line:p['reason']='浮盈回吐 '+str(p.get('give',40))+'%'
    return p['reason']

def summary(p,bid=None):
    c=dec(p['cost']);q=p['qty'];h,t=levels(p)
    pnl='等待实时买价' if bid is None else f'可卖 {bid:.2f}   浮盈 {(dec(bid)-c)*100*q:+.2f} 美元'
    return f"{q} 张  ·  成本 {c:.4f}   {pnl}\n最高浮盈 {(dec(p['peak'])-c)*100*q:.2f} 美元   止损线 {h:.4f}   盈利保护线 "+('未启动' if t is None else f'{t:.4f}')

def save(path,data):
    tmp=path.with_suffix('.tmp')
    with tmp.open('w',encoding='utf8') as fp:
        json.dump(data,fp,ensure_ascii=False,allow_nan=False)
        fp.flush();os.fsync(fp.fileno())
    tmp.replace(path)

