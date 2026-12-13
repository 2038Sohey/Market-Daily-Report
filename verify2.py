import inspect
import importlib
import re
import pandas as pd

# ==================================================
# T10: Historical Benchmark - All Tenors
# ==================================================

print("\n===== T10: HISTORICAL BENCHMARK =====")

HISTORICAL_MAP = {}

def inspect_transitions(df, field, current=None):

    if df is None or df.empty:
        print("No data")
        return

    if "DATE" not in df.columns:
        print("No DATE column")
        return

    if field not in df.columns:
        print("No value column")
        return

    d = df[["DATE", field]].dropna().copy()

    if d.empty:
        print("No valid observations")
        return

    d["DATE"] = pd.to_datetime(d["DATE"])
    d = d.sort_values("DATE")

    conflicts = (
        d.groupby("DATE")[field]
        .nunique()
        .gt(1)
        .sum()
    )

    print("Conflicting dates:", conflicts)

    if conflicts:
        print("Cannot establish unique daily mapping")
        return

    d = d.drop_duplicates("DATE")

    changed = d[field].ne(d[field].shift())
    transitions = d.loc[changed].iloc[1:]

    print("First date:", d["DATE"].min().date())
    print("Last date:", d["DATE"].max().date())
    print("Unique securities:", d[field].nunique())
    print("Observed transitions:", len(transitions))

    print(
        "Transition dates:",
        transitions["DATE"]
        .dt.strftime("%Y-%m-%d")
        .tolist()
    )

    if current is not None:
        print(
            "Last observation matches current:",
            str(d[field].iloc[-1]) == str(current)
        )

    return d


for tenor in TENORS:

    ticker = f"GT{tenor} Govt"
    field = "generic_ticker_cusip"

    print(f"\n--- {tenor}Y ---")

    if tenor == 10:
        df = RESULTS.get(
            "T02_hist_generic_ticker_cusip_GT10"
        )
    else:
        df = None

    if df is None:
        df = probe(
            f"T10_GT{tenor}_history",
            field,
            ticker,
            120
        )

    current = ALIAS_MAP.get(
        tenor, {}
    ).get(f"CT{tenor} Govt")

    HISTORICAL_MAP[tenor] = inspect_transitions(
        df,
        field,
        current
    )


# ==================================================
# T11: On-the-run Status
# ==================================================

print("\n===== T11: ON-THE-RUN STATUS =====")

mapping = ALIAS_MAP.get(10, {})

for suffix in ["A", "B", "C", "D"]:

    cusip = mapping.get(
        f"CT10{suffix} Govt"
    )

    if not valid_cusip(cusip):
        continue

    ticker = cusip + " Govt"

    probe(
        f"T11_{suffix}_latest",
        "is_us_on_the_run",
        ticker
    )

    df = probe(
        f"T11_{suffix}_history",
        "is_us_on_the_run",
        ticker,
        120
    )

    inspect_transitions(
        df,
        "is_us_on_the_run"
    )


# ==================================================
# T12: Coupon and Pricing Source
# ==================================================

print("\n===== T12: REFERENCE DATA =====")

if FIXED is not None:

    for field in [
        "cpn",
        "pricing_source",
        "pricing_source_typ",
        "rt_pricing_source"
    ]:

        if field in dir(bq.data):

            probe(
                f"T12_{field}",
                field,
                FIXED
            )

        else:
            print(field, "NOT DISCOVERED")


# ==================================================
# T13: Field Documentation
# ==================================================

print("\n===== T13: FIELD DOCUMENTATION =====")

for field in [
    "generic_ticker_cusip",
    "is_us_on_the_run",
    "fut_cur_gen_ticker",
    "fair_value_snapshot_at_1500"
]:

    print("\n---", field, "---")

    try:
        doc = inspect.getdoc(
            getattr(bq.data, field)
        ) or ""

        DOCS[field] = doc
        print(doc)

    except Exception as e:
        print(type(e).__name__)


# ==================================================
# T14: Yield and Price Parameters
# ==================================================

print("\n===== T14: YIELD PARAMETERS =====")

for field in [
    "yield_",
    "px_last",
    "px_mid",
    "generic_ticker_px_mid"
]:

    print("\n---", field, "---")

    try:

        doc = inspect.getdoc(
            getattr(bq.data, field)
        ) or ""

        DOCS[field] = doc

        lines = doc.splitlines()
        selected = set()

        pattern = (
            r"pricing.source|"
            r"price.source|"
            r"quote.side|"
            r"price.side|"
            r"price.type|"
            r"yield.type|"
            r"time.zone|"
            r"timezone|"
            r"snapshot|"
            r"intraday|"
            r"timestamp|"
            r"settlement|"
            r"\bmid\b|"
            r"\bbid\b|"
            r"\bask\b|"
            r"\btime\b"
        )

        for i, line in enumerate(lines):

            if re.search(
                pattern,
                line,
                re.IGNORECASE
            ):

                for j in range(
                    max(0, i - 1),
                    min(len(lines), i + 3)
                ):
                    selected.add(j)

        for i in sorted(selected)[:100]:
            print(lines[i])

    except Exception as e:
        print(type(e).__name__)


# ==================================================
# T15: Historical Mid Price
# ==================================================

print("\n===== T15: HISTORICAL MID PRICE =====")

if FIXED is not None:

    for field in ["px_mid", "px_last"]:

        probe(
            f"T15_{field}",
            field,
            FIXED,
            7
        )

probe(
    "T15_generic_mid",
    "generic_ticker_px_mid",
    "GT10 Govt",
    7
)


# ==================================================
# T16: BQuant API Discovery
# ==================================================

print("\n===== T16: BQAPI DISCOVERY =====")

try:

    api = importlib.import_module("bqapi")

    print("bqapi import: SUCCESS")
    print(
        "Version:",
        getattr(api, "__version__", "Unknown")
    )

    print("\nPublic namespace:")

    public_names = [
        name for name in dir(api)
        if not name.startswith("_")
    ]

    print(public_names)

    for name in public_names:

        if not any(
            word in name.lower()
            for word in [
                "session",
                "history",
                "historical",
                "intraday",
                "client",
                "request",
                "service",
                "market",
                "connect",
                "bar",
                "tick",
                "bdh",
                "bdp",
                "blp"
            ]
        ):
            continue

        print("\n---", name, "---")

        try:

            obj = getattr(api, name)

            try:
                print(
                    "Signature:",
                    inspect.signature(obj)
                )
            except Exception:
                pass

            print(
                (inspect.getdoc(obj) or "")[:1200]
            )

        except Exception as e:
            print(type(e).__name__)

except Exception as e:

    print("bqapi import:", type(e).__name__)


# ==================================================
# T17: BLPAPI Import
# ==================================================

print("\n===== T17: BLPAPI =====")

try:

    import blpapi

    print("blpapi import: SUCCESS")

    print(
        "Version:",
        getattr(
            blpapi,
            "__version__",
            "Unknown"
        )
    )

    for name in [
        "Session",
        "SessionOptions",
        "Request",
        "Service",
        "Event"
    ]:

        print(
            name,
            hasattr(blpapi, name)
        )

except Exception as e:

    print("blpapi import:", type(e).__name__)

print(
    "No API connection attempted."
)


# ==================================================
# T18: WTI Historical Contract Transitions
# ==================================================

print("\n===== T18: WTI ROLL =====")

df = RESULTS.get(
    "T09_fut_cur_gen_ticker_hist"
)

WTI_HISTORY = inspect_transitions(
    df,
    "fut_cur_gen_ticker"
)


# ==================================================
# Summary
# ==================================================

print("\n===== ADDITIONAL SUMMARY =====")

REPORT = pd.DataFrame(SUMMARY)

mask = REPORT["test"].str.match(
    r"T(10|11|12|15)_"
)

print(
    REPORT.loc[
        mask,
        [
            "test",
            "status",
            "rows",
            "dates",
            "non_null",
            "unique"
        ]
    ].to_string(index=False)
)

print("\n===== COMPLETE =====")
