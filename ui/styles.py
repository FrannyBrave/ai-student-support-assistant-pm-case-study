"""Consistent B2B EdTech SaaS visual design system for EduAssist AI."""

from __future__ import annotations

import html
import streamlit as st

PALETTE = {
    "primary": "#1D4ED8",
    "primary_dark": "#1E3A8A",
    "primary_soft": "#EFF6FF",
    "bg": "#F8FAFC",
    "surface": "#FFFFFF",
    "border": "#E2E8F0",
    "text": "#0F172A",
    "muted": "#475569",
    "success": "#047857",
    "success_bg": "#ECFDF5",
    "warning": "#B45309",
    "warning_bg": "#FFFBEB",
    "danger": "#B91C1C",
    "danger_bg": "#FEF2F2",
    "info": "#0369A1",
    "info_bg": "#F0F9FF",
    "purple": "#6D28D9",
    "purple_bg": "#F5F3FF",
}

CUSTOM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

html, body, [class*="css"] {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    color: #0F172A;
}

.stApp {
    background-color: #F8FAFC;
}

/* Main container spacing */
.block-container {
    padding-top: 1.4rem;
    padding-bottom: 3rem;
    max-width: 1320px;
}

/* Sidebar polish */
section[data-testid="stSidebar"] {
    background-color: #0F172A;
    color: #F8FAFC;
    border-right: 1px solid #1E293B;
}
section[data-testid="stSidebar"] * {
    color: #E2E8F0;
}
section[data-testid="stSidebar"] code {
    background-color: #1E293B !important;
    color: #93C5FD !important;
    border: 1px solid #334155;
    padding: 0.12rem 0.38rem;
    border-radius: 5px;
    font-size: 0.78rem;
}
section[data-testid="stSidebar"] .stRadio > div {
    gap: 0.3rem;
}
section[data-testid="stSidebar"] .stRadio label {
    background: transparent;
    border-radius: 8px;
    padding: 0.45rem 0.65rem;
    transition: background 0.15s ease;
}
section[data-testid="stSidebar"] .stRadio label:hover {
    background: rgba(255, 255, 255, 0.08);
}
section[data-testid="stSidebar"] .stButton button {
    background-color: #1E293B;
    color: #F8FAFC;
    border: 1px solid #334155;
    border-radius: 8px;
}
section[data-testid="stSidebar"] .stButton button:hover {
    background-color: #334155;
    border-color: #475569;
}

/* Card surfaces */
.edu-card {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
    padding: 1.15rem 1.25rem;
    margin-bottom: 0.9rem;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}

.edu-hero {
    background: linear-gradient(135deg, #0F172A 0%, #1E3A8A 62%, #1D4ED8 100%);
    color: #FFFFFF;
    border-radius: 14px;
    padding: 1.65rem 1.9rem;
    margin-bottom: 1.15rem;
    box-shadow: 0 6px 20px rgba(30, 58, 138, 0.14);
}
.edu-hero h1 {
    color: #FFFFFF !important;
    font-size: 1.7rem !important;
    font-weight: 700 !important;
    margin: 0 0 0.35rem 0 !important;
    letter-spacing: -0.02em;
}
.edu-hero p {
    color: #DBEAFE !important;
    font-size: 0.97rem;
    margin: 0;
    line-height: 1.5;
}

.edu-page-header {
    margin-bottom: 1.05rem;
    padding-bottom: 0.7rem;
    border-bottom: 1px solid #E2E8F0;
}
.edu-page-header h2 {
    margin: 0 0 0.25rem 0;
    font-size: 1.45rem;
    font-weight: 700;
    color: #0F172A;
    letter-spacing: -0.02em;
}
.edu-page-header p {
    margin: 0;
    color: #475569;
    font-size: 0.93rem;
}

/* KPI metric card */
.edu-kpi {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 11px;
    padding: 0.95rem 1.1rem;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03);
    min-height: 148px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
}
.edu-kpi-label {
    font-size: 0.76rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: #64748B;
    margin-bottom: 0.3rem;
}
.edu-kpi-value {
    font-size: 1.6rem;
    font-weight: 700;
    color: #0F172A;
    line-height: 1.15;
}
.edu-kpi-sub {
    font-size: 0.78rem;
    color: #475569;
    margin-top: 0.3rem;
}

/* Status pills */
.edu-pill {
    display: inline-block;
    padding: 0.18rem 0.58rem;
    border-radius: 999px;
    font-size: 0.74rem;
    font-weight: 600;
    letter-spacing: 0.01em;
    line-height: 1.35;
    margin-right: 0.3rem;
    margin-bottom: 0.2rem;
    border: 1px solid transparent;
}
.pill-primary { background: #EFF6FF; color: #1D4ED8; border-color: #BFDBFE; }
.pill-success { background: #ECFDF5; color: #047857; border-color: #A7F3D0; }
.pill-warning { background: #FFFBEB; color: #B45309; border-color: #FDE68A; }
.pill-danger  { background: #FEF2F2; color: #B91C1C; border-color: #FECACA; }
.pill-info    { background: #F0F9FF; color: #0369A1; border-color: #BAE6FD; }
.pill-purple  { background: #F5F3FF; color: #6D28D9; border-color: #DDD6FE; }
.pill-neutral { background: #F1F5F9; color: #334155; border-color: #CBD5E1; }

/* Simulated ticket box */
.edu-ticket {
    background: #FFFBEB;
    border: 1px solid #F59E0B;
    border-left: 4px solid #D97706;
    border-radius: 10px;
    padding: 0.9rem 1.05rem;
    margin: 0.65rem 0;
}

/* Mode notice bar */
.edu-banner {
    background: #EFF6FF;
    border: 1px solid #BFDBFE;
    border-radius: 10px;
    padding: 0.65rem 1rem;
    font-size: 0.86rem;
    color: #1E3A8A;
    margin-bottom: 1rem;
}
.edu-banner-warn {
    background: #FFFBEB;
    border: 1px solid #FDE68A;
    color: #92400E;
}

/* Tabs refinement */
.stTabs [data-baseweb="tab-list"] {
    gap: 0.4rem;
    border-bottom: 1px solid #E2E8F0;
}
.stTabs [data-baseweb="tab"] {
    border-radius: 8px 8px 0 0;
    padding: 0.5rem 1rem;
    font-weight: 600;
    font-size: 0.9rem;
}

/* Primary button refinement */
div.stButton > button[kind="primary"] {
    background-color: #1D4ED8;
    border-color: #1D4ED8;
    border-radius: 8px;
    font-weight: 600;
}
div.stButton > button[kind="primary"]:hover {
    background-color: #1E40AF;
    border-color: #1E40AF;
}
div.stButton > button[kind="secondary"] {
    border-radius: 8px;
    font-weight: 500;
}
</style>
"""


def inject_design_system() -> None:
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


def pill(text: str, tone: str = "neutral") -> str:
    safe = html.escape(str(text))
    return f'<span class="edu-pill pill-{tone}">{safe}</span>'


def render_page_header(title: str, subtitle: str, badges_html: str = "") -> None:
    st.markdown(
        f"""
        <div class="edu-page-header">
            <h2>{html.escape(title)}</h2>
            <p>{html.escape(subtitle)}</p>
            {f'<div style="margin-top:0.5rem;">{badges_html}</div>' if badges_html else ''}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(label: str, value: str, subtitle: str = "", accent: str | None = None) -> None:
    val_style = f' style="color:{accent};"' if accent else ""
    st.markdown(
        f"""
        <div class="edu-kpi">
            <div class="edu-kpi-label">{html.escape(label)}</div>
            <div class="edu-kpi-value"{val_style}>{html.escape(value)}</div>
            <div class="edu-kpi-sub">{html.escape(subtitle)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
