"""
LinkedIn Jobs Dashboard
Run:  streamlit run app/dashboard.py
"""

import io
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pandas as pd
import plotly.express as px

# If launched with plain Python, relaunch automatically using Streamlit.
# We do this before importing streamlit to avoid ScriptRunContext warnings.
if __name__ == "__main__" and "streamlit" not in sys.modules:
    print("Detected direct Python execution. Relaunching with Streamlit...")
    cmd = [sys.executable, "-m", "streamlit", "run", str(Path(__file__).resolve())]
    subprocess.Popen(cmd); raise SystemExit(0)

import streamlit as st

# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="LinkedIn Jobs Dashboard",
    page_icon="💼",
    layout="wide",
    initial_sidebar_state="expanded",
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FILE = PROJECT_ROOT / "data" / "output" / "linkedin_saved_jobs.xlsx"

TECH_TERMS = {
    # Programming languages
    "python", "sql", "java", "javascript", "typescript", "c++", "c#",
    ".net", "go", "rust", "scala", "r", "matlab", "php", "swift", "kotlin",
    # Frameworks / libraries
    "react", "node", "django", "flask", "fastapi", "spring", "angular", "vue",
    "tensorflow", "pytorch", "pandas", "numpy",
    # Cloud / infra
    "aws", "azure", "gcp", "docker", "kubernetes", "terraform", "linux",
    "devops", "git", "github", "gitlab",
    # Data / BI
    "spark", "hadoop", "kafka", "airflow", "dbt", "etl",
    "postgresql", "mysql", "mongodb", "redis", "elasticsearch",
    "tableau", "power bi", "looker", "excel",
    # AI / ML
    "machine learning", "deep learning", "nlp", "data science",
    "data engineering", "data analysis", "business intelligence",
    "llm", "generative ai", "computer vision",
    # Platforms
    "salesforce", "sap", "oracle", "sharepoint", "jira", "confluence",
    # Methodologies / patterns
    "agile", "scrum", "rest", "api", "microservices", "cloud", "ci/cd",
    # Soft skills
    "communication", "leadership", "collaboration", "stakeholder",
    "presentation", "project management", "problem solving", "analytical",
    "interpersonal",
}


# ── Helper functions ──────────────────────────────────────────────────────────

def extract_number(text):
    """Extract the first integer from a text string."""
    m = re.search(r"\d[\d,]*", str(text))
    return int(m.group().replace(",", "")) if m else None


def posted_days_ago(text):
    """Convert relative date text to approximate number of days."""
    text = str(text).lower()
    if any(w in text for w in ("just now", "today", "hour", "hours")):
        return 0
    if "yesterday" in text:
        return 1
    m = re.search(r"(\d+)\s*(day|week|month)", text)
    if not m:
        return None
    n = int(m.group(1))
    return {"day": n, "week": n * 7, "month": n * 30}[m.group(2)]


def parse_where_column(series):
    """
    Parse multi-line 'COUNT | LABEL' cells and aggregate across all rows.
    Returns a DataFrame with columns ['count', 'label'], sorted descending.
    """
    rows = []
    for cell in series:
        if pd.isna(cell) or str(cell).strip() in ("N/A", ""):
            continue
        for line in str(cell).splitlines():
            m = re.match(r"^(\d[\d,]*)\s*\|\s*(.+)$", line.strip())
            if m:
                rows.append({
                    "count": int(m.group(1).replace(",", "")),
                    "label": m.group(2).strip(),
                })
    if not rows:
        return pd.DataFrame(columns=["count", "label"])
    agg = pd.DataFrame(rows).groupby("label", as_index=False)["count"].sum()
    return agg.sort_values("count", ascending=False).reset_index(drop=True)


def top_skills(descriptions, top_n=30):
    """
    Count tech/skill keyword frequencies across a Series of job descriptions.
    Returns a DataFrame with columns ['skill', 'count'].
    """
    counter = Counter()
    for desc in descriptions:
        if pd.isna(desc) or str(desc).strip() in ("N/A", ""):
            continue
        text = str(desc).lower()
        # Multi-word terms first to avoid double-counting sub-words
        for term in TECH_TERMS:
            if " " in term:
                matches = re.findall(r"\b" + re.escape(term) + r"\b", text)
                if matches:
                    counter[term] += len(matches)
        # Single-word terms
        for word in re.findall(r"\b[a-z][a-z0-9+#./\-]{1,}\b", text):
            if word in TECH_TERMS and " " not in word:
                counter[word] += 1
    top = counter.most_common(top_n)
    return pd.DataFrame(top, columns=["skill", "count"]) if top else pd.DataFrame(columns=["skill", "count"])


def company_size_sort_key(size):
    """Return numeric sort key for company size strings like '501-1,000 employees'."""
    n = extract_number(size)
    return n if n is not None else 0


def clean_na(series):
    """Replace 'N/A' literal strings with pd.NA."""
    return series.replace("N/A", pd.NA)


def clean_seniority(value):
    """Strip '(inferred)' suffix for display and filtering."""
    return re.sub(r"\s*\(inferred\)\s*$", "", str(value), flags=re.IGNORECASE).strip()


def hbar(df, x, y, color_scale="Blues"):
    """Reusable horizontal bar chart with consistent styling."""
    fig = px.bar(
        df, x=x, y=y, orientation="h",
        color=x, color_continuous_scale=color_scale,
        labels={x: "Jobs", y: ""},
    )
    fig.update_layout(
        yaxis={"categoryorder": "total ascending"},
        showlegend=False,
        coloraxis_showscale=False,
        margin=dict(l=0, r=10, t=10, b=0),
    )
    return fig


def donut(data_series, color_sequence=None):
    """Reusable donut / pie chart."""
    df_d = clean_na(data_series).dropna().value_counts().reset_index()
    df_d.columns = ["label", "count"]
    colors = color_sequence or px.colors.qualitative.Set2
    fig = px.pie(df_d, names="label", values="count", hole=0.45,
                 color_discrete_sequence=colors)
    fig.update_layout(
        margin=dict(l=0, r=0, t=10, b=0),
        legend=dict(orientation="h", yanchor="bottom", y=-0.35),
    )
    return fig


def table_cols(df, cols):
    """Return only columns that exist in df."""
    return [c for c in cols if c in df.columns]


# ── Data loading ──────────────────────────────────────────────────────────────

@st.cache_data
def load_from_path(path, _mtime):
    return pd.read_excel(path).fillna("N/A")


# ── Sidebar ───────────────────────────────────────────────────────────────────

st.sidebar.title("💼 LinkedIn Jobs")
st.sidebar.caption("Personal-use dashboard")

uploaded = st.sidebar.file_uploader("Upload Excel file", type=["xlsx"])
if uploaded is not None:
    df_raw = pd.read_excel(io.BytesIO(uploaded.getvalue())).fillna("N/A")
else:
    default_path = Path(DEFAULT_FILE)
    if not default_path.exists():
        st.warning(
            f"No `{default_path}` found. "
            "Run the scraper first, or upload your Excel file using the sidebar."
        )
        st.stop()
    df_raw = load_from_path(str(default_path), os.path.getmtime(str(default_path)))

st.sidebar.markdown(f"**{len(df_raw)} total jobs**")
st.sidebar.markdown("---")
st.sidebar.subheader("Filters")


def filter_options(col, transform=None):
    """Build unique, sorted filter options for a column, excluding N/A."""
    if col not in df_raw.columns:
        return []
    vals = df_raw[col].dropna().unique()
    opts = sorted({(transform(v) if transform else v) for v in vals
                   if str(v) not in ("N/A", "")})
    return opts


sel_industry  = st.sidebar.multiselect("Industry",  filter_options("Industry"))
sel_location  = st.sidebar.multiselect("Location",  filter_options("Location"))
sel_work      = st.sidebar.multiselect("Work Type", filter_options("Work_Type"))
sel_seniority = st.sidebar.multiselect("Seniority", filter_options("Seniority_Level", clean_seniority))

# Apply filters
df = df_raw.copy()
if sel_industry:
    df = df[df["Industry"].isin(sel_industry)]
if sel_location:
    df = df[df["Location"].isin(sel_location)]
if sel_work:
    df = df[df["Work_Type"].isin(sel_work)]
if sel_seniority:
    df = df[df["Seniority_Level"].apply(clean_seniority).isin(sel_seniority)]

st.sidebar.markdown(f"*Showing **{len(df)}** jobs after filters*")

# ── Pre-compute derived columns ───────────────────────────────────────────────

df = df.copy()
df["_days_ago"] = (
    df["Posted_Date"].apply(posted_days_ago) if "Posted_Date" in df.columns else pd.NA
)
df["_applicants_n"] = (
    df["Applicants"].apply(extract_number) if "Applicants" in df.columns else pd.NA
)
df["_has_connections"] = (
    df["Connections_Here"].apply(lambda x: str(x).strip() not in ("N/A", ""))
    if "Connections_Here" in df.columns else False
)

# ── Page header ───────────────────────────────────────────────────────────────

st.title("💼 LinkedIn Saved Jobs — Dashboard")

if len(df) == 0:
    st.warning("No jobs match the current filters. Adjust the sidebar filters.")
    st.stop()

# ── Section 1: KPI row ────────────────────────────────────────────────────────

fresh_count  = int((df["_days_ago"] <= 7).sum())
conn_count   = int(df["_has_connections"].sum())
ind_count    = int(clean_na(df["Industry"]).dropna().nunique())
comp_count   = int(clean_na(df["Company"]).dropna().nunique())

k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Total Jobs",        len(df))
k2.metric("Unique Companies",  comp_count)
k3.metric("Unique Industries", ind_count)
k4.metric("With Connections",  conn_count,
          help="Jobs at companies where LinkedIn shows your connections")
k5.metric("Fresh (≤ 7 days)",  fresh_count,
          help="Posted within the last week")

st.markdown("---")

# ── Section 2: Location + Industry ───────────────────────────────────────────

col1, col2 = st.columns(2)

with col1:
    st.subheader("📍 Jobs by Location")
    loc_df = (clean_na(df["Location"]).dropna()
              .value_counts().head(15).reset_index())
    loc_df.columns = ["Location", "Count"]
    if not loc_df.empty:
        st.plotly_chart(hbar(loc_df, "Count", "Location", "Blues"),
                        width="stretch")
    else:
        st.info("No location data.")

with col2:
    st.subheader("🏭 Jobs by Industry")
    ind_df = (clean_na(df["Industry"]).dropna()
              .value_counts().head(15).reset_index())
    ind_df.columns = ["Industry", "Count"]
    if not ind_df.empty:
        st.plotly_chart(hbar(ind_df, "Count", "Industry", "Greens"),
                        width="stretch")
    else:
        st.info("No industry data.")

# ── Section 3: Work Type + Seniority + Employment Type ───────────────────────

c3, c4, c5 = st.columns(3)

with c3:
    st.subheader("🏠 Work Type")
    if clean_na(df["Work_Type"]).dropna().shape[0] > 0:
        st.plotly_chart(donut(df["Work_Type"]), width="stretch")
    else:
        st.info("No data.")

with c4:
    st.subheader("🎯 Seniority Level")
    sen_df = df.copy()
    sen_df["_sen"] = sen_df["Seniority_Level"].apply(clean_seniority)
    sen_vc = sen_df[sen_df["_sen"] != "N/A"]["_sen"].value_counts().reset_index()
    sen_vc.columns = ["Seniority", "Count"]
    if not sen_vc.empty:
        fig = px.bar(sen_vc, x="Seniority", y="Count",
                     color="Count", color_continuous_scale="Purples")
        fig.update_layout(xaxis_tickangle=-30, showlegend=False,
                          coloraxis_showscale=False,
                          margin=dict(l=0, r=0, t=10, b=60))
        st.plotly_chart(fig, width="stretch")
    else:
        st.info("No data.")

with c5:
    st.subheader("📋 Employment Type")
    if clean_na(df["Employment_Type"]).dropna().shape[0] > 0:
        st.plotly_chart(donut(df["Employment_Type"],
                              px.colors.qualitative.Pastel),
                        width="stretch")
    else:
        st.info("No data.")

# ── Section 4: Network Advantage ─────────────────────────────────────────────

st.markdown("---")
st.subheader("🤝 Network Advantage — Jobs Where You Have Connections")

conn_df = df[df["_has_connections"]].copy()
if not conn_df.empty:
    show = table_cols(conn_df, [
        "Title", "Company", "Location", "Industry",
        "Seniority_Level", "Connections_Here", "Posted_Date", "Link",
    ])
    st.dataframe(
        conn_df[show].reset_index(drop=True),
        width="stretch",
        hide_index=True,
        column_config={"Link": st.column_config.LinkColumn("Link", display_text="Open ↗")},
    )
else:
    st.info(
        "No connection data found. LinkedIn may not have shown connection info "
        "on the people page for these companies."
    )

# ── Section 5: Where employees are ───────────────────────────────────────────

st.markdown("---")
c6, c7 = st.columns(2)

with c6:
    st.subheader("🌍 Where Employees Live")
    st.caption("Aggregated across all companies in current filter")
    live_df = parse_where_column(df["Where_Live"]) if "Where_Live" in df.columns else pd.DataFrame()
    if not live_df.empty:
        top15 = live_df.head(15)
        fig = px.bar(top15, x="count", y="label", orientation="h",
                     labels={"count": "Employees", "label": ""},
                     color="count", color_continuous_scale="Oranges")
        fig.update_layout(yaxis={"categoryorder": "total ascending"},
                          showlegend=False, coloraxis_showscale=False,
                          margin=dict(l=0, r=10, t=10, b=0))
        st.plotly_chart(fig, width="stretch")
    else:
        st.info("No 'Where they live' data available.")

with c7:
    st.subheader("🎓 Where Employees Studied")
    st.caption("Aggregated across all companies in current filter")
    studied_df = parse_where_column(df["Where_Studied"]) if "Where_Studied" in df.columns else pd.DataFrame()
    if not studied_df.empty:
        top15s = studied_df.head(15)
        fig = px.bar(top15s, x="count", y="label", orientation="h",
                     labels={"count": "Employees", "label": ""},
                     color="count", color_continuous_scale="Reds")
        fig.update_layout(yaxis={"categoryorder": "total ascending"},
                          showlegend=False, coloraxis_showscale=False,
                          margin=dict(l=0, r=10, t=10, b=0))
        st.plotly_chart(fig, width="stretch")
    else:
        st.info("No 'Where they studied' data available.")

# ── Section 6: Competition Intelligence ──────────────────────────────────────

st.markdown("---")
st.subheader("⚡ Competition Intelligence")

c8, c9 = st.columns(2)

with c8:
    st.markdown("**🕐 Freshest Jobs** (posted most recently)")
    fresh_sorted = df[df["_days_ago"].notna()].sort_values("_days_ago")
    cols = table_cols(fresh_sorted, ["Title", "Company", "Location", "Posted_Date", "Applicants", "Link"])
    st.dataframe(
        fresh_sorted[cols].head(20).reset_index(drop=True),
        width="stretch", hide_index=True,
        column_config={"Link": st.column_config.LinkColumn("Link", display_text="Open ↗")},
    )

with c9:
    st.markdown("**🎯 Least Competitive** (fewest applicants)")
    low_sorted = df[df["_applicants_n"].notna()].sort_values("_applicants_n")
    cols = table_cols(low_sorted, ["Title", "Company", "Location", "Applicants", "Posted_Date", "Link"])
    st.dataframe(
        low_sorted[cols].head(20).reset_index(drop=True),
        width="stretch", hide_index=True,
        column_config={"Link": st.column_config.LinkColumn("Link", display_text="Open ↗")},
    )

# ── Section 7: Top Skills ─────────────────────────────────────────────────────

st.markdown("---")
st.subheader("🛠️ Top Skills & Keywords in Job Descriptions")

if "Job_Description" in df.columns:
    with st.spinner("Analysing job descriptions..."):
        skills_df = top_skills(df["Job_Description"])
    if not skills_df.empty:
        fig = px.bar(
            skills_df, x="count", y="skill", orientation="h",
            labels={"count": "Mentions", "skill": ""},
            color="count", color_continuous_scale="Teal",
        )
        fig.update_layout(
            yaxis={"categoryorder": "total ascending"},
            showlegend=False, coloraxis_showscale=False,
            height=680,
            margin=dict(l=0, r=10, t=10, b=0),
        )
        st.plotly_chart(fig, width="stretch")
    else:
        st.info("No recognisable skill keywords found in the job descriptions.")

# ── Section 8: Company Size + Applicants Distribution ────────────────────────

st.markdown("---")
c10, c11 = st.columns(2)

with c10:
    st.subheader("🏢 Company Size")
    cs_df = (clean_na(df["Company_Size"]).dropna()
             .value_counts().reset_index())
    cs_df.columns = ["Company_Size", "Count"]
    cs_df["_sort"] = cs_df["Company_Size"].apply(company_size_sort_key)
    cs_df = cs_df.sort_values("_sort").drop(columns=["_sort"])
    if not cs_df.empty:
        fig = px.bar(cs_df, x="Company_Size", y="Count",
                     color="Count", color_continuous_scale="Blues")
        fig.update_layout(xaxis_tickangle=-30, showlegend=False,
                          coloraxis_showscale=False,
                          margin=dict(l=0, r=0, t=10, b=80))
        st.plotly_chart(fig, width="stretch")
    else:
        st.info("No company size data available.")

with c11:
    st.subheader("📊 Applicant Count Distribution")
    app_df = df[df["_applicants_n"].notna() & (df["_applicants_n"] > 0)]
    if not app_df.empty:
        fig = px.histogram(
            app_df, x="_applicants_n", nbins=20,
            labels={"_applicants_n": "Applicant Count", "count": "Jobs"},
            color_discrete_sequence=["#636EFA"],
        )
        fig.update_layout(margin=dict(l=0, r=0, t=10, b=0))
        st.plotly_chart(fig, width="stretch")
    else:
        st.info("No applicant count data available.")

# ── Section 9: Full Searchable Table ─────────────────────────────────────────

st.markdown("---")
st.subheader("📋 All Jobs")

search = st.text_input("🔍 Search across all fields (title, company, skills...)", "")
display_df = df.copy()
if search:
    mask = display_df.apply(
        lambda row: row.astype(str).str.contains(search, case=False, na=False, regex=False).any(),
        axis=1,
    )
    display_df = display_df[mask]

show = table_cols(display_df, [
    "Title", "Company", "Location", "Work_Type", "Employment_Type",
    "Seniority_Level", "Industry", "Company_Size",
    "Applicants", "Posted_Date", "Connections_Here", "Link",
])
st.dataframe(
    display_df[show].reset_index(drop=True),
    width="stretch",
    hide_index=True,
    column_config={"Link": st.column_config.LinkColumn("Link", display_text="Open ↗")},
)
st.caption(f"Showing {len(display_df)} of {len(df)} jobs")


