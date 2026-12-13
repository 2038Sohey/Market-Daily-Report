import pandas as pd

series = {}

for source in ["BVN3", "BVN4", "BGN", "CMPN", "BVAL"]:

    df = RESULTS.get(f"10Y_{source}")

    if df is None or df.empty:
        continue

    col = next(
        c for c in df.columns
        if str(c).lower().startswith("yield")
    )

    s = df.set_index("DATE")[col]
    series[source] = pd.to_numeric(s, errors="coerce")

levels = pd.DataFrame(series).sort_index()
changes = levels.diff() * 100

print("===== 10Y YIELD (%) =====")
print(levels.round(4).to_string())

print("\n===== 10Y DAILY CHANGE (bp) =====")
print(changes.round(2).to_string())