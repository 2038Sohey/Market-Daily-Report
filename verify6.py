import bql
import pandas as pd

bq = bql.Service()

q = """
get(generic_ticker_cusip)
for('GT10 Govt')
with(dates=range(2026-11-09,2026-11-13))
"""

df = bq.execute(q)[0].df().reset_index()

df = df.sort_values("DATE")

ids = df["generic_ticker_cusip"].dropna().unique()

print("Unique CUSIPs:", len(ids))

WI_RESULTS = {}

if len(ids) == 2:

    securities = {
        "OLD": str(ids[0]) + " Govt",
        "NEW": str(ids[1]) + " Govt"
    }

    sources = {
        "DEFAULT": "",
        "BVN3": ",pricing_source='BVN3'",
        "BVN4": ",pricing_source='BVN4'"
    }

    for label, ticker in securities.items():

        for source, override in sources.items():

            q = f"""
            get(yield(
                yield_type=YTM,
                side=Mid
                {override}
            ))
            for('{ticker}')
            with(dates=range(2026-11-05,2026-11-13))
            """

            try:

                d = bq.execute(q)[0].df().reset_index()

                WI_RESULTS[(label, source)] = d

                col = next(
                    c for c in d.columns
                    if str(c).lower().startswith("yield")
                )

                print("\n", label, source)

                out = pd.DataFrame({
                    "DATE": d["DATE"],
                    "Available": d[col].notna()
                })

                print(out.to_string(index=False))

            except Exception as e:

                print(label, source, type(e).__name__)

else:

    print("Expected two distinct benchmark securities")
