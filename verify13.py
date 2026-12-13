import bql
import pandas as pd

bq = bql.Service()

tests = {
    "MIN_RANGE": """
        get(px_last)
        for('USGG10YR Index')
        with(dates=range(
            '2026-12-11T19:30:00',
            '2026-12-11T19:40:00',
            5, MIN
        ))
    """,
    "MIN_RANGE_INTRADAY": """
        get(px_last(mode=INTRADAY))
        for('USGG10YR Index')
        with(dates=range(
            '2026-12-11T19:30:00',
            '2026-12-11T19:40:00',
            5, MIN
        ))
    """
}

for label, q in tests.items():
    print("\n", label)

    try:
        df = bq.execute(q)[0].df().reset_index()

        print("Rows:", len(df))
        print("Columns:", df.columns.tolist())

        for col in ["DATE", "DATES", "TIME", "TIMESTAMP"]:
            if col in df.columns:
                print(df[col].to_string(index=False))
                print("Unique:", df[col].nunique())

    except Exception as e:
        print(type(e).__name__)