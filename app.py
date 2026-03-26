"""
InsightForge — End-to-End Data Analytics Dashboard
====================================================
Modern dark-themed Streamlit dashboard with full automated analysis,
intelligent insights, and Plotly interactive charts.
"""

import io
import os
import re
import json
import sqlite3
import threading
import warnings
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Optional, Tuple, List

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
from scipy import stats
from sklearn.preprocessing import StandardScaler
from sklearn.decomposition import PCA

warnings.filterwarnings("ignore")

# ─────────────────────────────────────────────────────────────
# HEALTH-CHECK ENDPOINT  (runs on :8502 in background thread)
# ─────────────────────────────────────────────────────────────
class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/healthz", "/health"):
            body = json.dumps({"status": "healthy", "app": "InsightForge"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *args):  # suppress access logs
        pass


def _start_health_server():
    # Start once per process (Streamlit can re-run the script).
    global _health_server_started
    with _health_server_start_lock:
        if _health_server_started:
            return

    try:
        # Use a configurable port for easier debugging/ops, defaulting to 8502.
        port = int(os.getenv("HEALTH_PORT", "8502"))
        server = HTTPServer(("0.0.0.0", port), _HealthHandler)
        _health_server_started = True
        _health_server_ready.set()
        server.serve_forever()
    except Exception as e:
        import traceback
        global _health_server_start_error
        _health_server_start_error = e
        _health_server_ready.set()
        # Keep traceback for debugging even if Streamlit captures background stdout poorly.
        traceback.print_exc()


_health_server_start_lock = threading.Lock()
_health_server_ready = threading.Event()
_health_server_started = False
_health_server_start_error = None

threading.Thread(target=_start_health_server, daemon=True).start()

# Give the background server a moment to bind, so we can surface errors in main logs.
if not _health_server_ready.wait(timeout=2.0):
    import sys
    msg = "[HealthServer] timed out waiting for server to start"
    print(msg, file=sys.stderr, flush=True)
    try:
        with open("/tmp/insightforge_health_debug.txt", "w", encoding="utf-8") as f:
            f.write(msg + "\n")
    except Exception:
        pass
elif not _health_server_started:
    import sys
    msg = f"[HealthServer] failed to start: {_health_server_start_error}"
    print(msg, file=sys.stderr, flush=True)
    try:
        with open("/tmp/insightforge_health_debug.txt", "w", encoding="utf-8") as f:
            f.write(msg + "\n")
    except Exception:
        pass
else:
    # Successful bind should also be recorded to file for reliability.
    try:
        with open("/tmp/insightforge_health_debug.txt", "w", encoding="utf-8") as f:
            f.write("[HealthServer] started successfully\n")
    except Exception:
        pass


# ─────────────────────────────────────────────────────────────
# PAGE CONFIG & GLOBAL STYLES
# ─────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="InsightForge",
    page_icon="🔬",
    layout="wide",
    initial_sidebar_state="expanded",
)

TEAL = "#00D4B8"
BLUE = "#2979FF"
PURPLE = "#AB47BC"
ORANGE = "#FF6D00"
PINK = "#F06292"
BG_DARK = "#0D1117"
CARD_BG = "#161B22"
BORDER = "#30363D"
TEXT = "#E6EDF3"
SUBTEXT = "#8B949E"

PALETTE = [TEAL, BLUE, PURPLE, ORANGE, PINK, "#69F0AE", "#FFD740", "#FF6E40"]

PLOTLY_TEMPLATE = dict(
    layout=go.Layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(22,27,34,0.8)",
        font=dict(color=TEXT, family="'DM Sans', sans-serif"),
        colorway=PALETTE,
        xaxis=dict(gridcolor=BORDER, linecolor=BORDER, zerolinecolor=BORDER),
        yaxis=dict(gridcolor=BORDER, linecolor=BORDER, zerolinecolor=BORDER),
        legend=dict(bgcolor="rgba(22,27,34,0.9)", bordercolor=BORDER, borderwidth=1),
        hoverlabel=dict(bgcolor=CARD_BG, bordercolor=TEAL, font_color=TEXT),
        margin=dict(t=50, l=10, r=10, b=10),
    )
)


def apply_template(fig):
    fig.update_layout(**PLOTLY_TEMPLATE["layout"].to_plotly_json())
    return fig


st.markdown(
    f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@300;400;500;600;700&family=Space+Grotesk:wght@400;500;700&display=swap');

html, body, [class*="css"] {{
    font-family: 'DM Sans', sans-serif;
    background-color: {BG_DARK};
    color: {TEXT};
}}
.stApp {{ background-color: {BG_DARK}; }}

/* Sidebar */
[data-testid="stSidebar"] {{
    background: linear-gradient(180deg, #0D1117 0%, #161B22 100%);
    border-right: 1px solid {BORDER};
}}
[data-testid="stSidebar"] .stMarkdown h1,
[data-testid="stSidebar"] .stMarkdown h2,
[data-testid="stSidebar"] .stMarkdown h3 {{
    color: {TEAL};
}}

/* Tabs */
.stTabs [data-baseweb="tab-list"] {{
    background: {CARD_BG};
    border-radius: 12px;
    padding: 4px;
    gap: 4px;
    border: 1px solid {BORDER};
}}
.stTabs [data-baseweb="tab"] {{
    border-radius: 8px;
    color: {SUBTEXT};
    font-weight: 500;
    padding: 8px 18px;
}}
.stTabs [aria-selected="true"] {{
    background: linear-gradient(135deg, {TEAL}22, {BLUE}22);
    color: {TEAL} !important;
    border: 1px solid {TEAL}55;
}}

/* Metric cards */
div[data-testid="metric-container"] {{
    background: {CARD_BG};
    border: 1px solid {BORDER};
    border-radius: 12px;
    padding: 12px 18px;
    transition: border-color 0.2s;
}}
div[data-testid="metric-container"]:hover {{
    border-color: {TEAL};
}}

/* Insight cards */
.insight-card {{
    background: linear-gradient(135deg, {CARD_BG}, #1C2333);
    border: 1px solid {TEAL}44;
    border-left: 4px solid {TEAL};
    border-radius: 10px;
    padding: 16px 20px;
    margin: 8px 0;
    font-size: 0.93rem;
    line-height: 1.6;
}}
.warning-card {{
    background: linear-gradient(135deg, {CARD_BG}, #1C2333);
    border: 1px solid {ORANGE}44;
    border-left: 4px solid {ORANGE};
    border-radius: 10px;
    padding: 16px 20px;
    margin: 8px 0;
    font-size: 0.93rem;
    line-height: 1.6;
}}
.section-header {{
    font-family: 'Space Grotesk', sans-serif;
    font-size: 1.4rem;
    font-weight: 700;
    color: {TEXT};
    margin: 24px 0 12px 0;
    padding-bottom: 8px;
    border-bottom: 1px solid {BORDER};
}}
.badge {{
    display: inline-block;
    padding: 2px 10px;
    border-radius: 20px;
    font-size: 0.78rem;
    font-weight: 600;
    margin: 2px;
}}
.badge-teal {{ background: {TEAL}22; color: {TEAL}; border: 1px solid {TEAL}44; }}
.badge-blue {{ background: {BLUE}22; color: {BLUE}; border: 1px solid {BLUE}44; }}
.badge-orange {{ background: {ORANGE}22; color: {ORANGE}; border: 1px solid {ORANGE}44; }}
.badge-pink {{ background: {PINK}22; color: {PINK}; border: 1px solid {PINK}44; }}

/* DataFrame */
.stDataFrame {{ border-radius: 10px; border: 1px solid {BORDER}; }}

/* Buttons */
.stButton > button {{
    background: linear-gradient(135deg, {TEAL}, {BLUE});
    color: #000;
    font-weight: 600;
    border: none;
    border-radius: 8px;
    padding: 8px 20px;
    transition: opacity 0.2s;
}}
.stButton > button:hover {{ opacity: 0.85; }}

/* Scrollbar */
::-webkit-scrollbar {{ width: 6px; height: 6px; }}
::-webkit-scrollbar-track {{ background: {BG_DARK}; }}
::-webkit-scrollbar-thumb {{ background: {BORDER}; border-radius: 3px; }}
::-webkit-scrollbar-thumb:hover {{ background: {TEAL}; }}
</style>
""",
    unsafe_allow_html=True,
)


# ─────────────────────────────────────────────────────────────
# UTILITY HELPERS
# ─────────────────────────────────────────────────────────────
def insight_card(text: str, kind: str = "info"):
    cls = "warning-card" if kind == "warning" else "insight-card"
    icon = "⚠️" if kind == "warning" else "💡"
    st.markdown(f'<div class="{cls}">{icon} {text}</div>', unsafe_allow_html=True)


def section(title: str):
    st.markdown(f'<div class="section-header">{title}</div>', unsafe_allow_html=True)


def badge(label: str, color: str = "teal"):
    st.markdown(f'<span class="badge badge-{color}">{label}</span>', unsafe_allow_html=True)


def numeric_cols(df: pd.DataFrame) -> List[str]:
    return df.select_dtypes(include="number").columns.tolist()


def cat_cols(df: pd.DataFrame) -> List[str]:
    return df.select_dtypes(include=["object", "category"]).columns.tolist()


def datetime_cols(df: pd.DataFrame) -> List[str]:
    return df.select_dtypes(include=["datetime64"]).columns.tolist()


def try_parse_dates(df: pd.DataFrame) -> pd.DataFrame:
    for col in df.select_dtypes(include="object").columns:
        if df[col].str.match(r"\d{4}[-/]\d{2}[-/]\d{2}", na=False).mean() > 0.6:
            try:
                df[col] = pd.to_datetime(df[col], errors="coerce")
            except Exception:
                pass
    return df


def skew_description(skew: float) -> str:
    if abs(skew) < 0.5:
        return "approximately symmetric"
    elif skew > 1:
        return "strongly right-skewed (long right tail)"
    elif skew > 0.5:
        return "moderately right-skewed"
    elif skew < -1:
        return "strongly left-skewed (long left tail)"
    else:
        return "moderately left-skewed"


def kurtosis_description(kurt: float) -> str:
    if kurt > 1:
        return "leptokurtic (heavy tails, sharp peak — extreme values more likely)"
    elif kurt < -1:
        return "platykurtic (light tails, flat peak — values more uniformly spread)"
    else:
        return "mesokurtic (near-normal tail behaviour)"


# ─────────────────────────────────────────────────────────────
# DATA LOADING
# ─────────────────────────────────────────────────────────────
@st.cache_data(show_spinner=False)
def load_csv(data: bytes, name: str) -> pd.DataFrame:
    return pd.read_csv(io.BytesIO(data))


@st.cache_data(show_spinner=False)
def load_excel(data: bytes) -> pd.DataFrame:
    return pd.read_excel(io.BytesIO(data))


@st.cache_data(show_spinner=False)
def load_json(data: bytes) -> pd.DataFrame:
    obj = json.loads(data)
    if isinstance(obj, list):
        return pd.DataFrame(obj)
    elif isinstance(obj, dict):
        # try records, columns, or split orientations
        for orient in ("records", "columns", "split", "index"):
            try:
                return pd.read_json(io.BytesIO(data), orient=orient)
            except Exception:
                pass
    return pd.DataFrame(obj)


@st.cache_data(show_spinner=False)
def load_sqlite(data: bytes) -> pd.DataFrame:
    tmp = "/tmp/_insightforge_upload.db"
    with open(tmp, "wb") as f:
        f.write(data)
    con = sqlite3.connect(tmp)
    tables = pd.read_sql("SELECT name FROM sqlite_master WHERE type='table'", con)[
        "name"
    ].tolist()
    if not tables:
        con.close()
        raise ValueError("No tables found in SQLite file.")
    df = pd.read_sql(f"SELECT * FROM [{tables[0]}]", con)
    con.close()
    return df


@st.cache_data(show_spinner=False)
def load_url(url: str) -> pd.DataFrame:
    import requests
    from bs4 import BeautifulSoup

    headers = {"User-Agent": "Mozilla/5.0 (InsightForge/1.0)"}
    try:
        tables = pd.read_html(url, flavor="bs4")
        if tables:
            return max(tables, key=len)
    except Exception:
        pass
    # Fallback: fetch and parse JSON API
    resp = requests.get(url, headers=headers, timeout=15)
    resp.raise_for_status()
    ct = resp.headers.get("content-type", "")
    if "json" in ct:
        data = resp.json()
        if isinstance(data, list):
            return pd.DataFrame(data)
        for key in ("data", "results", "items", "rows", "records"):
            if key in data and isinstance(data[key], list):
                return pd.DataFrame(data[key])
    raise ValueError("Could not extract tabular data from the URL.")


# ─────────────────────────────────────────────────────────────
# AUTO INSIGHT GENERATION
# ─────────────────────────────────────────────────────────────
def generate_intelligent_finds(df: pd.DataFrame) -> List[dict]:
    finds = []
    num = numeric_cols(df)
    cat = cat_cols(df)
    dt = datetime_cols(df)

    # Missing data
    miss_pct = df.isnull().mean()
    high_miss = miss_pct[miss_pct > 0.2]
    if len(high_miss):
        cols_str = ", ".join(f"<b>{c}</b> ({v:.0%})" for c, v in high_miss.items())
        finds.append(
            {
                "icon": "🔴",
                "title": "High Missing Data Detected",
                "text": f"{len(high_miss)} column(s) have >20% missing values: {cols_str}. Consider imputation or exclusion.",
                "color": ORANGE,
            }
        )

    # Duplicates
    dups = df.duplicated().sum()
    if dups > 0:
        finds.append(
            {
                "icon": "🟡",
                "title": "Duplicate Rows Found",
                "text": f"{dups:,} duplicate rows detected ({dups/len(df):.1%} of dataset). These may skew analysis if not removed.",
                "color": PINK,
            }
        )

    # Skewed numerics
    for col in num[:6]:
        sk = df[col].dropna().skew()
        if abs(sk) > 1.5:
            direction = "right" if sk > 0 else "left"
            finds.append(
                {
                    "icon": "📊",
                    "title": f"Skewed Distribution: {col}",
                    "text": f'Column <b>{col}</b> is strongly {direction}-skewed (skewness={sk:.2f}). A log or Box-Cox transform may normalise it for modelling.',
                    "color": TEAL,
                }
            )

    # High-cardinality categoricals
    for col in cat:
        card = df[col].nunique()
        if card > 50:
            finds.append(
                {
                    "icon": "🏷️",
                    "title": f"High Cardinality: {col}",
                    "text": f'<b>{col}</b> has {card:,} unique values. Consider grouping rare categories into "Other" before encoding.',
                    "color": BLUE,
                }
            )

    # Strong correlations
    if len(num) >= 2:
        corr = df[num].corr().abs()
        upper = corr.where(np.triu(np.ones(corr.shape), k=1).astype(bool))
        strong = upper.stack()[upper.stack() > 0.75]
        if len(strong):
            pair = strong.idxmax()
            val = strong.max()
            finds.append(
                {
                    "icon": "🔗",
                    "title": "Strong Correlation Found",
                    "text": f'<b>{pair[0]}</b> and <b>{pair[1]}</b> have a correlation of {val:.2f}. Multicollinearity may affect regression models.',
                    "color": PURPLE,
                }
            )

    # Time-series detection
    if dt:
        finds.append(
            {
                "icon": "📅",
                "title": "Time-Series Data Detected",
                "text": f'Column(s) <b>{", ".join(dt)}</b> parsed as datetime. Trend and seasonality analysis is available in the Bivariate tab.',
                "color": TEAL,
            }
        )

    # Outliers (IQR method)
    for col in num[:5]:
        q1, q3 = df[col].quantile(0.25), df[col].quantile(0.75)
        iqr = q3 - q1
        n_out = ((df[col] < q1 - 1.5 * iqr) | (df[col] > q3 + 1.5 * iqr)).sum()
        if n_out / len(df) > 0.05:
            finds.append(
                {
                    "icon": "⚡",
                    "title": f"Outliers in {col}",
                    "text": f'{n_out:,} outliers ({n_out/len(df):.1%}) detected in <b>{col}</b> via IQR method. Review business rules before removal.',
                    "color": ORANGE,
                }
            )

    # Dataset size advisory
    if len(df) < 100:
        finds.append(
            {
                "icon": "⚠️",
                "title": "Small Dataset",
                "text": f"Only {len(df):,} rows. Statistical conclusions may be unreliable — collect more data if possible.",
                "color": ORANGE,
            }
        )
    elif len(df) > 500_000:
        finds.append(
            {
                "icon": "🚀",
                "title": "Large Dataset",
                "text": f"{len(df):,} rows detected. Charts will use a 50k-row sample for rendering performance.",
                "color": TEAL,
            }
        )

    if not finds:
        finds.append(
            {
                "icon": "✅",
                "title": "Dataset Looks Clean",
                "text": "No major data quality issues found. The dataset appears ready for analysis.",
                "color": TEAL,
            }
        )

    return finds


def generate_executive_summary(df: pd.DataFrame) -> str:
    num = numeric_cols(df)
    cat = cat_cols(df)
    dt = datetime_cols(df)
    rows, cols = df.shape
    miss_rate = df.isnull().mean().mean()

    parts = [
        f"This dataset contains <b>{rows:,} rows</b> and <b>{cols} columns</b> — "
        f"<b>{len(num)} numeric</b>, <b>{len(cat)} categorical</b>, and <b>{len(dt)} datetime</b> features."
    ]
    if miss_rate > 0:
        parts.append(
            f"Overall missing-data rate is <b>{miss_rate:.1%}</b>, "
            + ("which is acceptable." if miss_rate < 0.05 else "requiring careful imputation strategy.")
        )
    if num:
        top = df[num].std().idxmax()
        parts.append(
            f"The highest-variance numeric column is <b>{top}</b> (σ={df[top].std():.2f}), "
            "suggesting wide spread that may drive model performance."
        )
    if cat:
        dom = df[cat[0]].value_counts().idxmax()
        pct = df[cat[0]].value_counts(normalize=True).max()
        parts.append(
            f"The dominant category in <b>{cat[0]}</b> is '<b>{dom}</b>' ({pct:.1%} of records)."
        )
    if dt:
        col = dt[0]
        span = df[col].max() - df[col].min()
        parts.append(f"Time span covered by <b>{col}</b>: <b>{span}</b>.")

    return " ".join(parts)


# ─────────────────────────────────────────────────────────────
# TAB 1 — DATA INSPECTION & CLEANING
# ─────────────────────────────────────────────────────────────
def tab_inspection(df: pd.DataFrame) -> pd.DataFrame:
    section("📋 Dataset Overview")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Rows", f"{df.shape[0]:,}")
    c2.metric("Columns", df.shape[1])
    c3.metric("Numeric", len(numeric_cols(df)))
    c4.metric("Categorical", len(cat_cols(df)))

    with st.expander("🔍 Preview (first 100 rows)", expanded=True):
        st.dataframe(df.head(100), use_container_width=True)

    section("🧬 Column Types & Stats")
    dtype_df = pd.DataFrame(
        {
            "Column": df.columns,
            "DType": df.dtypes.astype(str).values,
            "Non-Null": df.count().values,
            "Null%": (df.isnull().mean() * 100).round(2).values,
            "Unique": df.nunique().values,
            "Sample": [str(df[c].dropna().iloc[0]) if df[c].dropna().shape[0] else "—" for c in df.columns],
        }
    )
    st.dataframe(dtype_df, use_container_width=True)

    section("🩹 Missing Value Analysis")
    miss = df.isnull().sum()
    miss = miss[miss > 0]
    if miss.empty:
        insight_card("No missing values detected. Dataset is complete! ✅")
    else:
        fig = go.Figure(
            go.Bar(
                x=miss.index.tolist(),
                y=miss.values,
                marker=dict(color=ORANGE, opacity=0.85),
                text=[f"{v} ({v/len(df):.1%})" for v in miss.values],
                textposition="outside",
            )
        )
        fig.update_layout(
            title="Missing Value Counts per Column",
            xaxis_title="Column",
            yaxis_title="Missing Count",
        )
        apply_template(fig)
        st.plotly_chart(fig, use_container_width=True)

        section("🛠️ Cleaning Actions")
        col_to_clean = st.selectbox("Select column to handle missing values:", miss.index.tolist())
        strategy = st.radio(
            "Imputation strategy:",
            ["Mean (numeric)", "Median (numeric)", "Mode", "Forward Fill", "Drop Rows"],
            horizontal=True,
        )
        if st.button("Apply Imputation"):
            col = col_to_clean
            if strategy == "Mean (numeric)" and pd.api.types.is_numeric_dtype(df[col]):
                df[col].fillna(df[col].mean(), inplace=True)
            elif strategy == "Median (numeric)" and pd.api.types.is_numeric_dtype(df[col]):
                df[col].fillna(df[col].median(), inplace=True)
            elif strategy == "Mode":
                df[col].fillna(df[col].mode()[0], inplace=True)
            elif strategy == "Forward Fill":
                df[col].ffill(inplace=True)
            elif strategy == "Drop Rows":
                df.dropna(subset=[col], inplace=True)
            st.success(f"Applied '{strategy}' to **{col}**. Remaining nulls: {df[col].isnull().sum()}")
            st.session_state["df"] = df

    section("🗑️ Duplicate Rows")
    dups = df.duplicated().sum()
    if dups == 0:
        insight_card("No duplicate rows found.")
    else:
        insight_card(
            f"{dups:,} duplicate rows detected ({dups/len(df):.1%} of dataset).",
            kind="warning",
        )
        if st.button("Remove Duplicates"):
            df.drop_duplicates(inplace=True)
            df.reset_index(drop=True, inplace=True)
            st.success(f"Removed {dups:,} duplicates. New shape: {df.shape}")
            st.session_state["df"] = df

    section("🎯 Outlier Detection (IQR Method)")
    num = numeric_cols(df)
    if num:
        sel_col = st.selectbox("Select numeric column:", num, key="outlier_col")
        q1, q3 = df[sel_col].quantile(0.25), df[sel_col].quantile(0.75)
        iqr = q3 - q1
        lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        is_out = (df[sel_col] < lower) | (df[sel_col] > upper)
        n_out = is_out.sum()

        fig = go.Figure()
        fig.add_trace(
            go.Box(
                y=df[sel_col],
                name=sel_col,
                marker_color=TEAL,
                boxpoints="outliers",
                jitter=0.3,
            )
        )
        apply_template(fig)
        fig.update_layout(title=f"Box Plot — {sel_col} (IQR outlier bounds)")
        st.plotly_chart(fig, use_container_width=True)

        if n_out:
            insight_card(
                f"{n_out:,} outliers ({n_out/len(df):.1%}) outside [{lower:.2f}, {upper:.2f}]. "
                "Decide whether to cap, remove, or keep them based on domain knowledge.",
                kind="warning",
            )
            action = st.radio("Outlier treatment:", ["Cap (Winsorise)", "Remove", "Keep"], horizontal=True)
            if st.button("Apply Outlier Treatment"):
                if action == "Cap (Winsorise)":
                    df[sel_col] = df[sel_col].clip(lower, upper)
                    st.success(f"Capped {sel_col} to [{lower:.2f}, {upper:.2f}].")
                elif action == "Remove":
                    df = df[~is_out].reset_index(drop=True)
                    st.success(f"Removed {n_out:,} outlier rows.")
                st.session_state["df"] = df
        else:
            insight_card(f"No IQR outliers detected in **{sel_col}**.")

    return df


# ─────────────────────────────────────────────────────────────
# TAB 2 — UNIVARIATE ANALYSIS
# ─────────────────────────────────────────────────────────────
def tab_univariate(df: pd.DataFrame):
    num = numeric_cols(df)
    cat = cat_cols(df)

    if num:
        section("📐 Numeric Summary Statistics")
        desc = df[num].describe().T
        desc["skew"] = df[num].skew()
        desc["kurtosis"] = df[num].kurtosis()
        st.dataframe(desc.style.format("{:.3f}"), use_container_width=True)

        section("🔢 Numeric Column Deep-Dive")
        sel = st.selectbox("Choose a numeric column:", num, key="uni_num")
        col_data = df[sel].dropna()

        sk = col_data.skew()
        ku = col_data.kurtosis()
        mean_, median_, mode_ = col_data.mean(), col_data.median(), col_data.mode().iloc[0]

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Mean", f"{mean_:.4g}")
        c2.metric("Median", f"{median_:.4g}")
        c3.metric("Mode", f"{mode_:.4g}")
        c4.metric("Std Dev", f"{col_data.std():.4g}")
        c1b, c2b, c3b, c4b = st.columns(4)
        c1b.metric("Min", f"{col_data.min():.4g}")
        c2b.metric("Max", f"{col_data.max():.4g}")
        c3b.metric("Skewness", f"{sk:.3f}")
        c4b.metric("Kurtosis", f"{ku:.3f}")

        row1c1, row1c2 = st.columns(2)

        # Histogram
        with row1c1:
            fig = px.histogram(
                df, x=sel, nbins=40, color_discrete_sequence=[TEAL],
                marginal="box", opacity=0.85,
            )
            apply_template(fig)
            fig.update_layout(title=f"Histogram + Box — {sel}")
            st.plotly_chart(fig, use_container_width=True)

        # KDE / density
        with row1c2:
            kde_x = np.linspace(col_data.min(), col_data.max(), 400)
            kde_y = stats.gaussian_kde(col_data)(kde_x)
            fig2 = go.Figure()
            fig2.add_trace(go.Scatter(x=kde_x, y=kde_y, fill="tozeroy", line=dict(color=BLUE), name="KDE"))
            fig2.add_vline(x=mean_, line=dict(color=ORANGE, dash="dash"), annotation_text="Mean")
            fig2.add_vline(x=median_, line=dict(color=TEAL, dash="dot"), annotation_text="Median")
            apply_template(fig2)
            fig2.update_layout(title=f"Density Plot — {sel}", yaxis_title="Density")
            st.plotly_chart(fig2, use_container_width=True)

        insight_card(
            f"<b>{sel}</b> is {skew_description(sk)} (skewness = {sk:.2f}) and "
            f"{kurtosis_description(ku)} (excess kurtosis = {ku:.2f}). "
            f"Mean ({mean_:.4g}) {'≈' if abs(mean_ - median_) / (col_data.std() + 1e-9) < 0.1 else '≠'} "
            f"Median ({median_:.4g}), "
            + (
                "suggesting the mean is pulled by extreme values — the median is a more robust central measure."
                if abs(sk) > 0.5
                else "indicating the mean is a reliable central measure."
            )
        )

        # Box plot
        row2c1, row2c2 = st.columns(2)
        with row2c1:
            fig3 = go.Figure(
                go.Box(
                    y=col_data, name=sel, marker_color=PURPLE, boxmean="sd",
                    boxpoints="outliers",
                )
            )
            apply_template(fig3)
            fig3.update_layout(title=f"Box Plot — {sel}")
            st.plotly_chart(fig3, use_container_width=True)

        # Violin
        with row2c2:
            fig4 = go.Figure(
                go.Violin(
                    y=col_data, name=sel, box_visible=True, meanline_visible=True,
                    line_color=TEAL, fillcolor=TEAL + "33",
                )
            )
            apply_template(fig4)
            fig4.update_layout(title=f"Violin Plot — {sel}")
            st.plotly_chart(fig4, use_container_width=True)

        insight_card(
            f"The interquartile range (IQR) is [{col_data.quantile(0.25):.4g}, {col_data.quantile(0.75):.4g}]. "
            f"The violin plot reveals the full density shape — "
            + (
                "the distribution is multimodal, suggesting distinct sub-populations in the data."
                if ku < -0.5
                else "the distribution is unimodal."
            )
        )

    if cat:
        section("🏷️ Categorical Column Analysis")
        sel_cat = st.selectbox("Choose a categorical column:", cat, key="uni_cat")
        vc = df[sel_cat].value_counts().head(30)

        rc1, rc2 = st.columns(2)
        with rc1:
            fig5 = go.Figure(
                go.Bar(
                    x=vc.index.tolist(), y=vc.values,
                    marker=dict(
                        color=vc.values,
                        colorscale=[[0, BLUE + "66"], [1, TEAL]],
                    ),
                    text=vc.values, textposition="outside",
                )
            )
            apply_template(fig5)
            fig5.update_layout(title=f"Frequency Bar Chart — {sel_cat}", xaxis_tickangle=-30)
            st.plotly_chart(fig5, use_container_width=True)

        with rc2:
            fig6 = px.pie(
                values=vc.values, names=vc.index.tolist(),
                color_discrete_sequence=PALETTE, hole=0.4,
            )
            apply_template(fig6)
            fig6.update_layout(title=f"Pie / Donut Chart — {sel_cat}")
            st.plotly_chart(fig6, use_container_width=True)

        dom_val = vc.index[0]
        dom_pct = vc.values[0] / len(df)
        insight_card(
            f"<b>{sel_cat}</b> has <b>{df[sel_cat].nunique():,}</b> unique values. "
            f"The dominant category is '<b>{dom_val}</b>' at {dom_pct:.1%} of records. "
            + (
                f"The top-3 account for {vc.head(3).sum()/len(df):.1%} of data — a long-tail distribution."
                if df[sel_cat].nunique() > 5
                else "Distribution appears fairly concentrated."
            )
        )


# ─────────────────────────────────────────────────────────────
# TAB 3 — BIVARIATE & MULTIVARIATE
# ─────────────────────────────────────────────────────────────
def tab_bivariate(df: pd.DataFrame):
    num = numeric_cols(df)
    cat = cat_cols(df)
    dt = datetime_cols(df)
    sample = df.sample(min(50_000, len(df)), random_state=42) if len(df) > 50_000 else df

    # ── Correlation heatmap ──────────────────────────────────
    if len(num) >= 2:
        section("🌡️ Correlation Heatmap")
        corr = df[num].corr()
        fig = go.Figure(
            go.Heatmap(
                z=corr.values, x=corr.columns.tolist(), y=corr.index.tolist(),
                colorscale=[[0, "#2979FF"], [0.5, "#0D1117"], [1, "#00D4B8"]],
                zmin=-1, zmax=1, text=np.round(corr.values, 2),
                texttemplate="%{text}", hoverongaps=False,
            )
        )
        apply_template(fig)
        fig.update_layout(title="Pearson Correlation Matrix", height=max(400, len(num) * 50))
        st.plotly_chart(fig, use_container_width=True)

        strong_pairs = []
        up = corr.where(np.triu(np.ones(corr.shape), k=1).astype(bool))
        stk = up.stack()
        pos = stk[stk > 0.6]
        neg = stk[stk < -0.6]
        if len(pos):
            best = pos.idxmax()
            strong_pairs.append(f"strong positive between <b>{best[0]}</b>↔<b>{best[1]}</b> ({pos.max():.2f})")
        if len(neg):
            worst = neg.idxmin()
            strong_pairs.append(f"strong negative between <b>{worst[0]}</b>↔<b>{worst[1]}</b> ({neg.min():.2f})")
        insight_card(
            "The heatmap shows pairwise linear relationships. "
            + (", ".join(strong_pairs) + "." if strong_pairs else "No strong correlations (>0.6) detected.")
            + " High positive correlation indicates redundant features; high negative may reveal trade-offs."
        )

    # ── Scatter + regression ────────────────────────────────
    if len(num) >= 2:
        section("🔵 Scatter Plot + Regression Line")
        sc1, sc2 = st.columns(2)
        x_sel = sc1.selectbox("X axis:", num, key="biv_x")
        y_sel = sc2.selectbox("Y axis:", num, index=min(1, len(num) - 1), key="biv_y")
        color_sel = st.selectbox("Colour by (optional):", ["None"] + cat, key="biv_color")

        color_arg = None if color_sel == "None" else color_sel
        fig = px.scatter(
            sample, x=x_sel, y=y_sel, color=color_arg,
            trendline="ols", opacity=0.7,
            color_discrete_sequence=PALETTE,
        )
        apply_template(fig)
        fig.update_layout(title=f"Scatter: {x_sel} vs {y_sel}")
        st.plotly_chart(fig, use_container_width=True)

        r, p = stats.pearsonr(df[x_sel].dropna(), df[y_sel].dropna()) if df[[x_sel, y_sel]].dropna().shape[0] > 2 else (0, 1)
        insight_card(
            f"Pearson r = <b>{r:.3f}</b> (p {'< 0.001' if p < 0.001 else f'= {p:.3f}'}). "
            + (
                f"There is a {'positive' if r > 0 else 'negative'} linear relationship between <b>{x_sel}</b> and <b>{y_sel}</b>."
                if abs(r) > 0.3
                else f"No strong linear relationship between <b>{x_sel}</b> and <b>{y_sel}</b> — consider non-linear models."
            )
        )

    # ── Line plot (time-series) ─────────────────────────────
    if dt and num:
        section("📈 Time-Series Line Plot")
        dt_sel = st.selectbox("Date column:", dt, key="ts_dt")
        y_ts = st.selectbox("Value column:", num, key="ts_y")
        ts_df = df[[dt_sel, y_ts]].dropna().sort_values(dt_sel)
        fig = px.line(
            ts_df, x=dt_sel, y=y_ts, color_discrete_sequence=[TEAL],
            markers=len(ts_df) < 200,
        )
        apply_template(fig)
        fig.update_layout(title=f"{y_ts} over Time")
        st.plotly_chart(fig, use_container_width=True)
        insight_card(
            f"The time-series of <b>{y_ts}</b> spans from <b>{ts_df[dt_sel].min().date()}</b> "
            f"to <b>{ts_df[dt_sel].max().date()}</b>. "
            "Observe peaks and troughs for seasonality or trend shifts. "
            "Monotone trends suggest growth/decline; oscillating patterns suggest cyclicality."
        )

    # ── Box/Violin by category ──────────────────────────────
    if num and cat:
        section("📦 Box & Violin Plots by Category")
        bv1, bv2 = st.columns(2)
        num_bv = bv1.selectbox("Numeric column:", num, key="bv_num")
        cat_bv = bv2.selectbox("Category column:", cat, key="bv_cat")
        top_cats = df[cat_bv].value_counts().head(10).index.tolist()
        sub = df[df[cat_bv].isin(top_cats)]

        bcol1, bcol2 = st.columns(2)
        with bcol1:
            fig = px.box(sub, x=cat_bv, y=num_bv, color=cat_bv, color_discrete_sequence=PALETTE)
            apply_template(fig)
            fig.update_layout(title=f"Box Plot: {num_bv} by {cat_bv}", showlegend=False, xaxis_tickangle=-20)
            st.plotly_chart(fig, use_container_width=True)
        with bcol2:
            fig = px.violin(sub, x=cat_bv, y=num_bv, color=cat_bv, box=True, color_discrete_sequence=PALETTE)
            apply_template(fig)
            fig.update_layout(title=f"Violin Plot: {num_bv} by {cat_bv}", showlegend=False, xaxis_tickangle=-20)
            st.plotly_chart(fig, use_container_width=True)

        group_means = sub.groupby(cat_bv)[num_bv].mean().sort_values(ascending=False)
        top_g, bot_g = group_means.index[0], group_means.index[-1]
        insight_card(
            f"Distribution of <b>{num_bv}</b> varies significantly across <b>{cat_bv}</b> categories. "
            f"Highest mean: <b>{top_g}</b> ({group_means[top_g]:.4g}); "
            f"lowest mean: <b>{bot_g}</b> ({group_means[bot_g]:.4g}). "
            "Wide violin shapes indicate high variance within that group; narrow shapes indicate consistency."
        )

    # ── Pair plot (SPLOM) ───────────────────────────────────
    if len(num) >= 3:
        section("🔗 Pair Plot (SPLOM)")
        splom_cols = num[:min(6, len(num))]
        color_splom = st.selectbox("Colour by:", ["None"] + cat, key="splom_color")
        color_arg = None if color_splom == "None" else color_splom
        dims = [dict(label=c, values=sample[c]) for c in splom_cols]
        fig = go.Figure(
            go.Splom(
                dimensions=dims,
                showupperhalf=False,
                diagonal_visible=True,
                marker=dict(
                    color=sample[color_arg].astype("category").cat.codes if color_arg else TEAL,
                    colorscale="Teal" if not color_arg else "Viridis",
                    size=3, opacity=0.6,
                    showscale=False,
                ),
            )
        )
        apply_template(fig)
        fig.update_layout(title="Scatter Plot Matrix (SPLOM)", height=700)
        st.plotly_chart(fig, use_container_width=True)
        insight_card(
            f"The SPLOM shows all pairwise relationships between {len(splom_cols)} numeric features. "
            "Elliptical patterns indicate linear correlation; circular/random scatter indicates independence; "
            "curved patterns may indicate non-linear relationships worth exploring with polynomial features."
        )

    # ── Joint plot (scatter + marginals) ───────────────────
    if len(num) >= 2:
        section("🎯 Joint Plot (Scatter + Marginals)")
        jp1, jp2 = st.columns(2)
        jx = jp1.selectbox("X:", num, key="jp_x")
        jy = jp2.selectbox("Y:", num, index=min(1, len(num) - 1), key="jp_y")
        joint_df = sample[[jx, jy]].dropna()

        fig = make_subplots(
            rows=2, cols=2,
            column_widths=[0.8, 0.2], row_heights=[0.2, 0.8],
            shared_xaxes=True, shared_yaxes=True,
        )
        fig.add_trace(go.Scatter(x=joint_df[jx], y=joint_df[jy], mode="markers",
                                 marker=dict(color=TEAL, opacity=0.5, size=4), name="Data"), row=2, col=1)
        fig.add_trace(go.Histogram(x=joint_df[jx], marker_color=BLUE, opacity=0.75, name=jx, nbinsx=40), row=1, col=1)
        fig.add_trace(go.Histogram(y=joint_df[jy], marker_color=PURPLE, opacity=0.75, name=jy, nbinsy=40), row=2, col=2)
        apply_template(fig)
        fig.update_layout(title=f"Joint Plot: {jx} vs {jy}", showlegend=False, height=550)
        st.plotly_chart(fig, use_container_width=True)
        insight_card(
            f"The joint plot combines marginal histograms with a central scatter. "
            f"<b>{jx}</b> has {skew_description(joint_df[jx].skew())} marginal distribution; "
            f"<b>{jy}</b> has {skew_description(joint_df[jy].skew())} marginal distribution. "
            "Overlapping dense regions in the scatter identify the most common (x,y) combinations."
        )

    # ── 3D Scatter ──────────────────────────────────────────
    if len(num) >= 3:
        section("🌐 3D Scatter Plot")
        d1, d2, d3 = st.columns(3)
        ax1 = d1.selectbox("X:", num, key="3d_x")
        ax2 = d2.selectbox("Y:", num, index=1, key="3d_y")
        ax3 = d3.selectbox("Z:", num, index=min(2, len(num) - 1), key="3d_z")
        color3d = st.selectbox("Colour:", ["None"] + cat + num, key="3d_color")
        fig = px.scatter_3d(
            sample, x=ax1, y=ax2, z=ax3,
            color=None if color3d == "None" else color3d,
            opacity=0.7, size_max=5,
            color_discrete_sequence=PALETTE,
            color_continuous_scale="Teal",
        )
        apply_template(fig)
        fig.update_layout(title=f"3D Scatter: {ax1} / {ax2} / {ax3}", height=600)
        st.plotly_chart(fig, use_container_width=True)
        insight_card(
            f"The 3D scatter reveals the joint distribution across <b>{ax1}</b>, <b>{ax2}</b>, and <b>{ax3}</b>. "
            "Rotating the plot uncovers hidden cluster structures or planar relationships that 2D projections miss. "
            "Use colour encoding to examine how a fourth variable partitions the 3D space."
        )

    # ── Histograms & Density overlays ──────────────────────
    if len(num) >= 2:
        section("📊 Multi-Column Histogram & Density Overlay")
        hist_cols = st.multiselect("Select columns to overlay:", num, default=num[:min(4, len(num))], key="hist_multi")
        if hist_cols:
            fig = go.Figure()
            for i, col in enumerate(hist_cols):
                col_d = df[col].dropna()
                kde_x = np.linspace(col_d.min(), col_d.max(), 300)
                kde_y = stats.gaussian_kde(col_d)(kde_x)
                # Normalise KDE to histogram scale
                fig.add_trace(go.Histogram(x=col_d, name=col, opacity=0.45, nbinsx=40,
                                           marker_color=PALETTE[i % len(PALETTE)], histnorm="probability density"))
                fig.add_trace(go.Scatter(x=kde_x, y=kde_y, name=f"{col} KDE",
                                         line=dict(color=PALETTE[i % len(PALETTE)], width=2)))
            apply_template(fig)
            fig.update_layout(title="Overlaid Histograms + KDE", barmode="overlay")
            st.plotly_chart(fig, use_container_width=True)
            insight_card(
                "Overlaying multiple distributions reveals relative spread and shift between variables. "
                "Peaks in the KDE curves highlight the most frequent value ranges. "
                "Significant overlap means the variables operate on similar scales; divergence suggests different magnitudes."
            )

    # ── Bar chart (aggregated) ──────────────────────────────
    if cat and num:
        section("📊 Aggregated Bar Chart")
        ab1, ab2, ab3 = st.columns(3)
        cat_bar = ab1.selectbox("Category:", cat, key="bar_cat")
        num_bar = ab2.selectbox("Value:", num, key="bar_num")
        agg_fn = ab3.selectbox("Aggregation:", ["mean", "sum", "count", "median", "max", "min"], key="bar_agg")
        bar_df = df.groupby(cat_bar)[num_bar].agg(agg_fn).sort_values(ascending=False).head(20).reset_index()
        fig = px.bar(
            bar_df, x=cat_bar, y=num_bar,
            color=num_bar, color_continuous_scale="teal",
            text_auto=".3g",
        )
        apply_template(fig)
        fig.update_layout(title=f"{agg_fn.capitalize()} of {num_bar} by {cat_bar}", xaxis_tickangle=-25)
        st.plotly_chart(fig, use_container_width=True)
        top_cat = bar_df.iloc[0][cat_bar]
        insight_card(
            f"The <b>{agg_fn}</b> of <b>{num_bar}</b> is highest for '<b>{top_cat}</b>' "
            f"({bar_df.iloc[0][num_bar]:.4g}), "
            f"which is {bar_df.iloc[0][num_bar]/bar_df[num_bar].mean():.1f}× the overall average. "
            "Bar ranking highlights which categories drive the most value — focus business efforts accordingly."
        )

    # ── Subplots (multi-chart layout) ──────────────────────
    if len(num) >= 4:
        section("🔲 Subplot Grid (Multi-Chart Layout)")
        sub_cols = num[:4]
        fig = make_subplots(
            rows=2, cols=2,
            subplot_titles=[f"Histogram: {c}" for c in sub_cols],
        )
        positions = [(1, 1), (1, 2), (2, 1), (2, 2)]
        for (r, c_), col in zip(positions, sub_cols):
            fig.add_trace(
                go.Histogram(x=df[col], name=col, marker_color=PALETTE[sub_cols.index(col)], opacity=0.8, nbinsx=30),
                row=r, col=c_,
            )
        apply_template(fig)
        fig.update_layout(title="Distribution Overview — Top 4 Numeric Columns", showlegend=False, height=500)
        st.plotly_chart(fig, use_container_width=True)
        insight_card(
            "Side-by-side subplot grids enable rapid visual comparison of distributions. "
            "Consistent scale across subplots makes magnitude differences immediately apparent. "
            "Look for similar shape patterns which may indicate underlying shared drivers."
        )

    # ── Sunburst & Treemap ──────────────────────────────────
    if len(cat) >= 2:
        section("🌞 Sunburst & Treemap (Hierarchical)")
        st1, st2 = st.columns(2)
        parent_cat = st1.selectbox("Parent (level 1):", cat, key="sun_parent")
        child_cat = st2.selectbox("Child (level 2):", [c for c in cat if c != parent_cat], key="sun_child")
        val_col = st.selectbox("Value (size):", ["Count"] + num, key="sun_val")

        if val_col == "Count":
            hier_df = df.groupby([parent_cat, child_cat]).size().reset_index(name="count")
            val_col_actual = "count"
        else:
            hier_df = df.groupby([parent_cat, child_cat])[val_col].sum().reset_index()
            val_col_actual = val_col

        sb_col1, sb_col2 = st.columns(2)
        with sb_col1:
            fig = px.sunburst(
                hier_df, path=[parent_cat, child_cat], values=val_col_actual,
                color_discrete_sequence=PALETTE,
            )
            apply_template(fig)
            fig.update_layout(title="Sunburst Chart")
            st.plotly_chart(fig, use_container_width=True)
        with sb_col2:
            fig = px.treemap(
                hier_df, path=[parent_cat, child_cat], values=val_col_actual,
                color_discrete_sequence=PALETTE,
            )
            apply_template(fig)
            fig.update_layout(title="Treemap")
            st.plotly_chart(fig, use_container_width=True)
        insight_card(
            f"Sunburst and treemap visualisations reveal the hierarchical composition of "
            f"<b>{parent_cat} → {child_cat}</b>. "
            "Each slice/block is proportional to its share of the total. "
            "Dominant inner segments represent categories that drive the most volume."
        )

    # ── Choropleth map ──────────────────────────────────────
    geo_patterns = ["country", "nation", "region", "state", "iso", "code", "geo"]
    geo_cols = [c for c in df.columns if any(p in c.lower() for p in geo_patterns)]
    if geo_cols and num:
        section("🗺️ Choropleth Map")
        geo_col = st.selectbox("Geographic column:", geo_cols, key="choro_geo")
        val_col = st.selectbox("Value column:", num, key="choro_val")
        fig = px.choropleth(
            df.groupby(geo_col)[val_col].mean().reset_index(),
            locations=geo_col,
            locationmode="country names",
            color=val_col,
            color_continuous_scale="Teal",
        )
        apply_template(fig)
        fig.update_layout(title=f"Choropleth: Mean {val_col} by {geo_col}", geo=dict(bgcolor=BG_DARK, showframe=False))
        st.plotly_chart(fig, use_container_width=True)
        insight_card(
            f"The choropleth maps average <b>{val_col}</b> to geographic regions. "
            "Dark/bright colours highlight geographic concentration. "
            "Spatial clustering may indicate regulatory, cultural, or economic drivers."
        )

    # ── Animated plot ───────────────────────────────────────
    if dt and num and cat:
        section("▶️ Animated Scatter (Play Button)")
        anim_dt = st.selectbox("Date column:", dt, key="anim_dt")
        anim_x = st.selectbox("X:", num, key="anim_x")
        anim_y = st.selectbox("Y:", num, index=min(1, len(num) - 1), key="anim_y")
        anim_color = st.selectbox("Colour:", cat, key="anim_color")
        anim_df = df.dropna(subset=[anim_dt, anim_x, anim_y]).copy()
        anim_df["_period"] = anim_df[anim_dt].dt.to_period("M").astype(str)
        top_anim_cats = anim_df[anim_color].value_counts().head(8).index.tolist()
        anim_df = anim_df[anim_df[anim_color].isin(top_anim_cats)]
        if anim_df["_period"].nunique() > 1:
            fig = px.scatter(
                anim_df, x=anim_x, y=anim_y, color=anim_color,
                animation_frame="_period", animation_group=anim_color,
                color_discrete_sequence=PALETTE, opacity=0.8,
                size_max=20,
            )
            apply_template(fig)
            fig.update_layout(title=f"Animated: {anim_x} vs {anim_y} over time")
            st.plotly_chart(fig, use_container_width=True)
            insight_card(
                f"The animated scatter traces the evolution of <b>{anim_x}</b> vs <b>{anim_y}</b> "
                f"month-by-month. Press ▶ to watch category trajectories move. "
                "Groups that shift dramatically indicate rapid change in behaviour over the period."
            )
        else:
            insight_card("Not enough time periods to animate — need at least 2 months of data.", kind="warning")

    elif num and cat and dt:
        pass  # silent skip if conditions not met
    elif num and cat:
        # Animated bar race fallback
        section("▶️ Animated Bar Chart (Race)")
        insight_card(
            "Animated bar race requires a datetime column. "
            "Upload data with a date field to enable time-based animations.",
            kind="warning",
        )

    # ── Interactive hover scatter ───────────────────────────
    if len(num) >= 2:
        section("🖱️ Interactive Hover Scatter")
        ih1, ih2 = st.columns(2)
        ihx = ih1.selectbox("X:", num, key="ih_x")
        ihy = ih2.selectbox("Y:", num, index=min(1, len(num) - 1), key="ih_y")
        hover_extras = st.multiselect("Extra hover columns:", [c for c in df.columns if c not in [ihx, ihy]], key="ih_hover")

        fig = px.scatter(
            sample, x=ihx, y=ihy,
            hover_data=hover_extras if hover_extras else None,
            color_discrete_sequence=[TEAL],
            opacity=0.7,
            size_max=10,
        )
        fig.update_traces(marker=dict(size=6, line=dict(width=0.5, color="white")))
        apply_template(fig)
        fig.update_layout(title=f"Interactive Hover: {ihx} vs {ihy}", dragmode="select")
        st.plotly_chart(fig, use_container_width=True)
        insight_card(
            f"Hover over any point to inspect individual record details. "
            f"Use box-select or lasso to highlight subsets. "
            f"The scatter of <b>{ihx}</b> vs <b>{ihy}</b> shows "
            + ("potential clustering — consider K-means to formalise groups." if len(num) >= 3 else "the raw relationship between the two variables.")
        )


# ─────────────────────────────────────────────────────────────
# HOME / INTELLIGENT FINDS
# ─────────────────────────────────────────────────────────────
def tab_home(df: pd.DataFrame):
    st.markdown(
        f"""
<div style="text-align:center; padding: 20px 0 10px 0;">
  <h1 style="font-family:'Space Grotesk',sans-serif; font-size:2.6rem;
     background:linear-gradient(135deg,{TEAL},{BLUE}); -webkit-background-clip:text;
     -webkit-text-fill-color:transparent; margin:0;">InsightForge</h1>
  <p style="color:{SUBTEXT}; font-size:1.05rem; margin:6px 0 0 0;">
     Automated Data Analytics &amp; Intelligent Insights
  </p>
</div>
""",
        unsafe_allow_html=True,
    )
    st.divider()

    # Top metrics
    num = numeric_cols(df)
    cat = cat_cols(df)
    dt = datetime_cols(df)
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("📦 Rows", f"{df.shape[0]:,}")
    c2.metric("📐 Columns", df.shape[1])
    c3.metric("🔢 Numeric", len(num))
    c4.metric("🏷️ Categorical", len(cat))
    c5.metric("⏱️ Missing %", f"{df.isnull().mean().mean():.1%}")

    st.divider()

    # Executive Summary
    section("📝 Executive Summary")
    summary = generate_executive_summary(df)
    st.markdown(
        f'<div class="insight-card" style="font-size:1rem;">{summary}</div>',
        unsafe_allow_html=True,
    )

    st.divider()

    # Intelligent Finds
    section("🧠 Intelligent Finds")
    finds = generate_intelligent_finds(df)
    cols_per_row = 2
    for i in range(0, len(finds), cols_per_row):
        row_finds = finds[i : i + cols_per_row]
        cols = st.columns(len(row_finds))
        for col, find in zip(cols, row_finds):
            with col:
                st.markdown(
                    f"""
<div style="background:{CARD_BG};border:1px solid {find['color']}44;
     border-left:4px solid {find['color']};border-radius:10px;
     padding:16px;margin:4px 0;min-height:110px;">
  <div style="font-size:1.5rem;margin-bottom:6px;">{find['icon']}</div>
  <div style="font-weight:700;color:{find['color']};font-size:0.9rem;margin-bottom:6px;">
    {find['title']}
  </div>
  <div style="color:{SUBTEXT};font-size:0.83rem;line-height:1.5;">
    {find['text']}
  </div>
</div>
""",
                    unsafe_allow_html=True,
                )

    # Quick distribution overview
    if len(num) >= 1:
        st.divider()
        section("📊 Quick Numeric Overview")
        show_cols = num[:8]
        fig = make_subplots(
            rows=2,
            cols=min(4, len(show_cols)),
            subplot_titles=show_cols,
        )
        for i, col in enumerate(show_cols):
            r, c_ = divmod(i, 4)
            fig.add_trace(
                go.Histogram(x=df[col], marker_color=PALETTE[i % len(PALETTE)], opacity=0.8, nbinsx=20, showlegend=False),
                row=r + 1, col=c_ + 1,
            )
        apply_template(fig)
        fig.update_layout(height=350, title="Distribution of Numeric Columns", showlegend=False)
        st.plotly_chart(fig, use_container_width=True)


# ─────────────────────────────────────────────────────────────
# SIDEBAR
# ─────────────────────────────────────────────────────────────
def sidebar() -> Optional[pd.DataFrame]:
    with st.sidebar:
        st.markdown(
            f"""
<div style="text-align:center;padding:10px 0 20px 0;">
  <div style="font-family:'Space Grotesk',sans-serif;font-size:1.5rem;
       font-weight:700;color:{TEAL};">🔬 InsightForge</div>
  <div style="color:{SUBTEXT};font-size:0.8rem;">v1.0 · Analytics Dashboard</div>
</div>
""",
            unsafe_allow_html=True,
        )
        st.divider()
        st.markdown(f"**Upload Data**", unsafe_allow_html=True)
        source = st.radio("Data source:", ["File Upload", "Website URL"], horizontal=True)
        df = None

        if source == "File Upload":
            uploaded = st.file_uploader(
                "Drop file here",
                type=["csv", "xlsx", "xls", "json", "db"],
                help="Supported: CSV, Excel, JSON, SQLite .db",
            )
            if uploaded:
                with st.spinner("Loading…"):
                    try:
                        ext = uploaded.name.rsplit(".", 1)[-1].lower()
                        raw = uploaded.read()
                        if ext == "csv":
                            df = load_csv(raw, uploaded.name)
                        elif ext in ("xlsx", "xls"):
                            df = load_excel(raw)
                        elif ext == "json":
                            df = load_json(raw)
                        elif ext == "db":
                            df = load_sqlite(raw)
                        else:
                            st.error("Unsupported file type.")
                        if df is not None:
                            df = try_parse_dates(df)
                            st.success(f"✅ Loaded: {df.shape[0]:,} rows × {df.shape[1]} cols")
                    except Exception as e:
                        st.error(f"Error loading file: {e}")

        else:
            url = st.text_input("Enter URL:", placeholder="https://example.com/data-table")
            if url and st.button("Fetch Data"):
                with st.spinner("Fetching…"):
                    try:
                        df = load_url(url)
                        df = try_parse_dates(df)
                        st.success(f"✅ Fetched: {df.shape[0]:,} rows × {df.shape[1]} cols")
                    except Exception as e:
                        st.error(f"Could not extract data: {e}")

        st.divider()
        st.markdown(
            f"""
<div style="color:{SUBTEXT};font-size:0.78rem;line-height:1.7;">
<b style="color:{TEXT};">Supported Analyses</b><br>
✦ Data Inspection & Cleaning<br>
✦ Univariate Statistics<br>
✦ Correlation & Scatter<br>
✦ Time-Series Trends<br>
✦ 3D Scatter & SPLOM<br>
✦ Sunburst & Treemaps<br>
✦ Animated Charts<br>
✦ Auto Insight Generation
</div>
""",
            unsafe_allow_html=True,
        )

    return df


# ─────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────
def main():
    df_new = sidebar()
    if df_new is not None:
        st.session_state["df"] = df_new

    df = st.session_state.get("df", None)

    if df is None:
        # Landing page
        st.markdown(
            f"""
<div style="text-align:center; padding: 60px 20px;">
  <div style="font-size:4rem;">🔬</div>
  <h1 style="font-family:'Space Grotesk',sans-serif;font-size:3rem;
     background:linear-gradient(135deg,{TEAL},{BLUE});
     -webkit-background-clip:text;-webkit-text-fill-color:transparent;margin:10px 0;">
    InsightForge
  </h1>
  <p style="color:{SUBTEXT};font-size:1.2rem;max-width:600px;margin:0 auto 30px auto;">
    Upload a CSV, Excel, JSON, or SQLite file — or paste a URL —
    and get a full automated analytics report in seconds.
  </p>
  <div style="display:flex;justify-content:center;gap:12px;flex-wrap:wrap;">
    <span class="badge badge-teal">📊 30+ Chart Types</span>
    <span class="badge badge-blue">🧠 Auto Insights</span>
    <span class="badge badge-pink">⚡ Interactive Plotly</span>
    <span class="badge badge-orange">🧹 Data Cleaning</span>
  </div>
</div>
""",
            unsafe_allow_html=True,
        )

        # Sample data download
        st.divider()
        st.markdown(f"<div style='text-align:center;color:{SUBTEXT};'>👈 Upload data via the sidebar to begin</div>", unsafe_allow_html=True)

        # Show sample data button
        col_center = st.columns([1, 2, 1])[1]
        with col_center:
            if st.button("🎲 Load Sample Dataset"):
                np.random.seed(42)
                n = 500
                categories = np.random.choice(["Electronics", "Clothing", "Food", "Sports", "Books"], n)
                regions = np.random.choice(["North", "South", "East", "West", "Central"], n)
                dates = pd.date_range("2022-01-01", periods=n, freq="D")
                sample_df = pd.DataFrame(
                    {
                        "date": dates,
                        "category": categories,
                        "region": regions,
                        "revenue": np.random.lognormal(7, 0.8, n).round(2),
                        "units_sold": np.random.poisson(25, n),
                        "discount_pct": np.random.uniform(0, 40, n).round(1),
                        "customer_rating": np.random.normal(3.8, 0.7, n).clip(1, 5).round(1),
                        "profit_margin": np.random.normal(0.25, 0.1, n).clip(0, 0.6).round(3),
                        "return_rate": np.random.beta(2, 10, n).round(3),
                    }
                )
                # Add some missing values
                sample_df.loc[np.random.choice(n, 30, replace=False), "customer_rating"] = np.nan
                sample_df.loc[np.random.choice(n, 15, replace=False), "discount_pct"] = np.nan
                st.session_state["df"] = sample_df
                st.rerun()
        return

    # Main dashboard with tabs
    tabs = st.tabs(["🏠 Home", "🔍 Inspection", "📊 Univariate", "📈 Bivariate & Multivariate"])

    with tabs[0]:
        tab_home(df)

    with tabs[1]:
        updated_df = tab_inspection(df)
        if updated_df is not None:
            st.session_state["df"] = updated_df

    with tabs[2]:
        tab_univariate(df)

    with tabs[3]:
        tab_bivariate(df)


if __name__ == "__main__":
    main()
