import copy,asyncio,queue,traceback,hashlib
from guard_core import *
from ib_async import IB,StartupFetch,MarketOrder
ROOT=Path(__file__).resolve().parent
DATA=Path.home()/'Library'/'Application Support'/'OptionGuard'/'protection_data'
PORTS={'实盘':7496,'模拟':7497,'只读':7496}

class SessionIB(IB):
    def reqAutoOpenOrders(self,autoBind=True):
        # Do not bind or modify the user's TWS orders on client 0.
        return None

def eligible(c,day):
    return (c.secType=='OPT' and c.symbol in ('QQQ','SPY') and c.tradingClass==c.symbol
        and c.right in ('C','P') and c.currency=='USD' and str(c.multiplier)=='100'
        and c.conId>0 and c.lastTradeDateOrContractMonth==day)

def verify(ib,mode,pin):
    if not ib.isConnected():raise ValueError('连接已断开')
    ids=ib.managedAccounts()
    pat=r'DU[0-9]+' if mode=='模拟' else r'U[0-9]+'
    if len(ids)!=1 or not re.fullmatch(pat,ids[0]) or ids[0]!=pin:
        raise ValueError('账户与输入不符、账户类型错误或有多个账户，已停止。')
    return ids[0]

def match(position,fills,account,day):
    c=position.contract
    if not eligible(c,day) or position.account!=account or not position.position or position.position<=0:
        raise ValueError('不是目标多头持仓')
    if any(f.contract.secType=='BAG' and f.execution.acctNumber==account and
           (f.contract.symbol==c.symbol or any(leg.conId==c.conId for leg in f.contract.comboLegs or [])) for f in fills):
        raise ValueError('发现相关组合成交，暂停接管')
    qty=dec(position.position)
    if qty!=int(qty):raise ValueError('张数异常')
    rows=[f.execution for f in fills if f.execution.acctNumber==account and f.contract.conId==c.conId and f.execution.time.astimezone(NY).strftime('%Y%m%d')==day]
    # Only the current uninterrupted long lot, starting from flat.
    # Require full fill history. A reduction keeps the cost of the remainder.
    units=0;cost=D(0);ids=[];buys=[];last=None
    for e in sorted(rows,key=lambda z:(z.time,z.execId)):
        n=dec(e.shares)
        if not e.execId or e.time.tzinfo is None or n<=0 or n!=int(n) or e.pendingPriceRevision or e.side not in ('BOT','SLD'):
            raise ValueError('成交待核对')
        if e.side=='BOT':
            if units==0:ids=[];buys=[]
            cost=(cost*units+dec(e.price)*n)/(units+n)
            units+=int(n);buys.append(e)
        else:units-=int(n)
        if units<0:raise ValueError('发现做空或成交历史不完整')
        ids.append(e.execId);last=e.time
    if units!=qty or not buys or len(set(ids))!=len(ids) or cost<=0:
        raise ValueError('持仓与今日成交尚未匹配')
    if any(e.clientId!=0 or (e.orderId>0 and not re.fullmatch(r'OG2-[a-f0-9]{12}',e.orderRef or '')) or e.liquidation or e.modelCode for e in buys):
        raise ValueError('未确认是 TWS 手动或助手买入，未接管')
    if not position.avgCost or abs(dec(position.avgCost)/100-cost)>max(D('.05'),cost*D('.03')):
        raise ValueError('成交均价与账户成本不一致')
    return dict(cost=str(cost),qty=units,ids=ids,buys=[e.execId for e in buys],last=last.timestamp())

def reconcile(old,lot):
    if old and old['buys']==lot['buys']:
        if old['cost']!=lot['cost'] or old['qty']<lot['qty']:raise ValueError('成交记录发生变化，请核对')
        old.update(lot)
        return old
    if old and old['sent'] and set(old['buys'])&set(lot['buys']):
        raise ValueError('卖单待核对，请勿加仓')
    p=create(lot['cost'],lot['qty'])
    p.update(lot)
    return p

def valid_quote(ticker,stamp):
    return bool(ticker.marketDataType==1 and ticker.bid and ticker.bidSize and ticker.bidSize>=1 and
        math.isfinite(ticker.bid) and ticker.bid>0 and stamp and 0<=time.time()-stamp<=5)

def obstructed(orders,c):
    return any(t.contract.conId==c.conId or t.contract.secType=='BAG' for t in orders)

def signature(positions,c,account):
    found=[v for v in positions if v.account==account and v.contract.conId==c.conId and v.position]
    if len(found)!=1:raise ValueError('持仓已变化，未发单')
    return found[0]

def close_checked(ib,mode,pin,c,p,day,allowed,fresh,persist):
    if mode not in ('模拟','实盘') or not allowed() or not p['reason'] or p['sent']:return None
    verify(ib,mode,pin)
    if not eligible(c,day) or c.exchange!='SMART':raise ValueError('合约不符')
    fills=ib.reqExecutions()
    snapshots=ib.reqPositions()
    if any(v.position and v.position<0 and v.contract.secType=='OPT' and v.contract.symbol in ('QQQ','SPY') and v.contract.lastTradeDateOrContractMonth==day for v in snapshots):
        raise ValueError('发现空腿，停止卖出')
    pos=signature(snapshots,c,pin)
    lot=match(pos,fills,pin,day)
    if any(lot[k]!=p[k] for k in lot):raise ValueError('成交记录已变化，暂停卖出')
    if obstructed(ib.reqAllOpenOrders(),c):raise ValueError('存在挂单或组合单，未发单，请在 TWS 核对')
    current=signature(ib.positions(),c,pin)
    if current.position!=pos.position or current.avgCost!=pos.avgCost:raise ValueError('仓位变化，未发单')
    verify(ib,mode,pin)
    if not allowed() or not fresh():return None
    order=MarketOrder('SELL',p['qty'],account=pin,tif='DAY',outsideRth=False,orderRef='OG2-EXIT')
    p['sent']=True
    persist()
    if not allowed() or not fresh():
        p['sent']=False
        persist()
        return None
    try:return ib.placeOrder(c,order)
    except Exception as exc:
        raise RuntimeError('提交状态不明，禁止重发') from exc

class Guard:
    def __init__(self,mode,pin,out,stop):
        self.mode,self.pin,self.out,self.stop=mode,pin,out,stop
        self.ib=None;self.broken=False;self.watch={};self.trades={};self.state={};self.j=None;self.manual=None;self.choices=[];self.post={};self.settings={}
    def tell(self,s):self.out.put(('msg',s))
    def run(self):
        loop=asyncio.new_event_loop();asyncio.set_event_loop(loop)
        try:self.session()
        except Exception as e:
            self.tell('已停止保护，请在 TWS 核对。'+(str(e) if isinstance(e,ValueError) else '检查交易时段、TWS 接口和行情权限。'))
            with (DATA/'errors.txt').open('a',encoding='utf8') as fp:traceback.print_exc(file=fp)
        finally:
            if self.ib:self.ib.disconnect()
            loop.close()
            self.out.put(('done',None))
    def allowed(self):
        return not self.stop.is_set() and not self.broken and self.ib.isConnected() and self.start<=time.time()<self.end
    def error(self,req,code,msg,*a):
        if code in (2104,2106,2158,2107,2108):return
        self.tell(f'TWS {code} · {str(msg)[:115]}')
        if code==202 and getattr(self,'pending',None) and req==self.pending.order.orderId:return
        if code in (1100,1101,1102,1300,2103,2110,504,502,326,354,10167,10197,10168,201,202,10349,10089,10147,10148):
            self.broken=True
    def persist(self):save(self.path,self.state)
    def tick(self,t):
        try:
            k=str(t.contract.conId)
            if k not in self.watch:return
            w=self.watch[k]
            if t is not w['t']:return
            for z in t.ticks:
                if z.tickType not in (0,1):continue
                stamp=z.time.timestamp()
                if not valid_quote(t,stamp) or stamp<self.state[k]['last']:
                    w['stamp']=None
                    continue
                w['stamp']=stamp
                p=self.state[k]
                if self.j:
                    try:self.j.bid(int(k),stamp,z.price if z.tickType==1 and z.price and z.price>0 else t.bid)
                    except Exception:self.tell('复盘写入异常，请核对日志')
                if not p['sent'] and self.allowed():
                    before=(p['peak'],p['reason'])
                    # Each bid within one network packet can matter for a trailing trigger.
                    if z.tickType==1 and z.price and z.price>0 and z.size and z.size>=1:
                        update(p,z.price)
                    elif z.tickType==0 and z.size and z.size>=1:
                        update(p,t.bid)
                    else:
                        w['stamp']=None
                        continue
                    if before!=(p['peak'],p['reason']):
                        self.persist()
                        if self.j and p['reason']:self.j.event(t.contract,'触发',summary(p,t.bid)+' '+p['reason'])
        except Exception:
            self.broken=True;self.tell('报价或记录异常，请接管。')
    def session(self):
        import pandas_market_calendars as cal
        t=datetime.now(NY)
        day=self.day=t.strftime('%Y%m%d')
        hours=cal.get_calendar('NYSE').schedule(t.date(),t.date())
        if hours.empty:raise ValueError('今天休市。仅在美股常规交易时段运行。')
        self.start=hours.market_open.iloc[0].timestamp()
        self.end=hours.market_close.iloc[0].timestamp()
        if not self.start<=time.time()<self.end:raise ValueError('常规交易时段以外，未连接。')
        self.path=DATA/(self.mode+day+hashlib.sha256(self.pin.encode()).hexdigest()[:14]+'.json')
        if self.path.exists():self.state=json.loads(self.path.read_text(encoding='utf8'))
        ib=self.ib=SessionIB()
        ib.RaiseRequestErrors=True;ib.RequestTimeout=6
        ib.errorEvent+=self.error
        ib.connect('127.0.0.1',PORTS[self.mode],clientId=0,timeout=6,readonly=True,raiseSyncErrors=True,fetchFields=StartupFetch.POSITIONS)
        verify(ib,self.mode,self.pin)
        ib.reqMarketDataType(1)
        self.tell('已连接，仅当日单腿多仓。没有收盘自动清仓。')
        self.fills=[];self.lastcheck=0;self.epoch=0;self.checked=-1
        def changed(*args):self.epoch+=1
        ib.execDetailsEvent+=changed
        def status(tr):
            if self.j and tr.order.account==self.pin and (tr.order.orderRef or '').startswith('OG2-'):
                try:self.j.event(tr.contract,'委托状态',f'{tr.order.orderRef} {tr.orderStatus.status} 已成交 {tr.orderStatus.filled}')
                except Exception:self.tell('状态记录失败，请核对 TWS')
        ib.orderStatusEvent+=status
        while self.allowed():
            ib.sleep(.15)
            if not self.allowed():break
            verify(ib,self.mode,self.pin)
            self.step()
        if not self.stop.is_set():raise ValueError('行情、连接或时段结束，请立即核对。')
    def step(self):
        ib=self.ib
        positions=[v for v in ib.positions() if v.account==self.pin and v.position and v.contract.secType=='OPT' and v.contract.symbol in ('QQQ','SPY') and v.contract.lastTradeDateOrContractMonth==self.day]
        report=[]
        for k in list(self.watch):
            if not any(str(v.contract.conId)==k for v in positions):
                ended=self.watch.pop(k)['t']
                if self.j:
                    ended.updateEvent-=self.tick
                    ended.updateEvent+=self.post_tick
                    self.post[int(k)]=(ended,time.time()+930)
                    self.j.sync(ib.fills(),self.pin,self.day)
                else:ib.cancelMktData(ended.contract)
                self.tell('仓位消失，已停止该合约监控，请核对成交。')
        if any(v.position<0 or not eligible(v.contract,self.day) for v in positions):
            self.out.put(('view','存在空腿或非标准合约，暂停全部自动卖出，请接管。'));return
        if not positions:
            self.checked=-1
            self.out.put(('view','等待 QQQ / SPY 当日期权买入成交…'));return
        if time.monotonic()-self.lastcheck>2 or getattr(self,'checked',-1)!=self.epoch:
            self.checked=self.epoch
            self.fills=ib.reqExecutions()
            if self.j:self.j.sync(self.fills,self.pin,self.day)
            self.orders=ib.reqAllOpenOrders()
            self.lastcheck=time.monotonic()
        for v in positions:
            c=copy.copy(v.contract);c.exchange='SMART'
            k=str(c.conId);name=c.localSymbol or str(c.conId)
            try:
                lot=match(v,self.fills,self.pin,self.day)
                old=self.state.get(k)
                if old is None or old['ids']!=lot['ids']:
                    p=reconcile(old,lot)
                    if p is not old:p.update(self.settings)
                    self.state[k]=p;self.persist()
                    if self.j:self.j.event(c,'同步持仓',summary(p)+str(self.settings))
                    if k in self.watch:ib.cancelMktData(self.watch.pop(k)['t'].contract)
                    self.tell(name+' 已同步成交，最高浮盈从可见报价起算。')
                p=self.state[k]
                if p['sent']:
                    tr=self.trades.get(k)
                    status=tr.orderStatus.status if tr else '待核对'
                    report.append(name+' · '+p['reason']+' · 已锁定，不重发。TWS '+status+'，请核对剩余仓位。')
                    continue
                if k not in self.watch:
                    if c.conId in self.post:
                        prev,_=self.post.pop(c.conId)
                        prev.updateEvent-=self.post_tick
                        ib.cancelMktData(prev.contract)
                    ticker=ib.reqMktData(c)
                    self.watch[k]=dict(t=ticker,stamp=None)
                    ticker.updateEvent+=self.tick
                w=self.watch[k];ticker=w['t']
                def fresh():return valid_quote(ticker,w['stamp'])
                label='监控中'
                ident=(k,name,p['qty'],tuple(p['ids']))
                if fresh() and not p['reason'] and not obstructed(self.orders,c):self.choices.append(ident)
                manual=self.manual==ident
                if not fresh():label='等待有效实时 Bid · 未保护'
                elif obstructed(self.orders,c):label='挂单未完成或存在组合单 · 暂停卖出'
                elif p['reason'] or manual:
                    if manual:
                        self.manual=None
                        if not p['reason']:p['reason']='手动立即退出'
                    label=p['reason']+(' · 只读观察，不发单' if self.mode=='只读' else ' · 等待复核，尚未提交')
                    epoch=self.epoch
                    try:
                        tr=close_checked(ib,self.mode,self.pin,c,p,self.day,lambda:self.allowed() and self.epoch==epoch,fresh,self.persist)
                    finally:
                        if manual and not p['sent'] and p['reason']=='手动立即退出':
                            p['reason']=''
                            self.persist()
                            self.tell('立即退出未提交，请在 TWS 核对')
                    if tr:
                        self.trades[k]=tr
                        if self.j:self.j.event(c,'提交卖单',p['reason']+' 已提交，成交另查')
                        label=p['reason']+' · 卖出请求已提交，待核对成交'
                        self.tell(name+' '+label)
                report.append(name+' · '+label+'\n'+summary(p,ticker.bid if fresh() else None))
            except ValueError as exc:
                if isinstance(exc,json.JSONDecodeError):raise
                if k in self.watch:ib.cancelMktData(self.watch.pop(k)['t'].contract)
                report.append(name+' · 未保护 · '+str(exc))
        self.out.put(('view','\n\n'.join(report)))
import sqlite3,csv
class Journal:
    def __init__(self,path):
        self.db=sqlite3.connect(path,timeout=1)
        self.db.executescript("""
        create table if not exists fills(id text primary key,ts real,cid integer,name text,side text,n integer,px real,fee real,ref text);
        create table if not exists events(ts real,cid integer,name text,kind text,detail text);
        create table if not exists bids(ts real,cid integer,bid real);
        create index if not exists lookup on bids(cid,ts);
        """)
        self.last={}
    def event(self,c,kind,detail):
        with self.db:self.db.execute('insert into events values(?,?,?,?,?)',(time.time(),c.conId,c.localSymbol,kind,detail))
    def bid(self,cid,stamp,bid):
        if self.last.get(cid)==(stamp,bid):return
        self.last[cid]=(stamp,bid)
        self.db.execute('insert into bids values(?,?,?)',(stamp,cid,float(bid)))
    def sync(self,fills,pin,day):
        with self.db:
            for f in fills:
                c,e=f.contract,f.execution
                if e.acctNumber!=pin or not eligible(c,day) or not e.execId or e.time.astimezone(NY).strftime('%Y%m%d')!=day:continue
                if e.side not in ('BOT','SLD') or not e.price or not e.shares:continue
                cr=getattr(f,'commissionReport',None)
                fee=getattr(cr,'commissionAndFees',None)
                fee=float(fee) if fee is not None and cr.currency=='USD' and abs(fee)<100000 else None
                self.db.execute('''insert into fills values(?,?,?,?,?,?,?,?,?) on conflict(id) do update set fee=coalesce(excluded.fee,fills.fee)''',
                (e.execId,e.time.timestamp(),c.conId,c.localSymbol,e.side,int(e.shares),float(e.price),fee,e.orderRef))
    def export(self,folder):
        def stamp(t):return datetime.fromtimestamp(t,NY).strftime('%Y-%m-%d %H:%M:%S')
        def write(name,headers,rows):
            with (folder/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as fp:
                w=csv.writer(fp);w.writerow(headers.split())
                for row in rows:w.writerow(["'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v for v in row])
        fills=self.db.execute('select * from fills order by ts,rowid').fetchall()
        write('成交明细','成交编号 纽约时间 合约ID 合约 方向 张数 成交价 美元费用 订单标记',([k,stamp(t),cid,name,('买入' if side=='BOT' else '卖出'),n,x,fee,ref] for k,t,cid,name,side,n,x,fee,ref in fills))
        write('保护日志','纽约时间 合约ID 合约 事件 详情',([stamp(t),*v] for t,*v in self.db.execute('select * from events order by ts')))
        result=[];openlots={};compare=[]
        for k,t,cid,name,side,n,x,fee,ref in fills:
            p=openlots.setdefault(cid,[0,0,0,0,0,0,t])
            if p is None:continue
            if side=='BOT':p[1]+=x*n;p[2]+=n;p[0]+=n
            else:p[3]+=x*n;p[4]+=n;p[0]-=n
            p[5]=None if p[5] is None or fee is None else p[5]+fee
            if p[0]<0:openlots[cid]=None;continue
            if p[0]:continue
            gross=round((p[3]-p[1])*100,2)
            post=[]
            for m in (5,10,15):
                row=self.db.execute('select bid from bids where cid=? and ts between ? and ? order by ts limit 1',(cid,t+60*m,t+60*m+15)).fetchone()
                post.append(row[0] if row else '')
            peak=self.db.execute('select max(bid) from bids where cid=? and ts between ? and ?',(cid,p[6],t)).fetchone()[0]
            result.append([name,stamp(p[6]),stamp(t),p[2],round(p[1]/p[2],4),round(p[3]/p[4],4),peak,gross,p[5],round(gross-p[5],2) if p[5]!=None else '费用待核',*post])
            if p[2]==1:
                trace=self.db.execute('select ts,bid from bids where cid=? and ts between ? and ? order by ts,rowid',(cid,p[6],t)).fetchall()
                for loss,give in [(10,40),(15,40),(20,40),(20,30),(20,50)]:
                    sim=create(p[1],1,loss,15);sim['give']=give
                    hit=['未观测到触发' if trace else '无报价','','']
                    for at,b in trace:
                        if update(sim,b):
                            hit=[sim['reason'],stamp(at),b];break
                    compare.append([name,stamp(p[6]),loss,15,give,len(trace),*hit])
            del openlots[cid]
        write('参数对照','合约 买入纽约时间 止损百分比 启动百分比 回吐百分比 持有期报价数 结果 首次触发时间 触发Bid',compare)
        write('平仓复盘','合约 首次买入纽约时间 最后卖出纽约时间 累计张数 买入均价 卖出均价 已观测最高Bid 毛盈亏美元 费用美元 净盈亏美元 退出5分Bid 退出10分Bid 退出15分Bid',result)
        from html import escape
        html=['<meta charset="utf-8"><title>期权交易复盘</title><style>body{margin:3%;font:15px system-ui;color:#18324a;background:#f3f7fa}table{background:white;border-collapse:collapse;white-space:nowrap}td,th{padding:10px;border-bottom:1px solid #dae3ef}th{background:#18324a;color:white}h2{color:#087769}div{overflow:auto}</style>',
              f'<h1>期权交易复盘 · {len(fills)} 条成交 · {len(result)} 轮平仓</h1>',
              '<p>纽约时间 · 美元 · 仅限本机收到的当日到期成交。空白代表缺数据。退出后买价仅供观察，不能视作可实现收益。请对照券商结单。</p>']
        html.append('<p>参数对照仅回放单张交易在实际持仓期间采集到的报价，缺失行情会影响结果。触发价不等于成交价，未触发无法推算后续盈亏。</p>')
        for title in ('平仓复盘','成交明细','保护日志','参数对照'):
            html.append('<h2>'+title+'</h2><div><table>')
            with (folder/(title+'.csv')).open(encoding='utf-8-sig',newline='') as fp:
                for i,row in enumerate(csv.reader(fp)):
                    tag='td' if i else 'th'
                    html.append('<tr>'+''.join(f'<{tag}>{escape(x)}</{tag}>' for x in row)+'</tr>')
            html.append('</table></div>')
        (folder/'交易复盘.html').write_text(''.join(html),encoding='utf8')
        return len(fills),len(result)

def wallet(summary,account,principal,percent):
    def usd(tag):
        vals=[dec(z.value) for z in summary if z.account==account and z.tag==tag and z.currency=='USD']
        if not vals or min(vals)<=0 or max(vals)>=D('1e12'):raise ValueError('无法验证美元净值或可用资金，不买入')
        return min(vals)
    nav=usd('NetLiquidation')
    principal=dec(principal);percent=dec(percent)
    if principal<0 or not 0<percent<=100:raise ValueError('请核对本金和百分比')
    return min(min(nav,principal or nav)*percent/100,usd('AvailableFunds'),usd('TotalCashValue'))
def ranked(c,t,budget,day,right,target):
    if not eligible(c,day) or c.right!=right or c.exchange!='SMART' or t.marketDataType!=1:return None
    if not all(v is not None and math.isfinite(v) and v>0 for v in [t.bid,t.ask,t.bidSize,t.askSize]):return None
    if t.bidSize<1 or t.askSize<1 or t.ask<t.bid:return None
    spread=2*(t.ask-t.bid)/(t.ask+t.bid)
    delta=getattr(t.modelGreeks,'delta',None)
    if delta is None or not .20<=delta*(1 if right=='C' else -1)<=.60 or spread>.10:return None
    if dec(t.ask)*100+D('1')>budget:return None
    return (abs(abs(delta)-target),spread,t.ask,c.conId)
def entry_gate(g,c,limit,budget):
    if g.mode not in ('实盘','模拟') or not g.allowed():raise ValueError('未启用交易')
    verify(g.ib,g.mode,g.pin)
    if not eligible(c,g.day) or c.exchange!='SMART' or not 0<dec(limit)*100<=budget-1:raise ValueError('合约或预算不符')
    if any(v.position and v.contract.secType in ('OPT','BAG') and v.contract.symbol in ('QQQ','SPY') for v in g.ib.reqPositions()):raise ValueError('已有相关期权持仓，不能重复买入')
    if any(t.contract.secType=='BAG' or t.contract.symbol in ('QQQ','SPY') for t in g.ib.reqAllOpenOrders()):raise ValueError('有相关挂单，拒绝买入')
    if any(v.position and v.contract.secType in ('OPT','BAG') and v.contract.symbol in ('QQQ','SPY') for v in g.ib.positions()):raise ValueError('持仓变化，未买入')
    if not g.allowed():raise ValueError('连接或时段已变化')
    verify(g.ib,g.mode,g.pin)

from ib_async import Stock,Option,LimitOrder
class Desk(Guard):
    def __init__(self,mode,pin,out,stop,cmd,settings):
        super().__init__(mode,pin,out,stop)
        self.cmd=cmd;self.settings=settings;self.post={};self.scan=None;self.manual=None
        self.pending=None;self.j=None;self.syncAt=0;self.choices=[];self.lastList=None
    def run(self):
        try:super().run()
        finally:
            if self.j:
                try:self.j.sync(self.ib.fills(),self.pin,self.day)
                finally:self.j.db.commit();self.j.db.close()
    def scan_chain(self,symbol,right,principal,pct,target):
        self.scan=None
        if symbol not in ('QQQ','SPY') or right not in ('C','P') or target not in (.30,.40,.50):raise ValueError('请选择标的和方向')
        ib=self.ib
        if self.pending or any(p.position and p.contract.symbol in ('QQQ','SPY') and p.contract.secType=='OPT' for p in ib.positions()):raise ValueError('保护持仓优先，仅空仓时选链')
        cap=wallet(ib.accountSummary(self.pin),self.pin,principal,pct)
        self.tell(f'本笔预算 ${cap:.2f}，含预留 1 美元。仅筛选 1 张。')
        st,=ib.qualifyContracts(Stock(symbol,'SMART','USD'))
        chains=ib.reqSecDefOptParams(symbol,'','STK',st.conId)
        exps=sorted({e for ch in chains if ch.exchange=='SMART' and ch.tradingClass==symbol and str(ch.multiplier)=='100' for e in ch.expirations if e>=self.day})
        self.tell(symbol+' 可见到期日 '+(', '.join(exps[:5]) or '无'))
        if self.day not in exps:raise ValueError('期权链没有纽约今天的日期，禁止替换其他到期日')
        probe=Option(symbol,self.day,0,right,'SMART',multiplier='100',currency='USD',tradingClass=symbol)
        options=[v.contract for v in ib.reqContractDetails(probe) if eligible(v.contract,self.day) and v.contract.symbol==symbol and v.contract.right==right]
        if not options:raise ValueError('当日没有合格标准合约')
        for opt in options:
            if opt.conId in self.post:
                pt,_=self.post.pop(opt.conId)
                pt.updateEvent-=self.post_tick
                ib.cancelMktData(pt.contract)
                self.tell('重新选链，结束先前该方向的退出后报价记录')
        subscribed=[]
        try:
            def subscribe(c):
                t=ib.reqMktData(c);subscribed.append(c);return t
            since=datetime.now(NY).timestamp()
            q=subscribe(st)
            for _ in range(25):
                ib.sleep(.1)
                if q.time and q.time.timestamp()>=since and q.marketDataType==1 and q.bid and q.ask and 0<q.bid<=q.ask:break
            else:raise ValueError('缺少标的实时行情')
            spot=(q.bid+q.ask)/2
            opts=sorted(options,key=lambda c:abs(c.strike-spot))[:14]
            start=time.monotonic()
            for c in opts:c.exchange='SMART'
            tickers=[(c,subscribe(c)) for c in opts]
            ib.sleep(1.8)
            rankedRows=[]
            for c,t in tickers:
                rank=ranked(c,t,cap,self.day,right,target)
                if rank and t.time and t.time.timestamp()>=since:rankedRows.append((rank,c,t.bid,t.ask,t.modelGreeks.delta))
            if not rankedRows or time.monotonic()-start>5:raise ValueError('附近合约无合格实时报价，检查预算、价差和行情权限')
            rankedRows.sort(key=lambda r:r[0])
            token=os.urandom(8).hex()
            self.scan=(token,time.monotonic(),rankedRows[:3],principal,pct,target,cap)
            self.out.put(('options',[(token,i,f'{i+1}  {c.localSymbol}  买价 {bid:.2f}  卖价 {ask:.2f}  Δ {delta:.2f}  1 张 ${ask*100:.2f}',c.localSymbol,ask) for i,(_,c,bid,ask,delta) in enumerate(rankedRows[:3])]))
        finally:
            for c in subscribed:ib.cancelMktData(c)
    def enter(self,token,index):
        snap=self.scan;self.scan=None
        if not snap or token!=snap[0] or time.monotonic()-snap[1]>20 or self.pending:raise ValueError('列表失效，请重新选链')
        _,_,items,principal,pct,target,cap=snap
        _,c,_,limit,_=items[index]
        ib=self.ib
        if self.mode not in ('模拟','实盘') or not self.allowed():raise ValueError('未启用交易')
        if self.end-time.time()<60:raise ValueError('收盘前一分钟不买入')
        cap=min(cap,wallet(ib.accountSummary(self.pin),self.pin,principal,pct))
        start=time.monotonic()
        since=datetime.now(NY).timestamp()
        c=copy.copy(c)
        ticker=ib.reqMktData(c)
        try:
            for _ in range(20):
                ib.sleep(.1)
                if ticker.time and ticker.time.timestamp()>=since and ranked(c,ticker,cap,self.day,c.right,target):break
            else:raise ValueError('报价未通过复核，未下单')
            epoch=self.epoch
            entry_gate(self,c,limit,cap)
            if self.epoch!=epoch or self.end-time.time()<60:raise ValueError("成交变化或临近收盘，未买入")
            if time.monotonic()-start>4 or ticker.ask>limit or not ranked(c,ticker,cap,self.day,c.right,target):raise ValueError('报价上涨、过期或价差过大，未下单')
            limit=ticker.ask
            ref='OG2-'+os.urandom(6).hex()
            order=LimitOrder('BUY',1,limit,tif='IOC',account=self.pin,orderRef=ref,outsideRth=False)
            self.j.event(c,'买入请求',f'{ref} 1 张 限价 {limit} IOC')
            if not self.allowed() or time.monotonic()-snap[1]>20:raise ValueError('确认超时，未下单')
            try:self.pending=ib.placeOrder(c,order)
            except Exception as e:raise RuntimeError('买单状态不明，核对 TWS') from e
            self.j.event(c,'提交买单',ref+' 已提交，成交另查')
            self.tell('已提交限价买单，尚未确认成交。请在 TWS 核对。')
        finally:ib.cancelMktData(c)
    def step(self):
        ib=self.ib
        if not self.j:
            self.j=Journal(self.path.with_suffix('.db'))
            self.j.sync(ib.reqExecutions(),self.pin,self.day)
            self.syncAt=time.monotonic()
        now=time.monotonic()
        if now-self.syncAt>2:
            self.j.sync(ib.fills(),self.pin,self.day)
            self.syncAt=now
        for cid,(ticker,deadline) in list(self.post.items()):
            if time.time()>deadline:
                ib.cancelMktData(ticker.contract);del self.post[cid]
        if self.pending:
            p=self.pending
            if p.isDone():
                self.tell('买单状态 '+p.orderStatus.status+' · 成交 '+str(p.orderStatus.filled)+' 张')
                if not p.orderStatus.filled or any(v.contract.conId==p.contract.conId for v in ib.positions()):
                    self.pending=None
        try:action=self.cmd.get_nowait()
        except queue.Empty:action=None
        if action:
            try:
                if action[0]=='scan':
                    try:self.scan_chain(*action[1:])
                    finally:self.out.put(('scanDone',None))
                elif action[0]=='buy':self.enter(*action[1:])
                elif action[0]=='close':
                    if self.mode not in ('实盘','模拟') or time.monotonic()-action[2]>5 or action[1] not in self.choices:
                        raise ValueError('手动退出目标已变化，未发单')
                    self.manual=action[1]
            except ValueError as exc:self.tell(str(exc))
            except Exception as exc:
                if isinstance(exc,RuntimeError) or not self.allowed():raise
                self.tell('本次请求未完成，请检查 TWS 和行情权限。')
        self.choices=[]
        outside=[v.contract.localSymbol for v in ib.positions() if v.contract.secType=='OPT' and v.contract.symbol in ('QQQ','SPY') and v.position and v.contract.lastTradeDateOrContractMonth!=self.day]
        if outside!=getattr(self,'outside',[]):
            self.out.put(('outside','未保护其他到期日：'+' / '.join(outside) if outside else ''))
            self.outside=outside
        super().step()
        if self.manual:
            self.tell('退出未提交，请在 TWS 核对。');self.manual=None
        if self.choices!=self.lastList:
            self.out.put(('hold',self.choices));self.lastList=self.choices
    def post_tick(self,t):
        try:
            if self.j and t.marketDataType==1:
                for z in t.ticks:
                    if z.tickType==1 and z.price and z.price>0 and z.size and z.size>0:
                        self.j.bid(t.contract.conId,z.time.timestamp(),z.price)
        except Exception:self.tell('复盘报价记录失败')


def probe(port):
    loop=asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    ib=SessionIB()
    try:
        ib.RequestTimeout=6
        ib.connect('127.0.0.1',port,clientId=0,timeout=6,readonly=True,raiseSyncErrors=True,fetchFields=StartupFetch.POSITIONS)
        ids=ib.managedAccounts()
        if len(ids)!=1 or not re.fullmatch('DU[0-9]+' if port==7497 else 'U[0-9]+',ids[0]):
            return '账户类型或数量不匹配。未启动监控。'
        positions=ib.reqPositions()
        return ('模拟' if port==7497 else '真实')+'账户尾号 '+ids[0][-4:]+' · 持仓记录 '+str(len(positions))+' 条。只读检查通过，未启动保护。'
    finally:
        ib.disconnect()
        loop.close()
