import sys,os,queue,threading,tkinter as tk
from pathlib import Path
from tkinter import ttk,messagebox
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from guard_core import *
DATA=Path.home()/'Library'/'Application Support'/'OptionGuard'/'protection_data'
DATA.mkdir(exist_ok=True,parents=True)
BG='#edf3f7';NAVY='#16304a';GREEN='#00765b';RED='#b43136'
class Window:
    def __init__(self,r):
        self.r=r;self.running=False;self.out=queue.Queue();self.state=None
        r.title('期权保护助手 V2  ·  QQQ / SPY');r.configure(bg=BG);r.geometry('1100x810');r.minsize(910,715)
        def band(bg=BG):
            f=tk.Frame(r,bg=bg,padx=16,pady=6);f.pack(fill='x');return f
        def txt(f,v,size=10,color=NAVY):
            tk.Label(f,text=v,bg=f['bg'],fg=color,font=('PingFang SC',size)).pack(side='left',padx=4)
        head=band(NAVY);txt(head,'期权保护助手',18,'white');txt(head,'QQQ  /  SPY     当日期权  ·  买入 CALL / PUT',11,'#aae5d0')
        self.rows=[];self.held=[];self.rules=[]
        line=band('white')
        def ent(f,v,width=6):
            w=ttk.Entry(f,width=width,font=('Helvetica',11));w.insert(0,v);w.pack(side='left',padx=3);return w
        def choose(f,items,width):
            w=ttk.Combobox(f,values=items,width=width,state='readonly');w.current(0);w.pack(side='left',padx=3);return w
        for label,n in [('止损 %','20'),('盈利启动 %','15'),('浮盈回吐 %','40')]:
            txt(line,label);self.rules.append(ent(line,n))
        txt(line,'新仓生效 · 已有记录沿用旧设置',9,GREEN)
        self.mode=ttk.Combobox((row:=band()),width=10,state='readonly',values=['离线演示','只读','模拟','实盘'],font=('PingFang SC',11))
        self.mode.pack(side='left');self.mode.current(0);self.mode.bind('<<ComboboxSelected>>',self.reset)
        txt(row,'TWS 账户号');self.pin=ttk.Entry(row,width=15,show='*',font=('Helvetica',12));self.pin.pack(side='left')
        def btn(f,t,fn,color):
            b=tk.Button(f,text=t,command=fn,bg=color,fg='white',font=('PingFang SC',10),relief='flat',padx=13,pady=5)
            b.pack(side='left',padx=5);return b
        self.go=btn(row,'开始保护',self.start,GREEN);self.stop=btn(row,'停止监控',self.halt,RED);btn(row,'使用说明',self.help,NAVY)
        testrow=band()
        self.testbtn=btn(testrow,'检查 TWS 连接',self.check_link,NAVY)
        txt(testrow,'休市可用 · 模拟选 7497，真实或只读选 7496 · 不下单',11)
        self.checking=False
        self.banner=tk.Label(r,font=('PingFang SC',11,'bold'),bg=BG,fg=NAVY);self.banner.pack(fill='x')
        demo=band();self.demo=btn(demo,'演示买入 $2',self.buy,NAVY)
        self.steps=[btn(demo,'Bid '+q,lambda q=q:self.quote(q),GREEN if i<2 else RED) for i,q in enumerate(['2.30','3.00','2.60','1.60'])]
        row2=band('white')
        self.sym=choose(row2,['QQQ','SPY'],6);self.direction=choose(row2,['CALL','PUT'],5)
        txt(row2,'本金上限 $（空白取净值）',9);self.cap=ent(row2,'',9)
        txt(row2,'每笔 %');self.percent=ent(row2,'',5)
        txt(row2,'目标 |Δ|');self.delta=choose(row2,['0.30','0.40','0.50'],6)
        btn(row2,'查当日期权',self.scan_chain,NAVY)
        pick=band()
        self.options=ttk.Combobox(pick,state='readonly',width=74);self.options.pack(side='left',fill='x',expand=True)
        btn(pick,'买入 1 张…',self.purchase,GREEN)
        actions=band()
        self.hold=ttk.Combobox(actions,state='readonly',width=36);self.hold.pack(side='left',fill='x',expand=True)
        btn(actions,'立即退出所选仓位…',self.exit_trade,RED)
        btn(actions,'交易记录 / 导出',self.history,NAVY)
        self.outside=tk.Label(r,fg=RED,bg=BG,font=('PingFang SC',10));self.outside.pack(fill='x')
        self.status=tk.Text(r,height=5,font=('PingFang SC',11),fg=NAVY,bg='white',relief='flat',padx=12,pady=9,wrap='word')
        self.status.pack(fill='both',expand=True,padx=18,pady=4)
        tk.Label(r,text='本地监控，断网、休眠、行情中断或退出时无保护。无收盘清仓。市价成交价不保证。',fg=RED,bg=BG,font=('PingFang SC',10)).pack()
        self.log=tk.Listbox(r,height=5,bg=NAVY,fg='white',font=('PingFang SC',10),relief='flat')
        self.log.pack(fill='x',padx=18,pady=9)
        self.reset();self.poll();r.protocol('WM_DELETE_WINDOW',self.close)
    def note(self,v):
        self.log.insert(0,datetime.now().strftime('%H:%M:%S')+'   '+v)
        if self.log.size()>150:self.log.delete(150,'end')
    def view(self,v):
        if getattr(self,'last',None)==v:return
        self.last=v
        self.status.config(state='normal');self.status.delete('1.0','end');self.status.insert('end',v);self.status.config(state='disabled')
    def reset(self,*a):
        demo=self.mode.get()=='离线演示'
        self.state=None
        self.hold_list([]);self.rows=[];self.options.set('');self.options.config(values=[])
        self.outside.config(text='')
        for w in self.rules:w.config(state='normal')
        for w in [self.pin,self.go]:w.config(state='disabled' if demo else 'normal')
        for w in [self.demo]+self.steps:w.config(state='normal' if demo else 'disabled')
        self.stop.config(state='disabled')
        self.go.config(text={'只读':'连接只读','模拟':'启动模拟','实盘':'启动实盘'}.get(self.mode.get(),'开始保护'),bg=RED if self.mode.get()=='实盘' else GREEN)
        self.banner.config(text='离线演示 · 不连接券商' if demo else self.mode.get()+' · 尚未启动',fg=NAVY)
        self.view('先点“演示买入 $2”，依次点击 2.30 → 3.00 → 2.60 查看盈利保护。\n重新演示买入后，点击 1.60 查看固定止损。' if demo else '先在本机登录 TWS，输入对应账户号，点击启动。\n仅处理当天可核对的 TWS 手动买入单腿多仓。请先使用只读或模拟。\n已有符合条件的仓位也会接管。请勿同时操作相同合约。')
    def buy(self):
        try:rules=self.risk()
        except ValueError as exc:return self.note(str(exc))
        self.state=create(2,1);self.state.update(rules);self.view(summary(self.state));self.note('离线演示 · 买入 1 张，成本 2.00')
    def quote(self,q):
        if not self.state or self.state['reason']:return self.note('请先点演示买入。')
        why=update(self.state,q);self.view(summary(self.state,float(q))+'\n'+(why+' · 演示退出' if why else '演示持有'))
        self.note('演示 Bid '+q+' · '+(why or '持有'))
    def help(self):
        messagebox.showinfo('使用说明','仅支持 QQQ / SPY 当日期权。停止监控不会平仓。退出需选中仓位并确认。选链仅在空仓使用，买入须确认，IOC 可能未成交。交易记录可导出当前设备收到的当日成交。\n\n先启动，再在 TWS 手动买入。仅单一 U 实盘账户 7496 或 DU 模拟账户 7497，使用客户端 0。只读模式不会下单。\n\n只管理当日手动买入、成交可核对的 QQQ / SPY 标准当日 CALL 或 PUT 多头。不要用于组合、价差或多个程序同时交易。未成交、资料不全、存在同合约挂单或组合挂单时不发单。\n\n采用成交均价和有效实时 Bid，不含手续费。加仓重新计算，减仓保留每股峰值。监控中断时的最高价无法补回。触发后按剩余张数提交一次 DAY 市价卖单，拒单或部分成交请手动处理。\n\n仅美股常规交易时段。请在窗口核对监控状态及模拟成交。遇到异常应立即在 TWS 检查。')
    def risk(self):
        try:
            values=[int(w.get()) for w in self.rules]
            loss,arm,give=values
            if not (1<=loss<=95 and 1<=arm<=300 and 1<=give<=99):raise ValueError()
        except Exception:raise ValueError('止损 1–95、启动 1–300、回吐 1–99，请输入整数百分比')
        return dict(zip(('loss','arm','give'),map(str,values)))
    def hold_list(self,rows):
        last=self.held[self.hold.current()] if self.hold.current()>=0 and self.held else None
        self.held=rows
        self.hold.config(values=[f'{v[1]}  × {v[2]}' for v in rows])
        self.hold.set('')
        if last in rows:self.hold.current(rows.index(last))
        elif len(rows)==1:self.hold.current(0)
    def exit_trade(self):
        i=self.hold.current()
        if self.mode.get()=='离线演示':
            if self.state and not self.state['reason']:
                self.state['reason']='手动退出';self.view('演示 · 已手动退出')
            return
        if not self.running or self.mode.get()=='只读' or i<0:return self.note('请先选中已监控、无挂单且有实时买价的持仓')
        item=self.held[i];q=self.cmd
        if messagebox.askyesno('确认立即退出',f'{self.mode.get()} · {item[1]}\n按市价卖出剩余 {item[2]} 张？成交价格不保证。',default='no') and self.running and self.cmd is q:
            q.put(('close',item,time.monotonic()));self.note('已请求退出，等待持仓复核和成交回报')
    def scan_chain(self):
        if not self.running:return self.note('请先启动只读、模拟或实盘模式')
        try:
            principal=dec(self.cap.get().strip() or '0');pct=dec(self.percent.get())
            if principal<0 or not 0<pct<=100:raise ValueError()
        except Exception:return self.note('请填写每笔百分比，大于 0 且不超过 100。本金留空取账户净值。')
        self.rows=[];self.options.set('');self.options.config(values=[])
        if getattr(self,'scanning',False):return self.note('请等待上次查询结束')
        self.scanning=True
        self.cmd.put(('scan',self.sym.get(),self.direction.get()[0],str(principal),str(pct),float(self.delta.get())))
        self.scanFields=self.form();self.note('查询今日到期日及报价，目标 Delta 仅用于排序')
    def form(self):
        return tuple(v.get() for v in (self.sym,self.direction,self.cap,self.percent,self.delta))
    def purchase(self):
        i=self.options.current()
        if not self.running or self.mode.get() not in ('实盘','模拟'):return self.note('请启动模拟或实盘。只读不会发单。')
        if i<0 or not self.rows or self.form()!=self.scanFields:return self.note('请选择合约，修改条件后需要重新查询')
        token,index,_,name,px=self.rows[i];q=self.cmd
        if messagebox.askyesno('确认限价买入',f'{self.mode.get()} · 账户尾号 {self.pin.get().strip()[-4:]}\n{name}  × 1 张\n限价最高 ${px:.2f}，权利金 ${100*px:.2f}，费用另计。\n成交后按已设规则本地保护，请确认监控状态。立即发送 IOC 限价买单？',default='no') and self.running and self.cmd is q:
            q.put(('buy',token,index));self.rows=[];self.options.set('');self.options.config(values=[])
            self.note('已确认，正在复核报价和仓位')
    def history(self):
        from tkinter import filedialog
        path=filedialog.askopenfilename(initialdir=DATA,title='选择日期和账户记录（仅当前设备）',filetypes=[('本地交易日志','*.db')])
        if not path:return
        try:
            from guard_ib import Journal
            folder=DATA/'复盘'/Path(path).stem
            folder.mkdir(parents=True,exist_ok=True)
            j=Journal(Path(path))
            try:n,k=j.export(folder)
            finally:j.db.close()
            self.note(f'已导出 {n} 笔成交、{k} 笔完整平仓。费用待核请对照 TWS。')
            folder=folder/'交易复盘.html'
            if sys.platform=='darwin':
                import subprocess
                subprocess.Popen(['/usr/bin/open',str(folder)])
            else:os.startfile(str(folder))
        except Exception as e:messagebox.showerror('导出失败','请关闭已打开的复盘文件后重试。'+str(e))

    def check_link(self):
        if self.running or self.checking:return
        port=7497 if self.mode.get()=='模拟' else 7496
        self.checking=True
        self.note('正在只读检查本机端口 '+str(port))
        def task():
            try:
                from guard_ib import probe
                result=probe(port)
            except Exception:result='连接失败，请核对 TWS 登录、API 端口和客户端 0 是否被占用。'
            self.out.put(('probe',result))
        threading.Thread(target=task,daemon=True).start()
    def start(self):
        if self.checking:return messagebox.showinfo('请稍候','正在检查连接，请稍后启动。')
        mode=self.mode.get();pin=self.pin.get().strip().upper()
        if self.running or mode=='离线演示':return
        if not re.fullmatch('DU[0-9]+' if mode=='模拟' else 'U[0-9]+',pin):return messagebox.showwarning('账户','请填写对应的 TWS 账户号。')
        try:rules=self.risk()
        except ValueError as exc:return self.note(str(exc))
        if mode!='只读' and not messagebox.askyesno('确认'+mode+'自动卖出',f'{mode}账户 · 尾号 {pin[-4:]}\n\n本次启动将接管已有及新增的合格当日 QQQ / SPY 期权多头。\n\n新仓跌 {rules["loss"]}% 或曾盈利 {rules["arm"]}% 后回吐最高浮盈 {rules["give"]}%，将自动提交全部剩余张数的市价卖单，不再逐笔询问。\n\n仅限独立单腿。请确认没有价差、组合交易、其他卖单或并行交易程序。断线无保护。\n\n确定启动？',default='no'):return
        for w in self.rules:w.config(state='disabled')
        self.cmd=queue.Queue()
        self.stopflag=threading.Event();self.running=True;self.lastUpdate=time.monotonic()
        for w in (self.mode,self.pin,self.go):w.config(state='disabled')
        self.stop.config(state='normal')
        self.banner.config(text=mode+' · 启动中，等待核对',fg=RED if mode=='实盘' else NAVY);self.view('正在检查时段和账户…')
        def worker():
            try:
                from guard_ib import Desk
                Desk(mode,pin,self.out,self.stopflag,self.cmd,rules).run()
            except Exception:
                self.out.put(('msg','启动失败，请核对本机依赖。'));self.out.put(('done',None))
        threading.Thread(target=worker,daemon=True).start()
    def halt(self):
        if self.running and messagebox.askyesno('停止监控','停止后不再保护，不撤销已提交的委托。确认停止？',default='no'):
            self.stopflag.set();self.banner.config(text='正在停止…')
    def close(self):
        if self.running:self.halt();return
        self.r.destroy()
    def poll(self):
        while not self.out.empty():
            k,v=self.out.get()
            if k=='probe':
                self.checking=False
                self.note(v)
                messagebox.showinfo('TWS 只读检查',v)
            elif k=='msg':self.note(v)
            elif k=='outside':self.outside.config(text=v)
            elif k=='hold':self.hold_list(v)
            elif k=='scanDone':self.scanning=False
            elif k=='options':
                self.rows=v;self.options.set('');self.options.config(values=[z[2] for z in v])
                self.note('按目标 Delta、价差和权利金排序。请选择，20 秒内确认，不自动下单。')
            elif k=='view':
                self.lastUpdate=time.monotonic()
                self.banner.config(text=self.mode.get()+(' · 仅观察，不下单' if self.mode.get()=='只读' else ' · 自动卖出已启用，请核对下方每笔状态'))
                self.view(v)
            else:
                self.scanning=False;self.running=False;self.mode.config(state='readonly');self.reset()
                self.banner.config(text='未保护 · 已停止，请核对 TWS',fg=RED)
                self.view('当前没有运行中的保护。请查看下方记录，并在 TWS 核对持仓和委托。')
        if self.running and time.monotonic()-getattr(self,'lastUpdate',time.monotonic())>5:
            self.banner.config(text='数据刷新超时 · 保护状态不明，请在 TWS 核对',fg=RED)
        self.testbtn.config(state='disabled' if self.running or self.checking else 'normal')
        self.r.after(150,self.poll)
if __name__=='__main__':
    r=tk.Tk()
    with (DATA/'app.lock').open('a+b') as handle:
        import fcntl
        try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            r.withdraw();messagebox.showinfo('期权保护助手','程序已在运行，请查看任务栏。')
        else:Window(r);r.mainloop()
