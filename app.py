import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import plotly.express as px
from datetime import datetime, timedelta
from plotly.subplots import make_subplots

# =====================================================================
# 1. 시뮬레이션 데이터 생성기 (Mock Data Generator with realistic correlations)
# =====================================================================
@st.cache_data
def generate_mock_data():
    # 2021년부터 2026년까지 주간(금요일 기준) 데이터 생성
    dates = pd.date_range(start="2021-01-01", end="2026-07-10", freq="W-FRI")
    n = len(dates)
    t = np.linspace(0, 10, n)
    
    # [Macro] SOFR: 저금리에서 고금리로 가파르게 상승 후 유지되는 현실적 패스
    sofr = 0.05 + 5.2 * (1 / (1 + np.exp(-(t - 4)))) + np.random.normal(0, 0.05, n)
    
    # [Macro] HY OAS: 매크로 스트레스 구간(중반부)에서 스파이크
    hy_oas = 400 + 250 * np.sin(t * 0.8) + 40 * np.random.normal(0, 1, n)
    
    # [Risk] Implied Default Rate: HY OAS와 강한 양의 상관관계
    implied_default = (hy_oas / 150) + np.random.normal(0, 0.2, n)
    
    # [Risk] ICR: 금리(SOFR) 상승 시 차주의 이자 상환 능력 하락 (역의 상관관계)
    icr = 3.2 - 0.35 * sofr + np.random.normal(0, 0.1, n)
    
    # [Risk] Non-Accrual Rate: ICR 하락 및 금리 고공행진에 후행하여 증가
    non_accrual = 0.8 + 1.2 * (4.0 - icr) + np.random.normal(0, 0.2, n)
    non_accrual = np.clip(non_accrual, 0.5, 12.0)
    
    # [Yield] BDC NAV Prem/Disc: HY OAS 상승 시 강한 할인(음수) 발생
    bdc_nav = -1.0 - (hy_oas - 350) / 40 + np.random.normal(0, 1.5, n)
    
    # [Yield] DL vs BSL Spread: 시장 경색(OAS 상승) 시 비유동성 프리미엄 확대
    dl_bsl_spread = 200 + (hy_oas - 300) * 0.35 + np.random.normal(0, 15, n)
    
    # [Macro] CLO Issuance: 스프레드 안정화 구간에서 발행 증가, 경색 구간에서 감소
    clo_issuance = 3.5 - (hy_oas - 400) / 150 + np.random.normal(0, 0.3, n)
    clo_issuance = np.clip(clo_issuance, 0.1, 8.0)

    df = pd.DataFrame({
        'Date': dates,
        'SOFR (%)': np.round(sofr, 2),
        'HY OAS (bps)': np.round(hy_oas, 0),
        'Implied Default Rate (%)': np.round(implied_default, 2),
        'ICR (x)': np.round(icr, 2),
        'Non-Accrual Rate (%)': np.round(non_accrual, 2),
        'BDC NAV Prem/Disc (%)': np.round(bdc_nav, 2),
        'DL vs BSL Spread (bps)': np.round(dl_bsl_spread, 0),
        'CLO Issuance ($B)': np.round(clo_issuance, 2)
    })
    return df

# =====================================================================
# 2. UI/UX 레이아웃 & 컨트롤 패널 세팅
# =====================================================================
st.set_page_config(page_title="Private Credit Intelligence", layout="wide", initial_sidebar_state="expanded")
st.title("🛡️ Private Credit Intelligence Dashboard")
st.markdown("사모신용 포트폴리오 매니저를 위한 **실시간 선행지표/대리지표(Proxy) 트래킹 시스템**입니다.")

# 전체 데이터 로드
df_all = generate_mock_data()
max_date = df_all['Date'].max().date()

with st.sidebar:
    st.header("⚙️ Control Panel")
    with st.form("control_form"):
        # 1) 기준 일자 (Base Date)
        base_date = st.date_input("기준 일자 (Base Date)", value=max_date, min_value=df_all['Date'].min().date(), max_value=max_date)
        
        # 2) 조회 기간 (Lookback Period)
        lookback_options = {"3개월": 90, "6개월": 180, "1년": 365, "3년": 1095}
        lookback_label = st.selectbox("조회 기간 (Lookback Period)", list(lookback_options.keys()), index=2)
        lookback_days = lookback_options[lookback_label]
        
        # 3) 조회 버튼
        submitted = st.form_submit_button("🔍 조회 (Execute)", use_container_width=True)

# 데이터 필터링
start_date = pd.to_datetime(base_date) - timedelta(days=lookback_days)
end_date = pd.to_datetime(base_date)

# 조회 기간 내 데이터
mask = (df_all['Date'] >= start_date) & (df_all['Date'] <= end_date)
df_filtered = df_all.loc[mask].reset_index(drop=True)

# 기준일 관련 가장 최근 3주치(기준일, -1주, -4주) 데이터 추출 로직
try:
    df_history = df_all[df_all['Date'] <= end_date].reset_index(drop=True)
    current_data = df_history.iloc[-1]
    prev_week_data = df_history.iloc[-2]
    prev_month_data = df_history.iloc[-5] if len(df_history) >= 5 else df_history.iloc[0]
except IndexError:
    st.error("충분한 과거 데이터가 없습니다. 기준 일자를 조정해주세요.")
    st.stop()

st.divider()

# =====================================================================
# 3. 투자 인사이트 요약 패널 (Summary Cards & Alerts)
# =====================================================================
st.subheader("📊 핵심 투자 지표 (선택 일자 기준)")

# 위험 신호 감지 로직 (경보)
alert_messages = []
if current_data['Non-Accrual Rate (%)'] - prev_month_data['Non-Accrual Rate (%)'] > 1.0:
    alert_messages.append("🚨 **위험 경보:** 전월 대비 무수익여신 비율(Non-Accrual Rate)이 1.0%p 이상 급등했습니다. 포트폴리오 건전성 리뷰 요망.")
if current_data['ICR (x)'] < 1.5:
    alert_messages.append("⚠️ **주의 경보:** 이자보상배율(ICR)이 1.5x 미만으로 하락했습니다. 이자 지급 능력 악화 징후.")
if current_data['BDC NAV Prem/Disc (%)'] < -10.0:
    alert_messages.append("📉 **시장 경색:** BDC ETF NAV 할인율이 -10%를 초과했습니다. 프라이빗 자산 마크다운에 대비하세요.")

if alert_messages:
    for msg in alert_messages:
        st.warning(msg)
else:
    st.success("✅ 현재 기준 주요 크레딧 리스크 지표가 안정적인 상태(Threshold 이내)를 유지하고 있습니다.")

# 메트릭 카드 렌더링 함수
def render_metric(col, title, current, prev, is_inverse=False, unit=""):
    diff = current - prev
    # 지표 특성에 따른 색상 반전 (예: 연체율은 오르면 빨간색, ICR은 내리면 빨간색)
    d_color = "inverse" if is_inverse else "normal"
    col.metric(
        label=title,
        value=f"{current:.2f}{unit}",
        delta=f"{diff:+.2f}{unit} (WoW)",
        delta_color=d_color
    )

col1, col2, col3, col4, col5 = st.columns(5)
render_metric(col1, "Implied Default Rate", current_data['Implied Default Rate (%)'], prev_week_data['Implied Default Rate (%)'], is_inverse=True, unit="%")
render_metric(col2, "Non-Accrual Rate", current_data['Non-Accrual Rate (%)'], prev_week_data['Non-Accrual Rate (%)'], is_inverse=True, unit="%")
render_metric(col3, "Interest Coverage (ICR)", current_data['ICR (x)'], prev_week_data['ICR (x)'], is_inverse=False, unit="x")
render_metric(col4, "BDC NAV P/D", current_data['BDC NAV Prem/Disc (%)'], prev_week_data['BDC NAV Prem/Disc (%)'], is_inverse=False, unit="%")
render_metric(col5, "DL vs BSL Spread", current_data['DL vs BSL Spread (bps)'], prev_week_data['DL vs BSL Spread (bps)'], is_inverse=True, unit="bps")

st.divider()

# =====================================================================
# 4. 상관관계 분석 차트 (Interactive Charts)
# =====================================================================
st.subheader("📈 인텔리전스 상관관계 분석 (Public Proxy to Private Signal)")
c1, c2 = st.columns(2)

with c1:
    st.markdown("**1. 시장 심리 Proxy: BDC NAV 할인율 vs 하이일드 스프레드**")
    st.caption("BDC NAV 할인 폭이 커질수록(아래로 향할수록), 향후 사모펀드 자산 재평가 시 손실 인식 확률이 높음을 암시합니다.")
    
    fig1 = make_subplots(specs=[[{"secondary_y": True}]])
    
    fig1.add_trace(
        go.Scatter(x=df_filtered['Date'], y=df_filtered['BDC NAV Prem/Disc (%)'], 
                   name='BDC NAV 할인율 (%)', line=dict(color='#ff4b4b', width=2),
                   hovertemplate='날짜: %{x|%Y-%m-%d}<br>BDC 할인율: %{y:.2f}%<extra></extra>'),
        secondary_y=False,
    )
    fig1.add_trace(
        go.Scatter(x=df_filtered['Date'], y=df_filtered['HY OAS (bps)'], 
                   name='HY OAS (bps)', line=dict(color='#3b82f6', width=2),
                   hovertemplate='날짜: %{x|%Y-%m-%d}<br>HY OAS: %{y:.0f} bps<extra></extra>'),
        secondary_y=True,
    )
    
    fig1.update_layout(
        height=400, margin=dict(l=0, r=0, t=30, b=0),
        hovermode="x unified", legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
    )
    fig1.update_yaxes(title_text="BDC NAV P/D (%)", secondary_y=False)
    fig1.update_yaxes(title_text="HY OAS (bps)", secondary_y=True)
    
    st.plotly_chart(fig1, use_container_width=True)

with c2:
    st.markdown("**2. 차주 건전성 Risk: 매크로 금리(SOFR) 상승과 이자보상배율(ICR)의 궤적**")
    st.caption("우하향하는 추세는 기준금리 인상기 동안 차주의 이자 상환 능력이 훼손되고 있음을 의미합니다.")
    
    fig2 = px.scatter(
        df_filtered, x="SOFR (%)", y="ICR (x)", 
        color="Date", color_continuous_scale="Viridis",
        trendline="ols",
        hover_data={"Date": "|%Y-%m-%d"}
    )
    
    fig2.update_traces(
        marker=dict(size=8, opacity=0.7, line=dict(width=1, color='DarkSlateGrey')),
        hovertemplate='<b>%{customdata[0]}</b><br>SOFR: %{x:.2f}%<br>ICR: %{y:.2f}x<extra></extra>'
    )
    
    # 1.5x 위험선 추가
    fig2.add_hline(y=1.5, line_dash="dash", line_color="red", annotation_text="Risk Threshold (1.5x)")
    
    fig2.update_layout(
        height=400, margin=dict(l=0, r=0, t=30, b=0),
        coloraxis_colorbar=dict(title="진행 시점")
    )
    
    st.plotly_chart(fig2, use_container_width=True)

st.markdown("---")
st.markdown("*(c) 2026 Private Credit Quantitative Research Team. Generated for Internal PM Use.*")
