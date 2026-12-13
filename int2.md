
# Treasury Intraday Monitor — Excel
Version 2.0


## 1. Objective

Bloomberg Excel Add-inを使用して、
米国債Generic Yieldの前営業日CLSからの
変化幅を5分足チャートとして表示する。

BQuant Market MonitorのIntraday部分を
Excelで独立して実装する。


## 2. Specification

| Item          | Specification          |
|---------------|------------------------|
| Instruments   | 2Y, 5Y, 10Y, 30Y       |
| Frequency     | 5 minutes              |
| Timezone      | New York Time (ET)     |
| Start         | Previous Day 19:00 ET  |
| End           | Selected CLS           |
| CLS Selection | 15:00 / 16:00 / 17:00  |
| Default CLS   | 17:00 ET               |
| Baseline      | Previous Trading CLS   |
| Y-axis        | Change (bp)            |
| X-axis        | ET                     |
| London Entry  | 03:00 ET               |
| NY Entry      | 08:00 ET               |
| Data Source   | Bloomberg Excel BDH    |
| Chart Type    | XY Scatter             |
| VBA           | Not required           |
| Python        | Not required           |


### 2.1 Timezone Policy

すべての日時をETで統一する。

Bloomberg BDH:
TZ=New_York

Excel内でのJST変換は行わない。
米国DSTの計算も不要。

Chart Start:
Previous Calendar Day 19:00 ET

冬時間では09:00 JSTに相当する。
夏時間では08:00 JSTに相当する。

JSTの開始時刻を固定するよりも、
ET基準の簡潔な設計を優先する。

London Entryは03:00 ETに固定する。
米英のDST切替日が異なる期間については、
実際の08:00 London Timeとのずれを許容する。


## 3. Workbook Structure

Workbook Name:
Treasury_Intraday.xlsx

| Sheet    | Purpose                       |
|----------|-------------------------------|
| Intraday | Configuration and final chart |
| Raw      | Bloomberg BDH data            |
| Calc     | Calculations and diagnostics  |

各シート名は完全に一致させる。


## 4. Sheet: Intraday

### 4.1 Cell Layout

A列: Variable Name
B列: Variable Value

以下のTSVをIntraday!A1に貼り付ける。

--- BEGIN TSV ---

Parameter	Value
Report Date	2026/12/11
Previous Trading Date	2026/12/10
Close Time (ET)	17:00
Start Time (ET)	19:00
Bar Size (min)	5
Chart Start (ET)	=B2-1+B5
Chart End (ET)	=B2+B4
Previous CLS (ET)	=B3+B4
Bar Timestamp Adjustment	=TIME(0,5,0)
Time Zone	New_York
London Entry (ET)	=B2+TIME(3,0,0)
New York Entry (ET)	=B2+TIME(8,0,0)
Lookback (min)	30
BDH Start (ET)	=B9-B14/1440
BDH End (ET)	=B8
Expected Points	=1+ROUND((B8-B7)*1440/B6,0)
Chart Title	Treasury Intraday
Chart Subtitle	=TEXT(B2,"dd mmm yyyy")&" | "&TEXT(B4,"hh:mm")&" ET"
Source Note	USGG | vs Previous Session Close

--- END TSV ---


### 4.2 Cell Reference

| Cell | Variable                 |
|------|--------------------------|
| B2   | Report Date              |
| B3   | Previous Trading Date    |
| B4   | Close Time               |
| B5   | Start Time               |
| B6   | Bar Size                 |
| B7   | Chart Start              |
| B8   | Chart End                |
| B9   | Previous CLS             |
| B10  | Bar Timestamp Adjustment |
| B11  | Time Zone                |
| B12  | London Entry             |
| B13  | New York Entry           |
| B14  | Lookback Minutes         |
| B15  | BDH Start                |
| B16  | BDH End                  |
| B17  | Expected Points          |
| B18  | Chart Title              |
| B19  | Chart Subtitle           |
| B20  | Source Note              |


### 4.3 Daily Input

通常変更するセル:

B2: Report Date
B3: Previous Trading Date
B4: Close Time

B3は前営業日を手入力する。

単純にB2-1とはしない。
Weekend及びTreasury Holidayを考慮する。


### 4.4 Close Time Selection

Cell:
B4

Data Validation:
List

Source:
15:00,16:00,17:00

時刻型として認識されていることを確認する。


### 4.5 Cell Formatting

B2:B3:
yyyy/mm/dd

B4:B5:
hh:mm

B6:
0

B7:B9:
yyyy/mm/dd hh:mm

B10:
hh:mm

B12:B13:
yyyy/mm/dd hh:mm

B14:
0

B15:B16:
yyyy/mm/dd hh:mm

B17:
0


### 4.6 Expected Output

Example:

Report Date:
2026/12/11

Previous Trading Date:
2026/12/10

Close Time:
17:00 ET

Previous CLS:
2026/12/10 17:00

BDH Start:
2026/12/10 16:30

Chart Start:
2026/12/10 19:00

London Entry:
2026/12/11 03:00

NY Entry:
2026/12/11 08:00

Chart End:
2026/12/11 17:00

Expected Points:
265


### 4.7 Bar Timestamp Adjustment

Intraday!B10:

Barの開始時刻が返される場合:
=TIME(0,5,0)

Barの終了時刻が返される場合:
=0

Example:

Timestamp = 16:55
Bar Period = 16:55-17:00

このBarの終了時点を17:00 CLSとして使用する場合、
B10 = 00:05

現時点では00:05を暫定設定とする。

BloombergのTimestamp Conventionを確認した上で
最終決定する。

単に欠損を解消する目的で変更しない。


## 5. Sheet: Raw

### 5.1 Purpose

Bloombergから各年限の5分足を取得する。

各年限は独立したTimestampを持つ。

観測件数やTimestampが異なる可能性があるため、
Rawデータの行番号だけで年限間を対応させない。


### 5.2 Instruments

| Tenor | Bloomberg Ticker |
|-------|------------------|
| 2Y    | USGG2YR Index    |
| 5Y    | USGG5YR Index    |
| 10Y   | USGG10YR Index   |
| 30Y   | USGG30YR Index   |


### 5.3 Paste-ready TSV

以下をRaw!A1に一括貼り付けする。

既存のBloomberg出力範囲は事前にクリアする。

--- BEGIN TSV ---

USGG2YR Index	Yield		USGG5YR Index	Yield		USGG10YR Index	Yield		USGG30YR Index	Yield
Timestamp	2Y	Separator	Timestamp	5Y	Separator	Timestamp	10Y	Separator	Timestamp	30Y
=BDH(A$1,"LAST_PRICE",TEXT(Intraday!$B$15,"mm/dd/yyyy hh:mm:ss"),TEXT(Intraday!$B$16,"mm/dd/yyyy hh:mm:ss"),"BarTp=T","BarSz="&Intraday!$B$6,"TZ=New_York")			=BDH(D$1,"LAST_PRICE",TEXT(Intraday!$B$15,"mm/dd/yyyy hh:mm:ss"),TEXT(Intraday!$B$16,"mm/dd/yyyy hh:mm:ss"),"BarTp=T","BarSz="&Intraday!$B$6,"TZ=New_York")			=BDH(G$1,"LAST_PRICE",TEXT(Intraday!$B$15,"mm/dd/yyyy hh:mm:ss"),TEXT(Intraday!$B$16,"mm/dd/yyyy hh:mm:ss"),"BarTp=T","BarSz="&Intraday!$B$6,"TZ=New_York")			=BDH(J$1,"LAST_PRICE",TEXT(Intraday!$B$15,"mm/dd/yyyy hh:mm:ss"),TEXT(Intraday!$B$16,"mm/dd/yyyy hh:mm:ss"),"BarTp=T","BarSz="&Intraday!$B$6,"TZ=New_York")

--- END TSV ---


### 5.4 Column Reference

| Column | Content      |
|--------|--------------|
| A      | 2Y Timestamp |
| B      | 2Y Yield     |
| C      | Separator    |
| D      | 5Y Timestamp |
| E      | 5Y Yield     |
| F      | Separator    |
| G      | 10Y Timestamp|
| H      | 10Y Yield    |
| I      | Separator    |
| J      | 30Y Timestamp|
| K      | 30Y Yield    |

BDH Formula Cells:

A3
D3
G3
J3

Bloombergが独自のHeaderを返す場合も、
TimestampとYieldの列位置は上記に合わせる。


### 5.5 BDH Parameters

LAST_PRICE:
Generic Yield

BarTp=T:
Trade Bar

BarSz=5:
5-minute Bar

TZ=New_York:
New York Time

Start:
Previous CLS - 30 minutes

End:
Selected Current CLS

BDHの時刻引数は秒まで指定する。
Excel上のTimestamp表示は分単位で構わない。


### 5.6 Formatting

A:A
D:D
G:G
J:J

Custom Format:
yyyy/mm/dd hh:mm

B:B
E:E
H:H
K:K

Custom Format:
0.0000

Timestamp列の幅:
22 characters

Yield列の幅:
12 characters


### 5.7 Validation

Timestampが数値型であることを確認する。

=ISNUMBER(Raw!A3)

Expected:
TRUE

日付を含むことを確認する。

=TEXT(Raw!A3,"yyyy/mm/dd hh:mm")

Expected:
Actual Date and Time

hh:mmとhh:mm:ssは表示形式の違いであり、
Excel内部の日時型には影響しない。


## 6. Sheet: Calc

### 6.1 Purpose

- Previous CLSの抽出
- 共通Timestampの生成
- 4年限のTimestamp照合
- 前日比bpの計算
- Zero Lineの生成
- London / NY Entryの生成
- Latest Valueの取得
- Diagnostics


### 6.2 Cell Layout

| Range   | Purpose              |
|---------|----------------------|
| A1:F1   | Tenor Header         |
| A2:E2   | Previous CLS         |
| A3      | Section Label        |
| A4:F4   | Chart Header         |
| A5:F... | Chart Data           |
| H1:I2   | Y-axis Bounds        |
| H4:L6   | Session Lines        |
| H9:K10  | Latest Values        |
| H15:L29 | Diagnostics          |

IMPORTANT:

Calc!A4 = Time (ET)
Calc!A5 = SEQUENCE Formula

A4は文字列である。
A5が最初のTimestampである。

すべての数式はこの配置を前提とする。


### 6.3 Paste-ready TSV

既存のCalc!A1:L3000をクリアする。

以下のTSV全体をCalc!A1に一括貼り付けする。

数式を下方向にコピーする必要はない。
SEQUENCEとXLOOKUPのスピルを使用する。

空白行による行番号のずれを避けるため、
補助系列の各行にもラベルを配置している。

--- BEGIN TSV ---

Tenor	2Y	5Y	10Y	30Y	Zero	Section	Lower Bound	Upper Bound
Previous CLS	=XLOOKUP(ROUND((Intraday!$B$9-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$A$3:$A$3000*1440,0),-1),IF(ISNUMBER(Raw!$B$3:$B$3000),Raw!$B$3:$B$3000,NA()),NA(),0)	=XLOOKUP(ROUND((Intraday!$B$9-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$D$3:$D$3000*1440,0),-1),IF(ISNUMBER(Raw!$E$3:$E$3000),Raw!$E$3:$E$3000,NA()),NA(),0)	=XLOOKUP(ROUND((Intraday!$B$9-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$G$3:$G$3000*1440,0),-1),IF(ISNUMBER(Raw!$H$3:$H$3000),Raw!$H$3:$H$3000,NA()),NA(),0)	=XLOOKUP(ROUND((Intraday!$B$9-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$J$3:$J$3000*1440,0),-1),IF(ISNUMBER(Raw!$K$3:$K$3000),Raw!$K$3:$K$3000,NA()),NA(),0)		Bounds	=IFERROR(MIN(-1,FLOOR.MATH(AGGREGATE(15,6,B5:E3000,1),1)),-1)	=IFERROR(MAX(1,CEILING.MATH(AGGREGATE(14,6,B5:E3000,1),1)),1)
Change (bp)
Time (ET)	2Y	5Y	10Y	30Y	Zero	Session	LDN Time	LDN Y		NY Time	NY Y
=SEQUENCE(Intraday!$B$17,1,Intraday!$B$7,Intraday!$B$6/1440)	=(XLOOKUP(ROUND(($A$5#-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$A$3:$A$3000*1440,0),-1),IF(ISNUMBER(Raw!$B$3:$B$3000),Raw!$B$3:$B$3000,NA()),NA(),0)-B$2)*100	=(XLOOKUP(ROUND(($A$5#-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$D$3:$D$3000*1440,0),-1),IF(ISNUMBER(Raw!$E$3:$E$3000),Raw!$E$3:$E$3000,NA()),NA(),0)-C$2)*100	=(XLOOKUP(ROUND(($A$5#-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$G$3:$G$3000*1440,0),-1),IF(ISNUMBER(Raw!$H$3:$H$3000),Raw!$H$3:$H$3000,NA()),NA(),0)-D$2)*100	=(XLOOKUP(ROUND(($A$5#-Intraday!$B$10)*1440,0),IFERROR(ROUND(Raw!$J$3:$J$3000*1440,0),-1),IF(ISNUMBER(Raw!$K$3:$K$3000),Raw!$K$3:$K$3000,NA()),NA(),0)-E$2)*100	=IF(ISNUMBER(A5#),0,NA())	Lower	=Intraday!$B$12	=$H$2		=Intraday!$B$13	=$H$2
						Upper	=Intraday!$B$12	=$I$2		=Intraday!$B$13	=$I$2
						-
						-
						Latest	2Y	5Y	10Y	30Y
						Value	=IFERROR(LOOKUP(2,1/ISNUMBER(B5#),B5#),NA())	=IFERROR(LOOKUP(2,1/ISNUMBER(C5#),C5#),NA())	=IFERROR(LOOKUP(2,1/ISNUMBER(D5#),D5#),NA())	=IFERROR(LOOKUP(2,1/ISNUMBER(E5#),E5#),NA())
						-
						-
						-
						-
						Check	Diagnostics	2Y	5Y	10Y	30Y
							Chart Start	=TEXT(Intraday!$B$7,"yyyy/mm/dd hh:mm")
							Chart End	=TEXT(Intraday!$B$8,"yyyy/mm/dd hh:mm")
							Previous CLS	=TEXT(Intraday!$B$9,"yyyy/mm/dd hh:mm")
							Lookup Start	=TEXT(Intraday!$B$7-Intraday!$B$10,"yyyy/mm/dd hh:mm")
							Raw First	=IF(COUNT(Raw!A3:A3000)>0,TEXT(MIN(Raw!A3:A3000),"yyyy/mm/dd hh:mm"),"No Data")	=IF(COUNT(Raw!D3:D3000)>0,TEXT(MIN(Raw!D3:D3000),"yyyy/mm/dd hh:mm"),"No Data")	=IF(COUNT(Raw!G3:G3000)>0,TEXT(MIN(Raw!G3:G3000),"yyyy/mm/dd hh:mm"),"No Data")	=IF(COUNT(Raw!J3:J3000)>0,TEXT(MIN(Raw!J3:J3000),"yyyy/mm/dd hh:mm"),"No Data")
							Raw Last	=IF(COUNT(Raw!A3:A3000)>0,TEXT(MAX(Raw!A3:A3000),"yyyy/mm/dd hh:mm"),"No Data")	=IF(COUNT(Raw!D3:D3000)>0,TEXT(MAX(Raw!D3:D3000),"yyyy/mm/dd hh:mm"),"No Data")	=IF(COUNT(Raw!G3:G3000)>0,TEXT(MAX(Raw!G3:G3000),"yyyy/mm/dd hh:mm"),"No Data")	=IF(COUNT(Raw!J3:J3000)>0,TEXT(MAX(Raw!J3:J3000),"yyyy/mm/dd hh:mm"),"No Data")
							Raw Count	=COUNT(Raw!A3:A3000)	=COUNT(Raw!D3:D3000)	=COUNT(Raw!G3:G3000)	=COUNT(Raw!J3:J3000)
							Valid Changes	=COUNT(B5#)	=COUNT(C5#)	=COUNT(D5#)	=COUNT(E5#)
							Missing Changes	=ROWS(A5#)-COUNT(B5#)	=ROWS(A5#)-COUNT(C5#)	=ROWS(A5#)-COUNT(D5#)	=ROWS(A5#)-COUNT(E5#)
							Coverage	=COUNT(B5#)/ROWS(A5#)	=COUNT(C5#)/ROWS(A5#)	=COUNT(D5#)/ROWS(A5#)	=COUNT(E5#)/ROWS(A5#)
							First Matched Time	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(B5#),A5#),"yyyy/mm/dd hh:mm"),"No Data")	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(C5#),A5#),"yyyy/mm/dd hh:mm"),"No Data")	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(D5#),A5#),"yyyy/mm/dd hh:mm"),"No Data")	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(E5#),A5#),"yyyy/mm/dd hh:mm"),"No Data")
							Last Matched Time	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(B5#),A5#,NA(),0,-1),"yyyy/mm/dd hh:mm"),"No Data")	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(C5#),A5#,NA(),0,-1),"yyyy/mm/dd hh:mm"),"No Data")	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(D5#),A5#,NA(),0,-1),"yyyy/mm/dd hh:mm"),"No Data")	=IFERROR(TEXT(XLOOKUP(TRUE,ISNUMBER(E5#),A5#,NA(),0,-1),"yyyy/mm/dd hh:mm"),"No Data")
							Baseline Status	=IF(ISNUMBER(B2),"OK","Missing")	=IF(ISNUMBER(C2),"OK","Missing")	=IF(ISNUMBER(D2),"OK","Missing")	=IF(ISNUMBER(E2),"OK","Missing")
							End Point Status	=IFERROR(IF(ISNUMBER(INDEX(B5#,ROWS(A5#))),"OK","Missing"),"Missing")	=IFERROR(IF(ISNUMBER(INDEX(C5#,ROWS(A5#))),"OK","Missing"),"Missing")	=IFERROR(IF(ISNUMBER(INDEX(D5#,ROWS(A5#))),"OK","Missing"),"Missing")	=IFERROR(IF(ISNUMBER(INDEX(E5#,ROWS(A5#))),"OK","Missing"),"Missing")

--- END TSV ---


### 6.4 Calculation Logic

Previous CLS:

y_i,prev =
    Yield observed at Previous CLS

Intraday Change:

Delta_y_i,t =
    (y_i,t - y_i,prev) * 100

Example:

Previous CLS = 4.2500
Current Yield = 4.2850

Change =
    (4.2850 - 4.2500) * 100
    = +3.50 bp

Generic Yieldは百分率単位で取得されるため、
100倍することでbpに変換する。


### 6.5 Timestamp Matching

Excelの日時は浮動小数点数である。

Timestampの完全一致比較では
丸め誤差が発生する可能性がある。

そこで分単位の整数に変換する。

Timestamp Key:

ROUND(Timestamp * 1440, 0)

1 day = 1440 minutes

日付を含めた整数値で比較するため、
日付をまたぐデータも区別できる。

TEXTによる時刻文字列だけの比較は行わない。


### 6.6 Bar Timestamp Mapping

Lookup Timestamp:

Chart Timestamp - Intraday!B10

Example:

Bar Timestamp Adjustment = 00:05

| Chart Time | Raw Lookup Time |
|------------|-----------------|
| 19:00      | 18:55           |
| 19:05      | 19:00           |
| 19:10      | 19:05           |
| 19:15      | 19:10           |

Previous CLSについても同一の補正を適用する。

前日CLSとIntradayで異なる時刻定義を使用しない。


### 6.7 Missing Value Policy

Timestampが存在しない場合:
#N/A

Yieldが数値でない場合:
#N/A

Previous CLSが存在しない場合:
当該年限の全Changeを#N/Aとする。

以下は禁止:

- Missing Yieldを0に置換する
- Future Observationを使用する
- 無制限のForward Fill
- 人工的な補間
- 別のPricing Sourceからの無条件補完

必要に応じて将来的にStale Quoteを
許容時間付きAs-of Lookupで処理する。


### 6.8 Formatting

A5:A3000:
yyyy/mm/dd hh:mm

B2:E2:
0.0000

B5:E3000:
+0.00;-0.00;0.00

F5:F3000:
0

H5:H6:
yyyy/mm/dd hh:mm

K5:K6:
yyyy/mm/dd hh:mm

H10:K10:
+0.00;-0.00;0.00

I25:L25:
0.0%


### 6.9 Diagnostics Reference

| Row | Check              |
|-----|--------------------|
| 15  | Diagnostics Header |
| 16  | Chart Start        |
| 17  | Chart End          |
| 18  | Previous CLS       |
| 19  | Lookup Start       |
| 20  | Raw First          |
| 21  | Raw Last           |
| 22  | Raw Count          |
| 23  | Valid Changes      |
| 24  | Missing Changes    |
| 25  | Coverage           |
| 26  | First Matched Time |
| 27  | Last Matched Time  |
| 28  | Baseline Status    |
| 29  | End Point Status   |


### 6.10 Initial Validation

Calc!A4:
Time (ET)

Calc!A5:
2026/12/10 19:00

Calc!A6:
2026/12/10 19:05

Calc!A269:
2026/12/11 17:00

Expected Points:
265

Calc!B2:E2:
All numeric values

Calc!I28:L28:
OK

Calc!I29:L29:
OK, if all endpoint observations exist

Coverage:
確認可能な限り100%が望ましい。

実際の市場データ欠損による低下は許容する。
ただし取得範囲やTimezoneの誤りと区別する。


## 7. Dynamic Named Ranges

Excel:
Formulas -> Name Manager -> New

Scope:
Workbook


### ChartTime

=Calc!$A$5:INDEX(Calc!$A:$A,4+ROWS(Calc!$A$5#))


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


### Purpose

CLS変更時にチャートの参照範囲を
自動的に変更する。

| CLS   | Duration | Points |
|-------|----------|--------|
| 15:00 | 20 hours | 241    |
| 16:00 | 21 hours | 253    |
| 17:00 | 22 hours | 265    |

Start Time:
Previous Day 19:00 ET

Bar Size:
5 minutes


## 8. Chart Creation

### 8.1 Location

Sheet:
Intraday

ConfigurationはA:B列に配置。

ChartはD2付近から右側に配置する。


### 8.2 Chart Type

Insert
 -> Scatter
 -> Scatter with Straight Lines

Do not use:

- Category-axis line chart
- Smoothed lines
- Markers

日時を連続的な数値軸として扱う。


### 8.3 Series Configuration

| Series | X Values  | Y Values  |
|--------|-----------|-----------|
| 2Y     | ChartTime | Chart2Y   |
| 5Y     | ChartTime | Chart5Y   |
| 10Y    | ChartTime | Chart10Y  |
| 30Y    | ChartTime | Chart30Y  |
| Zero   | ChartTime | ChartZero |
| LDN    | H5:H6     | I5:I6     |
| NY     | K5:K6     | L5:L6     |

Named Range Example:

='Treasury_Intraday.xlsx'!ChartTime

='Treasury_Intraday.xlsx'!Chart2Y

Actual Workbook Nameに合わせて変更する。


### 8.4 Session Series

London Entry:

X:
=Calc!$H$5:$H$6

Y:
=Calc!$I$5:$I$6

New York Entry:

X:
=Calc!$K$5:$K$6

Y:
=Calc!$L$5:$L$6

両系列とも同一Timestampに対して
異なるY値を与えることで縦線を表示する。


### 8.5 Chart Title

Title:
Treasury Intraday

Link to:
=Intraday!$B$18

Subtitle:
=Intraday!$B$19

Source Note:
=Intraday!$B$20

Subtitle及びSource Noteは
セルにリンクしたText Boxとして追加可能。


## 9. Chart Design

### 9.1 General

Background:
White (#FFFFFF)

Chart Border:
None

Plot Area Border:
None

Width:
21 cm

Height:
9 cm

Font:
Arial / Aptos

Title Size:
14 pt

Axis Size:
9 pt

Legend Size:
9 pt

Legend Position:
Top

Line Smoothing:
Off

Marker:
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

Line Width:
0.75 pt

Line Style:
Solid

Legend:
Hidden


### 9.4 Session Lines

Color:
#A2A9B0

RGB:
162,169,176

Line Width:
0.75 pt

Line Style:
Dashed

Marker:
None

Legend:
Hidden

Labels:
LDN
NY


### 9.5 Gridlines

Horizontal:
Enabled

Vertical:
Disabled

Color:
#E3E6E9

RGB:
227,230,233

Line Width:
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

Zero Lineを含めることで
ゼロが表示範囲から外れないようにする。


### 9.7 X-axis

Title:
ET

Number Format:
hh:mm

Major Unit:
0.125

0.125 day = 3 hours

Minimum:
Auto

Maximum:
Auto

X-axisの上下限をExcel標準UIから
セルに直接リンクすることはできない。

必要に応じて手動で調整する。

前日19:00を開始点とし、
日付をまたいで指定CLSまで表示する。


### 9.8 Missing Observations

Select Data
 -> Hidden and Empty Cells
 -> Show empty cells as gaps

対応するExcelバージョンでは
#N/Aを空白セルとして表示する設定を有効化する。

欠損をゼロとして描画しない。


## 10. Latest Value Labels

各年限の最新有効Change:

| Cell | Tenor |
|------|-------|
| H10  | 2Y    |
| I10  | 5Y    |
| J10  | 10Y   |
| K10  | 30Y   |

Number Format:
+0.0;-0.0;0.0

チャート右端に最新値を表示する場合、
Data Labelまたは補助系列を使用する。

現段階ではLatest Valueの取得までを実装する。
自動Endpoint LabelはOptionalとする。

最新有効観測値と指定CLS時点の観測値は
必ずしも一致しない。

DiagnosticsのEnd Point Status及び
Last Matched Timeを併せて確認する。


## 11. Roll Handling

Treasury Intraday:
Generic Yield Index

Treasury Curve:
Fixed CUSIP

Generic Benchmarkの交代によって
Intradayに段差が発生する可能性がある。

Roll時の段差を人工的に除去しない。

必要に応じてRoll Dayであることを注記する。


## 12. Relationship with BQuant Market Monitor

### 12.1 Treasury Curve

Environment:
BQuant

Instruments:
Individual Treasury CUSIPs

Tenors:
2Y, 3Y, 5Y, 7Y, 10Y, 20Y, 30Y

Pricing Source:

15:00 ET -> BVN3
16:00 ET -> BVN4
17:00 ET -> BGN (provisional)

Daily Change:
Same CUSIP and Same Pricing Source

Roll:
Display old and new securities.


### 12.2 Treasury Intraday

Environment:
Excel

Instruments:
USGG2YR Index
USGG5YR Index
USGG10YR Index
USGG30YR Index

Timezone:
ET

Frequency:
5 minutes

Baseline:
Previous Generic CLS

Data Source:
Bloomberg BDH


### 12.3 Cross Asset

Environment:
BQuant

Implementation:
market_monitor.py


### 12.4 SPX Sectors

Environment:
BQuant

Implementation:
market_monitor.py


### 12.5 Consistency Policy

Treasury CurveとTreasury Intradayでは、
銘柄定義とPricing Sourceが異なる。

したがって両チャートのDaily Changeが
完全に一致する必要はない。

IntradayのBaselineにBVN3、BVN4、BGNの
Yieldを混在させない。

BGNの17:00 ETへの割当は暫定であり、
厳密な5pm Snapshotとは断定しない。


## 13. Daily Workflow

1. Open Treasury_Intraday.xlsx.

2. Set Intraday!B2.
   Report Date

3. Set Intraday!B3.
   Previous Trading Date

4. Select Intraday!B4.
   Close Time

5. Bloomberg Refresh.

6. Check Calc!B2:E2.
   Previous CLS

7. Check Calc!I25:L25.
   Coverage

8. Check Calc!I28:L29.
   Baseline / End Point Status

9. Confirm Treasury Intraday Chart.

10. Copy Chart as Picture.

11. Paste into Outlook.

12. Insert BQuant-generated daily charts.


## 14. Error Handling

### 14.1 #SPILL!

Possible Causes:

- Existing values in spill range
- Old formulas below row 5
- Merged cells
- Formula placed inside Excel Table

Action:

Clear destination range.
Use normal Excel worksheet cells.


### 14.2 Previous CLS = #N/A

Check:

Intraday!B3
Intraday!B9
Intraday!B10
Raw First
Raw Last
Raw Yield

Potential Causes:

- Incorrect Previous Trading Date
- Missing CLS Bar
- Incorrect Bar Timestamp Adjustment
- Timezone mismatch


### 14.3 All Intraday Values = #N/A

Check:

Calc!A4:
Must be header.

Calc!A5:
Must be numeric Timestamp.

=ISNUMBER(Calc!A5)

Expected:
TRUE

Check BDH:
TZ=New_York

Check Raw First and Raw Last.

Check Intraday!B7 and B8.

Check Timestamp matching.


### 14.4 Partial #N/A

Potential Causes:

- Missing observations
- Inactive session
- Missing first or last Bar
- Irregular Timestamp

Do not automatically replace with zero.


### 14.5 Timestamp Match Test

2Y first chart observation:

=SUMPRODUCT(--(IFERROR(ROUND(Raw!$A$3:$A$3000*1440,0),-1)=ROUND((Intraday!$B$7-Intraday!$B$10)*1440,0)))

Expected:
1

Result = 0:
No matching Timestamp.

Result > 1:
Duplicate Timestamp.

このテストはCalc!A5に依存しない。


## 15. Validation Checklist

### Configuration

- [ ] Report Date is correct
- [ ] Previous Trading Date is correct
- [ ] CLS selection works
- [ ] Timezone is ET
- [ ] Chart Start is previous day 19:00
- [ ] Chart End is selected CLS
- [ ] Expected Points is correct


### Bloomberg

- [ ] TZ=New_York applied
- [ ] 2Y data available
- [ ] 5Y data available
- [ ] 10Y data available
- [ ] 30Y data available
- [ ] Timestamp is numeric
- [ ] Timestamp includes date
- [ ] Bar interval is five minutes
- [ ] Bar timestamp convention verified


### Calc

- [ ] A4 contains Time (ET)
- [ ] A5 contains first numeric Timestamp
- [ ] Previous CLS available for all tenors
- [ ] Change calculated in bp
- [ ] Spill ranges work
- [ ] Missing values remain #N/A
- [ ] Coverage checked
- [ ] Endpoint checked
- [ ] No look-ahead observation


### Chart

- [ ] Four yield series displayed
- [ ] X-axis displays ET
- [ ] Y-axis displays bp
- [ ] Zero Line displayed
- [ ] London Entry displayed
- [ ] NY Entry displayed
- [ ] Dynamic Named Ranges work
- [ ] Missing observations handled correctly
- [ ] Outlook image quality acceptable


## 16. Future Improvements

Priority 1:

- Verify Bar Timestamp convention
- Confirm coverage for all four tenors
- Confirm CLS selection

Priority 2:

- Automatic Treasury Trading Calendar
- Early Close handling
- Stale Quote detection
- Automatic Report Date selection

Priority 3:

- Automatic Endpoint Labels
- Exact London DST adjustment
- Roll Day annotation
- One-click image export

Priority 4:

- Optional BQuant Enterprise provider
- Integration with market_monitor.py


## 17. Implementation Status

Confirmed:

- Bloomberg Excel BDH can return Intraday data.
- Raw Timestamp is numeric Excel datetime.
- Raw Timestamp includes calendar date.
- Previous CLS extraction has returned numeric yields.
- TZ=New_York is available per user verification.

Not Confirmed:

- Correct timestamp convention of five-minute Bars.
- Full-session coverage for all four tenors.
- Complete execution of revised Excel formulas.
- Automatic chart range behavior in installed Excel.

Design Decisions:

- ET only.
- Fixed 19:00 ET start.
- Fixed 03:00 ET London reference line.
- Previous Trading Date initially entered manually.
- No unconditional Forward Fill.
- No VBA or Python.
- Excel used only for Treasury Intraday.
- Remaining Market Monitor charts produced in BQuant.


END OF SPECIFICATION
