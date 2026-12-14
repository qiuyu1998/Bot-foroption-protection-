# 期权保护助手 V2 · 中文使用说明

**[点击下载 Windows 和 Mac 合集 ZIP](https://github.com/qiuyu1998/Bot-foroption-protection-/archive/refs/heads/main.zip)**　·　完整解压后先读「使用说明.html」。

This is designed to help to protect your profit and stop loss.

适用于 IBKR Trader Workstation（TWS）和 QQQ、SPY 当日到期的标准美元期权。仅支持单账户、单腿买入的看涨 CALL 和看跌 PUT。两者都能卖出平仓。助手不判断涨跌，不接管卖空、组合或其他到期日。

**先用离线演示，再用模拟账户。** 实盘启动后，已有和新增的合格持仓都可能自动按市价卖出，不再逐笔询问。退出程序、休眠、断网、数据中断或常规交易结束后没有本地保护。没有收盘自动清仓。市价成交价和最大损失均无保证。

## 01　下载与安装

在 GitHub 仓库首页点绿色 **Code → Download ZIP**，或使用朋友发来的原始分享包。完整解压后进入对应系统文件夹。两个系统均需联网安装依赖，安装过程中不会连接券商。先确认来源，遇到系统安全提示不要关闭安全保护。

**Windows 10 / 11 · Intel 或 AMD 64 位**

1. 安装 [Python 3.14.11 官方版](https://www.python.org/downloads/release/python-31411/)，选择 Windows installer (64-bit)，保留 Tcl/Tk、pip 和文件关联。
2. 打开 Windows 文件夹，双击 Install.pyw，点击确定，等待自检通过。若双击打开了编辑器，可右键选择用 Python 启动，或用 Python 3.14 的 IDLE 打开后按 F5。
3. 双击桌面的「期权保护助手 V2 分享版」。安装目录为 %LOCALAPPDATA%/OptionGuardV2。安装后保留 Python。

**Mac · Apple 芯片 M 系列**

1. 点苹果菜单 → 关于本机，确认芯片为 Apple M 系列。Intel Mac 不适用。安装 [Python 3.14.11 官方版](https://www.python.org/downloads/release/python-31411/)，选择 macOS 64-bit universal2 installer。按安装器提示完成证书安装。
2. 打开 Mac 文件夹，双击 Install.command。若文件没有执行权限，可在 Python 3.14 自带的 IDLE 中选择 File → Open 打开 install.py，再选 Run → Run Module。等待完成提示。
3. 打开个人「应用程序」中的「期权保护助手」，也可使用桌面入口。升级会更新原 Mac 助手的启动入口。请先核对持仓，关闭旧版再安装。

## 02　不连券商，先试一遍

启动后选择「离线演示」。保持默认设置，点「演示买入 $2」，依次点击 Bid 2.30 → 3.00 → 2.60。预期显示浮盈回吐退出。再次点演示买入，再点 Bid 1.60，预期显示固定止损。演示不会产生真实订单或券商成交记录。

**默认参数怎么算？** 买入价 2.00 美元，止损 20% 对应买价 1.60。买价涨到 2.30 时盈利达到 15%，启动跟踪。若最高到 3.00，每股最高浮盈为 1.00，回吐其中 40% 后在 2.60 触发。触发看实时买价 Bid，费用和滑点另计。新参数用于新接管的仓位，已有记录沿用旧设置。

## 03　连接自己的 TWS

1. 在同一台电脑登录 [IBKR TWS](https://www.interactivebrokers.com/en/trading/tws.php)，初次选择 Paper Trading 模拟账户。请勿向任何人发送券商密码、验证码或交易记录。
2. 打开 Global Configuration → API → Settings，勾选 Enable ActiveX and Socket Clients，仅允许本机连接。核对模拟端口 7497，真实端口 7496。客户端编号 0 需空闲。参考 [IBKR 官方配置](https://www.interactivebrokers.com/docs/tws-api/doc/api-settings)。
3. 只看真实账户时保留 Read-Only API，助手选择「只读」。要让助手在相应账户提交委托，才需要取消该账户的 Read-Only API。开启写入权限后请确保本机没有不可信的交易程序。
4. 选择助手模式，输入 TWS 账户编号，模拟一般以 DU 开头，真实以 U 开头。这里不用登录用户名或密码。点击「启动模拟」。监控仅在美股常规交易时段运行。Mac 的「检查 TWS 连接」可以在休市时检查连接，不会开启保护。
5. 用模拟账户检查持仓、成交和实时行情。每笔仓位应显示「监控中」。出现未保护、暂停、等待报价或异常，请立即在 TWS 核对。保持电脑唤醒，不要在多台电脑或多个助手中同时管理同一账户。

## 04　选合约、买入与退出

**选链**　相关期权空仓时选择 QQQ 或 SPY、CALL 或 PUT，填写每笔百分比。本金上限留空或填 0 会取美元账户净值。预算按净值和本金上限中较小者乘百分比，再受美元可用资金和现金限制。例：本金上限 5,000 美元、净值不低于上限、每笔 2%，预算最多 100 美元。预留 1 美元不保证覆盖手续费。

**买入**　点「查当日期权」。仅核对纽约当天到期日，检查最接近平值的 14 档，要求实时双边报价、相对价差不超过 10%、绝对 Delta 在 0.20 至 0.60 之间。按目标 Delta 距离、价差和价格列出最多三项。选中后 20 秒内确认买入一张。限价 IOC 未立即成交部分取消。提交后在 TWS 核对成交，再确认助手已接管。筛选排名不代表盈利概率。

**退出**　选择已监控的仓位，点「立即退出所选仓位」并确认。只有通过持仓、实时行情和挂单检查后才会提交全部剩余张数的市价卖单。若不能提交、拒单或未成交，直接在 TWS 核对处理。不要重复发单。

**停止监控不会平仓，也不会撤销已提交的订单。** 即使助手正在运行，也要在收盘前自行核对仓位和到期风险。

## 05　交易复盘与排查

点「交易记录 / 导出」，选择对应模式和日期的 .db 文件。浏览器会打开本地报告，旁边有成交明细、平仓复盘、保护日志、参数对照四份 CSV。交易时间按纽约显示。手续费缺失时显示费用待核。以券商成交和结单为准。

退出后保持运行，才能尝试记录 5、10、15 分钟后的买价。每个时间点仅取随后 15 秒内的首个可见买价。重查同方向期权链、重新买入、断线或收盘可能中断采集。参数对照仅回放实际持仓期间采集到的单张交易报价，不能视为模拟成交收益。

**查不到当日期权**　核对纽约交易日、美元账户数据、预算、实时行情及 Delta 权限。在 TWS 的 More 中查看 Weeklies / Quarterlies，参考 [IBKR 期权链设置](https://www.interactivebrokers.com/support/faq/content/show-more-contracts-option-chains-38467736)。其他到期日不会自动替代或获得保护。

**安装失败**　检查 Python 版本、芯片、网络和安装日志。Windows 在 %LOCALAPPDATA%/OptionGuardV2/install.log，Mac 在 ~/Library/Application Support/OptionGuard/install.log。分享版仅完成 Windows 离线功能测试，Mac 需真机确认，券商连接和下单需在模拟账户自行验证。

**保护隐私**　数据保存在上面安装目录下的 protection_data 文件夹，不会自动同步。只转发原始下载包，不要发安装目录、数据库、日志、账户截图或复盘报告。
