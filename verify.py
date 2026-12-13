
import bql
import pandas as pd
import importlib.util
import inspect
import re

bq = bql.Service()

# ==================================================
# Configuration
# ==================================================

DAILY_DAYS = 7
HISTORY_DAYS = 120

TENORS = [2, 3, 5, 7, 10, 20, 30]
SUFFIXES = ["", "A", "B", "C", "D"]

SHOW_DOCS = False

RESULTS = {}
ERRORS = {}
SUMMARY = []

# ==================================================
# Diagnostic helpers
# ==================================================

def find_col(df, name):
    for col in df.columns:
        if str(col).lower() == name.lower():
            return col
    return None


def value_cols(df):
    excluded = {
        "id", "date", "currency",
        "timestamp", "time", "as_of_date"
    }
    return [
        c for c in df.columns
        if str(c).lower() not in excluded
    ]


def safe_nunique(series):
    try:
        return series.nunique(dropna=True)
    except Exception:
        return None


def classify_error(e):
    msg = str(e).lower()

    keywords = {
        "SYNTAX": [
            "syntax", "unable to parse"
        ],
        "INVALID_FIELD": [
            "unknown field", "invalid field",
            "unknown item", "invalid item"
        ],
        "PARAMETER": [
            "parameter", "override", "argument"
        ],
        "ENTITLEMENT": [
            "entitlement", "permission",
            "not authorized", "not entitled"
        ],
        "INVALID_SECURITY": [
            "invalid security", "unknown security"
        ],
        "TIMEOUT": [
            "timeout", "timed out"
        ]
    }

    for category, words in keywords.items():
        if any(word in msg for word in words):
            return category

    return type(e).__name__


def probe(label, field, securities, days=None):

    if isinstance(securities, str):
        universe = "'" + securities + "'"
    else:
        universe = "[" + ",".join(
            "'" + s + "'" for s in securities
        ) + "]"

    q = f"get({field}) for({universe})"

    if days is not None:
        q += f" with(dates=range(-{days}d,-1d))"

    try:
        response = bq.execute(q)
        df = response[0].df().reset_index()

        RESULTS[label] = df

        cols = value_cols(df)
        date_col = find_col(df, "DATE")

        non_null = {
            str(c): int(df[c].notna().sum())
            for c in cols
        }

        unique = {
            str(c): safe_nunique(df[c])
            for c in cols
        }

        n_dates = (
            int(df[date_col].nunique())
            if date_col is not None
            else None
        )

        status = (
            "DATA"
            if sum(non_null.values()) > 0
            else "EMPTY"
        )

        SUMMARY.append({
            "test": label,
            "status": status,
            "rows": len(df),
            "dates": n_dates,
            "non_null": str(non_null),
            "unique": str(unique)
        })

        print(
            label, status,
            "| rows:", len(df),
            "| dates:", n_dates,
            "| non_null:", non_null,
            "| unique:", unique
        )

        return df

    except Exception as e:

        ERRORS[label] = str(e)

        category = classify_error(e)

        SUMMARY.append({
            "test": label,
            "status": category,
            "rows": None,
            "dates": None,
            "non_null": None,
            "unique": None
        })

        print(label, "ERROR:", category)

        return None


def get_first_value(df, field):

    if df is None or df.empty:
        return None

    col = find_col(df, field)

    if col is None:
        return None

    values = df[col].dropna()

    if values.empty:
        return None

    return values.iloc[0]


def valid_cusip(value):

    return (
        value is not None
        and re.fullmatch(
            r"[0-9A-Z]{9}",
            str(value)
        ) is not None
    )


# ==================================================
# T01: CT Alias Coverage
# ==================================================

print("\n===== T01: CT ALIASES =====")

ALIAS_MAP = {}

for tenor in TENORS:

    tickers = [
        f"CT{tenor}{suffix} Govt"
        for suffix in SUFFIXES
    ]

    df = probe(
        f"T01_{tenor}Y",
        "id_cusip",
        tickers
    )

    if df is None:
        continue

    id_col = find_col(df, "ID")
    cusip_col = find_col(df, "id_cusip")

    if id_col is None or cusip_col is None:
        continue

    mapping = {
        str(row[id_col]): str(row[cusip_col])
        for _, row in df.iterrows()
        if valid_cusip(row[cusip_col])
    }

    ALIAS_MAP[tenor] = mapping

    current = mapping.get(f"CT{tenor} Govt")
    a = mapping.get(f"CT{tenor}A Govt")

    old_ids = [
        mapping.get(f"CT{tenor}{s} Govt")
        for s in ["A", "B", "C", "D"]
    ]

    available = [
        x for x in old_ids
        if x is not None
    ]

    print(
        "  CT == A:",
        current == a
        if current is not None and a is not None
        else "UNKNOWN"
    )

    print(
        "  A/B/C/D distinct:",
        len(set(available)) == 4
        if len(available) == 4
        else "INCOMPLETE"
    )


# ==================================================
# T02: Historical Benchmark Resolution
# ==================================================

print("\n===== T02: HISTORICAL BENCHMARK =====")

benchmark_fields = [
    "id_cusip",
    "generic_ticker_cusip",
    "benchmark_status"
]

benchmark_tickers = [
    "CT10 Govt",
    "CT10A Govt",
    "CT10B Govt",
    "CT10C Govt",
    "CT10D Govt",
    "GT10 Govt"
]

for field in benchmark_fields:

    probe(
        f"T02_static_{field}",
        field,
        benchmark_tickers
    )

    for ticker in ["CT10 Govt", "GT10 Govt"]:

        probe(
            f"T02_hist_{field}_{ticker[:4]}",
            field,
            ticker,
            HISTORY_DAYS
        )


# ==================================================
# T03: Immutable Security Identification
# ==================================================

print("\n===== T03: FIXED SECURITY =====")

cusip = ALIAS_MAP.get(10, {}).get("CT10 Govt")

if not valid_cusip(cusip):

    df = probe(
        "T03_current_cusip",
        "id_cusip",
        "CT10 Govt"
    )

    cusip = get_first_value(df, "id_cusip")

FIXED = None

if valid_cusip(cusip):

    candidate = str(cusip) + " Govt"

    df = probe(
        "T03_fixed_id",
        "id_cusip",
        candidate
    )

    returned = get_first_value(df, "id_cusip")

    if returned == cusip:

        FIXED = candidate

        print("CUSIP MATCH: True")

        probe(
            "T03_fixed_px_last",
            "px_last",
            FIXED,
            DAILY_DAYS
        )

    else:
        print("CUSIP MATCH: False")

else:
    print("SKIPPED: Current CUSIP unavailable")


# ==================================================
# T04: Security Reference Fields
# ==================================================

print("\n===== T04: SECURITY REFERENCE =====")

reference_fields = [
    "id_isin",
    "coupon",
    "maturity",
    "issue_date",
    "auction_date",
    "first_settle_dt",
    "cpn_freq",
    "day_cnt_des"
]

if FIXED is not None:

    for field in reference_fields:

        probe(
            f"T04_{field}",
            field,
            FIXED
        )

    probe(
        "T04_historical_benchmark_status",
        "benchmark_status",
        FIXED,
        HISTORY_DAYS
    )

else:
    print("SKIPPED: Fixed security unavailable")


# ==================================================
# T05: Historical Yield
# ==================================================

print("\n===== T05: SECURITY YIELD =====")

yield_fields = [
    "yield",
    "yield(yield_type=YTM)",
    "yield_to_maturity",
    "yield_to_worst",
    "mid_yield_to_maturity_contributed",
    "mid_yield_convention_contributed",
    "mid_yield_to_convention_contributed",
    "prior_close_bid_yield",
    "trace_last_trade_yield"
]

if FIXED is not None:

    for field in yield_fields:

        probe(
            f"T05_latest_{field}",
            field,
            FIXED
        )

        probe(
            f"T05_hist_{field}",
            field,
            FIXED,
            DAILY_DAYS
        )

else:
    print("SKIPPED: Fixed security unavailable")


# ==================================================
# T06: 3pm / 5pm Snapshot
# ==================================================

print("\n===== T06: SNAPSHOT =====")

snapshot_fields = [
    "fair_value_snapshot_at_1500",
    "fair_value_snapshot_at_1700"
]

snapshot_universe = {
    "CT10": "CT10 Govt",
    "GT10": "GT10 Govt",
    "USGG10": "USGG10YR Index"
}

if FIXED is not None:
    snapshot_universe["FIXED"] = FIXED

for label, ticker in snapshot_universe.items():

    for field in snapshot_fields:

        short_name = field[-4:]

        probe(
            f"T06_{label}_{short_name}_latest",
            field,
            ticker
        )

        probe(
            f"T06_{label}_{short_name}_hist",
            field,
            ticker,
            DAILY_DAYS
        )


# ==================================================
# T07: Intraday API Availability
# ==================================================

print("\n===== T07: INTRADAY API =====")

PACKAGE_STATUS = {}

for name in [
    "blpapi",
    "bqapi",
    "xbbg"
]:

    try:
        available = (
            importlib.util.find_spec(name)
            is not None
        )

    except Exception:
        available = False

    PACKAGE_STATUS[name] = available
    print(name, available)


for label, obj in [
    ("bq", bq),
    ("bq.data", bq.data),
    ("bq.func", getattr(bq, "func", None))
]:

    if obj is None:
        continue

    names = [
        name for name in dir(obj)
        if any(
            k in name.lower()
            for k in [
                "intraday",
                "tick",
                "snapshot",
                "bar"
            ]
        )
        and not name.startswith("_")
        and "fair_value_snapshot" not in name
    ]

    print(label, names)

print(
    "Intraday history:",
    "UNVERIFIED - documented API required"
)


# ==================================================
# T08: Field Discovery and Documentation
# ==================================================

print("\n===== T08: FIELD DISCOVERY =====")

FIELD_NAMES = dir(bq.data)

search_terms = [
    "generic_ticker",
    "benchmark_status",
    "on_the_run",
    "auction_date",
    "issue_date",
    "pricing_source",
    "quote_source",
    "px_mid",
    "mid_yield",
    "yield_to_maturity"
]

for term in search_terms:

    matches = [
        name for name in FIELD_NAMES
        if term in name.lower()
    ]

    print(term, matches[:20])


DOC_FIELDS = [
    "id_cusip",
    "generic_ticker_cusip",
    "benchmark_status",
    "yield_",
    "yield_to_maturity",
    "mid_yield_to_maturity_contributed",
    "fair_value_snapshot_at_1500",
    "fair_value_snapshot_at_1700",
    "px_last"
]

DOCS = {}

for field in DOC_FIELDS:

    try:

        obj = getattr(bq.data, field)

        doc = inspect.getdoc(obj) or ""

        DOCS[field] = doc

        print(
            field,
            "| documentation chars:",
            len(doc)
        )

        if SHOW_DOCS:
            print(doc[:2000])

    except Exception as e:
        print(field, type(e).__name__)


# ==================================================
# T09: WTI Contract Identification
# ==================================================

print("\n===== T09: WTI CONTRACT =====")

futures_fields = [
    name for name in FIELD_NAMES
    if name.startswith("fut")
    and any(
        k in name.lower()
        for k in [
            "generic",
            "contract",
            "underlying",
            "month",
            "expiry"
        ]
    )
]

print("Futures field candidates:")
print(futures_fields[:40])

probe(
    "T09_WTI_px_last",
    "px_last",
    "CL1 Comdty",
    DAILY_DAYS
)

# Unverified candidate fields.
# Only test if exposed by the BQL namespace.

for field in [
    "fut_cur_gen_ticker",
    "fut_gen_month",
    "fut_month_yr",
    "fut_last_trade_dt"
]:

    if field in FIELD_NAMES:

        probe(
            f"T09_{field}_latest",
            field,
            "CL1 Comdty"
        )

        probe(
            f"T09_{field}_hist",
            field,
            "CL1 Comdty",
            HISTORY_DAYS
        )


# ==================================================
# Final Summary
# ==================================================

print("\n===== FINAL SUMMARY =====")

REPORT = pd.DataFrame(SUMMARY)

if not REPORT.empty:

    print(
        REPORT[
            ["test", "status", "rows", "dates"]
        ].to_string(index=False)
    )

    print("\nStatus counts:")

    print(
        REPORT["status"].value_counts()
    )

print("\n===== IMPORTANT =====")

print(
    "DATA means a non-null response was received."
)

print(
    "Pricing source, quote side, yield units, "
    "snapshot timezone and historical membership "
    "must be verified separately."
)

print(
    "Raw observations are retained in RESULTS "
    "for local inspection only."
)

print(
    "Raw exception messages are retained in ERRORS."
)

print(
    "Field documentation is retained in DOCS."
)

print("\n===== DIAGNOSTICS COMPLETE =====")
