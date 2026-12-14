import sys,runpy,tempfile,threading
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from guard_ib import *
from types import SimpleNamespace as NS
from ib_async import Option,Execution,Position,Ticker
from ib_async.objects import TickData
asyncio.set_event_loop(asyncio.new_event_loop())
def blocked(f):
    try:f()
    except ValueError:return
    raise AssertionError('unsafe')
p=create(2,1)
for b in (2.29,1.61,2.3,2.19,3,2.61):assert not update(p,b)
assert levels(p)==(D('1.60'),D('2.60'))
assert update(p,2.60)=='浮盈回吐 40%'
p=create(2,1);update(p,2.30);assert update(p,2.18)=='浮盈回吐 40%'
p=create(2,1);assert update(p,1.6)=='固定止损'
blocked(lambda:update(create(2,1),float('nan')))
print('PASS +15%, 40% retracement, -20%')
t=datetime.now(NY);day=t.strftime('%Y%m%d')
pin='U12345'
c=Option('QQQ',day,640,'P','SMART',multiplier='100',currency='USD',tradingClass='QQQ',conId=123)
def fill(i,qty,px,side='BOT'):
    return NS(contract=c,execution=Execution(execId=str(i),acctNumber=pin,clientId=0,orderId=0,time=t,side=side,shares=D(qty),price=D(px)))
class Fake:
    accounts=[pin]
    pos=[Position(pin,c,D(2),D('200.65'))]
    rows=[fill(1,1,'1.9'),fill(2,1,'2.1')]
    orders=[]
    sent=[]
    def isConnected(self):return True
    def managedAccounts(self):return self.accounts
    def reqPositions(self):return self.pos
    positions=reqPositions
    def reqExecutions(self):return self.rows
    def reqAllOpenOrders(self):return self.orders
    def reqMktData(self,c):
        self.t=Ticker(contract=c,marketDataType=1)
        return self.t
    def placeOrder(self,c,o):
        self.sent.append(o)
        return NS(orderStatus=NS(status='Submitted'))
ib=Fake()
lot=match(ib.pos[0],ib.rows,pin,day)
assert dec(lot['cost'])==2
for accounts in [['DU123'],['U12345','U234'],['U000']]:
    ib.accounts=accounts;blocked(lambda:verify(ib,'实盘',pin))
ib.accounts=[pin]
blocked(lambda:verify(ib,'模拟',pin))
blocked(lambda:match(ib.pos[0],ib.rows[:1],pin,day))
ib.rows[0].execution.clientId=5
blocked(lambda:match(ib.pos[0],ib.rows,pin,day))
ib.rows[0].execution.clientId=0
p=reconcile(None,lot);update(p,3)
small=match(Position(pin,c,1,200),ib.rows+[fill(3,1,'2.7','SLD')],pin,day)
assert reconcile(p,small)['qty']==1 and p['peak']=='3'
print('PASS account, partial fills, manual reduction and cost')
with tempfile.TemporaryDirectory() as tmp:
    g=Guard('实盘',pin,queue.Queue(),threading.Event())
    g.start=time.time()-60;g.end=time.time()+300;g.day=day;g.ib=ib;g.path=Path(tmp)/'test.json';g.epoch=0;g.lastcheck=0
    g.step()
    def tick(v,age=0):
        z=ib.t;z.bid=v;z.bidSize=1;z.ticks=[TickData(datetime.now(NY)-__import__('datetime').timedelta(seconds=age),1,v,1)]
        z.updateEvent.emit(z)
    tick(1.0,10);g.step();assert not ib.sent
    ib.t.marketDataType=3;tick(1.0);g.step();assert not ib.sent
    ib.t.marketDataType=1;tick(2.30);tick(3)
    g.state=json.loads(g.path.read_text(encoding='utf8'))
    assert dec(g.state['123']['peak'])==3
    tick(2.60)
    p=g.state['123']
    assert p['reason']=='浮盈回吐 40%'
    def test(mode):return close_checked(ib,mode,pin,c,p,day,lambda:True,lambda:True,g.persist)
    assert test('只读') is None
    ib.orders=[NS(contract=c)]
    blocked(lambda:test('实盘'))
    assert not ib.sent
    ib.orders=[];g.step();g.step()
    assert len(ib.sent)==1
    o=ib.sent[0];assert (o.account,o.action,o.totalQuantity,o.orderType,o.tif)==(pin,'SELL',2,'MKT','DAY')
    assert json.loads(g.path.read_text(encoding='utf8'))['123']['sent']
    assert not test('实盘')
print('PASS quote, reconnect state, outstanding order, single SELL using fake only')
gui=runpy.run_path('guard.pyw')
r=gui['tk'].Tk();r.withdraw();w=gui['Window'](r)
w.demo.invoke()
for btn in w.steps[:3]:btn.invoke()
assert w.state['reason']=='浮盈回吐 40%'
w.demo.invoke();w.steps[3].invoke()
assert w.state['reason']=='固定止损'
r.destroy()
print('PASS offline UI')
class Broker(Fake):
    def fills(self):return self.rows
    def accountSummary(self,account):
        return [NS(account=account,tag=k,value='10000',currency='USD') for k in ('NetLiquidation','AvailableFunds','TotalCashValue')]
    def qualifyContracts(self,s):return [s]
    def reqSecDefOptParams(self,*args):return [NS(exchange='SMART',tradingClass='QQQ',multiplier='100',expirations=[day])]
    def reqContractDetails(self,*args):return [NS(contract=c)]
    def cancelMktData(self,*args):pass
    def sleep(self,*args):pass
    ask=2.
    def reqMktData(self,opt):
        self.t=Ticker(contract=opt,time=datetime.now(NY),bid=1.97,ask=self.ask,bidSize=1,askSize=1,marketDataType=1,modelGreeks=NS(delta=-.30))
        return self.t
with tempfile.TemporaryDirectory() as tmp:
    ib=Broker();ib.sent=[];ib.pos=[];ib.rows=[]
    c.localSymbol='QQQ TEST PUT'
    g=Desk('实盘',pin,queue.Queue(),threading.Event(),queue.Queue(),dict(loss='15',give='30',arm='15'))
    g.start=time.time()-60;g.end=time.time()+300;g.day=day;g.ib=ib;g.path=Path(tmp)/'test.json';g.epoch=0;g.lastcheck=0
    g.step()
    def scan(pct=3):g.scan_chain('QQQ','P',0,pct,.30)
    blocked(lambda:scan(2))
    scan();ib.ask=2.01;blocked(lambda:g.enter(g.scan[0],0))
    assert not ib.sent
    ib.ask=2.;scan();token=g.scan[0];g.enter(token,0)
    blocked(lambda:g.enter(token,0))
    o,=ib.sent
    assert (o.action,o.orderType,o.tif,o.totalQuantity,o.lmtPrice)==('BUY','LMT','IOC',1,2)
    g.pending=None;ib.pos=Fake.pos;ib.rows=Fake.rows
    g.step();tick(2.1);g.step()
    assert g.state['123']['loss']=='15'
    cmd=('close',g.choices[0],time.monotonic())
    g.cmd.put(cmd);g.step();g.cmd.put(cmd);g.step()
    assert len(ib.sent)==2 and ib.sent[-1].action=='SELL'
    ib.rows=ib.rows+[fill(3,2,'2.5','SLD')]
    j=g.j;j.sync(ib.rows,pin,day)
    folder=Path(tmp)
    assert j.export(folder)==(3,1) and '费用待核' in (folder/'交易复盘.html').read_text('utf8')
    for f in ib.rows:f.commissionReport=NS(commissionAndFees=.5,currency='USD')
    j.bid(123,t.timestamp()+300,2.77)
    j.sync(ib.rows,pin,day);assert j.export(folder)==(3,1)
    assert '98.5,2.77' in (folder/'平仓复盘.csv').read_text('utf8')
    j.db.close()
print('PASS budget, limit, manual exit, journal, fees, replay')

with tempfile.TemporaryDirectory() as tmp:
    folder=Path(tmp);j=Journal(folder/'a.db')
    a=fill(4,1,'2');b=fill(5,1,'2.5','SLD')
    b.execution.time=t+__import__('datetime').timedelta(seconds=30)
    a.execution.time=t.replace(hour=10,minute=0,second=0)
    b.execution.time=a.execution.time+__import__('datetime').timedelta(seconds=30)
    j.sync([a,b],pin,day)
    for i,px in enumerate([1.69,2.4,2.23]):j.bid(123,a.execution.time.timestamp()+i+1,px)
    j.db.commit();j.export(folder);j.db.close()
    with (folder/'参数对照.csv').open(encoding='utf-8-sig') as fp:report=list(csv.reader(fp))
    assert len(report)==6 and report[2][-1]=='1.69' and report[3][-1]=='2.23' and not report[5][-1]
print('PASS parameter comparison')
