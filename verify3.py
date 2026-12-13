
import pandas as pd
import inspect
import importlib
import re

# ==================================================
# T19: Validate Historical Benchmark Membership
# ==================================================

print("\n===== T19: BENCHMARK VALIDATION =====")

gt = HISTORICAL_MAP.get(10)

def normalize_otr(value):

    if pd.isna(value):
        return None

    s = str(value).strip().lower()

    if s in ["true", "yes", "y", "1", "1.0"]:
        return True

    if s in ["false", "no", "n", "0", "0.0"]:
        return False

    return None


if gt is not None and not gt.empty:

    gt = gt.copy()

    gt["DATE"] = pd.to_datetime(
        gt["DATE"]
    ).dt.normalize()

    for suffix in ["A", "B", "C", "D"]:

        print("\n--- CT10" + suffix + " ---")

        cusip = ALIAS_MAP.get(
            10, {}
        ).get("CT10" + suffix + " Govt")

        df = RESULTS.get(
            "T11_" + suffix + "_history"
        )

        if df is None or df.empty or cusip is None:
            print("SKIPPED")
            continue

        date_col = next(
            (
                c for c in df.columns
                if str(c).upper() in ["DATE", "DATES"]
            ),
            None
        )

        if date_col is None:
            print("No DATE or DATES")
            continue

        d = df[
            [date_col, "is_us_on_the_run"]
        ].copy()

        d = d.rename(
            columns={date_col: "DATE"}
        )

        d["DATE"] = pd.to_datetime(
            d["DATE"]
        ).dt.normalize()

        print(
            "Status encoding:",
            d["is_us_on_the_run"]
            .dropna()
            .unique()
            .tolist()
        )

        d["OTR"] = d[
            "is_us_on_the_run"
        ].map(normalize_otr)

        merged = gt.merge(
            d,
            on="DATE",
            how="inner"
        )

        merged["GT_CURRENT"] = (
            merged["generic_ticker_cusip"]
            .astype(str)
            .eq(str(cusip))
        )

        valid = merged.dropna(
            subset=["OTR"]
        ).copy()

        valid["MATCH"] = (
            valid["GT_CURRENT"] == valid["OTR"]
        )

        print("Matched dates:", len(merged))
        print("Comparable dates:", len(valid))
        print(
            "Unknown status:",
            len(merged) - len(valid)
        )
        print(
            "Agreement:",
            int(valid["MATCH"].sum()),
            "/",
            len(valid)
        )

        weekdays = valid[
            valid["DATE"].dt.dayofweek < 5
        ]

        print(
            "Weekday agreement:",
            int(weekdays["MATCH"].sum()),
            "/",
            len(weekdays)
        )

        mismatch = valid.loc[
            ~valid["MATCH"], "DATE"
        ]

        print(
            "Mismatch dates:",
            mismatch.dt.strftime(
                "%Y-%m-%d"
            ).tolist()[:20]
        )

else:
    print("GT10 historical mapping unavailable")


# ==================================================
# T20: Yield Side and Pricing Source
# ==================================================

print("\n===== T20: YIELD SIDE / SOURCE =====")

YIELD_TESTS = {
    "default": "yield(yield_type=YTM)",
    "mid": "yield(yield_type=YTM,side=Mid)",
    "bid": "yield(yield_type=YTM,side=Bid)",
    "ask": "yield(yield_type=YTM,side=Ask)",
    "bval": (
        "yield(yield_type=YTM,"
        "pricing_source='BVAL')"
    ),
    "bval_mid": (
        "yield(yield_type=YTM,"
        "side=Mid,pricing_source='BVAL')"
    ),
    "bval_bid": (
        "yield(yield_type=YTM,"
        "side=Bid,pricing_source='BVAL')"
    ),
    "bval_ask": (
        "yield(yield_type=YTM,"
        "side=Ask,pricing_source='BVAL')"
    )
}

if FIXED is not None:

    for label, field in YIELD_TESTS.items():

        probe(
            "T20_" + label,
            field,
            FIXED,
            7
        )

    probe(
        "T20_px_mid_bval",
        "px_mid(pricing_source='BVAL')",
        FIXED,
        7
    )

    probe(
        "T20_px_last_bval",
        "px_last(pricing_source='BVAL')",
        FIXED,
        7
    )

else:
    print("Fixed security unavailable")


# ==================================================
# T20B: Compare Yield Series
# ==================================================

print("\n===== T20B: YIELD COMPARISON =====")

def extract_numeric_series(label):

    df = RESULTS.get(label)

    if df is None or df.empty:
        return None

    date_col = next(
        (
            c for c in df.columns
            if str(c).upper() in ["DATE", "DATES"]
        ),
        None
    )

    if date_col is None:
        return None

    cols = [
        c for c in df.columns
        if str(c).lower().startswith("yield")
    ]

    if len(cols) != 1:
        return None

    d = df[[date_col, cols[0]]].copy()

    d.columns = ["DATE", label]

    d["DATE"] = pd.to_datetime(
        d["DATE"]
    )

    d[label] = pd.to_numeric(
        d[label],
        errors="coerce"
    )

    if d["DATE"].duplicated().any():
        return None

    return d.set_index("DATE")[label]


series = []

for label in YIELD_TESTS:

    s = extract_numeric_series(
        "T20_" + label
    )

    if s is not None:
        series.append(s)

if series:

    YIELD_COMPARE = pd.concat(
        series,
        axis=1
    )

    print(
        "Available observations:",
        YIELD_COMPARE.notna().sum().to_dict()
    )

    for group in [
        ("T20_bid", "T20_mid", "T20_ask"),
        ("T20_bval_bid", "T20_bval_mid",
         "T20_bval_ask")
    ]:

        if all(
            c in YIELD_COMPARE.columns
            for c in group
        ):

            d = YIELD_COMPARE[
                list(group)
            ].dropna()

            if d.empty:
                continue

            bid = d[group[0]]
            mid = d[group[1]]
            ask = d[group[2]]

            between = (
                (mid >= pd.concat(
                    [bid, ask], axis=1
                ).min(axis=1) - 1e-8)
                &
                (mid <= pd.concat(
                    [bid, ask], axis=1
                ).max(axis=1) + 1e-8)
            )

            print(
                group,
                "Mid between Bid and Ask:",
                int(between.sum()),
                "/",
                len(d)
            )

            print(
                "Bid equals Ask:",
                int((bid - ask).abs()
                    .lt(1e-8).sum()),
                "/",
                len(d)
            )

    if all(
        c in YIELD_COMPARE.columns
        for c in ["T20_default", "T20_mid"]
    ):

        d = YIELD_COMPARE[
            ["T20_default", "T20_mid"]
        ].dropna()

        print(
            "Default equals Mid:",
            int(
                (d["T20_default"] - d["T20_mid"])
                .abs().lt(1e-8).sum()
            ),
            "/",
            len(d)
        )

else:
    print("No comparable yield series")


# ==================================================
# T21: BQAPI Interface Discovery
# ==================================================

print("\n===== T21: BQAPI INTERFACES =====")

import bqapi

BQAPI_DOCS = {}

def describe_object(label, obj):

    print("\n---", label, "---")

    try:
        print(
            "Signature:",
            inspect.signature(obj)
        )
    except Exception:
        pass

    doc = inspect.getdoc(obj) or ""

    BQAPI_DOCS[label] = doc

    if doc:
        print(doc[:2200])


for module_name in [
    "refdata",
    "requests",
    "request",
    "mktbar"
]:

    try:

        module = getattr(
            bqapi,
            module_name,
            None
        )

        if module is None:

            module = importlib.import_module(
                "bqapi." + module_name
            )

        print(
            "\n===== bqapi." + module_name + " ====="
        )

        names = [
            n for n in dir(module)
            if not n.startswith("_")
        ]

        print("Public names:", names)

        relevant = [
            n for n in names
            if any(
                k in n.lower()
                for k in [
                    "intraday",
                    "histor",
                    "bar",
                    "tick",
                    "request",
                    "reference",
                    "refdata",
                    "get_data",
                    "bdh",
                    "bdp"
                ]
            )
        ]

        for name in relevant[:20]:

            describe_object(
                module_name + "." + name,
                getattr(module, name)
            )

    except Exception as e:

        print(
            module_name,
            type(e).__name__
        )


for name in [
    "send_request",
    "promise_service"
]:

    obj = getattr(
        bqapi.Session,
        name,
        None
    )

    if obj is not None:

        describe_object(
            "Session." + name,
            obj
        )


# ==================================================
# T22: BQL Intraday Mode
# ==================================================

print("\n===== T22: BQL INTRADAY MODE =====")

if FIXED is not None:

    fields = {
        "yield_intraday": (
            "yield(yield_type=YTM,"
            "side=Mid,mode=INTRADAY)"
        ),
        "px_mid_intraday": (
            "px_mid(mode=INTRADAY)"
        ),
        "px_last_intraday": (
            "px_last(mode=INTRADAY)"
        )
    }

    for label, field in fields.items():

        df = probe(
            "T22_" + label,
            field,
            FIXED,
            3
        )

        if df is not None:

            print(
                "Columns:",
                df.columns.tolist()
            )

            print(
                "Dtypes:",
                df.dtypes.astype(str).to_dict()
            )

            for col in df.columns:

                if any(
                    k in str(col).lower()
                    for k in ["date", "time"]
                ):

                    print(
                        col,
                        "unique:",
                        df[col].nunique()
                    )

else:
    print("Fixed security unavailable")


# ==================================================
# Final Summary
# ==================================================

print("\n===== FINAL SUMMARY =====")

REPORT = pd.DataFrame(SUMMARY)

mask = REPORT["test"].str.match(
    r"T(20|22)_"
)

print(
    REPORT.loc[
        mask,
        [
            "test",
            "status",
            "rows",
            "dates",
            "non_null"
        ]
    ].to_string(index=False)
)

print(
    "\nNo new BLPAPI session was opened."
)

print(
    "No actual prices, yields or CUSIPs "
    "were printed."
)

print("\n===== COMPLETE =====")
