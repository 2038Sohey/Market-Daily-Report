import bql
import pandas as pd

bq = bql.Service()

START = "2026-12-07"
END = "2026-12-11"

q = f"""
get(generic_ticker_cusip)
for('GT3 Govt')
with(dates=range({START},{END}))
"""

df = bq.execute(q)[0].df().reset_index()
df = df.sort_values("DATE")

ids = df["generic_ticker_cusip"].dropna().unique()

print("Unique CUSIPs:", len(ids))

ROLL_RESULTS = {}

if len(ids) == 2:

    for label, cusip in zip(["OLD", "NEW"], ids):

        ticker = str(cusip) + " Govt"

        series = []

        for source in ["BVN3", "BVN4", "BGN", "CMPN"]:

            q = f"""
            get(yield(
                yield_type=YTM,
                side=Mid,
                pricing_source='{source}'
            ))
            for('{ticker}')
            with(dates=range({START},{END}))
            """

            try:

                d = bq.execute(q)[0].df().reset_index()

                ROLL_RESULTS[(label, source)] = d

                col = next(
                    c for c in d.columns
                    if str(c).lower().startswith("yield")
                )

                s = d.set_index("DATE")[col]
                s.name = source

                series.append(s)

            except Exception as e:

                print(label, source, type(e).__name__)

        if series:

            comp = pd.concat(series, axis=1)

            print("\n", label, "AVAILABILITY")
            print(comp.notna().to_string())

            print("\n", label, "SOURCE COMPARISON")

            for a, b in [
                ("BVN3", "BVN4"),
                ("BVN3", "BGN"),
                ("BVN4", "BGN"),
                ("BGN", "CMPN")
            ]:

                if a in comp and b in comp:

                    d = comp[[a, b]].dropna()

                    print(
                        a, "vs", b,
                        "common:", len(d),
                        "identical:",
                        int(
                            (d[a] - d[b])
                            .abs().lt(1e-8).sum()
                        )
                    )

else:

    print("Expected two benchmark securities")

print("\n===== COMPLETE =====")