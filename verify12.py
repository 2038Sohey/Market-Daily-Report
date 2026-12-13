
import bql
import pandas as pd
import inspect
import importlib
import pkgutil
import warnings

from datetime import datetime

bq = bql.Service()

TICKER = "USGG10YR Index"

# 14:30 / 14:35 / 14:40 ET
# 19:30 / 19:35 / 19:40 UTC

TIMES = [
    "2026-12-11T19:30:00",
    "2026-12-11T19:35:00",
    "2026-12-11T19:40:00"
]

DATETIMES = [
    datetime.fromisoformat(t)
    for t in TIMES
]

RESULTS = {}
ERRORS = {}
SUMMARY = []

# ==================================================
# Response inspection
# ==================================================

def run_probe(label, operation):

    print("\n---", label, "---")

    try:

        with warnings.catch_warnings(record=True) as w:

            warnings.simplefilter("always")

            r = operation()
            df = r[0].df().reset_index()

        RESULTS[label] = df

        print("Rows:", len(df))
        print("Columns:", df.columns.tolist())

        value_cols = [
            c for c in df.columns
            if str(c).lower().startswith("px_last")
        ]

        non_null = sum(
            int(df[c].notna().sum())
            for c in value_cols
        )

        print("Non-null values:", non_null)

        intraday = False

        for c in df.columns:

            if not any(
                k in str(c).lower()
                for k in ["date", "time"]
            ):
                continue

            print(
                c,
                "dtype:", df[c].dtype,
                "unique:", df[c].nunique()
            )

            t = pd.to_datetime(
                df[c],
                errors="coerce"
            ).dropna()

            if t.empty:
                continue

            non_midnight = (
                (t.dt.hour != 0)
                | (t.dt.minute != 0)
                | (t.dt.second != 0)
            )

            print(
                "Non-midnight timestamps:",
                int(non_midnight.sum())
            )

            print(
                "Distinct times:",
                t.dt.strftime("%H:%M:%S")
                .nunique()
            )

            if (
                t.dt.strftime("%H:%M:%S").nunique() > 1
                and non_null > 0
            ):
                intraday = True

        status = (
            "INTRADAY_CANDIDATE"
            if intraday
            else "DATA_NO_INTRADAY"
            if non_null > 0
            else "EMPTY"
        )

        print("Status:", status)

        if w:
            print(
                "Warnings:",
                sorted(set(
                    type(x.message).__name__
                    for x in w
                ))
            )

        SUMMARY.append({
            "test": label,
            "status": status,
            "rows": len(df),
            "non_null": non_null
        })

    except Exception as e:

        ERRORS[label] = str(e)

        print("ERROR:", type(e).__name__)

        SUMMARY.append({
            "test": label,
            "status": type(e).__name__,
            "rows": 0,
            "non_null": 0
        })


# ==================================================
# T50: Standard BQL control
# ==================================================

print("\n===== T50: BQL CONTROL =====")

run_probe(
    "T50_daily",
    lambda: bq.execute(
        "get(px_last) "
        "for('USGG10YR Index') "
        "with(dates=range("
        "2026-12-10,2026-12-11))"
    )
)


# ==================================================
# T51: BQL Python datetime parameters
# ==================================================

print("\n===== T51: PYTHON DATETIME =====")

def python_request(**kwargs):

    item = bq.data.px_last(**kwargs)

    request = bql.Request(
        TICKER,
        item
    )

    return bq.execute(request)


tests = {
    "T51_single_string": {
        "dates": TIMES[0]
    },
    "T51_single_datetime": {
        "dates": DATETIMES[0]
    },
    "T51_string_list": {
        "dates": TIMES
    },
    "T51_datetime_list": {
        "dates": DATETIMES
    },
    "T51_string_list_intraday": {
        "dates": TIMES,
        "mode": "INTRADAY"
    },
    "T51_datetime_list_intraday": {
        "dates": DATETIMES,
        "mode": "INTRADAY"
    }
}

for label, kwargs in tests.items():

    run_probe(
        label,
        lambda kwargs=kwargs:
            python_request(**kwargs)
    )


# ==================================================
# T52: BQL string datetime queries
# ==================================================

print("\n===== T52: STRING DATETIME =====")

queries = {
    "T52_single": f"""
        get(px_last)
        for('{TICKER}')
        with(dates='{TIMES[0]}')
    """,

    "T52_range": f"""
        get(px_last)
        for('{TICKER}')
        with(dates=range(
            '{TIMES[0]}',
            '{TIMES[-1]}'
        ))
    """,

    "T52_range_intraday": f"""
        get(px_last(mode=INTRADAY))
        for('{TICKER}')
        with(dates=range(
            '{TIMES[0]}',
            '{TIMES[-1]}'
        ))
    """,

    "T52_list_intraday": f"""
        get(px_last(mode=INTRADAY))
        for('{TICKER}')
        with(dates=[
            '{TIMES[0]}',
            '{TIMES[1]}',
            '{TIMES[2]}'
        ])
    """
}

for label, query in queries.items():

    run_probe(
        label,
        lambda query=query:
            bq.execute(query)
    )


# ==================================================
# T53: BQL function discovery
# ==================================================

print("\n===== T53: BQL FUNCTIONS =====")

DISCOVERY = {}

for label, obj in [
    ("bq", bq),
    ("bq.data", bq.data),
    ("bq.func", getattr(bq, "func", None)),
    ("bq.univ", getattr(bq, "univ", None)),
    ("bql", bql)
]:

    if obj is None:
        continue

    matches = [
        n for n in dir(obj)
        if not n.startswith("_")
        and any(
            k in n.lower()
            for k in [
                "intraday",
                "historical",
                "datetime",
                "timestamp",
                "timeseries",
                "time_series",
                "minute",
                "market_data",
                "marketdata"
            ]
        )
    ]

    DISCOVERY[label] = matches

    print(label, matches[:40])


for name in [
    "range",
    "datetime",
    "time"
]:

    try:

        obj = getattr(bq.func, name)

        print("\nFunction:", name)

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

        print(name, type(e).__name__)


# ==================================================
# T54: Alternative BQuant interfaces
# ==================================================

print("\n===== T54: ALTERNATIVE INTERFACES =====")

MODULES = [
    "bloomberg.bquant.data_interfaces",
    "bloomberg.bquant.event_studies"
]

PUBLIC_INTERFACES = {}

def inspect_public(label, module):

    names = [
        n for n in dir(module)
        if not n.startswith("_")
    ]

    print("Public names:", names[:60])

    PUBLIC_INTERFACES[label] = names

    relevant = [
        n for n in names
        if any(
            k in n.lower()
            for k in [
                "intraday",
                "historical",
                "market",
                "timeseries",
                "time_series",
                "minute",
                "bar",
                "tick",
                "get_data",
                "fetch",
                "query",
                "client"
            ]
        )
    ]

    for name in relevant[:20]:

        try:

            obj = getattr(module, name)

            print("\nInterface:", name)

            try:
                print(
                    "Signature:",
                    inspect.signature(obj)
                )
            except Exception:
                pass

            doc = inspect.getdoc(obj) or ""

            print(doc[:1000])

        except Exception as e:

            print(type(e).__name__)


for module_name in MODULES:

    print("\n---", module_name, "---")

    try:

        module = importlib.import_module(
            module_name
        )

        print("IMPORT SUCCESS")

        inspect_public(
            module_name,
            module
        )

        if hasattr(module, "__path__"):

            submodules = [
                m.name
                for m in pkgutil.iter_modules(
                    module.__path__
                )
                if not m.name.startswith("_")
            ]

            print(
                "\nPublic submodules:",
                submodules
            )

            # Inspect relevant public modules only.

            relevant = [
                n for n in submodules
                if any(
                    k in n.lower()
                    for k in [
                        "intraday",
                        "historical",
                        "market_data",
                        "marketdata",
                        "timeseries",
                        "time_series",
                        "bars",
                        "ticks"
                    ]
                )
            ]

            for sub in relevant[:5]:

                full_name = module_name + "." + sub

                try:

                    child = importlib.import_module(
                        full_name
                    )

                    print("\n---", full_name, "---")

                    inspect_public(
                        full_name,
                        child
                    )

                except Exception as e:

                    print(
                        sub,
                        type(e).__name__
                    )

    except Exception as e:

        print("IMPORT ERROR:", type(e).__name__)


# ==================================================
# Final summary
# ==================================================

print("\n===== FINAL SUMMARY =====")

REPORT = pd.DataFrame(SUMMARY)

print(REPORT.to_string(index=False))

candidates = REPORT.loc[
    REPORT["status"] == "INTRADAY_CANDIDATE",
    "test"
].tolist()

print("\nIntraday candidates:", candidates)

print("Raw results: RESULTS")
print("Raw errors: ERRORS")
print("Discovered interfaces: PUBLIC_INTERFACES")

print("\n===== COMPLETE =====")
