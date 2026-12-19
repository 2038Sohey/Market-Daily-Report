# Morning Monitor 操作マニュアル

BQuant Desktop で米国債カーブ、Cross Asset 表、S&P 500 セクター別騰落率を表示し、メール用の PNG を保存します。実行に必要なファイルは `market_monitor2.py` だけです。このマニュアルはノートブックに読み込む必要はありません。

## 1. 毎朝の操作

ノートブックと同じフォルダーに本体を置き、カーネル起動時とファイル更新後に次のセルを実行します。

```python
%run market_monitor2.py
```

次のセルをメインパネルとして保存してください。これは、現在のCT銘柄を固定し、BVN3で比較する設定です。Bloombergで利回りの返値が 4.25 なら 4.25% を意味することを確認した場合の例です。

```python
figures = main(
    report_date=None,
    close_time_et="15:00",
    treasury_data_method="current_ct",
    ct_unit="percent",
    non_trading_day="previous",
    combined=True,
)
```

- 毎朝このセルを実行します。右上のカメラボタンで上下をまとめたPNGを保存できます。初期幅800px、出力倍率2倍です。
- 表示日、カーブの凡例にある比較日、価格ソース、N/A の有無を確認します。
- `main()` の引数をすべて省略すると、初期設定の `individual` が選ばれます。過去の銘柄情報が未設定の場合は、上の例のように `current_ct` を指定してください。
- 現在のCT銘柄は過去の指標銘柄と異なることがあります。過去日の再現では、下記の「米国債の比較方式」を確認してください。

## 2. 日付と価格ソースを変える

```python
figures = main(
    report_date="2026-10-11",
    close_time_et="16:00",
    treasury_data_method="current_ct",
    ct_unit="percent",
    non_trading_day="previous",
)
```

10月11日は日曜なので、この設定では10月9日（金）のレポートになり、米国債は10月8日（木）比です。指定日と実際の表示日が違う場合は図に注記されます。

| `close_time_et` | 米国債の価格ソース | 確認事項 |
|---|---|---|
| `"15:00"` | BVN3 | BQuantで個別10年債の2日分を取得した実績あり |
| `"16:00"` | BVN4 | 対象銘柄の履歴取得可否、時刻、単位を端末で照合 |
| `"17:00"` | BGN | 時刻との対応は暫定。日次値だけでは17時の観測と確定できません |

時刻はニューヨーク時間です。夏時間は自動で反映します。この指定は米国債だけに適用されます。株式や為替などの日次値にはそれぞれ異なる観測時刻があります。

## 3. main の引数

| 引数 | 初期値 | 用途 |
|---|---|---|
| `report_date` | `None` | 米国市場の観測日。自動選択または `"YYYY-MM-DD"`。自動選択では米国債・株式のうち営業している市場の予定終了を確認します。 |
| `close_time_et` | `None` | 本体の `CLOSE_TIME_ET` は15時。上の3時刻から選択。 |
| `treasury_data_method` | `None` | 本体の初期設定は `"individual"`。普段のCT固定比較は `"current_ct"`。 |
| `ct_unit` | `None` | CTの元データ単位。4.25が4.25%なら `"percent"`、0.0425が4.25%なら `"decimal"`。未設定時は元の単位で表示します。 |
| `bvn3_unit` | `None` | 既存セルとの互換用。15時で `ct_unit` 未設定時に使用します。 |
| `yield_unit` | `None` | USGG日次値用。指定方法は `ct_unit` と同じです。 |
| `non_trading_day` | `"keep"` | 指定日を維持。`"previous"` は米国債と株式の両方が休場の場合に前の米国営業日に戻します。片方のみ休場なら日付を維持します。 |
| `combined` | `True` | 上下を1枚で表示。`False` ならそれぞれの図に保存ボタンが付きます。 |
| `show` | `True` | `False` なら取得・計算のみ行い、表示せずに図を返します。 |
| `figure_width` | `800` | 論理幅をpxで指定。800以上。 |
| `bq` | `None` | 既存の `bql.Service()` を渡すと再利用します。通常は自動初期化します。 |
| `verbose` | `False` | `True` でBQLエラーをローカル表示します。結果を社外に共有しないでください。 |
| `manual_cusips` | `None` | `individual` 専用。キーは年限と時差付き時刻の組、値は照合済みCUSIP。実際の識別子はBQuant内だけで管理します。 |
| `mode` | `"bloomberg"` | 本番はBQL。`"mock"` は合成データによる動作確認専用。取得失敗時の自動切替はありません。 |
| `as_of` | `None` | 模擬テスト用。Bloomberg日次モードでは指定できません。過去の公表時点の版は再現しません。 |

### 米国債の比較方式

- **current_ct** は実行時のCT候補を各年限でCUSIPに変換し、同じCUSIPで当日と前営業日のMid YTMを照会します。発行前や取引履歴がない日は欠損です。過去のロールは判定しません。短縮取引日の終了後に指定した時刻へ、早い時刻の値を繰り越しません。
- **individual** は時点別の指標銘柄と確認済みの価格条件が必要です。ロール時は旧債と新債を分け、それぞれ同一銘柄で計算します。履歴や設定が足りない場合は N/A です。
- **generic_daily** はUSGGの日次系列です。時刻指定は省略してください。指標銘柄の入れ替えを含む可能性があります。

## 4. 表示と計算

| 対象 | Change の計算 | 色 |
|---|---|---|
| 米国債 | %表示の利回り差 × 100。単位を設定した場合はbp表示 | 上昇は緑、低下は赤。バーと前日比ラベルに適用 |
| 株式、セクター、DXY、USDJPY、Bitcoin、WTI、Gold | （当日値 ÷ 比較日値 − 1）× 100 | プラスは緑、マイナスは赤 |
| VIX、MOVE | 当日値 − 前営業日値、pt | 同上 |
| CDX IG | 当日スプレッド − 前営業日スプレッド、bp | 同上 |
| CDX HY | 当日価格 − 前営業日価格、pt | 同上 |

変化なしと欠損はグレーです。欠損時は N/A と表示します。

**Bitcoin** は指定銘柄 `XBTC Curncy` の日次値を前暦日と比較します。月曜は日曜比です。日曜の観測がない場合は金曜に戻さず、前日比を N/A にします。米国市場のレポート日を基準とし、週末に暗号資産だけのレポートは生成しません。17時ETは当日値の表示を開始する暫定設定です。実際の締め時刻、通貨、週末の配信有無はBQuantで確認してください。

**CDX** はどちらも単純差です。設定は `CREDIT_UNITS` にあります。IGは `CDX IG CDSI GEN 5Y Corp` をbp建てとして扱います。入力が百分率なら `"percent"`、小数なら `"decimal"` とし、bpに換算します。HYは `CDX HY CDSI GEN 5Y PRC Corp` を価格建ての `"price_points"` として扱います。HYもスプレッドで出すには、スプレッド系列の識別子と単位を確認し、銘柄と計算設定の両方を変更する必要があります。WTIやCDXの汎用系列ではロールの影響を含むことがあります。

## 5. 取得済みデータを再利用する

`main` は表示方法にかかわらず、米国債とCross Asset・セクターの2つのPlotly Figureを返します。次の操作で再照会は発生しません。

```python
curve, cross = figures
show_monitor(figures, combined=False)  # 個別に保存
show_monitor(figures, combined=True)   # 一枚に戻す
```

```python
panel = combined_figure(curve, cross)  # 結合したFigureを取得
panel.show(renderer=RENDERER, config=export_config(panel, scale=2))
```

## 6. N/A の確認と初回チェック

まず、実際の日付、CTの取得状況、銘柄ごとの理由を確認します。

```python
curve, cross = figures
print(curve.layout.meta["report_date"])
print(curve.layout.meta.get("coverage"))  # current_ct の年限別取得状況
print(cross.layout.meta["issues"])
for name in ("Bitcoin", "CDX IG", "CDX HY"):
    item = cross.layout.meta["assets"][name]
    print(name, item["validation_status"], item["unit"])
```

- `BOTH_DATES` は同一銘柄で両日分を取得できた状態です。指標銘柄の当時の所属や観測時刻までは確定しません。
- `CLOSED` は休場、`PENDING` は予定時刻前、`MISSING` は必要な日付の観測なし、`DUPLICATE` は同日重複です。
- `DAILY_ONLY` は日付を照合して採用した日次値です。公表時刻や改定履歴の確認は別途必要です。
- 全件取得に失敗した場合は、ログイン、銘柄権限、指定日、配信の有無を確認してください。

次のセルは対象3銘柄だけを再照会します。識別子が通っても、気配単位や商品定義は端末での照合が必要です。

```python
import bql
bq = bql.Service()
names = ("Bitcoin", "CDX IG", "CDX HY")
tickers = {k: BLOOMBERG_TICKERS[k] for k in names}
display(validate_tickers(bq, candidates=tickers))
```

| 関数 | 用途 |
|---|---|
| `fetch_daily_data(bq, tickers=list(tickers.values()))` | 直近の日次値とDATEをBQuant内で確認。当日も照会する場合は `include_today=True`。 |
| `check_bvn3("2026-12-11", bq=bq)["summary"]` | 10年債1本のCUSIP照合と2営業日のBVN3取得状況を確認。 |
| `run_bql(**kwargs)` | Bloombergモードを指定して `main` を呼び出します。 |
| `run_self_tests()` | 合成データによる内部テスト。Bloomberg接続は不要です。 |

実際の市場データ、個別銘柄の識別子、リクエストID、エラー全文は許可された環境内で管理してください。
