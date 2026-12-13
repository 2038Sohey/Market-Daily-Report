
import bql
import pandas as pd
import re

bq = bql.Service()

TENORS = [2, 3, 5, 7, 10, 20, 30]

SOURCES = [
    "DEFAULT",
    "BVN3",
    "BVN4",
    "BGN",
    "CMPN",
    "BVAL"
]

START = "2026-12-07"
END = "2026-12-11"

RESULTS = {}
ERRORS = {}
SUMMARY = []

print("===== PRICING SOURCE TEST =====")

for tenor in TENORS:

    print(f"\n===== {tenor}Y =====")

    # Resolve historical benchmark.

    try:

        q = f"""
        get(generic_ticker_cusip)
        for('GT{tenor} Govt')
        with(dates=range({START},{END}))
        """

        df = bq.execute(q)[0].df().reset_index()

        df = df.sort_values("DATE")

        ids = df[
            "generic_ticker_cusip"
        ].dropna().unique()

        if len(ids) != 1:
            print("ROLL OR UNRESOLVED: SKIPPED")
            continue

        cusip = str(ids[0])

        if not re.fullmatch(
            r"[0-9A-Z]{9}", cusip
        ):
            print("INVALID CUSIP")
            continue

        ticker = cusip + " Govt"

        print("Security resolved")

    except Exception as e:

        print(
            "RESOLUTION ERROR:",
            type(e).__name__
        )

        continue

    # Retrieve historical mid yields.

    series = []

    for source in SOURCES:

        label = f"{tenor}Y_{source}"

        override = (
            ""
            if source == "DEFAULT"
            else f",pricing_source='{source}'"
        )

        field = (
            "yield(yield_type=YTM,"
            f"side=Mid{override})"
        )

        q = f"""
        get({field})
        for('{ticker}')
        with(dates=range({START},{END}))
        """

        try:

            df = bq.execute(q)[0].df().reset_index()

            RESULTS[label] = df

            col = next(
                c for c in df.columns
                if str(c).lower().startswith(
                    "yield"
                )
            )

            n = int(df[col].notna().sum())

            status = "DATA" if n else "EMPTY"

            print(source, status, n)

            SUMMARY.append({
                "tenor": tenor,
                "source": source,
                "status": status,
                "non_null": n
            })

            if n == 0 or "DATE" not in df:
                continue

            d = df[["DATE", col]].copy()

            d["DATE"] = pd.to_datetime(
                d["DATE"]
            )

            d[col] = pd.to_numeric(
                d[col],
                errors="coerce"
            )

            if d["DATE"].duplicated().any():
                print("DUPLICATE DATES")
                continue

            s = d.set_index("DATE")[col]
            s.name = source

            series.append(s)

        except Exception as e:

            ERRORS[label] = str(e)

            print(source, type(e).__name__)

            SUMMARY.append({
                "tenor": tenor,
                "source": source,
                "status": type(e).__name__,
                "non_null": 0
            })

    # Compare sources without printing yields.

    if not series:
        continue

    comp = pd.concat(series, axis=1)

    print("\nSource comparison:")

    pairs = [
        ("DEFAULT", "BVAL"),
        ("DEFAULT", "BGN"),
        ("DEFAULT", "CMPN"),
        ("BVN3", "BVN4"),
        ("BVN3", "BGN"),
        ("BVN4", "BGN"),
        ("BGN", "CMPN")
    ]

    for a, b in pairs:

        if a not in comp or b not in comp:
            continue

        d = comp[[a, b]].dropna()

        if d.empty:
            continue

        same = (
            (d[a] - d[b]).abs() < 1e-8
        ).sum()

        print(
            a, "vs", b,
            "| common:", len(d),
            "| identical:", int(same)
        )

print("\n===== FINAL SUMMARY =====")

report = pd.DataFrame(SUMMARY)

if not report.empty:

    print(
        report.pivot_table(
            index="tenor",
            columns="source",
            values="non_null",
            aggfunc="first"
        ).to_string()
    )

print("\n===== COMPLETE =====")

print(
    "Non-null observations do not "
    "verify closing timestamps."
)
