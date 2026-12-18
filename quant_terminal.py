
import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

# ==========================================
# 1. WEBSITE CONFIGURATION
# ==========================================

from auth import require_access
require_access("research")

# V20.2: fail-closed shared-password gate, before any workspace or data retrieval.
import hmac
import time


def require_terminal_access():
    require_access("research")


require_terminal_access()

# V10 presentation layer (no changes to financial models).
import plotly.io as pio
from copy import deepcopy

terminal_template = deepcopy(pio.templates["plotly_dark"])
terminal_template.layout.update(
    paper_bgcolor="#141A23", plot_bgcolor="#141A23",
    font=dict(family="Arial, sans-serif", color="#E6EBF2", size=12),
    colorway=["#61A8FF", "#48d8ae", "#36C99A", "#C49BFF", "#F47D80"],
    xaxis=dict(gridcolor="#27313D", zerolinecolor="#394553"),
    yaxis=dict(gridcolor="#27313D", zerolinecolor="#394553"),
    hoverlabel=dict(bgcolor="#1B2129", font_color="#E6EBF2"),
    margin=dict(l=55,r=25,t=65,b=65), legend=dict(orientation="h", y=-0.22), hovermode="closest",
)
pio.templates["quant_terminal"] = terminal_template
pio.templates.default = "quant_terminal"

st.markdown("""
<style>
.block-container {padding-top: 2.6rem; padding-bottom: 2rem; max-width: 1500px;}
[data-testid="stSidebar"] {border-right: 1px solid #303945;}
[data-testid="stMetric"] {border: 1px solid #303945; border-radius: 12px; padding: 16px 18px; background: #181E25;}
[data-testid="stMetricValue"] {font-variant-numeric: tabular-nums; font-family: ui-monospace, monospace;}
[data-testid="stMetricLabel"] {letter-spacing: .035em;}
[data-testid="stDataFrame"] {border: 1px solid #303945; border-radius: 4px;}
[data-testid="stSidebar"] h1 {color: #48d8ae; font-size: 1.35rem; letter-spacing: .08em;}
h1, h2, h3 {letter-spacing: -.025em;}
.qt-kicker {color: #48d8ae; font: 600 12px ui-monospace, monospace; letter-spacing: .14em; margin-bottom: .4rem;}
.qt-rule {height: 2px; background: linear-gradient(90deg,#48d8ae,#303945 45%); margin: .5rem 0 1.2rem;}
[data-testid="stForm"] {background: #171C24; border-radius: 14px; padding: 1.1rem; border: 1px solid #303945;}
[data-testid="stSidebar"] [role="radiogroup"] {gap: .35rem;}
[data-testid="stSidebar"] [role="radiogroup"] label {padding: .35rem .5rem; border-radius: 7px;}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {background: #333044;}
[data-testid="stAppViewContainer"] {background: #10151D;}
[data-testid="stSidebar"] {background: #151C27;}
[data-testid="stMetric"] {background: linear-gradient(145deg,#202B39,#171F2B); min-height: 105px;}
[data-testid="stPlotlyChart"] {border: 1px solid #2A3545; border-radius: 12px; overflow: hidden;}
[data-testid="stForm"] {background: #171F2B;}
[data-testid="stButton"] button, [data-testid="stFormSubmitButton"] button {border-radius: 8px;}
.qt-path {color:#9BAFC5; font-size:.8rem; letter-spacing:.07em; margin:1rem 0;}
</style>
""", unsafe_allow_html=True)


# V17 chart helpers: presentation only; preserve input observations and units.
def qt_line(data, title, x_title=None, y_title=None, percent=False, paths=False):
    frame = data.to_frame() if isinstance(data, pd.Series) else data
    fig = go.Figure()
    for i, col in enumerate(frame.columns):
        fig.add_scatter(x=frame.index, y=frame[col], name=str(col), mode='lines',
                        line=dict(width=1 if paths else 2), opacity=.48 if paths else 1,
                        showlegend=not paths and len(frame.columns)>1)
    fig.update_layout(title=title, height=360, xaxis_title=x_title or frame.index.name,
                      yaxis_title=y_title, hovermode='closest' if paths else 'x unified')
    if percent: fig.update_yaxes(tickformat='.1%')
    st.plotly_chart(fig, use_container_width=True, theme=None)

def qt_bar(data, title, horizontal=False, y_title=None):
    frame = data.to_frame() if isinstance(data, pd.Series) else data
    fig=go.Figure()
    for col in frame.columns:
        values=frame[col]
        color=['#36C99A' if v>=0 else '#F47D80' for v in values] if horizontal else None
        fig.add_bar(x=values if horizontal else frame.index, y=frame.index if horizontal else values,
                    orientation='h' if horizontal else 'v', name=str(col), marker_color=color)
    fig.update_layout(title=title,barmode='group',height=max(320,35*len(frame)+100) if horizontal else 350,
                      showlegend=len(frame.columns)>1,yaxis_title=y_title)
    st.plotly_chart(fig,use_container_width=True,theme=None)

st.sidebar.title("AXIOM RESEARCH")
st.sidebar.caption("Market Intelligence | V47.0")
st.sidebar.markdown("**MARKET WORKSPACE**")

ticker = st.sidebar.text_input(
    "Search Stock Ticker", "NVDA"
).strip().upper()

period = st.sidebar.selectbox(
    "Time Period",
    ["1mo", "3mo", "6mo", "1y", "5y"],
    index=2
)

chart_type = st.sidebar.selectbox(
    "Chart Type",
    ["Candlestick", "Line"]
)

show_ma = st.sidebar.checkbox(
    "Show Moving Averages", value=True
)

st.markdown('<div class="qt-kicker">RESEARCH WORKSTATION / V47.0</div>', unsafe_allow_html=True)
st.title("AXIOM | Market & Equity Research")
st.markdown('<div class="qt-rule"></div>', unsafe_allow_html=True)
st.caption("Equity research · Quantitative analytics · Global economics")

with st.sidebar.expander("Research module guide"):
    st.markdown("**Markets** — Overview, Intelligence, News, Historical Data\n\n**Equity research** — Fundamentals, DCF, Comparables\n\n**Quant lab** — Quantitative Research, Portfolio, Risk, Options, Backtesting\n\n**Personal** — Dashboard\n\n**Economics** — Macroeconomic Research")
    st.caption("Select a workspace and research tool in the sidebar.")
st.sidebar.caption("Research use only · Quotes may be delayed")

groups16 = {'Home': ['Research dashboard'], 'Markets': ['Overview', 'Market Intelligence', 'Financial News', 'Quantitative Research', 'Historical Data'], 'Equity research': ['Fundamental Analysis', 'DCF Valuation', 'Comparable Companies', 'Automated Research Reports'], 'Portfolio & trading': ['Portfolio Optimization', 'Monte Carlo & Risk', 'Options & Derivatives', 'Algorithmic Trading & Backtesting'], 'Personal': ['Personal Dashboard'], 'Economics & data science': ['Macroeconomic Research', 'Econometrics & Forecasting', 'Machine Learning & Factor Investing'], 'Advanced derivatives': ['Advanced Derivatives & Volatility']}
section16, page16 = st.session_state.get('v37_route', ('Home','Research dashboard'))
if section16 not in groups16 or page16 not in groups16[section16]:
    section16, page16 = 'Home','Research dashboard'
st.sidebar.caption("Select a workspace and research tool above.")
st.markdown(f'<div class="qt-path">{section16.upper()} / {page16.upper()}</div>', unsafe_allow_html=True)


if page16 not in ['Research dashboard', 'Portfolio Optimization', 'Monte Carlo & Risk', 'Algorithmic Trading & Backtesting', 'Personal Dashboard', 'Macroeconomic Research', 'Econometrics & Forecasting', 'Machine Learning & Factor Investing', 'Automated Research Reports'] and not ticker:
    st.warning("Enter a stock ticker.")
    st.stop()

# ==========================================
# 2. MARKET DATA ENGINE
# ==========================================

# SEC annual facts fallback. Configure SEC_USER_AGENT in Streamlit secrets.
import os
import json as _sec_json
from urllib.request import Request as _SecRequest, urlopen as _sec_open

def sec_agent():
    try:
        return str(st.secrets.get('SEC_USER_AGENT', os.getenv('SEC_USER_AGENT',''))).strip()
    except Exception:
        return os.getenv('SEC_USER_AGENT','').strip()

# V20: report export, no external rendering service or private data upload.
def research_pdf20(symbol, body):
    from io import BytesIO
    from xml.sax.saxutils import escape
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    buffer = BytesIO()
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name='QTTitle', fontName='Helvetica-Bold', fontSize=24, leading=29, textColor=colors.HexColor('#142338'), spaceAfter=15))
    styles.add(ParagraphStyle(name='QTSection', fontName='Helvetica-Bold', fontSize=13, leading=17, textColor=colors.HexColor('#80551A'), spaceBefore=14, spaceAfter=6, keepWithNext=True))
    styles.add(ParagraphStyle(name='QTBody', fontName='Helvetica', fontSize=10, leading=15, textColor=colors.HexColor('#253449'), spaceAfter=5, splitLongWords=True))
    story=[]
    for line in body.splitlines():
        line=line.strip()
        if not line: continue
        if line.startswith('## '): style='QTSection'; line=line[3:]
        elif line.startswith('# '): style='QTTitle'; line=line[2:]
        else: style='QTBody'
        story.append(Paragraph(escape(line),styles[style]))
    def furniture(canvas, doc):
        w,h=A4
        canvas.setFillColor(colors.HexColor('#142338')); canvas.rect(0,h-39,w,39,fill=1,stroke=0)
        canvas.setFillColor(colors.white); canvas.setFont('Helvetica-Bold',10); canvas.drawString(42,h-24,'AXIOM RESEARCH  /  EQUITY RESEARCH')
        canvas.setFillColor(colors.HexColor('#53657B')); canvas.setFont('Helvetica',8); canvas.drawString(42,25,'Independent research | Not investment advice'); canvas.drawRightString(w-42,25,str(doc.page))
    SimpleDocTemplate(buffer,pagesize=A4,leftMargin=42,rightMargin=42,topMargin=60,bottomMargin=45,title=f'{symbol} Equity Research',author='Quant Terminal').build(story,onFirstPage=furniture,onLaterPages=furniture)
    return buffer.getvalue()

if page16 == 'Research dashboard':
    st.subheader('Research dashboard')
    st.caption('Choose a workspace to begin. No market requests are required to open this page.')
    a,b,c=st.columns(3)
    a.metric('Research tools',sum(len(v) for k,v in groups16.items() if k!='Home'))
    b.metric('Data sources','3')
    c.metric('SEC configuration','Set' if '@' in sec_agent() else 'Not set')
    st.caption('Configuration status is not a live connectivity test.')
    def open_workspace20(group):
        st.session_state['ax_search']=''
        st.session_state['v37_selection']='Research / '+groups16[group][0]
    descriptions={'Markets':'Prices, news, market intelligence and historical data.', 'Equity research':'Financial statements, valuation and downloadable research.', 'Portfolio & trading':'Allocation, risk, options and strategy backtests.', 'Personal':'Session-based watchlists and portfolio records.', 'Economics & data science':'Macro indicators, econometrics and machine learning.', 'Advanced derivatives':'Volatility surfaces, stochastic models and hedging.'}
    cols=st.columns(2)
    for i,(group,tools) in enumerate(groups16.items()):
        if group=='Home': continue
        with cols[(i-1)%2]:
            with st.container(border=True):
                st.subheader(group)
                st.caption(descriptions[group])
                st.write(' · '.join(tools))
                st.button('Open '+group,key='home20_'+group,on_click=open_workspace20,args=(group,),use_container_width=True)
    st.subheader('Data sources & privacy')
    st.markdown('**Yahoo Finance:** market prices, vendor fundamentals, news and options.  \n**FRED:** economic observations, potentially revised.  \n**SEC EDGAR:** optional US annual filing facts; separate from vendor data.')
    st.info('Quotes may be delayed or unavailable. Verify private Streamlit access before entering personal records. Research models are not investment recommendations.')
    st.stop()

def sec_json(url, agent):
    if '@' not in agent:
        raise ValueError('Configure SEC_USER_AGENT with your name and contact email.')
    with _sec_open(_SecRequest(url, headers={'User-Agent':agent,'Accept':'application/json'}), timeout=12) as response:
        return _sec_json.load(response)

@st.cache_data(ttl=86400,max_entries=4,show_spinner=False)
def sec_directory(agent):
    return {v['ticker'].upper():v for v in sec_json('https://www.sec.gov/files/company_tickers.json',agent).values()}

@st.cache_data(ttl=3600,max_entries=64,show_spinner=False)
def sec_facts(symbol,agent):
    entry=sec_directory(agent).get(symbol.replace('.','-'))
    if not entry: return {}, None
    cik=int(entry['cik_str'])
    return sec_json(f'https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json',agent),cik

SEC_ROWS = (
 {'Total Revenue':('RevenueFromContractWithCustomerExcludingAssessedTax','Revenues','SalesRevenueNet'), 'Net Income':('NetIncomeLoss',), 'Operating Income':('OperatingIncomeLoss',), 'Gross Profit':('GrossProfit',), 'Cost Of Revenue':('CostOfRevenue','CostOfGoodsAndServicesSold'), 'Pretax Income':('IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest',), 'Tax Provision':('IncomeTaxExpenseBenefit',)},
 {'Total Assets':('Assets',), 'Stockholders Equity':('StockholdersEquity',), 'Cash And Cash Equivalents':('CashAndCashEquivalentsAtCarryingValue',), 'Inventory':('InventoryNet',), 'Accounts Receivable':('AccountsReceivableNetCurrent',), 'Accounts Payable':('AccountsPayableCurrent',)},
 {'Operating Cash Flow':('NetCashProvidedByUsedInOperatingActivities',), 'Capital Expenditure':('PaymentsToAcquirePropertyPlantAndEquipment',), 'Depreciation And Amortization':('DepreciationDepletionAndAmortization','DepreciationDepletionAndAmortizationPropertyPlantAndEquipment')})

def sec_frames(payload):
    facts=payload.get('facts',{}).get('us-gaap',{})
    frames=[]
    for group, mapping in enumerate(SEC_ROWS):
        rows={}
        for label,tags in mapping.items():
            chosen={}
            for tag in tags:
                for f in facts.get(tag,{}).get('units',{}).get('USD',[]):
                    if f.get('form') not in ('10-K','10-K/A') or not f.get('end') or not f.get('filed'): continue
                    if group!=1:
                        if not f.get('start'): continue
                        days=(pd.Timestamp(f['end'])-pd.Timestamp(f['start'])).days
                        if not 350<=days<=380: continue
                    elif f.get('start'): continue
                    end=f['end']; old=chosen.get(end)
                    if old is None or (old[0]==tag and f['filed']>old[1]): chosen[end]=(tag,f['filed'],f['val'])
            if chosen: rows[label]={pd.Timestamp(k):v[2] for k,v in chosen.items()}
        frames.append(pd.DataFrame.from_dict(rows,orient='index').sort_index(axis=1,ascending=False).iloc[:,:5])
    return tuple(frames)

def sec_annual(symbol):
    try:
        payload,cik=sec_facts(symbol,sec_agent())
        return sec_frames(payload),cik
    except Exception:
        return (pd.DataFrame(),pd.DataFrame(),pd.DataFrame()),None

@st.cache_data(ttl=300, max_entries=128, show_spinner=False)
def get_data(symbol, period):
    frame = yf.Ticker(symbol).history(period=period, auto_adjust=False)
    if not frame.empty and "Close" in frame:
        frame = frame.loc[np.isfinite(frame["Close"]) & (frame["Close"] > 0)].sort_index()
    return frame

@st.cache_data(ttl=900, max_entries=128, show_spinner=False)
def get_news(symbol):
    return yf.Ticker(symbol).get_news(count=15)

@st.cache_data(ttl=3600, max_entries=128, show_spinner=False)
def get_company(symbol):
    t = yf.Ticker(symbol)
    result = {}
    try:
        result.update(t.info or {})
    except Exception:
        pass
    try:
        meta = t.history_metadata
        for key in ('currency', 'longName', 'shortName'):
            if not result.get(key) and meta.get(key):
                result[key] = meta[key]
    except Exception:
        pass
    for target, source in [('marketCap','market_cap'), ('sharesOutstanding','shares'), ('currency','currency')]:
        if not result.get(target):
            try:
                result[target] = t.fast_info[source]
            except Exception:
                pass
    return result

if st.sidebar.button("Refresh selected market data"):
    for span in {period, "1y"}:
        get_data.clear(ticker, span)
    get_company.clear(ticker)
    get_news.clear(ticker)
    st.session_state.pop('v5_peer_results', None)
    st.session_state.pop('adv14_quotes', None)
    st.sidebar.success("Selected quote cache refreshed.")

if page16 not in ['Research dashboard', 'Portfolio Optimization', 'Monte Carlo & Risk', 'Algorithmic Trading & Backtesting', 'Personal Dashboard', 'Macroeconomic Research', 'Econometrics & Forecasting', 'Machine Learning & Factor Investing', 'Automated Research Reports']:
    try:
        data = get_data(ticker, period)
        research = get_data(ticker, "1y").copy()
    except Exception:
        st.error("Unable to retrieve market data.")
        st.stop()

    if len(data) < 2 or len(research) < 2:
        st.warning("Insufficient data. Check the stock ticker.")
        st.stop()

    try:
        info = get_company(ticker)
    except Exception:
        info = {}

    company = info.get("longName") or info.get("shortName") or ticker
    currency = info.get("currency") or ""

    # ==========================================
    # 3. QUANTITATIVE RESEARCH ENGINE
    # ==========================================

    price = research["Close"]
    adjusted = research.get("Adj Close", price)

    research["Return"] = adjusted.pct_change(fill_method=None)
    research["SMA20"] = price.rolling(20).mean()
    research["SMA50"] = price.rolling(50).mean()

    research["Volatility"] = (
        research["Return"].rolling(20).std()
        * np.sqrt(252)
    )

    research["Relative Volume"] = (
        research["Volume"]
        / research["Volume"].shift(1).rolling(20).mean()
    )

    delta = price.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.rolling(14).mean()
    avg_loss = loss.rolling(14).mean()

    rs = avg_gain / avg_loss
    research["RSI"] = 100 - (100 / (1 + rs))

    latest = research.iloc[-1]

    current = data["Close"].iloc[-1]
    previous = data["Close"].iloc[-2]

    change = current - previous
    pct = change / previous * 100

    # Calculate beta and market-adjusted return
    beta = np.nan
    market_return = np.nan

    try:
        market = get_data("SPY", "1y")
        market_price = market.get(
            "Adj Close", market["Close"]
        )

        returns = pd.concat(
            [
                research["Return"].rename("Stock"),
                market_price.pct_change(fill_method=None).rename("Market")
            ],
            axis=1
        ).dropna()

        if len(returns) >= 30:
            variance = returns["Market"].var()

            if variance > 0:
                beta = (
                    returns["Stock"].cov(returns["Market"])
                    / variance
                )

        if not returns.empty:
            if returns.index[-1] == research.index[-1]:
                market_return = returns["Market"].iloc[-1]

    except Exception:
        pass

def fmt(value, spec):
    return format(value, spec) if pd.notna(value) and np.isfinite(value) else "N/A"

# ==========================================
# 4. FINANCIAL NEWS AND SENTIMENT
# ==========================================

if page16 in ['Overview', 'Market Intelligence', 'Financial News']:
    @st.cache_resource
    def sentiment_engine18():
        return SentimentIntensityAnalyzer()
    analyzer = sentiment_engine18()
    articles = []
    news_failed = False

    try:
        news = get_news(ticker)

        for article in news:
            content = article.get("content", article)

            title = content.get("title", "")
            summary = content.get("summary") or ""

            if not title:
                continue

            provider = content.get("provider") or {}
            source = provider.get("displayName", "Unknown")

            date = content.get("pubDate", "")

            url = (
                content.get("canonicalUrl") or {}
            ).get("url", "")

            score = analyzer.polarity_scores(
                title + " " + summary
            )["compound"]

            if score >= 0.05:
                sentiment = "Positive"
            elif score <= -0.05:
                sentiment = "Negative"
            else:
                sentiment = "Neutral"

            articles.append({
                "Headline": title,
                "Summary": summary,
                "Source": source,
                "Date": date,
                "URL": url,
                "Sentiment": sentiment,
                "Score": score
            })

    except Exception:
        news_failed = True

    news_df = pd.DataFrame(articles)

    if not news_df.empty:
        news_df = news_df.drop_duplicates(
            subset=["Headline"]
        )

# ==========================================
# 5. STOCK OVERVIEW
# ==========================================

if page16 not in ['Research dashboard', 'Portfolio Optimization', 'Monte Carlo & Risk', 'Algorithmic Trading & Backtesting', 'Personal Dashboard', 'Macroeconomic Research', 'Econometrics & Forecasting', 'Machine Learning & Factor Investing', 'Automated Research Reports']:
    st.header(f"{ticker} | {company}")

    st.caption(
        f"Currency: {currency or 'Unknown'} | "
        f"Last valid price observation: {data.index[-1].date()}"
    )

    from datetime import datetime, timezone
    age18 = (datetime.now(timezone.utc).date() - data.index[-1].date()).days
    if age18 > 4:
        st.warning(f"Last valid price is {age18} calendar days old. Check provider availability and exchange holidays.")
    c1, c2, c3, c4 = st.columns(4)

    c1.metric(
        "Latest Price",
        f"{current:,.2f}",
        f"{pct:+.2f}%"
    )

    c2.metric(
        "Price Change",
        f"{change:+,.2f}"
    )

    c3.metric(
        "Reported Volume",
        fmt(data['Volume'].iloc[-1], ",.0f")
    )

    c4.metric(
        "Previous Close",
        f"{previous:,.2f}"
    )

# ==========================================
# 6. OVERVIEW TAB
# ==========================================

if page16 == 'Overview':
    try:

        fig = go.Figure()

        if chart_type == "Candlestick":

            fig.add_trace(go.Candlestick(
                x=data.index,
                open=data["Open"],
                high=data["High"],
                low=data["Low"],
                close=data["Close"],
                name="Price",
                increasing_line_color="#00FF88",
                decreasing_line_color="#FF4444"
            ))

        else:

            fig.add_trace(go.Scatter(
                x=data.index,
                y=data["Close"],
                mode="lines",
                name="Price",
                line=dict(color="#FFAA00")
            ))

        if show_ma:

            ma20 = data["Close"].rolling(20).mean().combine_first(research["SMA20"].reindex(data.index))
            ma50 = data["Close"].rolling(50).mean().combine_first(research["SMA50"].reindex(data.index))

            fig.add_trace(go.Scatter(
                x=data.index,
                y=ma20,
                name="SMA 20",
                line=dict(color="#FFAA00", width=1.5)
            ))

            fig.add_trace(go.Scatter(
                x=data.index,
                y=ma50,
                name="SMA 50",
                line=dict(color="#4488FF", width=1.5)
            ))

        fig.update_layout(
            template="quant_terminal",
            title=f"{ticker} Price Performance",
            xaxis_rangeslider_visible=False,
            height=500,
            legend=dict(orientation="h")
        )

        st.plotly_chart(fig, use_container_width=True)

        st.caption(
            "Market data may be delayed. "
            "Today's price and volume may be incomplete."
        )

        st.subheader("Market Movement Analysis")

        direction = (
            "increased" if pct > 0
            else "decreased" if pct < 0
            else "remained unchanged"
        )

        st.markdown(
            f"- **Price movement:** {ticker} has "
            f"{direction} by {abs(pct):.2f}% "
            "relative to its previous close."
        )

        if pd.notna(market_return):

            excess = latest["Return"] * 100 - market_return * 100

            st.markdown(
                f"- **Market comparison:** SPY returned "
                f"{market_return:.2%}. "
                f"The stock's adjusted relative performance was "
                f"{excess:+.2f} percentage points."
            )

        if pd.notna(latest["SMA20"]):

            trend = (
                "above" if current > latest["SMA20"]
                else "below" if current < latest["SMA20"]
                else "at"
            )

            st.markdown(
                f"- **Technical trend:** Price is {trend} "
                "its 20-day moving average."
            )

        if pd.notna(latest["RSI"]):

            if latest["RSI"] > 70:
                momentum = "Potentially overbought"
            elif latest["RSI"] < 30:
                momentum = "Potentially oversold"
            else:
                momentum = "Within the neutral range"

            st.markdown(
                f"- **Momentum:** {momentum}. "
                f"RSI is {latest['RSI']:.2f}."
            )

        if pd.notna(latest["Relative Volume"]):

            st.markdown(
                f"- **Trading activity:** Reported volume "
                f"is {latest['Relative Volume']:.2f}x "
                "the previous 20-session daily average. "
                "Intraday comparisons may be incomplete."
            )

        if not news_df.empty:

            average = news_df["Score"].mean()

            sentiment = (
                "positive" if average >= 0.05
                else "negative" if average <= -0.05
                else "neutral"
            )

            st.markdown(
                f"- **News sentiment:** Recent coverage "
                f"has an average {sentiment} tone."
            )

            st.subheader("Potential News Drivers")

            for _, article in news_df.head(3).iterrows():

                st.markdown(
                    f"**{article['Headline']}**"
                )

                st.caption(
                    f"{article['Source']} | "
                    f"{article['Date']}"
                )

                if article["Summary"]:
                    st.write(article["Summary"])

                if article["URL"].startswith("https://"):
                    st.link_button(
                        "Read Original Article",
                        article["URL"]
                    )

        st.info(
            "These observations identify potential market "
            "drivers. They do not establish the cause "
            "of a stock's price movement."
        )
    except Exception:
        st.error("This research tool could not complete. Check inputs or retry when data is available.")

# ==========================================
# V6.0 MARKET INTELLIGENCE ENGINE
# ==========================================

if page16 == 'Market Intelligence':
    try:
        st.subheader(f"Why is {ticker} moving?")
        st.caption("Rules-based research | Daily observations | Not causal proof")
        report = [f"{ticker} | {company}", f"Observation: {research.index[-1].date()}"]
        def finding(label, message):
            st.markdown(f"**{label}:** {message}")
            report.append(f"{label}: {message}")

        # Fit a market model using only observations BEFORE the target day.
        def daily_returns(frame):
            series = frame.get("Adj Close", frame["Close"]).copy()
            series.index = pd.DatetimeIndex(series.index).tz_localize(None).normalize()
            return series.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan)

        target = pd.Timestamp(research.index[-1]).tz_localize(None).normalize()
        stock_returns = daily_returns(research)
        actual = stock_returns.get(target, np.nan)
        expected = abnormal = zscore = model_beta = benchmark = np.nan
        try:
            aligned = pd.concat([stock_returns.rename("stock"),
                                 daily_returns(get_data("SPY", "1y")).rename("market")], axis=1).dropna()
            train = aligned.loc[aligned.index < target].tail(120)
            if target in aligned.index:
                benchmark = aligned.loc[target, "market"]
                if len(train) >= 60 and train["market"].var() > 0:
                    model_beta = train["stock"].cov(train["market"]) / train["market"].var()
                    alpha = train["stock"].mean() - model_beta * train["market"].mean()
                    expected = alpha + model_beta * benchmark
                    abnormal = actual - expected
                    residuals = train["stock"] - alpha - model_beta * train["market"]
                    sigma = np.sqrt((residuals ** 2).sum() / (len(train) - 2))
                    if sigma > 0:
                        zscore = abnormal / sigma
        except Exception:
            pass

        a, b, c, d = st.columns(4)
        a.metric("Adjusted daily return", fmt(actual, "+.2%"))
        b.metric("Model expected return", fmt(expected, "+.2%"))
        c.metric("Abnormal return", fmt(abnormal, "+.2%"))
        d.metric("Residual Z-score", fmt(zscore, "+.2f"))
        finding("Price movement", f"Reported price change versus previous close: {pct:+.2f}%.")
        if pd.notna(abnormal):
            finding("Market model", f"SPY returned {benchmark:+.2%}; estimated beta {model_beta:.2f}. Actual adjusted return differed from the model by {abnormal*100:+.2f} percentage points.")
        else:
            finding("Market model", "Unavailable: insufficient aligned history or benchmark data.")
        if pd.notna(zscore):
            finding("Statistical signal", f"Residual is {zscore:+.2f} historical residual standard deviations from zero. " + ("Unusual by the descriptive two-standard-deviation threshold." if abs(zscore)>=2 else "Within the descriptive two-standard-deviation threshold."))

        sectors = {"Technology":"XLK", "Financial Services":"XLF", "Healthcare":"XLV", "Energy":"XLE", "Industrials":"XLI", "Consumer Cyclical":"XLY", "Consumer Defensive":"XLP", "Utilities":"XLU", "Real Estate":"XLRE", "Basic Materials":"XLB", "Communication Services":"XLC"}
        sector = info.get("sector", "Unknown")
        industry = str(info.get("industry") or "")
        default_sector = "SOXX" if "semiconductor" in industry.lower() else sectors.get(sector, "")
        sector_symbol = st.text_input("Sector benchmark (optional; US ETF)", value=default_sector, key=f"sector_{ticker}").strip().upper()
        if sector_symbol:
            try:
                sr = daily_returns(get_data(sector_symbol, "1y")).get(target, np.nan)
                if pd.notna(sr) and pd.notna(actual):
                    finding("Sector comparison", f"{sector_symbol}: {sr:+.2%}; {ticker} relative performance: {(actual-sr)*100:+.2f} percentage points. Benchmark is a proxy, not a causal explanation.")
                else:
                    finding("Sector comparison", "No matching daily observation.")
            except Exception:
                finding("Sector comparison", "Benchmark unavailable.")
        if pd.notna(latest["Relative Volume"]):
            finding("Volume", f"{latest['Relative Volume']:.2f}x prior 20-session average. Current session may be incomplete.")
        if pd.notna(latest["RSI"]):
            finding("Momentum", f"RSI: {latest['RSI']:.2f}; this describes price behavior, not its cause.")

        st.subheader("Potential news catalysts")
        categories = {
            "Earnings / guidance": ["earnings", "guidance", "quarterly results", "revenue", "profit"],
            "Analyst action": ["upgrade", "downgrade", "price target", "analyst"],
            "Regulation / legal": ["regulation", "lawsuit", "antitrust", "export control", "tariff", "investigation"],
            "Corporate events": ["acquisition", "merger", "buyback", "dividend", "layoff", "ceo"],
            "Products / demand": ["launch", "demand", "orders", "supply", "chip", "product"],
            "Macroeconomics": ["inflation", "interest rate", "federal reserve", "recession"]
        }
        candidates = []
        if not news_df.empty:
            for _, article in news_df.iterrows():
                published = pd.to_datetime(article["Date"], utc=True, errors="coerce")
                if pd.isna(published):
                    continue
                # Use exchange-local date where available; exclude later dates and stale stories.
                tz = research.index.tz or "America/New_York"
                local = published.tz_convert(tz).tz_localize(None)
                age = (target - local.normalize()).days
                if not 0 <= age <= 3 or published > pd.Timestamp.now(tz="UTC"):
                    continue
                body = (article["Headline"] + " " + article["Summary"]).lower()
                tags = [label for label, words in categories.items() if any(w in body for w in words)]
                rank = (3-age) + min(len(tags), 3) + abs(article["Score"])
                candidates.append((rank, published, article, tags))
        candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
        if not candidates:
            finding("News evidence", "No dated articles within the three-calendar-day lookback. A specific catalyst cannot be identified from this feed.")
        else:
            finding("News evidence", f"{len(candidates)} recent articles found. Ranked by recency, keyword categories and absolute language sentiment; relevance is not verified.")
            for _, published, article, tags in candidates[:5]:
                label = ", ".join(tags) or "Unclassified"
                with st.expander(article["Headline"], expanded=True):
                    st.caption(f"{article['Source']} | {published} | {label} | {article['Sentiment']} tone")
                    st.write(article["Summary"] or "No summary provided.")
                    if article["URL"].startswith("https://"):
                        st.link_button("Read source", article["URL"])
                    report.append(f"Potential catalyst: {article['Headline']} | {label} | {article['Source']} | {published} | {article['URL']}")
        st.subheader("Research conclusion")
        conclusion = "The available evidence describes market-relative performance and possible news catalysts, but does not establish why the stock moved."
        if pd.notna(zscore) and abs(zscore) >= 2:
            conclusion += " The unusually large model residual warrants further company-specific research."
        if not candidates:
            conclusion += " No specific news explanation is supported by the retrieved articles."
        st.write(conclusion)
        report.append(conclusion)
        caveat = "Model: up to 120 prior aligned daily adjusted returns, minimum 60; SPY is a US equity proxy. Same-day news may have appeared after the move or market close. VADER is general language sentiment, not a return forecast. Data may be delayed or incomplete."
        st.caption(caveat)
        report.append(caveat)
        st.download_button("Download Research Report", "\n\n".join(report), file_name=f"{ticker}_research.txt", mime="text/plain")
    except Exception:
        st.error("This research tool could not complete. Check inputs or retry when data is available.")

# ==========================================
# 7. FINANCIAL NEWS TAB
# ==========================================

if page16 == 'Financial News':
    try:

        st.subheader("Financial News Intelligence")

        if news_df.empty:

            st.warning(
                "News retrieval failed." if news_failed
                else "No recent news available."
            )

        else:

            positive = (
                news_df["Sentiment"] == "Positive"
            ).sum()

            neutral = (
                news_df["Sentiment"] == "Neutral"
            ).sum()

            negative = (
                news_df["Sentiment"] == "Negative"
            ).sum()

            n1, n2, n3, n4 = st.columns(4)

            n1.metric(
                "Sentiment Score",
                f"{news_df['Score'].mean():.3f}"
            )

            n2.metric("Positive", int(positive))
            n3.metric("Neutral", int(neutral))
            n4.metric("Negative", int(negative))

            sentiment_chart = go.Figure(
                go.Bar(
                    x=["Positive", "Neutral", "Negative"],
                    y=[positive, neutral, negative],
                    marker_color=[
                        "#00CC88",
                        "#888888",
                        "#FF4444"
                    ]
                )
            )

            sentiment_chart.update_layout(
                template="quant_terminal",
                height=300,
                title="News Sentiment Distribution"
            )

            st.plotly_chart(
                sentiment_chart,
                use_container_width=True
            )

            st.caption(
                "VADER measures language tone, not "
                "expected stock returns."
            )

            for _, article in news_df.iterrows():

                with st.expander(article["Headline"]):

                    st.write(
                        f"Source: {article['Source']}"
                    )

                    st.write(
                        f"Published: {article['Date']}"
                    )

                    st.write(
                        f"Sentiment: {article['Sentiment']}"
                    )

                    st.write(
                        f"Score: {article['Score']:.3f}"
                    )

                    st.write(article["Summary"])

                    if article["URL"].startswith("https://"):
                        st.link_button(
                            "Read Article",
                            article["URL"]
                        )
    except Exception:
        st.error("This research tool could not complete. Check inputs or retry when data is available.")

# ==========================================
# 8. QUANTITATIVE RESEARCH TAB
# ==========================================

if page16 == 'Quantitative Research':
    try:

        st.subheader("Quantitative Indicators")

        q1, q2, q3 = st.columns(3)

        q1.metric(
            "RSI (14)",
            fmt(latest["RSI"], ".2f")
        )

        q2.metric(
            "Market Beta vs. SPY",
            fmt(beta, ".2f")
        )

        q3.metric(
            "Annualized Volatility",
            fmt(latest["Volatility"], ".2%")
        )

        q4, q5, q6 = st.columns(3)

        q4.metric(
            "20-Day Moving Average",
            fmt(latest["SMA20"], ",.2f")
        )

        q5.metric(
            "50-Day Moving Average",
            fmt(latest["SMA50"], ",.2f")
        )

        q6.metric(
            "Relative Volume",
            fmt(latest["Relative Volume"], ".2f") + "x"
            if pd.notna(latest["Relative Volume"])
            else "N/A"
        )

        st.subheader("Relative Strength Index")

        rsi_chart = go.Figure()

        rsi_chart.add_trace(go.Scatter(
            x=research.index,
            y=research["RSI"],
            name="RSI",
            line=dict(color="#FFAA00")
        ))

        rsi_chart.add_hline(
            y=70,
            line_dash="dash",
            line_color="red"
        )

        rsi_chart.add_hline(
            y=30,
            line_dash="dash",
            line_color="green"
        )

        rsi_chart.update_layout(
            template="quant_terminal",
            height=350,
            yaxis_range=[0, 100]
        )

        st.plotly_chart(
            rsi_chart,
            use_container_width=True
        )

        st.subheader("Historical Volatility")

        volatility_chart = go.Figure(
            go.Scatter(
                x=research.index,
                y=research["Volatility"] * 100,
                line=dict(color="#4488FF"),
                name="Volatility"
            )
        )

        volatility_chart.update_layout(
            template="quant_terminal",
            height=350,
            yaxis_title="Annualized Volatility (%)"
        )

        st.plotly_chart(
            volatility_chart,
            use_container_width=True
        )

        st.caption(
            "Indicators use up to one year of daily data. "
            "RSI uses simple rolling averages. "
            "Beta uses aligned daily returns against SPY."
        )
    except Exception:
        st.error("This research tool could not complete. Check inputs or retry when data is available.")

# ==========================================
# 9. HISTORICAL DATA TAB
# ==========================================

if page16 == 'Historical Data':
    try:

        st.subheader("Historical Market Data")

        table = data.copy()

        table.index = table.index.strftime("%Y-%m-%d")
        table.index.name = "Date"

        table = table.sort_index(ascending=False)

        st.dataframe(
            table.round(2),
            use_container_width=True
        )

        st.download_button(
            label="Download Historical Data (CSV)",
            data=table.to_csv(),
            file_name=f"{ticker}_historical_data.csv",
            mime="text/csv"
        )
    except Exception:
        st.error("This research tool could not complete. Check inputs or retry when data is available.")

# V6.0 FUNDAMENTALS AND VALUATION
@st.cache_data(ttl=3600, max_entries=128, show_spinner=False)
def statements(symbol):
    t = yf.Ticker(symbol)
    frames = []
    for attr in ('income_stmt', 'balance_sheet', 'cashflow'):
        try:
            frame = getattr(t, attr)
            frames.append(frame.sort_index(axis=1, ascending=False) if isinstance(frame, pd.DataFrame) else pd.DataFrame())
        except Exception:
            frames.append(pd.DataFrame())
    return tuple(frames)

def number(x):
    try:
        x = float(x)
        return x if np.isfinite(x) else np.nan
    except (TypeError, ValueError):
        return np.nan

def item(frame, *names, col=0):
    if frame.empty or len(frame.columns) <= col:
        return np.nan
    for name in names:
        if name in frame.index:
            v = number(frame.loc[name].iloc[col])
            if np.isfinite(v):
                return v
    return np.nan

def ratio(a,b):
    return a/b if np.isfinite(a) and np.isfinite(b) and b != 0 else np.nan

def valuation_fields(meta, income, balance, quote):
    out = {k:number(meta.get(k)) for k in ['marketCap','trailingPE','priceToBook','enterpriseToEbitda','priceToSalesTrailing12Months','profitMargins','returnOnEquity']}
    rev = item(income,'Total Revenue','Operating Revenue')
    if not np.isfinite(rev):
        rev = item(income,'Gross Profit') + item(income,'Cost Of Revenue','Reconciled Cost Of Revenue')
    ni = item(income,'Net Income')
    eq = item(balance,'Stockholders Equity')
    avg_eq = (eq+item(balance,'Stockholders Equity',col=1))/2
    sh = number(meta.get('sharesOutstanding'))
    if not sh > 0:
        sh = item(balance,'Ordinary Shares Number')
    if not out['marketCap'] > 0 and sh > 0 and quote > 0:
        out['marketCap'] = sh*quote
    mc = out['marketCap']
    same_currency = bool(meta.get('currency') and meta.get('currency') == meta.get('financialCurrency'))
    fallback = {'profitMargins':ratio(ni,rev),'returnOnEquity':ratio(ni,avg_eq)}
    if same_currency and mc > 0:
        ev = mc + item(balance,'Total Debt') - item(balance,'Cash Cash Equivalents And Short Term Investments','Cash And Cash Equivalents')
        fallback.update({'trailingPE':ratio(mc,ni) if ni>0 else np.nan,'priceToBook':ratio(mc,eq) if eq>0 else np.nan,'enterpriseToEbitda':ratio(ev,item(income,'EBITDA')) if item(income,'EBITDA')>0 else np.nan,'priceToSalesTrailing12Months':ratio(mc,rev) if rev>0 else np.nan})
    for k,v in fallback.items():
        if not np.isfinite(out[k]):
            out[k]=v
    return out

if page16 in ('Fundamental Analysis', 'DCF Valuation', 'Comparable Companies'):
    try:
        inc, bal, cf = statements(ticker)
        inc, bal, cf = [f.sort_index(axis=1, ascending=False) for f in (inc,bal,cf)]
    except Exception:
        inc, bal, cf = pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

    financial_currency = info.get('financialCurrency') or 'Unknown'
    revenue = item(inc,'Total Revenue','Operating Revenue')
    if not np.isfinite(revenue):
        gross = item(inc,'Gross Profit')
        cost = item(inc,'Cost Of Revenue','Reconciled Cost Of Revenue')
        if np.isfinite(gross) and np.isfinite(cost) and cost >= 0:
            revenue = gross + cost
    net = item(inc,'Net Income')
    ebit = item(inc,'EBIT','Operating Income')
    assets = item(bal,'Total Assets')
    equity = item(bal,'Stockholders Equity')
    assets_avg = (assets + item(bal,'Total Assets',col=1))/2
    equity_avg = (equity + item(bal,'Stockholders Equity',col=1))/2
    debt = item(bal,'Total Debt')
    cash = item(bal,'Cash Cash Equivalents And Short Term Investments','Cash And Cash Equivalents')
    ocf = item(cf,'Operating Cash Flow')
    capex = abs(item(cf,'Capital Expenditure'))
    da = item(cf,'Depreciation And Amortization','Depreciation Amortization Depletion')
    # Operating working capital excludes cash and financing debt; approximate using available rows.
    def nwc(col):
        return (item(bal,'Receivables','Accounts Receivable',col=col) + item(bal,'Inventory',col=col) - item(bal,'Accounts Payable',col=col))
    dnwc = nwc(0)-nwc(1)

    shares = number(info.get('sharesOutstanding'))
    share_source = 'Provider shares outstanding'
    if not shares > 0:
        shares = item(bal,'Ordinary Shares Number')
        share_source = 'Annual balance sheet: ' + (str(pd.Timestamp(bal.columns[0]).date()) if not bal.empty else 'unavailable')

    values = valuation_fields(info,inc,bal,current)


if page16 == 'Fundamental Analysis':
    try:
        st.subheader('Financial data sources')
        st.caption('Yahoo Finance market data and statements remain separate from SEC annual USD facts. SEC values may include restatements; not point-in-time data.')
        if not sec_agent():
            st.info('SEC EDGAR is optional. Configure SEC_USER_AGENT in Streamlit secrets to enable filing data.')
        elif st.button('Load SEC annual filing data',key='sec19_load'):
            sf,cik=sec_annual(ticker)
            if cik and any(not f.empty for f in sf):
                st.markdown(f'[SEC company filings](https://www.sec.gov/edgar/browse/?CIK={cik})')
                for label,frame in zip(['Income statement','Balance sheet','Cash flow'],sf):
                    st.markdown('**'+label+' — USD**')
                    st.dataframe(frame)
                    st.download_button('Download SEC '+label,frame.to_csv(),file_name=f'{ticker}_SEC_{label}.csv',key='sec19_'+label)
            else: st.warning('SEC facts unavailable. Check configuration, ticker or retry later.')
        st.subheader('Company profile')
        st.write(f"Sector: {info.get('sector','Unknown')} | Industry: {info.get('industry','Unknown')}")
        st.write(info.get('longBusinessSummary') or 'Company description unavailable.')
        st.caption(f'Annual financial statements in {financial_currency}; multiples use provider data or annual-statement estimates where currencies match; estimated market cap may use historical shares. Reporting periods may differ.')
        cols = st.columns(4)
        for c,(label,val,spec) in zip(cols,[('Market cap',values['marketCap']/1e9,',.2f'),('Trailing P/E',values['trailingPE'],'.2f'),('P/B',values['priceToBook'],'.2f'),('EV/EBITDA',values['enterpriseToEbitda'],'.2f')]):
            c.metric(label + (' (billions, quote currency)' if label=='Market cap' else ''),fmt(val,spec))
        st.subheader('Annual financial ratios')
        metrics = {'Net margin':ratio(net,revenue),'ROA (average assets)':ratio(net,assets_avg),'ROE (average equity)':ratio(net,equity_avg),'Debt / equity':ratio(debt,equity),'Operating cash flow less CapEx margin':ratio(ocf-capex,revenue)}
        st.dataframe(pd.DataFrame({'Ratio':list(metrics),'Value':[fmt(v,'.2%') for v in metrics.values()]}),hide_index=True)
        st.subheader('DuPont decomposition')
        d1,d2,d3=st.columns(3)
        d1.metric('Profit margin',fmt(ratio(net,revenue),'.2%'))
        d2.metric('Asset turnover',fmt(ratio(revenue,assets_avg),'.2f'))
        d3.metric('Equity multiplier',fmt(ratio(assets_avg,equity_avg),'.2f'))
        st.caption('Uses latest annual income and average beginning/ending balance sheet values. Check fiscal period alignment; negative equity can make ratios misleading.')
        st.subheader('Annual financial trends')
        trends = pd.DataFrame({
            'Revenue': pd.Series({c:item(inc,'Total Revenue','Operating Revenue',col=i) for i,c in enumerate(inc.columns)}),
            'Net income': pd.Series({c:item(inc,'Net Income',col=i) for i,c in enumerate(inc.columns)}),
            'Free cash flow (OCF less CapEx)': pd.Series({c:item(cf,'Operating Cash Flow',col=i)-abs(item(cf,'Capital Expenditure',col=i)) for i,c in enumerate(cf.columns)})
        }).sort_index()/1e9
        if not trends.dropna(how='all').empty:
            st.caption(f'{financial_currency} billions')
            qt_bar(trends.rename(index=lambda x: str(x)[:10]), 'Annual financial trends', y_title=f'{financial_currency} billions')
        for name,frame in [('Income statement',inc),('Balance sheet',bal),('Cash flow statement',cf)]:
            st.subheader(name)
            if frame.empty:
                st.warning('Statement unavailable.')
            else:
                priority = {'Income statement':['Total Revenue','Operating Revenue','Cost Of Revenue','Gross Profit','Operating Income','EBIT','EBITDA','Net Income','Basic EPS','Diluted EPS'], 'Balance sheet':['Total Assets','Current Assets','Total Liabilities Net Minority Interest','Current Liabilities','Total Debt','Stockholders Equity','Ordinary Shares Number'], 'Cash flow statement':['Operating Cash Flow','Investing Cash Flow','Financing Cash Flow','Capital Expenditure','Free Cash Flow']}[name]
                order = [r for r in priority if r in frame.index] + [r for r in frame.index if r not in priority]
                display=frame.loc[order].copy()/1e6
                for r in display.index:
                    if 'EPS' in r or 'Rate' in r:
                        display.loc[r] = frame.loc[r]
                    if 'Shares' in r or 'Share Issued' in r:
                        display.rename(index={r:r+' (million shares)'},inplace=True)
                display.columns=[str(pd.Timestamp(c).date()) for c in display.columns]
                st.caption(f'{financial_currency} millions; EPS in currency per share, rates unscaled, share counts in millions.')
                st.dataframe(display.round(2),use_container_width=True)
                st.download_button(f'Download {name}',frame.to_csv(),f'{ticker}_{name.replace(" ","_")}.csv',key=f'v4_{name}')
    except Exception:
        st.error("This research tool could not complete. Check inputs or retry when data is available.")

if page16 == 'DCF Valuation':
    try:
        st.subheader('Five-year FCFF discounted cash flow')
        st.caption('Scenario model, not a price prediction. All monetary inputs must use the same currency. Standard FCFF is generally unsuitable for banks and insurers.')
        tax=st.number_input('Assumed tax rate (%)',0.,60.,25.,key=f'{ticker}_v41_tax')/100
        estimated=ebit*(1-tax)+da-capex-dnwc
        st.write('Indicative annual FCFF (billions): '+fmt(estimated/1e9,',.3f'))
        st.caption('Estimate uses EBIT after tax + D&A − CapEx − change in receivables plus inventory less payables. This is a simplified working capital proxy; verify against filings. Missing components are not treated as zero.')
        with st.expander('CAPM and WACC calculator',expanded=True):
            a,b,c=st.columns(3)
            rf=a.number_input('Risk-free rate (%)',0.,30.,4.,key=f'{ticker}_v41_rf')/100
            premium=b.number_input('Equity risk premium (%)',0.,30.,5.,key=f'{ticker}_v41_erp')/100
            beta_input=c.number_input('Beta assumption',-5.,10.,float(np.clip(beta,-5,10)) if np.isfinite(beta) else 1.,key=f'{ticker}_v41_beta')
            cost_equity=rf+beta_input*premium
            d,e=st.columns(2)
            cost_debt=d.number_input('Pre-tax cost of debt (%)',0.,50.,5.,key=f'{ticker}_v41_cd')/100
            mc=values['marketCap']
            weight=ratio(debt,mc+debt) if financial_currency==currency and debt>=0 and mc>0 else np.nan
            dw=e.slider('Debt weight (%)',0.,100.,float(np.clip(weight*100,0,100)) if np.isfinite(weight) else 20.,key=f'{ticker}_v41_dw')/100
            calc_wacc=(1-dw)*cost_equity+dw*cost_debt*(1-tax)
            st.write(f'CAPM cost of equity: {cost_equity:.2%} | Calculated WACC: {calc_wacc:.2%}')
        st.caption('Enter or confirm all assumptions below. Zero defaults for unavailable inputs are placeholders, not reported values.')
        base=st.number_input('Base annual FCFF (billions)',value=float(estimated/1e9) if np.isfinite(estimated) else 0.,format='%.4f',key=f'{ticker}_v41_fcf')
        growth=st.slider('Annual FCFF growth (%)',-50.,50.,10.,key=f'{ticker}_v41_growth')/100
        discount=st.number_input('WACC (%)',0.1,60.,float(np.clip(calc_wacc*100,.1,60)),key=f'{ticker}_v41_wacc')/100
        terminal=st.slider('Terminal growth (%)',-5.,8.,3.,key=f'{ticker}_v41_terminal')/100
        a,b,c=st.columns(3)
        debt_b=a.number_input('Debt (billions)',min_value=0.,value=max(0.,float(debt/1e9)) if np.isfinite(debt) else 0.,key=f'{ticker}_v41_debt')
        cash_b=b.number_input('Cash (billions)',min_value=0.,value=max(0.,float(cash/1e9)) if np.isfinite(cash) else 0.,key=f'{ticker}_v41_cash')
        st.caption(f'Share count source: {share_source}. Verify current shares before valuation.')
        shares_b=c.number_input('Shares outstanding (billions)',min_value=0.,value=float(shares/1e9) if shares>0 else 0.,format='%.6f',key=f'{ticker}_v41_shares')
        confirmed=st.checkbox('I verified the inputs, currency and FCFF assumptions',key=f'{ticker}_v41_confirm')
        def dcf_value(w,g):
            if w<=g or base<=0 or shares_b<=0:
                return np.nan,np.nan,np.nan,np.nan
            flows=np.array([base*(1+growth)**i for i in range(1,6)])
            pv=sum(flows/(1+w)**np.arange(1,6))
            tv=flows[-1]*(1+g)/(w-g)/(1+w)**5
            ev=pv+tv
            return pv,tv,ev,(ev-debt_b+cash_b)/shares_b
        if discount<=terminal or base<=0 or shares_b<=0:
            st.warning('Require positive base FCFF and shares, and WACC greater than terminal growth.')
        elif confirmed:
            pv,tv,ev,intrinsic=dcf_value(discount,terminal)
            a,b,c=st.columns(3)
            a.metric('Enterprise value (billions)',f'{ev:,.2f}')
            b.metric('Equity value (billions)',f'{ev-debt_b+cash_b:,.2f}')
            c.metric('Intrinsic value per share',f'{intrinsic:,.2f}')
            if currency==financial_currency and currency and currency!='Unknown' and current>0:
                st.write(f'Implied upside/downside: {intrinsic/current-1:+.2%}')
            else:
                st.caption('Market price comparison suppressed because quote and reporting currencies differ or are unknown.')
            st.write(f'PV of forecast FCFF: {pv:,.2f}B | PV of terminal value: {tv:,.2f}B')
            flows=[base*(1+growth)**i for i in range(1,6)]
            forecast=pd.DataFrame({'Year':range(1,6),'FCFF (billions)':flows,'PV (billions)':[f/(1+discount)**i for i,f in enumerate(flows,1)]})
            st.dataframe(forecast.round(3),hide_index=True)
            st.bar_chart(forecast.set_index('Year')['FCFF (billions)'])
            st.subheader('Sensitivity: intrinsic value per share')
            ws=[discount+i*.01 for i in range(-2,3)]
            gs=[terminal+i*.005 for i in range(-2,3)]
            sensitivity=pd.DataFrame([[dcf_value(w,g)[3] if w>0 else np.nan for g in gs] for w in ws],index=[f'{w:.1%}' for w in ws],columns=[f'{g:.1%}' for g in gs])
            sensitivity.index.name='WACC / terminal growth'
            st.dataframe(sensitivity.round(2))
            st.download_button('Download DCF forecast',forecast.to_csv(index=False),f'{ticker}_dcf.csv')
    except Exception:
        st.error("This research tool could not complete. Check inputs or retry when data is available.")

if page16 == 'Comparable Companies':
    try:
        st.subheader('Comparable company analysis')
        st.caption('Enter economically comparable companies. Multiples and ratios may mix provider-reported and annual-statement estimates; fiscal dates and accounting policies can differ.')
        defaults={'NVDA':'AMD, AVGO, INTC','AAPL':'MSFT, GOOGL','MSFT':'ORCL, GOOGL','AMD':'NVDA, INTC, AVGO'}
        peers=st.text_input('Peer tickers (comma separated)',defaults.get(ticker,''),key=f'v4_peers_{ticker}')
        if st.button('Run peer comparison',key=f'{ticker}_v41_run_peers'):
            symbols=list(dict.fromkeys([ticker]+[p.strip().upper() for p in peers.split(',') if p.strip()]))[:9]
            rows=[]
            for symbol in symbols:
                try:
                    p=info if symbol == ticker else get_company(symbol)
                    if symbol == ticker:
                        v = values
                    else:
                        pi,pb,_ = statements(symbol)
                        ph = get_data(symbol,'1mo')
                        v = valuation_fields(p,pi.sort_index(axis=1,ascending=False),pb.sort_index(axis=1,ascending=False),number(ph['Close'].iloc[-1]) if not ph.empty else np.nan)
                    rows.append({'Ticker':symbol,'Sector':p.get('sector','Unknown'),'P/E':v['trailingPE'],'P/B':v['priceToBook'],'EV/EBITDA':v['enterpriseToEbitda'],'P/S':v['priceToSalesTrailing12Months'],'Net margin (%)':v['profitMargins']*100,'ROE (%)':v['returnOnEquity']*100})
                except Exception:
                    st.warning(f'Data unavailable for {symbol}.')
            st.session_state['v5_peer_results']=(ticker,peers,pd.DataFrame(rows))
        result=st.session_state.get('v5_peer_results')
        if result is not None and result[:2]==(ticker,peers) and not result[2].empty:
            frame=result[2]
            st.dataframe(frame.round(2),hide_index=True)
            others=frame[frame['Ticker']!=ticker]
            if not others.empty:
                st.write('Peer medians (positive multiples only)')
                multiples=['P/E','P/B','EV/EBITDA','P/S']
                st.dataframe(others[multiples].where(others[multiples]>0).median().to_frame('Median').round(2))
            st.download_button('Download peer comparison',frame.to_csv(index=False),f'{ticker}_peers.csv')
    except Exception:
        st.error("This research tool could not complete. Check inputs or retry when data is available.")

# V5 portfolio lab: long-only, fully invested, no leverage.
@st.cache_data(ttl=900, max_entries=128, show_spinner=False)
def portfolio_prices(symbols, horizon):
    series = []
    for symbol in symbols:
        h = get_data(symbol, horizon)
        if h.empty or 'Adj Close' not in h:
            raise ValueError(f'Adjusted prices unavailable for {symbol}')
        s = h['Adj Close'].copy()
        s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
        series.append(s[~s.index.duplicated(keep='last')].rename(symbol))
    return pd.concat(series, axis=1, join='inner').sort_index().dropna()

def portfolio_stats(weights, mu, cov, rf):
    ret = weights @ mu
    vol = np.sqrt(np.maximum(np.einsum('ij,jk,ik->i', weights, cov, weights), 0))
    sharpe = np.divide(ret-rf, vol, out=np.full_like(ret, np.nan), where=vol>1e-12)
    return ret, vol, sharpe

if page16 == 'Portfolio Optimization':
    try:
        st.subheader('Portfolio Optimization Lab')
        st.caption('Historical mean-variance estimates; long-only USD assets, fully invested, no leverage. Not forecasts or investment recommendations.')
        with st.form('portfolio_settings'):
            symbols_text = st.text_input('US-listed USD stock or ETF tickers', 'NVDA, MSFT, AAPL, GOOGL')
            a,b,c = st.columns(3)
            horizon = a.selectbox('Estimation history', ['1y','2y','5y'], index=1)
            capital = b.number_input('Investment amount (USD)', min_value=1.0, value=10000.0)
            rf_pct = c.number_input('Annual risk-free rate (%)', value=4.0, step=0.25)
            submitted = st.form_submit_button('Optimize portfolio')
        if submitted:
            st.session_state['portfolio_settings_v5'] = (symbols_text,horizon,capital,rf_pct)
        settings = st.session_state.get('portfolio_settings_v5')
        if settings:
            text_symbols,horizon,capital,rf_pct = settings
            symbols = list(dict.fromkeys(s.strip().upper() for s in text_symbols.split(',') if s.strip()))
            try:
                if not 2 <= len(symbols) <= 12:
                    raise ValueError('Enter 2 to 12 distinct tickers.')
                for s in symbols:
                    meta = get_company(s)
                    if meta.get('currency') != 'USD':
                        raise ValueError(f'USD quote currency could not be verified for {s}.')
                prices = portfolio_prices(tuple(dict.fromkeys(symbols+['SPY'])), horizon)
                # Exclude latest observation conservatively, which may be intraday.
                prices = prices.iloc[:-1]
                returns = prices.pct_change(fill_method=None).dropna()
                if len(returns) < 80:
                    raise ValueError('At least 80 aligned daily returns are required.')
                # Reserve last 20% for a simple out-of-sample illustration.
                split = int(len(returns)*0.8)
                train = returns[symbols].iloc[:split]
                test = returns.iloc[split:]
                mu = train.mean().to_numpy()*252
                cov = train.cov().to_numpy()*252
                rf = rf_pct/100
                n = len(symbols)
                rng = np.random.default_rng(42)
                weights = np.vstack([rng.dirichlet(np.ones(n), 12000), np.eye(n), np.ones((1,n))/n])
                ret,vol,sharpe = portfolio_stats(weights,mu,cov,rf)
                if not np.isfinite(sharpe).any():
                    raise ValueError('No valid nonzero-volatility portfolios.')
                # Refine sampled solutions with pairwise feasible weight transfers.
                def refine(w, objective):
                    w = w.copy()
                    def score(x):
                        r,v,s = portfolio_stats(x[None,:],mu,cov,rf)
                        return v[0] if objective=='risk' else (-s[0] if np.isfinite(s[0]) else np.inf)
                    best = score(w)
                    for step in [0.05,0.01,0.002,0.0005]:
                        for _ in range(100):
                            improved = False
                            for i in range(n):
                                for j in range(n):
                                    if i==j or w[i]<step: continue
                                    candidate=w.copy(); candidate[i]-=step; candidate[j]+=step
                                    value=score(candidate)
                                    if value < best-1e-12:
                                        w,best=candidate,value; improved=True
                            if not improved: break
                    return w
                chosen = np.vstack([np.ones(n)/n, refine(weights[np.argmin(vol)],'risk'), refine(weights[np.nanargmax(sharpe)],'sharpe')])
                names=['Equal weight','Minimum variance (approx.)','Maximum Sharpe (approx.)']
                r,v,s = portfolio_stats(chosen,mu,cov,rf)
                st.caption(f'Training: {train.index[0].date()} to {train.index[-1].date()} | {len(train)} daily returns | Holdout: {len(test)} days')
                summary=pd.DataFrame({'Annualized mean return (%)':r*100,'Annualized volatility (%)':v*100,'Sharpe ratio':s},index=names)
                st.dataframe(summary.round(3))
                fig=go.Figure(go.Scattergl(x=vol*100,y=ret*100,mode='markers',marker=dict(size=4,color=sharpe,colorscale='Viridis',showscale=True,colorbar=dict(title='Sharpe')),name='Sampled portfolios'))
                order=np.argsort(vol); frontier=[]; best=-np.inf
                for i in order:
                    if ret[i]>best:
                        frontier.append(i); best=ret[i]
                fig.add_trace(go.Scatter(x=vol[frontier]*100,y=ret[frontier]*100,mode='lines',name='Sampled efficient envelope'))
                fig.add_trace(go.Scatter(x=v*100,y=r*100,mode='markers+text',text=names,textposition='top center',marker=dict(size=12),name='Selected portfolios'))
                fig.update_layout(template='quant_terminal',xaxis_title='Annualized volatility (%)',yaxis_title='Annualized arithmetic return (%)',height=520)
                st.plotly_chart(fig,use_container_width=True)
                st.caption('Sampled frontier and locally refined solutions are approximations, not certified global optima.')
                allocation=pd.DataFrame(chosen.T,index=symbols,columns=names)
                st.subheader('Portfolio allocations (%)')
                st.dataframe((allocation*100).round(2))
                st.subheader('Dollar allocations')
                st.dataframe((allocation*capital).round(2))
                st.download_button('Download portfolio weights',allocation.to_csv(),'portfolio_weights.csv')
                for label,matrix in [('Correlation',train.corr()),('Annualized covariance',train.cov()*252)]:
                    st.subheader(label)
                    heat=go.Figure(go.Heatmap(z=matrix.values,x=symbols,y=symbols,colorscale='RdBu',zmid=0))
                    heat.update_layout(template='quant_terminal',height=400)
                    st.plotly_chart(heat,use_container_width=True)
                st.subheader('Holdout performance vs SPY')
                realized=pd.DataFrame(test[symbols].to_numpy()@chosen.T,index=test.index,columns=names)
                realized['SPY']=test['SPY']
                wealth=(1+realized).cumprod()*capital
                qt_line(wealth, "Portfolio performance", y_title="Portfolio value")
                st.caption('Weights estimated only on training data; holdout assumes daily rebalancing, no fees, taxes or slippage. Adjusted prices include provider adjustments. Historical results do not predict future returns.')
            except Exception as exc:
                st.warning(f'Portfolio analysis unavailable: {exc}')
    except Exception:
        st.error("This research tool could not complete. Check inputs or retry when data is available.")

# V6.0 MONTE CARLO AND RISK

def simulate_risk(log_returns, weights, capital, days, paths, seed):
    rng = np.random.default_rng(seed)
    mu = log_returns.mean().to_numpy()
    cov = log_returns.cov().to_numpy()
    eig, vec = np.linalg.eigh(cov)
    root = vec @ np.diag(np.sqrt(np.maximum(eig, 0)))
    wealth = np.empty((days + 1, paths))
    wealth[0] = capital
    for t in range(1, days + 1):
        shocks = rng.standard_normal((paths, len(weights))) @ root.T
        gross = np.exp(mu + shocks) @ weights
        wealth[t] = wealth[t-1] * gross
    return wealth

if page16 == 'Monte Carlo & Risk':
    try:
        st.subheader('Monte Carlo & Risk Modeling Lab')
        st.caption('Correlated geometric Brownian motion; historical log-return calibration, constant parameters, daily rebalancing, no fees or taxes. USD assets only. Simulations are not predictions.')
        with st.form('risk_settings_v6'):
            risk_symbols = st.text_input('Risk model tickers (one stock or up to 12 assets)', ticker)
            risk_weights = st.text_input('Portfolio weights (%) — blank for equal weights', '')
            a,b,c = st.columns(3)
            risk_history = a.selectbox('Risk estimation history', ['1y','2y','5y'], index=1)
            risk_capital = b.number_input('Starting investment (USD)', min_value=1.0, max_value=1e10, value=10000.0)
            risk_days = c.slider('Simulation horizon (trading days)', 1, 252, 63)
            a,b,c = st.columns(3)
            risk_paths = a.selectbox('Simulation paths', [1000,5000,10000], index=1)
            risk_conf = b.selectbox('Loss confidence level', [0.90,0.95,0.99], index=1, format_func=lambda x:f'{x:.0%}')
            risk_seed = c.number_input('Random seed', min_value=0, max_value=2147483647, value=42)
            risk_submit = st.form_submit_button('Run risk simulation')
        if risk_submit:
            st.session_state['risk_submitted_settings_v6'] = (risk_symbols,risk_weights,risk_history,risk_capital,risk_days,risk_paths,risk_conf,risk_seed)
        risk_settings = st.session_state.get('risk_submitted_settings_v6')
        if risk_settings:
            try:
                text, wt, hist, cap, days, paths, conf, seed = risk_settings
                syms = [s.strip().upper() for s in text.split(',') if s.strip()]
                if not 1 <= len(syms) <= 12 or len(set(syms)) != len(syms):
                    raise ValueError('Enter 1–12 distinct tickers.')
                w = np.array([float(x.strip())/100 for x in wt.split(',')]) if wt.strip() else np.ones(len(syms))/len(syms)
                if len(w)!=len(syms) or not np.isfinite(w).all() or (w<0).any() or not np.isclose(w.sum(),1,atol=1e-6):
                    raise ValueError('Enter one nonnegative weight per ticker, totaling 100%.')
                w = w/w.sum()
                for s in syms:
                    if get_company(s).get('currency') != 'USD':
                        raise ValueError(f'USD currency not verified for {s}.')
                p = portfolio_prices(tuple(syms),hist).iloc[:-1]
                if (p<=0).any().any():
                    raise ValueError('Nonpositive adjusted price encountered.')
                lr = np.log(p).diff().dropna()
                if len(lr)<80 or not np.isfinite(lr.to_numpy()).all():
                    raise ValueError('At least 80 valid aligned daily returns required.')
                wealth = simulate_risk(lr,w,cap,days,paths,int(seed))
                final = wealth[-1]
                loss = cap-final
                var = np.quantile(loss,conf)
                # Average of worst ceil((1-confidence)*N) outcomes.
                tail_n = max(1,int(np.ceil(round((1-conf)*paths,10))))
                es = np.sort(loss)[-tail_n:].mean()
                dd = 1-wealth/np.maximum.accumulate(wealth,axis=0)
                st.caption(f'Calibration: {lr.index[0].date()} to {lr.index[-1].date()} | {len(lr)} daily observations | {paths:,} paths | {days} trading days')
                a,b,c,d = st.columns(4)
                a.metric('Median terminal wealth',f'${np.median(final):,.2f}')
                b.metric(f'VaR ({conf:.0%})',f'${var:,.2f}')
                c.metric(f'Expected shortfall ({conf:.0%})',f'${es:,.2f}')
                d.metric('Simulated probability of loss',f'{np.mean(final<cap):.2%}')
                st.caption('VaR and expected shortfall use signed dollar losses; negative values indicate gains. Expected shortfall averages the worst simulated tail.')
                a,b,c = st.columns(3)
                a.metric('Mean terminal wealth',f'${final.mean():,.2f}')
                b.metric('Median maximum drawdown',f'{np.median(dd.max(axis=0)):.2%}')
                c.metric('95th percentile max drawdown',f'{np.quantile(dd.max(axis=0),.95):.2%}')
                q = np.quantile(wealth,[.05,.25,.5,.75,.95],axis=1)
                fig = go.Figure()
                for i in range(min(50,paths)):
                    fig.add_trace(go.Scatter(y=wealth[:,i],mode='lines',line=dict(width=.7,color='rgba(100,160,220,.18)'),showlegend=False,hoverinfo='skip'))
                for j,label in enumerate(['5th','25th','Median','75th','95th']):
                    fig.add_trace(go.Scatter(y=q[j],name=label,line=dict(width=3 if j==2 else 1.5)))
                fig.update_layout(template='quant_terminal',title='Simulated wealth paths and pointwise percentiles',xaxis_title='Trading days',yaxis_title='USD',height=480)
                st.plotly_chart(fig,use_container_width=True)
                fig = go.Figure(go.Histogram(x=final,nbinsx=60))
                fig.add_vline(x=cap,line_dash='dash',annotation_text='Starting capital')
                fig.add_vline(x=cap-var,line_dash='dash',annotation_text='VaR threshold')
                fig.update_layout(template='quant_terminal',title='Terminal wealth distribution',xaxis_title='USD',yaxis_title='Path count')
                st.plotly_chart(fig,use_container_width=True)
                daily = p.pct_change(fill_method=None).dropna() @ w
                st.subheader('Historical return diagnostics')
                st.dataframe(pd.DataFrame({'Value':[daily.mean()*252,daily.std()*np.sqrt(252),daily.skew(),daily.kurt(),(1-(1+daily).cumprod()/pd.concat([pd.Series([1.0]),(1+daily).cumprod().reset_index(drop=True)],ignore_index=True).cummax().iloc[1:].set_axis(daily.index)).max()]},index=['Annualized arithmetic return','Annualized volatility','Daily skewness','Daily excess kurtosis','Historical maximum drawdown']))
                st.subheader('Instantaneous stress scenarios')
                shocks = np.array([-.10,-.20,-.35,.10])
                st.dataframe(pd.DataFrame({'All assets shock (%)':shocks*100,'Portfolio P/L (USD)':cap*shocks,'Ending wealth (USD)':cap*(1+shocks)}),hide_index=True)
                st.dataframe(pd.DataFrame({'Ticker':syms,'Weight (%)':w*100,'Single-asset 30% drop P/L (USD)':-cap*w*.30}),hide_index=True)
                st.download_button('Download simulated terminal outcomes',pd.DataFrame({'Terminal wealth USD':final,'Loss USD':loss,'Maximum drawdown':dd.max(axis=0)}).to_csv(index=False),'risk_simulation.csv','text/csv')
                st.info('GBM assumes Gaussian log returns and constant covariance; it can underestimate crashes, jumps and changing volatility. Stress scenarios are hypothetical, not probability estimates. Portfolio weights are manually entered or equal-weight, not automatically imported from optimization.')
            except Exception as exc:
                st.warning(f'Risk simulation unavailable: {exc}')
    except Exception:
        st.error("This research tool could not complete. Check inputs or retry when data is available.")

# V7 European options analytics
import math

def bs7(s,k,t,r,q,v):
    d1=(math.log(s/k)+(r-q+v*v/2)*t)/(v*math.sqrt(t)); d2=d1-v*math.sqrt(t)
    N=lambda x: .5*math.erfc(-x/math.sqrt(2))
    n=math.exp(-d1*d1/2)/math.sqrt(2*math.pi)
    a=math.exp(-q*t); b=math.exp(-r*t)
    call=s*a*N(d1)-k*b*N(d2); put=k*b*N(-d2)-s*a*N(-d1)
    common=-s*a*n*v/(2*math.sqrt(t))
    gamma=a*n/(s*v*math.sqrt(t)); vega=s*a*n*math.sqrt(t)/100
    return call,put,[(a*N(d1),gamma,(common-r*k*b*N(d2)+q*s*a*N(d1))/365,vega,k*t*b*N(d2)/100),(a*(N(d1)-1),gamma,(common+r*k*b*N(-d2)-q*s*a*N(-d1))/365,vega,-k*t*b*N(-d2)/100)]

def iv7(price,s,k,t,r,q,kind):
    lo,hi=1e-8,5.0
    a=s*math.exp(-q*t); b=k*math.exp(-r*t)
    lower,upper=(max(0,a-b),a) if kind==0 else (max(0,b-a),b)
    if not lower < price < upper or price>bs7(s,k,t,r,q,hi)[kind]: return None
    for _ in range(80):
        mid=(lo+hi)/2
        if bs7(s,k,t,r,q,mid)[kind]<price: lo=mid
        else: hi=mid
    return (lo+hi)/2

@st.cache_data(ttl=300, max_entries=128, show_spinner=False)
def expiries7(symbol):
    return list(yf.Ticker(symbol).options)

@st.cache_data(ttl=300, max_entries=128, show_spinner=False)
def chain7(symbol,expiry):
    c=yf.Ticker(symbol).option_chain(expiry)
    return c.calls,c.puts

if page16 == 'Options & Derivatives':
    try:
        st.subheader('Options & Derivatives Lab')
        st.caption('European Black-Scholes-Merton model with continuous dividend yield. Listed US equity options are generally American-style; early exercise is not modeled. Prices per share, excluding fees.')
        a,b,c=st.columns(3)
        s=a.number_input('Spot price',min_value=.01,value=max(.01,float(current)),key=f'opt7_spot_{ticker}')
        k=b.number_input('Strike price',min_value=.01,value=max(.01,round(float(current),2)),key=f'opt7_strike_{ticker}')
        days=c.number_input('Calendar days to expiration',min_value=1,max_value=3650,value=30,key='opt7_days')
        a,b,c=st.columns(3)
        r=a.number_input('Risk-free rate (%)',min_value=-10.,max_value=30.,value=4.,key='opt7_r')/100
        q=b.number_input('Continuous dividend yield (%)',min_value=0.,max_value=30.,value=0.,key='opt7_q')/100
        v=c.number_input('Annual volatility (%)',min_value=.01,max_value=500.,value=30.,key='opt7_vol')/100
        t=days/365
        call,put,greeks=bs7(s,k,t,r,q,v)
        a,b,c=st.columns(3); a.metric('European call',f'{call:,.4f}'); b.metric('European put',f'{put:,.4f}'); c.metric('Put-call parity residual',f'{call-put-s*math.exp(-q*t)+k*math.exp(-r*t):.8f}')
        st.dataframe(pd.DataFrame(greeks,index=['Call','Put'],columns=['Delta','Gamma','Theta / calendar day','Vega / 1 vol point','Rho / 1 rate point']))
        st.caption('Greeks are local theoretical sensitivities; Vega and Rho are per percentage point.')
        kind=st.radio('Option type',['Call','Put'],horizontal=True,key='opt7_kind'); idx=int(kind=='Put')
        premium=st.number_input('Observed premium per share (manual input)',min_value=0.,value=5.,key='opt7_premium')
        iv=iv7(premium,s,k,t,r,q,idx)
        st.write('Implied volatility: '+(f'{iv:.2%}' if iv is not None else 'Unavailable: premium outside model bounds or volatility search range.'))
        st.caption('Manual premium is not automatically linked to market quotes.')
        x=np.linspace(0,max(s,k)*2,201); payoff=np.maximum(x-k,0) if idx==0 else np.maximum(k-x,0)
        fig=go.Figure(go.Scatter(x=x,y=(payoff-premium)*100,name='Long option P/L')); fig.add_hline(y=0); fig.update_layout(template='quant_terminal',title='Expiration profit/loss (illustrative 100-share contract)',xaxis_title='Underlying price at expiration',yaxis_title='Profit/loss (quote currency)'); st.plotly_chart(fig,use_container_width=True)
        st.write(f'Break-even: {k+premium if idx==0 else k-premium:,.2f} | Maximum loss: {premium*100:,.2f} per contract')
        st.subheader('Risk-neutral Monte Carlo pricing')
        paths=st.selectbox('Simulation paths',[5000,10000,50000,100000],index=1,key='opt7_paths')
        z=np.random.default_rng(42).standard_normal(paths); terminal=s*np.exp((r-q-v*v/2)*t+v*math.sqrt(t)*z)
        discounted=math.exp(-r*t)*(np.maximum(terminal-k,0) if idx==0 else np.maximum(k-terminal,0))
        estimate=float(discounted.mean()); se=float(discounted.std(ddof=1)/math.sqrt(paths))
        a,b,c=st.columns(3); a.metric('Monte Carlo price',f'{estimate:.4f}'); b.metric('Analytical price',f'{[call,put][idx]:.4f}'); c.metric('Monte Carlo standard error',f'{se:.4f}')
        st.write(f'Approximate 95% simulation interval for price: {estimate-1.96*se:.4f} to {estimate+1.96*se:.4f}')
        st.caption('Fixed random seed 42. Risk-neutral pricing, not a real-world price forecast.')
        st.subheader('Market options chains')
        if st.checkbox('Load available market expirations',key='opt7_load'):
            try:
                ex=expiries7(ticker)
                if not ex: st.warning('No expirations returned by provider.')
                else:
                    expiry=st.selectbox('Market expiration',ex,key=f'opt7_exp_{ticker}')
                    calls,puts=chain7(ticker,expiry)
                    for label,frame in [('Calls',calls),('Puts',puts)]:
                        st.write(label); cols=[c for c in ['contractSymbol','lastTradeDate','strike','lastPrice','bid','ask','volume','openInterest','impliedVolatility','inTheMoney'] if c in frame.columns]; st.dataframe(frame[cols],hide_index=True,use_container_width=True)
                        st.download_button('Download '+label,frame.to_csv(index=False),f'{ticker}_{expiry}_{label}.csv','text/csv',key=f'opt7_download_{label}')
                    st.caption('Provider quotes may be delayed, stale or missing. Provider implied volatility is not necessarily based on this model.')
            except Exception as exc: st.warning(f'Options chain unavailable: {exc}')
    except Exception:
        st.error("This research tool could not complete. Check inputs or retry when data is available.")


# V8: close signals, next-close execution, subsequent close-to-close exposure.
def backtest8(prices, strategy, fast, slow, cost):
    p=prices.iloc[:,0]; r=p.pct_change(fill_method=None); ma=p.rolling(slow).mean(); sd=p.rolling(slow).std()
    if strategy=='Moving-average crossover': signal=p.rolling(fast).mean()>ma
    elif strategy=='Momentum': signal=p.pct_change(slow)>0
    elif strategy=='MACD':
        m=p.ewm(span=fast,adjust=False).mean()-p.ewm(span=slow,adjust=False).mean(); signal=m>m.ewm(span=9,adjust=False).mean()
    elif strategy=='Buy and hold': signal=pd.Series(True,index=p.index)
    else:
        if strategy=='RSI':
            d=p.diff(); gain=d.clip(lower=0).rolling(fast).mean(); loss=(-d.clip(upper=0)).rolling(fast).mean(); osc=100*gain/(gain+loss); enter=osc<30; exit=osc>70
        else:
            z=(p-ma)/sd; enter=z<(-2 if strategy=='Bollinger Bands' else -1); exit=z>=0
        signal=pd.Series(np.where(enter,1,np.where(exit,0,np.nan)),index=p.index).ffill().fillna(0)
    signal=signal.astype(float); signal.iloc[:slow]=0
    target=signal.shift(1).fillna(0); held=target.shift(1).fillna(0)
    turnover=target.diff().abs().fillna(target.abs())
    return pd.DataFrame({'Asset':r,'SPY':prices.iloc[:,1].pct_change(fill_method=None),'Position':target,'Turnover':turnover,'Strategy':(1+held*r)*(1-cost*turnover)-1}).dropna()

def metrics8(r,b,rf):
    wealth=(1+r).cumprod(); peak=wealth.cummax().clip(lower=1); excess=r-((1+rf)**(1/252)-1); vol=r.std(); downside=np.sqrt(np.mean(np.minimum(excess,0)**2)); beta=r.cov(b)/b.var() if b.var()>0 else np.nan
    return {'Total return (%)':100*(wealth.iloc[-1]-1),'Annualized return (%)':100*(wealth.iloc[-1]**(252/len(r))-1),'Volatility (%)':100*vol*np.sqrt(252),'Sharpe':excess.mean()/vol*np.sqrt(252) if vol>0 else np.nan,'Sortino':excess.mean()/downside*np.sqrt(252) if downside>0 else np.nan,'Maximum drawdown (%)':100*(wealth/peak-1).min(),'Beta vs SPY':beta,'Annualized alpha (%)':100*252*(excess.mean()-beta*(b-((1+rf)**(1/252)-1)).mean())}

if page16 == 'Algorithmic Trading & Backtesting':
    try:
        st.header('Algorithmic Trading & Backtesting Lab')
        st.caption('Long-only or cash; adjusted daily closes, next-close execution, zero cash yield, no leverage or live orders. Historical results are not forecasts.')
        with st.form('bt8_form'):
            a,b,c=st.columns(3)
            symbol=a.text_input('US-listed USD ticker',ticker).strip().upper(); horizon=b.selectbox('History',['2y','5y','10y'],index=1); strategy=c.selectbox('Strategy',['Moving-average crossover','RSI','Momentum','Mean reversion','Bollinger Bands','MACD','Buy and hold'])
            a,b,c=st.columns(3); fast=a.number_input('Fast window / RSI period',2,100,14); slow=b.number_input('Slow window / lookback',3,250,50); capital=c.number_input('Starting capital (USD)',100.0,100000000.0,10000.0)
            a,b,c=st.columns(3); fee=a.number_input('Transaction cost (bps per side)',0.0,100.0,5.0); slip=b.number_input('Slippage (bps per side)',0.0,100.0,5.0); rf=c.number_input('Annual risk-free rate (%)',0.0,20.0,4.0)
            split=st.slider('Development history (%)',50,80,70); submitted=st.form_submit_button('Run backtest')
        if submitted: st.session_state['bt8_submitted']=(symbol,horizon,strategy,fast,slow,capital,fee,slip,rf,split)
        if 'bt8_submitted' in st.session_state:
            try:
                sym,hor,method,f,s,cap,fee,slip,rf,split=st.session_state['bt8_submitted']; cost=(fee+slip)/10000
                if not sym or f>=s: raise ValueError('Enter a ticker and use a fast window shorter than the slow window.')
                prices=portfolio_prices([sym,'SPY'],hor); prices.columns=['Asset','Benchmark']; prices=prices.iloc[:-1] # conservatively exclude latest potentially incomplete session
                if len(prices)<s+100 or (prices<=0).any().any(): raise ValueError('Insufficient valid history.')
                result=backtest8(prices,method,f,s,cost); result=result.iloc[s:]; cut=int(len(result)*split/100)
                st.write(f'{sym} | {method} | {result.index[0].date()} to {result.index[-1].date()}')
                for label,frame in [('Development period',result.iloc[:cut]),('Holdout period',result.iloc[cut:])]:
                    st.subheader(label); st.caption(f'{frame.index[0].date()} to {frame.index[-1].date()} | {len(frame)} sessions')
                    returns=frame[['Strategy','Asset','SPY']].copy(); returns.columns=['Strategy','Buy and hold','SPY']; stats=pd.DataFrame({col:metrics8(returns[col],returns['SPY'],rf/100) for col in returns}); st.dataframe(stats.round(3),use_container_width=True)
                    wealth=cap*(1+returns).cumprod(); qt_line(wealth, "Portfolio performance", y_title="Portfolio value"); st.line_chart(100*(wealth/wealth.cummax().clip(lower=cap)-1)); st.write(f'Position changes: {int(frame.Turnover.sum())} | Exposure: {frame.Position.shift(1).mean():.1%}')
                # Completed round trips only; exclude open positions and initial partial trade.
                entries=result.index[(result.Position==1)&(result.Turnover>0)]; exits=result.index[(result.Position==0)&(result.Turnover>0)]; trades=[]
                for entry in entries:
                    later=exits[exits>entry]
                    if len(later):
                        end=later[0]; trades.append({'Entry close':entry,'Exit close':end,'Net return':(1+result.loc[entry:end,'Strategy']).prod()-1})
                st.subheader('Completed trades (combined periods)'); trades=pd.DataFrame(trades)
                if not trades.empty:
                    rr=trades['Net return']; gains=rr[rr>0].sum(); losses=-rr[rr<0].sum(); st.write(f'Win rate: {(rr>0).mean():.1%} | Profit factor (sum of trade returns): {gains/losses:.2f}' if losses>0 else f'Win rate: {(rr>0).mean():.1%} | Profit factor: N/A (no losing trades)'); st.dataframe(trades,use_container_width=True)
                else: st.info('No completed round trips in the displayed history.')
                st.download_button('Download backtest daily results',result.to_csv(),f'{sym}_backtest.csv','text/csv',key='bt8_csv')
                st.caption('Signals use information through close t, execute at close t+1 and earn returns thereafter. Costs apply on position changes; benchmarks are frictionless. Holdout carries the existing position and resets displayed wealth; parameters are user-selected, not automatically optimized. Repeated tuning on holdout invalidates its independence. No taxes, liquidity constraints or survivorship corrections.')
            except Exception as exc: st.warning(f'Backtest unavailable: {exc}')
    except Exception:
        st.error("This research tool could not complete. Check inputs or retry when data is available.")


# V9: personal records are session-local; backups are explicitly user-managed.
import json
import re
import math
from datetime import date


def personal_ledger(records):
    holdings = {}
    realized = 0.0
    for t in records:
        symbol = t['symbol']
        qty, price, fee = (float(t[k]) for k in ('quantity','price','fee'))
        if not re.fullmatch(r'[A-Z0-9][A-Z0-9.\-]{0,14}', symbol) or not all(math.isfinite(x) for x in (qty,price,fee)) or qty <= 0 or price <= 0 or fee < 0:
            raise ValueError('Invalid transaction values.')
        date.fromisoformat(t['date'])
        shares, basis = holdings.get(symbol, (0.,0.))
        if t['side'] == 'Buy':
            shares += qty; basis += qty*price+fee
        elif t['side'] == 'Sell':
            if qty > shares + 1e-9: raise ValueError('Sale exceeds recorded shares.')
            removed = basis * min(qty/shares,1.) if shares else 0.
            realized += qty*price-fee-removed
            shares -= qty; basis -= removed
        else: raise ValueError('Invalid transaction side.')
        holdings[symbol] = (shares,basis) if shares > 1e-9 else (0.,0.)
    return holdings, realized

if page16 == 'Personal Dashboard':
    try:
        st.header('Personal Investment Dashboard')
        st.warning('Use only after verifying private app access. USD securities only. Records live in this session; download a backup before leaving. Backups are unencrypted. No brokerage connection.')
        if not st.checkbox('I have verified private app access; enable personal records for this session', key='private_ack18'):
            st.stop()
        if 'personal9' not in st.session_state:
            st.session_state.personal9 = {'watchlist': [], 'transactions': []}
        book = st.session_state.personal9
        with st.form('personal9_watch_form'):
            watch = st.text_input('Watchlist tickers, comma separated', ', '.join(book['watchlist']))
            if st.form_submit_button('Save watchlist'):
                symbols = list(dict.fromkeys(x.strip().upper() for x in watch.split(',') if x.strip()))
                if len(symbols)>30 or any(not re.fullmatch(r'[A-Z0-9][A-Z0-9.\-]{0,14}', x) for x in symbols): st.error('Enter up to 30 valid tickers.')
                else: book['watchlist'] = symbols
        st.write('Watchlist: ' + (', '.join(book['watchlist']) or 'Empty'))
        with st.form('personal9_trade_form'):
            a,b,c = st.columns(3)
            symbol = a.text_input('Ticker', 'NVDA').strip().upper()
            side = b.selectbox('Transaction', ['Buy','Sell'])
            day = c.date_input('Trade date', max_value=date.today())
            a,b,c = st.columns(3)
            qty = a.number_input('Shares', min_value=0.000001, value=1., format='%.6f')
            price = b.number_input('Price per share (USD)', min_value=0.000001, value=100., format='%.6f')
            fee = c.number_input('Fees (USD)', min_value=0., value=0.)
            if st.form_submit_button('Record transaction'):
                candidate = book['transactions'] + [dict(symbol=symbol,side=side,date=day.isoformat(),quantity=qty,price=price,fee=fee)]
                try:
                    candidate.sort(key=lambda x:x['date'])
                    personal_ledger(candidate)
                    book['transactions'] = candidate
                    st.success('Transaction recorded. Download an updated backup.')
                except ValueError as exc: st.error(str(exc))
        holdings, realized = personal_ledger(book['transactions'])
        st.metric('Realized gain/loss (USD)', f'{realized:,.2f}')
        if st.button('Refresh personal market quotes', key='personal9_quotes'):
            quotes = {}
            for sym in list(dict.fromkeys(book['watchlist']+[s for s,(q,b) in holdings.items() if q>0])):
                try:
                    obj=yf.Ticker(sym); hist=obj.history(period='5d',auto_adjust=False)
                    if obj.fast_info.currency == 'USD' and not hist.empty:
                        p=float(hist.Close.dropna().iloc[-1])
                        if math.isfinite(p) and p>0: quotes[sym]=(p,str(hist.index[-1]))
                except Exception: pass
            st.session_state.personal9_quotes_data=quotes
        quotes=st.session_state.get('personal9_quotes_data',{})
        if book['watchlist']:
            st.dataframe(pd.DataFrame([{'Ticker':s,'Latest price':quotes.get(s,(None,None))[0],'Observation':quotes.get(s,(None,None))[1]} for s in book['watchlist']]),use_container_width=True)
        rows=[]
        for sym,(q,b) in holdings.items():
            if q<=0: continue
            p,stamp=quotes.get(sym,(None,None)); value=q*p if p is not None else None
            rows.append({'Ticker':sym,'Shares':q,'Average cost':b/q,'Cost basis':b,'Price':p,'Quote observation':stamp,'Market value':value,'Unrealized gain':value-b if value is not None else None})
        if rows:
            frame=pd.DataFrame(rows); st.dataframe(frame,use_container_width=True)
            if frame['Market value'].notna().all():
                total=frame['Market value'].sum(); a,b=st.columns(2)
                a.metric('Open holdings value (USD)',f'{total:,.2f}'); b.metric('Unrealized gain/loss (USD)',f"{frame['Unrealized gain'].sum():,.2f}")
                st.plotly_chart(go.Figure(go.Pie(labels=frame.Ticker,values=frame['Market value'],hole=.4)),use_container_width=True)
            else: st.info('Refresh quotes to calculate complete portfolio value. Missing or non-USD quotes are not treated as zero.')
        st.caption('Weighted-average cost for research, not tax reporting. No automatic splits, dividends, cash balances or corporate actions. Quotes may be delayed.')
        st.subheader('Transaction history')
        st.dataframe(pd.DataFrame(book['transactions']),use_container_width=True)
        st.download_button('Download personal backup',json.dumps(book,indent=2,allow_nan=False),'quant-terminal-personal.json','application/json',key='personal9_download')
        upload=st.file_uploader('Restore personal backup',type=['json'],key='personal9_upload')
        if st.button('Replace records from backup',key='personal9_restore',disabled=upload is None):
            try:
                if upload.size>2_000_000: raise ValueError('Backup too large.')
                incoming=json.loads(upload.getvalue()); w=incoming['watchlist']; ts=incoming['transactions']
                if not isinstance(w,list) or len(w)>30 or any(not isinstance(s,str) or not re.fullmatch(r'[A-Z0-9][A-Z0-9.\-]{0,14}',s) for s in w) or not isinstance(ts,list) or len(ts)>5000: raise ValueError('Invalid backup.')
                clean=[{k:t[k] for k in ('symbol','side','date','quantity','price','fee')} for t in ts]
                for t in clean:
                    for k in ('quantity','price','fee'): t[k]=float(t[k])
                clean.sort(key=lambda t:t['date']); personal_ledger(clean)
                st.session_state.personal9={'watchlist':list(dict.fromkeys(w)),'transactions':clean}
                st.session_state.pop('personal9_quotes_data',None); st.rerun()
            except (ValueError,TypeError,KeyError,AttributeError,OverflowError): st.error('Invalid backup; existing records retained.')
        if st.checkbox('Confirm clearing all personal records',key='personal9_confirm_clear') and st.button('Clear personal session',key='personal9_clear'):
            st.session_state.personal9={'watchlist':[],'transactions':[]}; st.session_state.pop('personal9_quotes_data',None); st.rerun()
    except Exception:
        st.error("This research tool could not complete. Check inputs or retry when data is available.")

# V11: public FRED CSV endpoint, no API key required.
from urllib.parse import urlencode
from urllib.request import urlopen
from io import BytesIO

MACRO = {
    'Real GDP': ('GDPC1','Billions of chained dollars','Quarterly',4),
    'CPI': ('CPIAUCSL','Index','Monthly',12),
    'Core CPI': ('CPILFESL','Index','Monthly',12),
    'PCE price index': ('PCEPI','Index','Monthly',12),
    'Effective federal funds rate': ('FEDFUNDS','Percent','Monthly',12),
    'Unemployment rate': ('UNRATE','Percent','Monthly',12),
    'Nonfarm payrolls': ('PAYEMS','Thousands of persons','Monthly',12),
    '2-year Treasury yield': ('DGS2','Percent','Daily',None),
    '10-year Treasury yield': ('DGS10','Percent','Daily',None),
    '10-year minus 2-year spread': ('T10Y2Y','Percentage points','Daily',None),
    'Retail sales': ('RSAFS','Millions of dollars','Monthly',12),
    'Consumer sentiment': ('UMCSENT','Index','Monthly',12),
    'High-yield credit spread': ('BAMLH0A0HYM2','Percentage points','Daily',None),
    'M2 money supply': ('M2SL','Billions of dollars','Monthly',12),
}

@st.cache_data(ttl=3600, max_entries=128, show_spinner=False)
def macro_fetch(code):
    url = 'https://fred.stlouisfed.org/graph/fredgraph.csv?' + urlencode({'id':code})
    with urlopen(url, timeout=20) as response:
        frame = pd.read_csv(BytesIO(response.read(10_000_000)))
    dates = pd.to_datetime(frame.iloc[:,0], errors='coerce')
    values = pd.to_numeric(frame[code], errors='coerce')
    return pd.Series(values.to_numpy(), index=dates, name=code).dropna().sort_index()

def macro_transform(series, mode, frequency, lag):
    if mode == 'Level': return series
    if lag is None: raise ValueError('Growth transformations require monthly or quarterly data.')
    # Preserve missing calendar periods rather than shifting across gaps.
    s = series.resample('MS' if frequency == 'Monthly' else 'QS').last()
    if mode == 'Year-over-year (%)': return s.pct_change(lag, fill_method=None)*100
    if mode == 'Quarterly annualized growth (%)': return ((s/s.shift(1))**4-1)*100
    if mode == 'Period change (percentage points or units)': return s.diff()
    raise ValueError('Unknown transformation')

if page16 == 'Macroeconomic Research':
    try:
        st.header('Macroeconomic Research Lab')
        st.caption('Federal Reserve Economic Data (FRED) | US economy | Observation dates are not release dates; historical data may be revised.')
        with st.form('macro11_form'):
            chosen = st.multiselect('Economic indicators', list(MACRO), default=['Real GDP','CPI','Unemployment rate','Effective federal funds rate','10-year minus 2-year spread'], max_selections=8)
            years = st.selectbox('History (years)', [2,5,10,20], index=2)
            run_macro = st.form_submit_button('Load economic data')
        if run_macro: st.session_state['macro11_selection'] = (chosen,years)
        if 'macro11_selection' in st.session_state:
            selected, span = st.session_state['macro11_selection']
            exports = []
            for label in selected:
                code, units, frequency, lag = MACRO[label]
                try:
                    raw = macro_fetch(code)
                    if raw.empty: raise ValueError('No observations returned')
                except Exception as exc:
                    st.warning(f'{label}: data unavailable ({type(exc).__name__}). Retry later.')
                    continue
                st.subheader(label)
                modes = ['Level']
                if lag is not None:
                    modes += ['Period change (percentage points or units)']
                    if units != 'Percent': modes += ['Year-over-year (%)']
                    if frequency == 'Quarterly': modes += ['Quarterly annualized growth (%)']
                mode = st.selectbox('Transformation', modes, key='macro11_mode_'+code)
                transformed = macro_transform(raw, mode, frequency, lag).dropna()
                cutoff = pd.Timestamp.today().normalize()-pd.DateOffset(years=span)
                shown = transformed.loc[transformed.index >= cutoff]
                if shown.empty:
                    st.info('No observations in selected window.'); continue
                display_units = units if mode == 'Level' else ('%' if '(%)' in mode else ('percentage points' if units == 'Percent' else units))
                a,b,c = st.columns(3)
                a.metric('Latest observation', f'{shown.iloc[-1]:,.2f}')
                b.metric('Observation date', shown.index[-1].strftime('%Y-%m-%d'))
                c.metric('Frequency',frequency)
                fig = go.Figure(go.Scatter(x=shown.index,y=shown.values,mode='lines',line=dict(color='#48d8ae'),name=label))
                if code == 'T10Y2Y' and mode == 'Level':
                    fig.add_hline(y=0,line_dash='dash')
                    st.caption('A negative spread indicates an inverted 10y–2y yield curve; inversion is not a guaranteed recession signal.')
                fig.update_layout(height=330,yaxis_title=display_units,template='quant_terminal')
                st.plotly_chart(fig,use_container_width=True,key='macro11_chart_'+code)
                st.markdown(f'[Source and series notes: FRED {code}](https://fred.stlouisfed.org/series/{code})')
                exports.append(shown.rename('value').to_frame().assign(series=code, transformation=mode, units=display_units))
            if exports:
                output = pd.concat(exports).rename_axis('observation_date').reset_index()
                st.download_button('Download economic observations',output.to_csv(index=False),'macro_observations.csv','text/csv',key='macro11_csv')
            st.info('Latest available revised observations, not point-in-time vintages. Do not use these data directly for historical trading signals without accounting for release dates and revisions.')
    except Exception:
        st.error("This research tool could not complete. Check inputs or retry when data is available.")


# V12: econometrics, with chronological holdout and explicit transformations.
@st.cache_data(ttl=900, max_entries=128, show_spinner=False)
def econ_prices(symbol, span):
    h = yf.Ticker(symbol).history(period=span, auto_adjust=True)
    s = h['Close'].dropna()
    s = s.loc[np.isfinite(s) & (s > 0)].sort_index()
    s.index = pd.DatetimeIndex(s.index).tz_localize(None).normalize()
    # Conservatively exclude today's potentially incomplete session.
    return s.loc[s.index < pd.Timestamp.now(tz='America/New_York').tz_localize(None).normalize()]

if page16 == 'Econometrics & Forecasting':
    try:
        st.header('Econometrics & Forecasting Lab')
        st.caption('Educational statistical models; forecasts are conditional estimates, not trading recommendations. FRED data are revised observations.')
        a,b=st.columns(2)
        method=a.selectbox('Model', ['OLS regression','ADF / ACF / PACF','ARIMA forecast','GARCH(1,1)','Granger causality'])
        source=b.selectbox('Data source',['Stock daily returns (%)','Stock adjusted price','FRED monthly / quarterly'])
        paired_input=method in ['OLS regression','Granger causality']
        fred_choices=[k for k,v in MACRO.items() if v[3] is not None]
        symbol,other,span=ticker,'SPY','5y'
        fred_y,fred_x,transform,years=fred_choices[1],fred_choices[4],'Period change',10
        p,d,q,horizon,lag,train_pct=1,0,1,10,4,80
        with st.form('econ12_form'):
            a,b,c=st.columns(3)
            if source.startswith('Stock'):
                symbol=a.text_input('Dependent ticker',ticker)
                if paired_input: other=b.text_input('Explanatory ticker','SPY')
                span=c.selectbox('Stock history',['2y','5y','10y'],index=1)
            else:
                fred_y=a.selectbox('FRED dependent series',fred_choices,index=1)
                if paired_input: fred_x=b.selectbox('FRED explanatory series',fred_choices,index=4)
                years=c.selectbox('FRED history (years)',[5,10,20],index=1)
                transform=st.selectbox('FRED transformation',['Level','Period change','Year-over-year (%)'],index=1)
            if method=='ARIMA forecast':
                a,b,c=st.columns(3)
                p=a.number_input('AR order p',0,5,1); d=b.number_input('Differencing d',0,2,0); q=c.number_input('MA order q',0,5,1)
                a,b=st.columns(2); horizon=a.slider('Future forecast steps',1,60,10); train_pct=b.slider('Training share (%)',60,90,80)
            elif method=='GARCH(1,1)': horizon=st.slider('Future forecast steps',1,60,10)
            elif method=='Granger causality': lag=st.slider('Granger maximum lag',1,12,4)
            run_econ=st.form_submit_button('Run statistical model',type='primary')
        if run_econ:
            st.session_state['econ12_request'] = (method,source,symbol,other,span,fred_y,fred_x,transform,years,p,d,q,horizon,lag,train_pct)
        if 'econ12_request' in st.session_state and st.session_state['econ12_request'][:2]==(method,source):
            try:
                import statsmodels.api as sm
                from statsmodels.tsa.stattools import adfuller, acf, pacf, grangercausalitytests
                from statsmodels.tsa.arima.model import ARIMA
                from statsmodels.stats.diagnostic import acorr_ljungbox
                method,source,symbol,other,span,fred_y,fred_x,transform,years,p,d,q,horizon,lag,train_pct = st.session_state['econ12_request']
                paired = method in ['OLS regression','Granger causality']
                if source.startswith('Stock'):
                    def load_econ(s):
                        z = econ_prices(s.strip().upper(),span)
                        return z.pct_change(fill_method=None)*100 if source.endswith('(%)') else z
                    y = load_econ(symbol)
                    x = load_econ(other) if paired else None
                    step_label = 'trading sessions'
                else:
                    def load_fred_econ(label):
                        code,units,freq,periods = MACRO[label]
                        z = macro_fetch(code).resample('MS' if freq=='Monthly' else 'QS').last()
                        if transform=='Period change': z=z.diff()
                        elif transform=='Year-over-year (%)': z=z.pct_change(periods,fill_method=None)*100
                        return z.loc[z.index >= pd.Timestamp.today().normalize()-pd.DateOffset(years=years)]
                    if paired and MACRO[fred_y][2]!=MACRO[fred_x][2]: raise ValueError('Choose FRED series with matching frequencies.')
                    y=load_fred_econ(fred_y); x=load_fred_econ(fred_x) if paired else None
                    step_label=MACRO[fred_y][2]+' observations'
                frame=y.rename('y').to_frame()
                if paired: frame=frame.join(x.rename('x'),how='inner')
                frame=frame.replace([np.inf,-np.inf],np.nan).dropna().sort_index()
                if len(frame)<40: raise ValueError('At least 40 aligned observations required.')
                if source.startswith('FRED') and len(frame)!=len(pd.date_range(frame.index[0],frame.index[-1],freq='MS' if MACRO[fred_y][2]=='Monthly' else 'QS')): raise ValueError('Missing calendar periods: choose a more complete series.')
                y=frame.y
                if y.std()==0: raise ValueError('Dependent series is constant.')
                st.caption(f'{len(y)} observations | {y.index[0].date()} to {y.index[-1].date()} | {source} | {step_label}')
                qt_line(y, "Historical observations", y_title=source)
                if method=='OLS regression':
                    if frame.x.std()==0: raise ValueError('Explanatory series is constant.')
                    fit=sm.OLS(y,sm.add_constant(frame.x)).fit(cov_type='HAC',cov_kwds={'maxlags':min(5,len(y)//5)})
                    st.dataframe(pd.DataFrame({'Coefficient':fit.params,'HAC standard error':fit.bse,'t / z statistic':fit.tvalues,'p-value':fit.pvalues,'CI lower':fit.conf_int()[0],'CI upper':fit.conf_int()[1]}),column_config={'p-value':st.column_config.NumberColumn(format='%.2e')})
                    st.write(f'R²: {fit.rsquared:.4f} | Adjusted R²: {fit.rsquared_adj:.4f}')
                    st.plotly_chart(go.Figure([go.Scatter(x=frame.x,y=y,mode='markers',name='Observed'),go.Scatter(x=frame.x.sort_values(),y=fit.fittedvalues.loc[frame.x.sort_values().index],name='Fitted')]),key='econ12_ols')
                    st.caption('Contemporaneous association, not causal evidence. Nonstationary levels can produce spurious regression.')
                elif method=='ADF / ACF / PACF':
                    result=adfuller(y,autolag='AIC')
                    st.metric('ADF statistic',f'{result[0]:.4f}'); st.metric('p-value',f'{result[1]:.2e}')
                    st.write('Reject unit-root null at 5%.' if result[1]<.05 else 'Fail to reject unit-root null at 5%.')
                    st.write('Critical values',result[4]); st.caption(f'ADF with intercept; selected lags: {result[2]}')
                    n=min(30,len(y)//2-1)
                    for label,values in [('ACF',acf(y,nlags=n)),('PACF',pacf(y,nlags=n,method='ywm'))]:
                        fig=go.Figure(go.Bar(x=list(range(len(values))),y=values)); fig.update_layout(title=label,xaxis_title='Lag',yaxis_title='Correlation',height=300); fig.add_hline(y=1.96/np.sqrt(len(y)),line_dash='dash'); fig.add_hline(y=-1.96/np.sqrt(len(y)),line_dash='dash')
                        st.plotly_chart(fig,key='econ12_'+label)
                elif method=='ARIMA forecast':
                    cut=int(len(y)*train_pct/100); train=y.iloc[:cut]; test=y.iloc[cut:]
                    order=(int(p),int(d),int(q))
                    fit=ARIMA(train.to_numpy(),order=order).fit()
                    pred=np.asarray(fit.forecast(len(test))); err=test.to_numpy()-pred
                    a,b,c,e=st.columns(4); a.metric('Training AIC',f'{fit.aic:.2f}'); b.metric('Training BIC',f'{fit.bic:.2f}'); c.metric('Holdout MAE',f'{np.mean(abs(err)):.4f}'); e.metric('Holdout RMSE',f'{np.sqrt(np.mean(err**2)):.4f}')
                    qt_line(pd.DataFrame({'Actual':test,'Fixed-origin forecast':pred},index=test.index), 'Holdout forecast vs actual', y_title=source)
                    full=ARIMA(y.to_numpy(),order=order).fit(); fc=full.get_forecast(int(horizon)); ci=np.asarray(fc.conf_int())
                    out=pd.DataFrame({'Forecast':np.asarray(fc.predicted_mean),'Lower 95%':ci[:,0],'Upper 95%':ci[:,1]},index=pd.RangeIndex(1,int(horizon)+1,name='Future step'))
                    fig=go.Figure(); fig.add_scatter(x=out.index,y=out['Upper 95%'],line=dict(width=0),showlegend=False); fig.add_scatter(x=out.index,y=out['Lower 95%'],fill='tonexty',fillcolor='rgba(97,168,255,0.18)',line=dict(width=0),name='95% prediction interval'); fig.add_scatter(x=out.index,y=out['Forecast'],name='Forecast',line=dict(color='#48d8ae',width=3)); fig.update_layout(title='Forward forecast',xaxis_title='Future step',yaxis_title='Series units'); st.plotly_chart(fig,key='econ16_forecast'); st.dataframe(out)
                    st.dataframe(acorr_ljungbox(fit.resid,lags=[min(20,len(train)//4)],model_df=int(p+q),return_df=True))
                    if not fit.mle_retvals.get('converged',True) or not full.mle_retvals.get('converged',True): st.warning('Optimizer did not converge; do not rely on these estimates.')
                    st.download_button('Download ARIMA forecast',out.to_csv(),'arima_forecast.csv',key='econ12_arima_csv')
                    st.caption('Holdout is a single fixed-origin forecast. Future model refitted on all observations. Intervals are model-based; repeated tuning on holdout invalidates independent evaluation.')
                elif method=='GARCH(1,1)':
                    if source!='Stock daily returns (%)': raise ValueError('GARCH requires stock daily percentage returns.')
                    from arch import arch_model
                    fit=arch_model(y,mean='Constant',vol='GARCH',p=1,q=1,dist='t',rescale=False).fit(disp='off')
                    st.dataframe(pd.DataFrame({'Coefficient':fit.params,'p-value':fit.pvalues}),column_config={'p-value':st.column_config.NumberColumn(format='%.2e')}); st.write(f'AIC: {fit.aic:.2f} | BIC: {fit.bic:.2f}')
                    qt_line(fit.conditional_volatility.rename('Conditional daily volatility (%)'), 'Conditional volatility history', y_title='Daily volatility (%)')
                    variance=fit.forecast(horizon=int(horizon),reindex=False).variance.iloc[-1].to_numpy()
                    out=pd.DataFrame({'Daily volatility (%)':np.sqrt(variance),'Annualized volatility (%)':np.sqrt(variance*252)},index=pd.RangeIndex(1,int(horizon)+1,name='Future session'))
                    qt_line(out[["Annualized volatility (%)"]], "Annualized volatility forecast", y_title="Annualized volatility (%)"); qt_line(out[["Daily volatility (%)"]], "Daily volatility forecast", y_title="Daily volatility (%)"); st.dataframe(out)
                    if fit.convergence_flag: st.warning('GARCH optimization did not converge.')
                    if fit.params['alpha[1]']+fit.params['beta[1]']>=1: st.warning('Estimated variance persistence is at least one; long-run variance may not exist.')
                    st.caption('Full-sample conditional volatility forecast; not an out-of-sample accuracy test.')
                else:
                    if frame.x.std()==0: raise ValueError('Explanatory series is constant.')
                    rows=[]
                    for direction,columns in [('X predicts Y',['y','x']),('Y predicts X',['x','y'])]:
                        results=grangercausalitytests(frame[columns],maxlag=int(lag),)
                        for k,r in results.items():
                            f,pv,*_=r[0]['ssr_ftest']; rows.append((direction,k,f,pv))
                    out=pd.DataFrame(rows,columns=['Direction','Lag','F statistic','p-value']); out['Bonferroni p-value']=np.minimum(out['p-value']*len(out),1)
                    st.dataframe(out,column_config={k:st.column_config.NumberColumn(format='%.2e') for k in ['p-value','Bonferroni p-value']}); st.caption('Predictive precedence, not structural causality. Use stationary series; adjusted p-values account for tested directions and lags.')
                st.download_button('Download model input data',frame.to_csv(),'econometrics_data.csv',key='econ12_data_csv')
            except Exception as exc:
                st.error(f'Model unavailable: {exc}')
    except Exception:
        st.error("This research tool could not complete. Check inputs or retry when data is available.")

# V13: predictive research and current cross-sectional factor screening.
def ml_features13(prices):
    r=prices.pct_change(fill_method=None)
    return pd.DataFrame({'Return 1d':r,'Momentum 5d':prices.pct_change(5),'Momentum 20d':prices.pct_change(20),'Momentum 60d':prices.pct_change(60),'Volatility 20d':r.rolling(20).std()*np.sqrt(252),'Price / SMA50':prices/prices.rolling(50).mean()-1}).replace([np.inf,-np.inf],np.nan)

if page16 == 'Machine Learning & Factor Investing':
    try:
        st.header('Machine Learning & Factor Investing')
        st.caption('Research only. Historical relationships and current factor rankings do not guarantee future returns.')
        mode13=st.radio('Research mode',['Return prediction','Factor screener'],horizontal=True,key='ml13_mode')
        if mode13=='Return prediction':
            with st.form('ml13_predict_form'):
                sym13=st.text_input('Ticker',ticker,key='ml13_ticker').strip().upper()
                span13=st.selectbox('History',['2y','5y','10y'],index=1,key='ml13_span')
                model13=st.selectbox('Model',['Linear regression','Ridge regression','Random forest','Gradient boosting','Logistic regression'],key='ml13_model')
                h13=st.selectbox('Forward return horizon (trading sessions)',[1,5,20],index=1,key='ml13_horizon')
                split13=st.slider('Training share (%)',60,85,75,key='ml13_split')
                run13=st.form_submit_button('Train and evaluate model')
            if run13:
                try:
                    from sklearn.linear_model import LinearRegression,Ridge,LogisticRegression
                    from sklearn.ensemble import RandomForestRegressor,GradientBoostingRegressor
                    from sklearn.pipeline import make_pipeline
                    from sklearn.preprocessing import StandardScaler
                    from sklearn.metrics import mean_absolute_error,mean_squared_error,r2_score,accuracy_score,roc_auc_score,brier_score_loss
                    raw=get_data(sym13,span13).sort_index()
                    if 'Adj Close' not in raw: raise ValueError('Adjusted prices unavailable.')
                    p13=raw['Adj Close'].dropna(); p13=p13[p13>0]
                    features13=ml_features13(p13)
                    target13=p13.shift(-h13)/p13-1
                    frame13=features13.join(target13.rename('target')).dropna()
                    cut13=int(len(frame13)*split13/100)
                    train13=frame13.iloc[:cut13-h13]; test13=frame13.iloc[cut13:]
                    if len(train13)<100 or len(test13)<30: raise ValueError('Insufficient training or holdout observations.')
                    cols13=list(features13.columns); X=train13[cols13]; y=train13.target; Xt=test13[cols13]; yt=test13.target
                    models13={'Linear regression':LinearRegression(),'Ridge regression':Ridge(alpha=10),'Random forest':RandomForestRegressor(n_estimators=150,max_depth=5,min_samples_leaf=10,random_state=42,n_jobs=1),'Gradient boosting':GradientBoostingRegressor(n_estimators=100,max_depth=2,learning_rate=.03,random_state=42),'Logistic regression':LogisticRegression(max_iter=1000)}
                    clf13=model13=='Logistic regression'; estimator13=models13[model13]
                    pipe13=make_pipeline(StandardScaler(),estimator13)
                    pipe13.fit(X,(y>0).astype(int) if clf13 else y)
                    latest13=features13.dropna().tail(1)
                    st.caption(f'Training: {len(X)} observations | Holdout: {len(Xt)} | Purged gap: {h13} sessions | Latest feature date: {latest13.index[-1].date()}')
                    a,b,c=st.columns(3)
                    if clf13:
                        pred=pipe13.predict_proba(Xt)[:,1]; actual=(yt>0).astype(int); base=float((y>0).mean())
                        a.metric('Holdout accuracy',f'{accuracy_score(actual,pred>=.5):.2%}'); b.metric('Brier score',f'{brier_score_loss(actual,pred):.4f}'); c.metric('Baseline Brier',f'{brier_score_loss(actual,np.full(len(actual),base)):.4f}')
                        st.write('ROC AUC:',round(roc_auc_score(actual,pred),4) if actual.nunique()>1 else 'N/A')
                        st.metric('Latest model probability of positive return',f'{pipe13.predict_proba(latest13)[:,1][0]:.2%}')
                        out=pd.DataFrame({'Actual direction':actual,'Predicted probability':pred,'Training base rate':base},index=Xt.index)
                    else:
                        pred=pipe13.predict(Xt); base=float(y.mean())
                        a.metric('Holdout MAE',f'{mean_absolute_error(yt,pred):.2%}'); b.metric('Holdout RMSE',f'{np.sqrt(mean_squared_error(yt,pred)):.2%}'); c.metric('Holdout R²',f'{r2_score(yt,pred):.4f}')
                        st.write(f'Training-mean baseline RMSE: {np.sqrt(mean_squared_error(yt,np.full(len(yt),base))):.2%} | Direction accuracy: {np.mean((pred>0)==(yt.to_numpy()>0)):.2%}')
                        st.metric(f'Latest model estimate ({h13} sessions)',f'{pipe13.predict(latest13)[0]:.2%}')
                        out=pd.DataFrame({'Actual return':yt,'Predicted return':pred,'Training mean baseline':base},index=Xt.index)
                    qt_line(out, "Holdout predictions vs benchmark", percent=True); st.dataframe(out.tail(20))
                    if hasattr(estimator13,'feature_importances_'): importance=estimator13.feature_importances_; label='Tree feature importance'
                    else: importance=np.asarray(estimator13.coef_).ravel(); label='Standardized feature coefficients'
                    qt_bar(pd.Series(importance,index=cols13,name=label).sort_values(), label, horizontal=True); st.caption(label+'; not causal effects.')
                    st.download_button('Download holdout predictions',out.to_csv(),'ml_holdout.csv',key='ml13_download')
                    st.caption('Fixed model trained only on early observations; overlapping forward returns are not independent. No trading simulation or probability calibration. Repeated tuning on holdout compromises evaluation.')
                except Exception as exc: st.error(f'Model unavailable: {exc}')
        else:
            with st.form('ml13_factor_form'):
                universe13=st.text_area('USD equity tickers (comma separated, up to 20)','NVDA, MSFT, AAPL, GOOGL, AMD, AVGO, JPM, XOM',key='ml13_universe')
                factor13=['Momentum','Value','Quality','Low volatility','Size (small-cap tilt)']
                weights13={f:st.slider(f+' weight',0,100,20,key='ml13_weight_'+str(i)) for i,f in enumerate(factor13)}
                screen13=st.form_submit_button('Rank stocks')
            if screen13:
                try:
                    symbols13=list(dict.fromkeys(s.strip().upper() for s in universe13.split(',') if s.strip()))
                    if not 3<=len(symbols13)<=20 or sum(weights13.values())==0: raise ValueError('Enter 3–20 unique tickers and positive total factor weight.')
                    rows13=[]; skipped13=[]
                    for sym in symbols13:
                        try:
                            meta=get_company(sym); raw=get_data(sym,'1y').sort_index(); p=econ_prices(sym,'1y')
                            if meta.get('currency')!='USD' or len(p)<127: raise ValueError('USD currency or sufficient adjusted history unavailable')
                            fi,fb,_=statements(sym)
                            fv=valuation_fields(meta,fi,fb,number(raw['Close'].iloc[-1]))
                            pe=fv['trailingPE']; pb=fv['priceToBook']; roe=fv['returnOnEquity']; cap=fv['marketCap']
                            rows13.append({'Ticker':sym,'Price date':p.index[-1].date(),'Momentum':p.iloc[-1]/p.iloc[-127]-1,'Earnings yield':1/pe if pe is not None and pe>0 else np.nan,'Book yield':1/pb if pb is not None and pb>0 else np.nan,'Quality':roe,'Low volatility':-p.pct_change(fill_method=None).tail(126).std()*np.sqrt(252),'Size (small-cap tilt)':-np.log(cap) if cap is not None and cap>0 else np.nan})
                        except Exception as exc: skipped13.append(f'{sym}: {exc}')
                    if skipped13: st.warning('Excluded: '+'; '.join(skipped13))
                    if not rows13: raise ValueError('No usable stocks.')
                    raw13=pd.DataFrame(rows13).set_index('Ticker'); raw13=raw13.replace([np.inf,-np.inf],np.nan)
                    def z13(s):
                        sd=s.std(ddof=0)
                        return (s-s.mean())/sd if pd.notna(sd) and sd>0 else s.where(s.isna(),0)
                    scores13=pd.DataFrame(index=raw13.index)
                    for f in factor13:
                        if f=='Value': scores13[f]=(z13(raw13['Earnings yield'])+z13(raw13['Book yield']))/2
                        else: scores13[f]=z13(raw13[f])
                    active13=[f for f in factor13 if weights13[f]>0]; complete13=scores13[active13].dropna()
                    if len(complete13)<3:
                        st.dataframe(raw13); st.dataframe(scores13[active13].notna().sum().rename('Stocks with available factor'))
                        raise ValueError('Fewer than three complete stocks. Review coverage above and set unavailable factor weights to zero; no missing values are invented.')
                    rank13=complete13.copy(); rank13['Composite score']=sum(rank13[f]*weights13[f] for f in active13)/sum(weights13.values()); rank13=rank13.sort_values('Composite score',ascending=False); rank13.insert(0,'Rank',range(1,len(rank13)+1))
                    st.dataframe(rank13); qt_bar(rank13['Composite score'].sort_values(), 'Factor composite ranking', horizontal=True); st.subheader('Underlying observations'); st.dataframe(raw13)
                    st.caption('Current snapshot only; positive scores indicate relative factor strength within this universe. Value requires positive P/E and P/B. Quality uses ROE. Low volatility and size favor lower values. Missing active factors exclude stocks; no historical point-in-time fundamentals or factor backtest.')
                    st.download_button('Download factor rankings',rank13.join(raw13,rsuffix=' raw').to_csv(),'factor_rankings.csv',key='ml13_factor_csv')
                except Exception as exc: st.error(f'Screener unavailable: {exc}')
    except Exception:
        st.error("This research tool could not complete. Check inputs or retry when data is available.")

# V14 advanced derivatives: all prices per share, continuous dividend yield.
def tree14(s,k,t,r,q,v,n,put=False,american=False):
    dt=t/n; u=np.exp(v*np.sqrt(dt)); d=1/u; p=(np.exp((r-q)*dt)-d)/(u-d)
    if not 0<=p<=1: raise ValueError('Invalid risk-neutral probability; increase tree steps or volatility.')
    j=np.arange(n+1); spots=s*np.exp((2*j-n)*np.log(u)); sign=-1 if put else 1
    values=np.maximum(sign*(spots-k),0)
    for m in range(n-1,-1,-1):
        values=np.exp(-r*dt)*((1-p)*values[:-1]+p*values[1:])
        if american: values=np.maximum(values,sign*(s*np.exp((2*np.arange(m+1)-m)*np.log(u))-k))
    return float(values[0])

def paths14(s,t,r,q,v,steps,n,model,lam=.5,mu=-.1,jvol=.2,kappa=2.,theta=.04,xi=.3,rho=-.7):
    rng=np.random.default_rng(14); dt=t/steps; log=np.full(n,np.log(s)); var=np.full(n,v*v); sample=[np.full(30,s)]
    for _ in range(steps):
        z=rng.standard_normal(n)
        if model=='Merton':
            count=rng.poisson(lam*dt,n); jump=count*mu+np.sqrt(count)*jvol*rng.standard_normal(n)
            log+=(r-q-lam*np.expm1(mu+jvol*jvol/2)-v*v/2)*dt+v*np.sqrt(dt)*z+jump
        else:
            vp=np.maximum(var,0); log+=(r-q-vp/2)*dt+np.sqrt(vp*dt)*z
            zv=rho*z+np.sqrt(1-rho*rho)*rng.standard_normal(n)
            var+=kappa*(theta-vp)*dt+xi*np.sqrt(vp*dt)*zv
        sample.append(np.exp(log[:30]))
    return np.exp(log),np.array(sample)

if page16 == 'Advanced Derivatives & Volatility':
    try:
        st.subheader('Advanced Derivatives & Volatility')
        st.caption('Educational models, not executable quotes. All premiums per share; rates and dividend yields continuously compounded.')
        mode14=st.selectbox('Research mode',['Binomial tree','Volatility smile / surface','Merton / Heston simulation','Delta hedge','Strategy payoff'],key='adv14_mode')
        if mode14=='Volatility smile / surface':
            if st.button('Load option quotes',key='adv14_load'):
                st.session_state.pop('adv14_quotes',None)
                try:
                    rows=[]; failed=[]
                    expiries=expiries7(ticker)[:8]
                    if not expiries: raise ValueError('Provider returned no option expirations.')
                    for expiry in expiries:
                        try: calls,puts=chain7(ticker,expiry)
                        except Exception: failed.append(expiry); continue
                        for kind,chain in [('Call',calls),('Put',puts)]:
                            for _,a in chain.iterrows():
                                bid,ask,iv=a.get('bid'),a.get('ask'),a.get('impliedVolatility')
                                if all(np.isfinite(number(x)) for x in [bid,ask,iv,a.get('strike')]) and 0<bid<=ask and .005<iv<5 and a['strike']>0:
                                    rows.append({'Expiry':expiry,'Strike':float(a['strike']),'Type':kind,'IV (%)':100*iv,'Bid':bid,'Ask':ask})
                    if failed: st.warning('Unavailable expirations: '+', '.join(failed))
                    if not rows: raise ValueError('No option quotes passed bid, ask and IV validation. Try another ticker or refresh market data. No synthetic quotes substituted.')
                    st.session_state['adv14_quotes']=(ticker,pd.DataFrame(rows))
                except Exception as exc: st.error(str(exc))
            saved=st.session_state.get('adv14_quotes')
            if saved and saved[0]==ticker:
                quotes=saved[1]; kind=st.radio('Option type',['Call','Put'],key='adv14_kind'); data=quotes[quotes.Type==kind]
                st.markdown('### Implied volatility surface')
                spot=float(current)
                a,b,c=st.columns(3)
                band=a.slider('Strike range around spot (%)',10,100,30,5,key='adv141_band')
                spread=b.slider('Maximum bid–ask spread (%)',5,100,35,5,key='adv141_spread')
                show_points=c.checkbox('Show observed quotes',False,key='adv141_points')
                data=data.copy()
                data['Days']=(pd.to_datetime(data.Expiry)-pd.Timestamp.today().normalize()).dt.days
                data['Spread (%)']=100*(data.Ask-data.Bid)/((data.Ask+data.Bid)/2)
                data=data[(data.Strike>=spot*(1-band/100)) & (data.Strike<=spot*(1+band/100)) & (data.Days>0) & (data['Spread (%)']<=spread)]
                st.caption(f'{len(data)} filtered quotes · Spot ${spot:,.2f} · {data.Expiry.nunique()} expirations')
                if not data.empty:
                    from scipy.interpolate import griddata
                    pts=data.groupby(['Strike','Days'],as_index=False)['IV (%)'].median()
                    x=pts.Strike.to_numpy(); y=pts.Days.to_numpy(); z=pts['IV (%)'].to_numpy()
                    fig=go.Figure()
                    colors=[[0,'#164E9B'],[.25,'#16B8D4'],[.5,'#39D353'],[.75,'#E9E83C'],[1,'#F49A45']]
                    surface_ok=False
                    if len(pts)>=3 and np.linalg.matrix_rank(np.column_stack([x-x.mean(),y-y.mean()]))==2:
                        gx=np.linspace(x.min(),x.max(),45); gy=np.linspace(y.min(),y.max(),35)
                        xx,yy=np.meshgrid(gx,gy)
                        zz=griddata((x,y),z,(xx,yy),method='linear',rescale=True)
                        if np.isfinite(zz).any():
                            surface_ok=True
                            fig.add_trace(go.Surface(x=gx,y=gy,z=zz,colorscale=colors,connectgaps=False,colorbar=dict(title='IV %',thickness=16),hovertemplate='Strike $%{x:.2f}<br>Days %{y:.1f}<br>Interpolated IV %{z:.2f}%<extra></extra>',lighting=dict(ambient=.85,diffuse=.65,specular=.08,roughness=.9)))
                            for i in range(0,len(gy),3):
                                fig.add_trace(go.Scatter3d(x=gx,y=np.full(len(gx),gy[i]),z=zz[i,:],mode='lines',line=dict(color='#263542',width=2),hoverinfo='skip',showlegend=False))
                            for j in range(0,len(gx),4):
                                fig.add_trace(go.Scatter3d(x=np.full(len(gy),gx[j]),y=gy,z=zz[:,j],mode='lines',line=dict(color='#263542',width=2),hoverinfo='skip',showlegend=False))
                    if show_points or not surface_ok:
                        fig.add_trace(go.Scatter3d(x=x,y=y,z=z,mode='markers',name='Observed IV',marker=dict(size=3,color='#E6EBF2' if surface_ok else z,colorscale=colors,showscale=not surface_ok),hovertemplate='Strike $%{x:.2f}<br>Days %{y}<br>Observed IV %{z:.2f}%<extra></extra>'))
                    if not surface_ok: st.warning('Insufficient strike and expiration coverage for interpolation; showing observed quotes instead.')
                    axis=dict(backgroundcolor='#171C23',gridcolor='#35404D',showbackground=True,zerolinecolor='#35404D')
                    fig.update_layout(template='quant_terminal',height=720,margin=dict(l=0,r=0,t=25,b=0),paper_bgcolor='#101317',scene=dict(domain=dict(x=[0,1],y=[0,1]),xaxis=dict(title='Strike ($)',**axis),yaxis=dict(title='Days to expiration',**axis),zaxis=dict(title='Implied volatility (%)',**axis),aspectmode='manual',aspectratio=dict(x=1.65,y=1.25,z=.9),camera=dict(eye=dict(x=1.5,y=-1.65,z=1.05))),showlegend=False)
                    st.plotly_chart(fig,use_container_width=True,key='adv141_surface')
                    st.caption('Linear interpolation inside the observed quote hull only. Blank regions have insufficient coverage. Not an arbitrage-free fitted surface.')
                    st.markdown('### Volatility smile by expiration')
                    fig=go.Figure()
                    for expiry,g in data.groupby('Expiry'):
                        g=g.sort_values('Strike'); fig.add_scatter(x=g.Strike,y=g['IV (%)'],name=expiry,mode='lines+markers',marker=dict(size=4))
                    fig.add_vline(x=spot,line_dash='dash',line_color='#48d8ae')
                    fig.update_layout(template='quant_terminal',height=420,margin=dict(l=20,r=20,t=20,b=20),xaxis_title='Strike ($)',yaxis_title='Vendor implied volatility (%)'); st.plotly_chart(fig,use_container_width=True,key='adv141_smile')
                    with st.expander('Filtered market quotes'):
                        st.dataframe(data)
                        st.download_button('Export quotes',data.to_csv(index=False),'volatility_quotes.csv',key='adv14_csv')
                else: st.warning('No quotes pass the filters. Widen the strike range or bid–ask spread limit.')
                st.caption('Vendor IV, not recalculated from midpoint. Quotes may be stale; short-dated and illiquid contracts can have extreme IV.')
        else:
            with st.form('adv14_form'):
                a,b,c=st.columns(3); s=a.number_input('Spot',.01,1000000.,max(.01,float(current)),key='adv14_s_'+ticker); k=b.number_input('Strike',.01,1000000.,max(.01,float(current)),key='adv14_k_'+ticker); days=c.number_input('Days to expiry',1,1825,90,key='adv14_days')
                a,b,c=st.columns(3); r=a.number_input('Rate (%)',-10.,30.,4.,key='adv14_r')/100; q=b.number_input('Dividend yield (%)',0.,30.,0.,key='adv14_q')/100; v=c.number_input('Volatility (%)',1.,200.,30.,key='adv14_v')/100
                put=st.radio('Option type',['Call','Put'],horizontal=True,key='adv14_put')=='Put'
                if mode14=='Binomial tree': n=st.slider('Tree steps',50,1000,300,key='adv14_n')
                elif mode14=='Merton / Heston simulation':
                    model=st.radio('Process',['Merton','Heston'],key='adv14_model'); n=st.slider('Paths',2000,30000,10000,1000,key='adv14_paths'); steps=st.slider('Time steps',50,500,200,key='adv14_steps')
                    if model=='Merton':
                        lam=st.number_input('Jumps per year',0.,10.,.5); mu=st.number_input('Mean log jump',-1.,1.,-.1); jvol=st.number_input('Jump volatility',0.,1.,.2)
                    else:
                        kappa=st.number_input('Mean reversion',.01,10.,2.); theta=st.number_input('Long-run volatility (%)',1.,150.,20.)/100; xi=st.number_input('Volatility of variance',.01,2.,.3); rho=st.slider('Spot/variance correlation',-.99,.99,-.7)
                elif mode14=='Delta hedge': contracts=st.number_input('Signed option contracts (negative = short)',-10000,10000,-1); multiplier=st.number_input('Shares per contract',1,1000,100)
                else:
                    strategy=st.selectbox('Strategy',['Bull call spread','Bear put spread','Long straddle','Long strangle','Iron condor']); width=st.slider('Strike spacing (%)',1,40,10)/100
                run=st.form_submit_button('Run analysis')
            if run:
                try:
                    t=days/365; kind=int(put); bs=bs7(s,k,t,r,q,v)[kind]
                    if mode14=='Binomial tree':
                        eu=tree14(s,k,t,r,q,v,n,put); am=tree14(s,k,t,r,q,v,n,put,True); a,b,c=st.columns(3); a.metric('European tree',f'{eu:.4f}'); b.metric('American tree',f'{am:.4f}'); c.metric('Black-Scholes',f'{bs:.4f}'); st.write('Early exercise premium:',round(am-eu,6)); st.line_chart(pd.DataFrame({'European':[tree14(s,k,t,r,q,v,i,put) for i in [50,100,200,400,800]],'American':[tree14(s,k,t,r,q,v,i,put,True) for i in [50,100,200,400,800]]},index=[50,100,200,400,800]))
                    elif mode14=='Merton / Heston simulation':
                        args=dict(lam=lam,mu=mu,jvol=jvol) if model=='Merton' else dict(kappa=kappa,theta=theta**2,xi=xi,rho=rho)
                        terminal,sample=paths14(s,t,r,q,v,steps,n,model,**args); payoff=np.exp(-r*t)*np.maximum((k-terminal) if put else (terminal-k),0); price=payoff.mean(); se=payoff.std(ddof=1)/np.sqrt(n); st.metric('Simulated European premium',f'{price:.4f}'); st.write(f'95% Monte Carlo interval: {price-1.96*se:.4f} to {price+1.96*se:.4f}; Black-Scholes: {bs:.4f}'); qt_line(pd.DataFrame(sample,index=np.linspace(0,days,steps+1)), 'Simulated underlying paths', x_title='Days', y_title='Underlying price', paths=True); st.caption('Risk-neutral simulation; Heston uses full-truncation Euler. Interval excludes discretization and parameter uncertainty. Parameters are hypothetical, not calibrated.')
                    elif mode14=='Delta hedge':
                        delta=bs7(s,k,t,r,q,v)[2][kind][0]; shares=-contracts*multiplier*delta; st.metric('Stock shares to offset delta',f'{shares:.2f}'); st.write(f'Option delta: {delta:.4f}'); grid=np.linspace(.8*s,1.2*s,101); unhedged=np.array([(bs7(x,k,t,r,q,v)[kind]-bs)*contracts*multiplier for x in grid]); qt_line(pd.DataFrame({'Unhedged':unhedged,'Delta hedged':unhedged+shares*(grid-s)},index=grid), 'Hedged vs unhedged P/L', x_title='Underlying price', y_title='Position P/L'); st.caption('Instantaneous spot shock with time and volatility held constant; excludes financing, costs and rebalancing.')
                    else:
                        lo=k*(1-width); hi=k*(1+width); legs={'Bull call spread':[(0,k,1),(0,hi,-1)],'Bear put spread':[(1,k,1),(1,lo,-1)],'Long straddle':[(0,k,1),(1,k,1)],'Long strangle':[(0,hi,1),(1,lo,1)],'Iron condor':[(1,k*(1-2*width),1),(1,lo,-1),(0,hi,-1),(0,k*(1+2*width),1)]}[strategy]; premium=sum(qty*bs7(s,strike,t,r,q,v)[typ] for typ,strike,qty in legs); grid=np.unique(np.r_[np.linspace(0,max(s,k)*2,301),[strike for _,strike,_ in legs]]); pnl=sum(qty*np.maximum((strike-grid) if typ else (grid-strike),0) for typ,strike,qty in legs)-premium; st.metric('Net premium (debit positive)',f'{premium:.4f}'); st.dataframe(pd.DataFrame(legs,columns=['Type (0 call, 1 put)','Strike','Signed quantity'])); qt_line(pd.DataFrame({'Expiration P/L':pnl},index=grid), 'Strategy expiration P/L', x_title='Underlying price', y_title='P/L per share'); st.caption('Theoretical European premiums at flat volatility; expiration payoff excludes fees, financing and early assignment. Chart range is not a bound on potential profit.')
                except Exception as exc: st.error(f'Analysis unavailable: {exc}')
    except Exception:
        st.error("This research tool could not complete. Check inputs or retry when data is available.")

# V15: consolidated research report, independent of other tab widget state.
def report_dcf15(fcf, growth, wacc, terminal, net_debt, shares):
    if not all(np.isfinite(x) for x in [fcf,growth,wacc,terminal,net_debt,shares]) or fcf <= 0 or shares <= 0 or wacc <= terminal:
        return np.nan
    flows = [fcf*(1+growth)**i for i in range(1,6)]
    ev = sum(x/(1+wacc)**i for i,x in enumerate(flows,1)) + flows[-1]*(1+terminal)/(wacc-terminal)/(1+wacc)**5
    return (ev-net_debt)/shares

if page16 == 'Automated Research Reports':
    try:
        st.header('Automated Equity Research')
        st.caption('On-demand research report | USD comparisons only | Educational analysis, not investment advice.')
        with st.form('report15_form'):
            sym15=st.text_input('Company ticker',ticker).strip().upper()
            peers15=st.text_input('Comparable tickers (comma separated)','MSFT, AMD, AVGO')
            a,b,c=st.columns(3)
            growth15=a.number_input('FCFF growth (%)',-30.,50.,8.,key='rep15_g')/100
            wacc15=b.number_input('WACC (%)',1.,40.,10.,key='rep15_w')/100
            terminal15=c.number_input('Terminal growth (%)',-5.,8.,2.5,key='rep15_t')/100
            run15=st.form_submit_button('Generate research report')
        if run15:
            st.session_state.pop('report15_result',None)
            try:
                with st.spinner('Gathering market and financial data...'):
                    if not sym15 or wacc15<=terminal15: raise ValueError('Enter a ticker and WACC greater than terminal growth.')
                    meta=get_company(sym15); p=econ_prices(sym15,'1y'); bench=econ_prices('SPY','1y')
                    if len(p)<60: raise ValueError('Insufficient completed daily observations.')
                    r=p.pct_change(fill_method=None).dropna(); paired=pd.concat([r,bench.pct_change(fill_method=None)],axis=1).dropna(); paired.columns=['stock','market']
                    beta=ratio(paired.cov().iloc[0,1],paired.market.var()) if len(paired)>30 else np.nan
                    vol=r.std()*np.sqrt(252); dd=(p/p.cummax()-1).min(); var=-r.quantile(.05)
                    ret=p.iloc[-1]/p.iloc[0]-1; sma=p.tail(50).mean(); d=p.diff(); gain=d.clip(lower=0).tail(14).mean(); loss=-d.clip(upper=0).tail(14).mean(); rsi=100-100/(1+gain/loss) if loss>0 else (100 if gain>0 else 50)
                    fmt15=lambda x: f'{x:,.2f}' if np.isfinite(number(x)) else 'Unavailable'
                    pct15=lambda x: f'{x:.2%}' if np.isfinite(number(x)) else 'Unavailable'
                    lines=[f'# {sym15} | Equity Research Report',f'Generated UTC: {pd.Timestamp.now(tz="UTC").isoformat()}',f'Latest completed price observation: {p.index[-1].date()}', '## Executive summary',f'- Adjusted-price total return over available one-year history: {pct15(ret)}.',f'- Annualized historical volatility: {pct15(vol)}.',f'- Price is {"above" if p.iloc[-1]>sma else "at or below"} its 50-session moving average.', '## Company overview',f'Company: {meta.get("longName",sym15)}',f'Industry: {meta.get("industry","Unavailable")}',f'Quote currency: {meta.get("currency","Unavailable")}',f'Market capitalization (quote currency): {fmt15(meta.get("marketCap"))}', '## Fundamentals']
                    fi,fb,_=statements(sym15)
                    quote15=get_data(sym15,'1mo')
                    fv=valuation_fields(meta,fi,fb,number(quote15['Close'].iloc[-1]) if not quote15.empty else np.nan)
                    report_meta=dict(meta)
                    for key,value in fv.items():
                        if not np.isfinite(number(report_meta.get(key))): report_meta[key]=value
                    for key,names in [('totalRevenue',('Total Revenue','Operating Revenue')),('netIncomeToCommon',('Net Income Common Stockholders','Net Income'))]:
                        if not np.isfinite(number(report_meta.get(key))): report_meta[key]=item(fi,*names)
                    lines.append('Fundamentals use provider values or latest annual statement estimates; periods may differ.')
                    for label,key in [('Revenue','totalRevenue'),('Net income','netIncomeToCommon'),('ROE','returnOnEquity'),('Profit margin','profitMargins'),('Trailing P/E','trailingPE'),('Price/book','priceToBook')]:
                        lines.append(f'- {label}: '+(pct15(number(report_meta.get(key))) if key in ['returnOnEquity','profitMargins'] else fmt15(report_meta.get(key))))
                    if sec_agent():
                        sf,cik=sec_annual(sym15)
                        if cik and not sf[0].empty:
                            lines += ['## SEC annual filing cross-check',f'Source: https://www.sec.gov/edgar/browse/?CIK={cik} | USD annual facts; separate from vendor estimates.']
                            for label in ['Total Revenue','Net Income','Operating Income']:
                                row=sf[0].loc[label].dropna() if label in sf[0].index else pd.Series(dtype=float)
                                if not row.empty: lines.append(f'- {label}: {fmt15(row.iloc[0])} USD (fiscal end {row.index[0].date()})')
                        else: lines.append('SEC annual facts unavailable.')
                    lines+=['## Market and technical analysis',f'- SPY available-period adjusted return: {pct15(bench.iloc[-1]/bench.iloc[0]-1) if len(bench)>1 else "Unavailable"} (USD benchmark; periods may differ).',f'- 50-session adjusted-price SMA: {fmt15(sma)}',f'- 14-session simple RSI: {fmt15(rsi)}','## Risk assessment',f'- Beta versus SPY (daily local-currency returns, not FX adjusted): {fmt15(beta)}',f'- Maximum drawdown: {pct15(dd)}',f'- Historical 95% one-day VaR (loss fraction): {pct15(var)}; not a maximum loss.','## Intrinsic valuation']
                    val=np.nan
                    try:
                        inc,bal,cf=statements(sym15)
                        ebit=item(inc,'EBIT','Operating Income'); tax=item(inc,'Tax Provision'); pretax=item(inc,'Pretax Income'); rate=ratio(tax,pretax)
                        da=item(cf,'Depreciation And Amortization','Depreciation Amortization Depletion'); capex=item(cf,'Capital Expenditure'); wc=item(cf,'Change In Working Capital'); debt=item(bal,'Total Debt'); cash=item(bal,'Cash Cash Equivalents And Short Term Investments','Cash And Cash Equivalents'); shares=number(meta.get('sharesOutstanding'))
                        # Cash-flow statement working-capital change is signed cash impact.
                        fcf=ebit*(1-rate)+da-abs(capex)+wc
                        if meta.get('currency')=='USD' and meta.get('financialCurrency')=='USD' and np.isfinite(rate) and 0<=rate<=1 and all(not f.empty for f in [inc,bal,cf]) and inc.columns[0]==bal.columns[0]==cf.columns[0] and meta.get('sector')!='Financial Services':
                            val=report_dcf15(fcf,growth15,wacc15,terminal15,debt-cash,shares)
                        lines += [f'- Latest annual FCFF estimate: {fmt15(fcf)} (financial reporting currency).',f'- Five-year DCF value per share (USD): {fmt15(val)}',f'- Growth {growth15:.1%}; WACC {wacc15:.1%}; terminal growth {terminal15:.1%}.', '- FCFF = EBIT after effective tax + D&A − capex + signed working-capital cash impact. Net debt deducted; other equity adjustments omitted. Not suitable for financial firms. Missing inputs or mismatched fiscal dates suppress valuation.']
                    except Exception: lines.append('Annual statements unavailable; DCF omitted.')
                    lines+=['## Relative valuation','Provider multiples or annual-statement estimates; peer comparability and periods must be reviewed.']
                    rows=[]
                    for s15 in list(dict.fromkeys([sym15]+[x.strip().upper() for x in peers15.split(',') if x.strip()]))[:9]:
                        try:
                            m=get_company(s15); pi,pb,_=statements(s15); ph=get_data(s15,'1mo'); vv=valuation_fields(m,pi,pb,number(ph['Close'].iloc[-1]) if not ph.empty else np.nan); rows.append({'Ticker':s15,'Sector':m.get('sector','Unknown'),'P/E':vv['trailingPE'],'P/B':vv['priceToBook'],'EV/EBITDA':vv['enterpriseToEbitda']})
                        except Exception: lines.append(f'- {s15}: peer data unavailable.')
                    for row in rows: lines.append('- '+row['Ticker']+' | '+row['Sector']+' | '+', '.join(f'{k}: {fmt15(row[k])}' for k in ['P/E','P/B','EV/EBITDA']))
                    lines+=['## Macro context']
                    for code,label in [('DGS10','10-year Treasury yield'),('UNRATE','Unemployment rate'),('T10Y2Y','10Y–2Y spread')]:
                        try:
                            series=macro_fetch(code); lines.append(f'- {label}: {series.iloc[-1]:.2f} percentage points or percent as applicable ({series.index[-1].date()}); https://fred.stlouisfed.org/series/{code}')
                        except Exception: lines.append(f'- {label}: unavailable.')
                    lines+=['## Recent headlines (not verified explanations of price moves)']
                    try:
                        for article in (get_news(sym15) or [])[:5]:
                            content=article.get('content',article); title=content.get('title'); url=(content.get('canonicalUrl') or {}).get('url') or content.get('link',''); date=content.get('pubDate','')
                            if title: lines.append(f'- {title} | {date} | {url}')
                    except Exception: lines.append('Headlines unavailable.')
                    lines+=['## Investment thesis and risks',f'- Historical trend: {"positive" if ret>0 else "non-positive"} over the sampled period.',f'- Historical downside: drawdown {pct15(dd)}; future losses can be larger.', '- Validate competitive position, earnings sustainability, debt obligations and valuation assumptions before forming an investment thesis.', '- No automated buy/sell rating. GARCH, machine learning and options models remain separate research tools.', '## Sources and limitations',f'- Yahoo Finance: https://finance.yahoo.com/quote/{sym15}/ (vendor data may be delayed or incomplete).','- FRED: revised macro observations, not point-in-time data.','- Adjusted historical prices may differ from current quoted prices. DCF is a simplified scenario, not a target price. No guarantee of accuracy or future performance.']
                    st.session_state['report15_result']=(sym15,'\n\n'.join(lines),pd.DataFrame(rows),p)
            except Exception as exc: st.error(f'Report unavailable: {exc}')
        if 'report15_result' in st.session_state:
            rs,body,table,prices=st.session_state['report15_result']
            st.subheader(f'{rs} | Research report')
            try:
                st.download_button('Download professional report (.pdf)',research_pdf20(rs,body),file_name=f'{rs}_research.pdf',mime='application/pdf',key='rep20_pdf')
            except Exception:
                st.warning('PDF export unavailable; Markdown export remains available.')
            st.download_button('Download research report (.md)',body,file_name=f'{rs}_research.md',mime='text/markdown',key='rep15_dl')
            st.download_button('Download peer multiples (.csv)',table.to_csv(index=False),file_name=f'{rs}_peers.csv',mime='text/csv',key='rep15_csv')
            qt_line(prices.rename('Adjusted close'), 'Adjusted price history', y_title='Adjusted price')
            st.markdown('### Research brief')
            blocks=body.split('\n\n## ')
            st.markdown(blocks[0])
            sections={part.split('\n',1)[0]:part.split('\n',1)[1].strip() for part in blocks[1:] if '\n' in part}
            for heading in ['Executive summary','Company overview']:
                if heading in sections:
                    with st.container(border=True):
                        st.subheader(heading); st.markdown(sections.pop(heading))
            if not table.empty:
                st.subheader('Peer valuation snapshot'); st.dataframe(table, hide_index=True, use_container_width=True)
            for heading, content in sections.items():
                with st.expander(heading, expanded=heading in ['Fundamentals','Risk assessment','Intrinsic valuation']):
                    st.markdown(content)
    except Exception:
        st.error("This research tool could not complete. Check inputs or retry when data is available.")

st.divider()

st.caption(
    "AXIOM RESEARCH V20.2 | "
    "Independent Financial Research Platform | "
    "Data provided through Yahoo Finance, FRED and optional SEC EDGAR"
)