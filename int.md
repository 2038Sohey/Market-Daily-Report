
# Treasury Intraday Chart — Excel

## 1. Objective

Bloomberg Excel Add-inを使用し、米国債のGeneric Yieldの
前営業日CLSからの変化を5分足チャートとして表示する。

### Specification

- Instruments: 2Y, 5Y, 10Y, 30Y
- Frequency: 5 minutes
- Start: 08:00 JST
- End: Selected NY Close
- Close selection: 15:00 / 16:00 / 17:00 ET
- Default Close: 17:00 ET
- Y-axis: Change from previous CLS (bp)
- X-axis: JST
- London Entry: 08:00 London Time
- NY Entry: 08:00 New York Time
- US/UK DST: Automatically adjusted
- Data Source: Bloomberg Excel BDH
- Missing values: No artificial interpolation
- Chart Type: XY Scatter with straight lines


## 2. Workbook Structure

| Sheet    | Purpose                          |
|----------|----------------------------------|
| Intraday | Configuration and final chart    |
| Raw      | Bloomberg BDH raw data           |
| Calc     | Data alignment and bp calculation|

原則として毎朝変更するのはReport DateとCLSのみ。


## 3. Sheet: Intraday

### 3.1 Configuration

| Cell | Description              | Value      |
|------|--------------------------|------------|
| A2   | Report Date              |            |
| A3   | Previous Trading Date    |            |
| A4   | Close Time (ET)          |            |
| A5   | NY-JST Offset            |            |
| A6   | Previous NY-JST Offset   |            |
| A7   | Chart Start (JST)        |            |
| A8   | Chart End (JST)          |            |
| A9   | Previous CLS (JST)       |            |
| A10  | Bar Timestamp Adjustment |            |
| A11  | London-JST Offset        |            |
| A12  | London Entry (JST)       |            |
| A13  | New York Entry (JST)     |            |

### 3.2 Input Values

B2:
2026/12/11

B3:
2026/12/10

B4:
17:00

B4についてはデータの入力規則を設定する。

List:
15:00,16:00,17:00

B2、B3はExcelの日付型、
B4はExcelの時刻型として入力する。

B3は当面手入力とする。
将来的にはTreasury Trading Calendarを利用して自動化する。


### 3.3 US Daylight Saving Time

B5:

=LET(y,YEAR(B2),m,DATE(y,3,1),n,DATE(y,11,1),s,m+MOD(1-WEEKDAY(m),7)+7,e,n+MOD(1-WEEKDAY(n),7),IF(AND(B2>=s,B2<e),13,14))

B6:

=LET(y,YEAR(B3),m,DATE(y,3,1),n,DATE(y,11,1),s,m+MOD(1-WEEKDAY(m),7)+7,e,n+MOD(1-WEEKDAY(n),7),IF(AND(B3>=s,B3<e),13,14))

US DST:
- Start: Second Sunday in March
- End: First Sunday in November
- Summer: JST = ET + 13 hours
- Winter: JST = ET + 14 hours


### 3.4 Chart Time Range

B7:

=B2+TIME(8,0,0)

B8:

=B2+B4+B5/24

B9:

=B3+B4+B6/24

B10:

=TIME(0,5,0)

B10はBloombergのBar Timestampが
開始時刻を指す場合の補正値。

終了時刻を指す場合は以下に変更する。

=0

Bar Timestampの定義は実機で確認する。


### 3.5 UK Daylight Saving Time

B11:

=LET(y,YEAR(B2),m,EOMONTH(DATE(y,3,1),0),o,EOMONTH(DATE(y,10,1),0),s,m-MOD(WEEKDAY(m)-1,7),e,o-MOD(WEEKDAY(o)-1,7),IF(AND(B2>=s,B2<e),8,9))

UK DST:
- Start: Last Sunday in March
- End: Last Sunday in October
- Summer: JST = London Time + 8 hours
- Winter: JST = London Time + 9 hours


### 3.6 Session Entry

B12:

=B2+TIME(8,0,0)+B11/24

B13:

=B2+TIME(8,0,0)+B5/24

Session Entryはチャート上の参照時刻であり、
Treasury市場の厳密な開場時刻ではない。


### 3.7 Cell Formatting

B2:B3:
yyyy/mm/dd

B4:
hh:mm

B5:B6:
0

B7:B9:
yyyy/mm/dd hh:mm

B10:
hh:mm

B11:
0

B12:B13:
yyyy/mm/dd hh:mm


## 4. Sheet: Raw

### 4.1 Ticker Configuration

A1:
USGG2YR Index

D1:
USGG5YR Index

G1:
USGG10YR Index

J1:
USGG30YR Index


### 4.2 Column Configuration

| Column | Description |
|--------|-------------|
| A      | 2Y Time     |
| B      | 2Y Yield    |
| C      | Blank       |
| D      | 5Y Time     |
| E      | 5Y Yield    |
| F      | Blank       |
| G      | 10Y Time    |
| H      | 10Y Yield   |
| I      | Blank       |
| J      | 30Y Time    |
| K      | 30Y Yield   |

Row 1: Bloomberg Ticker
Row 2: Column Header
Row 3 onwards: Bloomberg Data


### 4.3 Column Headers

A2: Timestamp
B2: Yield
D2: Timestamp
E2: Yield
G2: Timestamp
H2: Yield
J2: Timestamp
K2: Yield


### 4.4 Bloomberg BDH

A3:

=BDH(A$1,"LAST_PRICE",TEXT(Intraday!$B$9-TIME(0,30,0),"mm/dd/yyyy hh:mm:ss"),TEXT(Intraday!$B$8,"mm/dd/yyyy hh:mm:ss"),"BarTp=T","BarSz=5","Dts=S","Sort=A")

D3:

=BDH(D$1,"LAST_PRICE",TEXT(Intraday!$B$9-TIME(0,30,0),"mm/dd/yyyy hh:mm:ss"),TEXT(Intraday!$B$8,"mm/dd/yyyy hh:mm:ss"),"BarTp=T","BarSz=5","Dts=S","Sort=A")

G3:

=BDH(G$1,"LAST_PRICE",TEXT(Intraday!$B$9-TIME(0,30,0),"mm/dd/yyyy hh:mm:ss"),TEXT(Intraday!$B$8,"mm/dd/yyyy hh:mm:ss"),"BarTp=T","BarSz=5","Dts=S","Sort=A")

J3:

=BDH(J$1,"LAST_PRICE",TEXT(Intraday!$B$9-TIME(0,30,0),"mm/dd/yyyy hh:mm:ss"),TEXT(Intraday!$B$8,"mm/dd/yyyy hh:mm:ss"),"BarTp=T","BarSz=5","Dts=S","Sort=A")


### 4.5 Bloomberg Parameters

LAST_PRICE:
Generic Yieldの観測値

BarTp=T:
Trade Bar

BarSz=5:
5-minute interval

Dts=S:
Timestamp表示

Sort=A:
Ascending order

Start:
Previous CLSの30分前

End:
Selected Report Date Close


### 4.6 Formatting

Columns A, D, G, J:
yyyy/mm/dd hh:mm:ss

Columns B, E, H, K:
0.0000

Timestamp列は十分な幅を確保する。

Bloombergの返却するTimestampがJSTであることを確認する。
BDHがヘッダー行を返す場合はデータ開始行を調整する。


## 5. Sheet: Calc

### 5.1 Cell Layout

| Cell | Value        |
|------|--------------|
| A1   | Tenor        |
| B1   | 2Y           |
| C1   | 5Y           |
| D1   | 10Y          |
| E1   | 30Y          |
| A2   | Previous CLS |
| A4   | Time (JST)   |
| B4   | 2Y           |
| C4   | 5Y           |
| D4   | 10Y          |
| E4   | 30Y          |
| F4   | Zero         |

Row 5 onwards:
Time series data


### 5.2 Previous Close Yield

B2:

=LET(t,INDEX(Raw!$A$3:$K$3000,0,1+3*(COLUMN()-2)),v,INDEX(Raw!$A$3:$K$3000,0,2+3*(COLUMN()-2)),XLOOKUP(ROUND((Intraday!$B$9-Intraday!$B$10)*1440,0),IFERROR(ROUND(t*1440,0),-1),IF(ISNUMBER(v),v,NA()),NA(),0))

Copy:
B2:E2

Description:

前営業日の指定CLS時刻に対応する
Generic Yieldを取得する。

時刻は分単位の整数に変換して比較する。
Excelの浮動小数点誤差を回避するため。

指定時刻の観測値が存在しない場合は
#N/Aを返す。

無条件のForward Fillは行わない。


### 5.3 Timestamp Generation

A5:

=SEQUENCE(1+ROUND((Intraday!$B$8-Intraday!$B$7)*288,0),1,Intraday!$B$7,1/288)

Description:

Chart StartからChart Endまで
5分間隔のTimestampを生成する。

1 day = 288 five-minute intervals

冬時間17:00 ETの場合:

Start:
2026/12/11 08:00 JST

End:
2026/12/12 07:00 JST

Duration:
23 hours

Number of intervals:
276

Number of timestamps:
277


### 5.4 Intraday Yield Change

B5:

=IF($A5="",NA(),LET(t,INDEX(Raw!$A$3:$K$3000,0,1+3*(COLUMN()-2)),v,INDEX(Raw!$A$3:$K$3000,0,2+3*(COLUMN()-2)),y,XLOOKUP(ROUND(($A5-Intraday!$B$10)*1440,0),IFERROR(ROUND(t*1440,0),-1),IF(ISNUMBER(v),v,NA()),NA(),0),(y-B$2)*100))

Copy:
B5:E300

Formula:

Change(bp) = (Yield(t) - Previous CLS Yield) * 100

Example:

Previous CLS = 4.250%
Current Yield = 4.285%

Change = (4.285 - 4.250) * 100
       = +3.5bp

東京時間08:00の観測値をゼロにするのではなく、
前営業日の指定CLSをゼロとする。


### 5.5 Zero Line

F5:

=IF(ISNUMBER(A5),0,NA())

Copy:
F5:F300

ゼロラインを独立したチャート系列として追加する。


### 5.6 Formatting

B2:E2:
0.000

Column A:
hh:mm

Columns B:E:
+0.0;-0.0;0.0

Column F:
0


## 6. Session Marker Data

Calcシートに補助系列を作成する。


### 6.1 Y-axis Range

H1:
Lower Bound

I1:
Upper Bound

H2:

=IFERROR(MIN(-1,FLOOR.MATH(AGGREGATE(15,6,B5:E300,1),1)),-1)

I2:

=IFERROR(MAX(1,CEILING.MATH(AGGREGATE(14,6,B5:E300,1),1)),1)

欠損値を除外して上下限を計算し、
ゼロが表示範囲に入るようにする。


### 6.2 London Entry

H4:
LDN Time

I4:
LDN Y

H5:

=Intraday!$B$12

H6:

=Intraday!$B$12

I5:

=$H$2

I6:

=$I$2


### 6.3 New York Entry

K4:
NY Time

L4:
NY Y

K5:

=Intraday!$B$13

K6:

=Intraday!$B$13

L5:

=$H$2

L6:

=$I$2


## 7. Dynamic Chart Range

Excelの名前の管理から以下の名前を定義する。

Scope:
Workbook


### ChartTime

=Calc!$A$5#


### Chart2Y

=Calc!$B$5:INDEX(Calc!$B:$B,4+ROWS(Calc!$A$5#))


### Chart5Y

=Calc!$C$5:INDEX(Calc!$C:$C,4+ROWS(Calc!$A$5#))


### Chart10Y

=Calc!$D$5:INDEX(Calc!$D:$D,4+ROWS(Calc!$A$5#))


### Chart30Y

=Calc!$E$5:INDEX(Calc!$E:$E,4+ROWS(Calc!$A$5#))


### ChartZero

=Calc!$F$5:INDEX(Calc!$F:$F,4+ROWS(Calc!$A$5#))


日付やCLSの変更によって観測数が変わっても、
チャート系列の参照範囲が自動的に変化する。

Excelのバージョンによっては、
スピル参照を名前の管理経由で使用する必要がある。


## 8. Chart Creation

### 8.1 Chart Type

Insert
  -> Scatter
  -> Scatter with Straight Lines

Do not use:
- Category-axis line chart
- Smoothed lines
- Markers


### 8.2 Data Series

| Series | X Values  | Y Values  |
|--------|-----------|-----------|
| 2Y     | ChartTime | Chart2Y   |
| 5Y     | ChartTime | Chart5Y   |
| 10Y    | ChartTime | Chart10Y  |
| 30Y    | ChartTime | Chart30Y  |
| Zero   | ChartTime | ChartZero |
| LDN    | H5:H6     | I5:I6     |
| NY     | K5:K6     | L5:L6     |

Named Rangeをチャートで使用するときは
Workbook名を付けて参照する。

Example:

=Overview.xlsx!ChartTime

=Overview.xlsx!Chart2Y

LDN、NYの補助系列はCalcシートを参照する。


### 8.3 Chart Title

Treasury Intraday

Title用セルを作る場合:

="Treasury Intraday"

Subtitle用セル:

=TEXT(B2,"dd mmm yyyy")&" | "&TEXT(B4,"hh:mm")&" ET"

Source Note:

USGG | vs Previous Session Close

チャートタイトルは最小限とする。


## 9. Chart Design

### 9.1 General

Background:
#FFFFFF

Chart Border:
None

Plot Area Border:
None

Width:
Approximately 21 cm

Height:
Approximately 9 cm

Font:
Arial / Aptos / Helvetica

Title Font Size:
14 pt

Axis Font Size:
9 pt

Legend Font Size:
9 pt

Legend Position:
Top

Line Smoothing:
Disabled

Data Markers:
None


### 9.2 Yield Series Colors

| Tenor | HEX     | RGB          |
|-------|---------|--------------|
| 2Y    | #172B3A | 23,43,58     |
| 5Y    | #477EA4 | 71,126,164   |
| 10Y   | #16816B | 22,129,107   |
| 30Y   | #AC792D | 172,121,45   |

Line Width:
1.25 pt

Line Style:
Solid


### 9.3 Zero Line

Color:
#919AA2

RGB:
145,154,162

Width:
0.75 pt

Line Style:
Solid

Legend:
Remove


### 9.4 Session Marker Lines

Color:
#A2A9B0

RGB:
162,169,176

Width:
0.75 pt

Line Style:
Dashed

Marker:
None

Labels:
LDN
NY

Legend:
Remove


### 9.5 Gridlines

Horizontal Gridlines:
Enabled

Vertical Gridlines:
Disabled

Color:
#E3E6E9

RGB:
227,230,233

Width:
0.5 pt


### 9.6 Y-axis

Title:
Change (bp)

Number Format:
+0.0;-0.0;0

Minimum:
Auto

Maximum:
Auto

Major Unit:
Auto

ゼロを必ず表示範囲に含める。
極端な相場変動に対応するため固定レンジは使用しない。


### 9.7 X-axis

Title:
JST

Number Format:
hh:mm

Major Unit:
0.125

0.125 day = 3 hours

Minimum:
Auto, or Chart Start

Maximum:
Auto, or Chart End

Excelの標準UIでは軸の上下限をセルに直接リンク
できないため、厳密な自動変更にはVBA等が必要。

当面は自動設定を使用する。


### 9.8 Missing Values

Hidden and Empty Cells:
Show empty cells as gaps

対応するExcelバージョンでは、
#N/Aを空白セルとして表示する設定を使用する。

Missing Observations:
Do not replace with zero.
Do not connect gaps indiscriminately.
Do not interpolate artificial market observations.


## 10. Final Value Labels

各年限の最新有効観測値を
チャート右端に表示することが望ましい。

Calcシートに以下の補助セルを作成する。

H9:
Latest 2Y

I9:
Latest 5Y

J9:
Latest 10Y

K9:
Latest 30Y

H10:

=LOOKUP(2,1/ISNUMBER(B5:B300),B5:B300)

I10:

=LOOKUP(2,1/ISNUMBER(C5:C300),C5:C300)

J10:

=LOOKUP(2,1/ISNUMBER(D5:D300),D5:D300)

K10:

=LOOKUP(2,1/ISNUMBER(E5:E300),E5:E300)

Number Format:
+0.0;-0.0;0.0

注意:
最新有効観測値が指定CLS時刻の値とは限らない。

将来的に最終観測Timestampも確認し、
欠損やStale Quoteを識別できるようにする。


## 11. Roll Handling

Intraday Chart:
Use Generic Yield Index.

Treasury Curve:
Use fixed CUSIP.

GenericのBenchmark交代によって、
Intraday Chartに段差が生じる可能性がある。

Roll日は必要に応じて注記する。

Do not artificially remove the discontinuity.
Do not force the chart to match the fixed-CUSIP
Treasury Curve.


## 12. Relationship with BQuant Market Monitor

### Treasury Curve

Environment:
BQuant

Instruments:
Individual Treasury CUSIPs

Tenors:
2Y, 3Y, 5Y, 7Y, 10Y, 20Y, 30Y

Pricing Sources:

15:00 ET = BVN3
16:00 ET = BVN4
17:00 ET = BGN (provisional)

Daily Change:
Same CUSIP and same Pricing Source

Roll:
Display new and old securities.


### Treasury Intraday

Environment:
Excel

Instruments:

USGG2YR Index
USGG5YR Index
USGG10YR Index
USGG30YR Index

Frequency:
5 minutes

Baseline:
Previous selected Generic CLS

Daily Change:
Same Generic Index and same time convention


### Important

Treasury CurveとTreasury Intradayでは、
銘柄定義およびPricing Sourceが異なる。

そのため、Treasury Intradayの最終値と
Treasury CurveのDaily Changeが完全に一致する
必要はない。

BGNの17:00 ETという時刻定義は暫定である。


## 13. Daily Workflow

Step 1:
Open Excel Workbook.

Step 2:
Set Report Date.

Step 3:
Set Previous Trading Date.

Step 4:
Select Close Time.

Step 5:
Bloomberg Refresh.

Step 6:
Confirm raw data availability.

Step 7:
Confirm previous CLS for all four tenors.

Step 8:
Confirm chart coverage.

Step 9:
Copy the chart as a picture.

Step 10:
Paste into Outlook market commentary email.


## 14. Validation Checklist

### Bloomberg Data

- [ ] USGG2YR Index data available
- [ ] USGG5YR Index data available
- [x] USGG10YR Index data returned by BDH
- [ ] USGG30YR Index data available
- [ ] Timestamp interval is five minutes
- [ ] Timestamp timezone is JST
- [ ] Bar timestamp start/end convention verified
- [ ] Yield values are in percentage units
- [ ] All four tenor baselines available
- [ ] Full Asian/London/NY coverage confirmed

### Calculations

- [ ] Previous Trading Date is correct
- [ ] Previous CLS is from the correct date
- [ ] 3pm / 4pm / 5pm selection works
- [ ] Daily changes calculated in bp
- [ ] US DST works
- [ ] UK DST works independently
- [ ] Missing values do not become zero
- [ ] No look-ahead observations
- [ ] Weekend and holiday handling works

### Chart

- [ ] Four yield series displayed
- [ ] Dynamic chart ranges work
- [ ] Zero line displayed
- [ ] London Entry displayed
- [ ] New York Entry displayed
- [ ] Axis date/time correctly formatted
- [ ] Missing observations displayed as gaps
- [ ] Final value labels correctly aligned
- [ ] Minimal title and sharp visual design
- [ ] Outlook image quality acceptable


## 15. Future Improvements

- Automatic previous Treasury trading date
- Automatic Report Date selection
- Treasury holiday calendar
- Early-close handling
- Stale Quote detection
- Automatic dynamic axis limits
- Automatic endpoint labels
- One-click refresh and image export
- Automatic chart title update
- Roll-day annotation
- Integration with BQuant-generated figures
- Optional BQuant Enterprise Intraday provider


## 16. Current Status

Confirmed:

- Bloomberg Excel BDH returns USGG10YR observations.
- BQL daily Treasury Yield retrieval works.
- Historical Treasury CUSIP resolution works.
- BVN3, BVN4 and BGN return historical yields.
- BGN is provisionally assigned to 17:00 ET.

Not Confirmed:

- Excel BDH timestamp timezone.
- Exact timestamp convention of five-minute bars.
- Full-session coverage for all four maturities.
- Exact historical BGN closing timestamp.
- All Excel formulas in this document.

BQuant Desktop native Intraday retrieval:
Unavailable through the tested methods.

Implementation decision:
Use Excel for Treasury Intraday and BQuant for
the remaining daily Market Monitor components.

END
