"""Morning market monitor — single-file BQuant implementation (reconstructed).

BQuant notebook: from morning_monitor import run; run()
Local demo: python morning_monitor.py --demo
Historical dates: python morning_monitor.py --date 2026-12-11 --close 5pm
No Bloomberg data is accessed in demo mode. All demo data are synthetic.
Daily BQL PX_LAST is NOT assumed to be a verified 3pm/5pm snapshot.
Supply an entitled intraday snapshot provider to produce exact-time rates closes.
"""
from __future__ import annotations
import argparse
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import warnings
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

RATES = {1:'USGG1YR Index',2:'USGG2YR Index',3:'USGG3YR Index',5:'USGG5YR Index',7:'USGG7YR Index',10:'USGG10YR Index',20:'USGG20YR Index',30:'USGG30YR Index'}
# Review tickers and pricing conventions against your terminal before production.
CROSS = {'S&P 500':('SPX Index','pct'),'Nasdaq 100':('NDX Index','pct'),'Dow':('INDU Index','pct'),'VIX':('VIX Index','pt'),'DXY':('DXY Index','pct'),'USDJPY':('USDJPY Curncy','pct'),'WTI':('CL1 Comdty','pct'),'Gold':('XAU Curncy','pct')}
SECTORS = {'Comm. Services':'S5TELS Index','Cons. Disc.':'S5COND Index','Cons. Staples':'S5CONS Index','Energy':'S5ENRS Index','Financials':'S5FINL Index','Health Care':'S5HLTH Index','Industrials':'S5INDU Index','Technology':'S5INFT Index','Materials':'S5MATR Index','Real Estate':'S5RLST Index','Utilities':'S5UTIL Index'}
UP, DOWN, MUTED, INK = '#087D58','#C54B49','#A0A8B2','#172533'
NY = ZoneInfo('America/New_York')

def session_dates(date=None, *, calendar='XNYS'):
    """Default: prior completed New York calendar day session. Explicit dates must be sessions.
    XNYS is an equity-calendar proxy, not a SIFMA/UST calendar. Inject dates via run(sessions=...).
    """
    import exchange_calendars as xc
    cal = xc.get_calendar(calendar)
    today = datetime.now(NY).date()
    end = pd.Timestamp(date if date else today-timedelta(days=1))
    sessions = cal.sessions_in_range(end-pd.Timedelta(days=21), end)
    if len(sessions)<2: raise ValueError('Insufficient calendar sessions')
    current = pd.Timestamp(sessions[-1]).date()
    if date and current != end.date(): raise ValueError(f'{end.date()} is not a {calendar} session')
    return pd.Timestamp(sessions[-2]).date(), current

def bql_daily(tickers, dates):
    import bql
    bq = bql.Service()
    field = bq.data.px_last(dates=bq.func.range(str(dates[0]),str(dates[1])))
    df = bq.execute(bql.Request(list(tickers), {'px_last':field}))[0].df().reset_index()
    required = {'ID','DATE','px_last'}
    if not required.issubset(df.columns): raise ValueError(f'Unexpected BQL schema: {list(df.columns)}')
    df['DATE'] = pd.to_datetime(df['DATE']).dt.date
    df['px_last'] = pd.to_numeric(df['px_last'], errors='coerce')
    if df.duplicated(['DATE','ID']).any(): raise ValueError('Duplicate BQL observations; inspect source')
    return df.pivot(index='DATE', columns='ID', values='px_last').reindex(index=list(dates),columns=list(tickers))

def demo_daily(tickers, dates):
    rng = np.random.default_rng(126)
    result = pd.DataFrame(index=list(dates),columns=list(tickers),dtype=float)
    for tenor,ticker in RATES.items():
        old=3.45 + 0.24*np.log(tenor)
        result[ticker]=[old,old+rng.normal(0,0.045)]
    for ticker in set(tickers)-set(RATES.values()):
        old=rng.uniform(25,5000)
        result[ticker]=[old,old*(1+rng.normal(0,0.008))]
    return result

def colors(values):
    return [UP if v>0 else DOWN if v<0 else MUTED for v in values]

def style(fig, width, height):
    fig.update_layout(template='plotly_white',width=width,height=height,font=dict(family='Arial',size=12,color=INK),margin=dict(l=52,r=52,t=52,b=42),paper_bgcolor='white',plot_bgcolor='white',hovermode='closest')
    return fig

def curve_figure(data, dates, basis):
    t=list(RATES); tickers=list(RATES.values()); x=[f'{n}Y' for n in t]
    old=data.loc[dates[0],tickers].to_numpy(dtype=float); new=data.loc[dates[1],tickers].to_numpy(dtype=float)
    bp=(new-old)*100
    fig=make_subplots(specs=[[{'secondary_y':True}]])
    fig.add_trace(go.Bar(x=x,y=bp,name='Δ bp',marker_color=colors(bp),opacity=.32,hovertemplate='%{x}: %{y:+.1f}bp<extra></extra>'),secondary_y=True)
    fig.add_trace(go.Scatter(x=x,y=old,mode='lines+markers',name=str(dates[0]),line=dict(color=MUTED,width=1.5)),secondary_y=False)
    fig.add_trace(go.Scatter(x=x,y=new,mode='lines+markers',name=str(dates[1]),line=dict(color=INK,width=2.5),marker=dict(size=6)),secondary_y=False)
    valid=np.abs(bp[np.isfinite(bp)])
    lim=max(5,float(valid.max())*1.35) if len(valid) else 5
    style(fig,800,480)
    fig.update_layout(title=dict(text=f'UST Curve · {basis}',x=.04),legend=dict(orientation='h',x=0,y=1.02,xanchor='left',yanchor='bottom'),margin=dict(l=55,r=55,t=80,b=40),bargap=.42)
    fig.update_yaxes(title_text='Yield (%)',gridcolor='#E8EBEF',secondary_y=False,tickformat='.2f')
    fig.update_yaxes(title_text='Δ bp',range=[-lim,lim],showgrid=False,zeroline=False,secondary_y=True)
    fig.update_xaxes(showgrid=False)
    return fig

def market_figure(data,dates):
    old,new=data.loc[dates[0]],data.loc[dates[1]]
    names=[]; lasts=[]; changes=[]; cc=[]
    for name,(ticker,kind) in CROSS.items():
        a,b=old[ticker],new[ticker]; change=(b/a-1)*100 if kind=='pct' and a else b-a if kind=='pt' else np.nan
        names.append(name); lasts.append(f'{b:,.2f}' if pd.notna(b) else 'N/A'); changes.append((f'{change:+.2f}'+('%' if kind=='pct' else ' pt')) if pd.notna(change) else 'N/A'); cc.append(UP if change>0 else DOWN if change<0 else MUTED)
    sector=pd.Series({name:(new[ticker]/old[ticker]-1)*100 if pd.notna(old[ticker]) and old[ticker]!=0 else np.nan for name,ticker in SECTORS.items()}).sort_values()
    fig=make_subplots(rows=1,cols=2,specs=[[{'type':'table'},{'type':'xy'}]],column_widths=[.43,.57],horizontal_spacing=.16,subplot_titles=['Cross Asset','SPX Sectors'])
    fig.add_trace(go.Table(header=dict(values=['Asset','Close','Δ'],fill_color='#E9EDF1',align=['left','right','right'],font=dict(color=INK,size=12)),cells=dict(values=[names,lasts,changes],align=['left','right','right'],fill_color='white',font=dict(color=[[INK]*len(names),[INK]*len(names),cc],size=12),height=29)),row=1,col=1)
    fig.add_trace(go.Bar(x=sector.values,y=sector.index,orientation='h',marker_color=colors(sector.values),showlegend=False,hovertemplate='%{y}: %{x:+.2f}%<extra></extra>'),row=1,col=2)
    style(fig,1000,420); fig.update_xaxes(ticksuffix='%',gridcolor='#E8EBEF',zerolinecolor=MUTED,row=1,col=2); fig.update_yaxes(showgrid=False,row=1,col=2)
    return fig

def run(date=None, close='5pm', *, demo=False, snapshot_provider=None, sessions=None, output_dir='morning_output', show=True):
    """snapshot_provider(tickers, dates, close) must return exact-time yields (%) in
    a DataFrame indexed by Python dates with ticker columns; provider must verify
    observation timestamps, early closes, and entitlement. No silent daily fallback.
    """
    if close not in {'3pm','5pm'}: raise ValueError('close must be 3pm or 5pm NY')
    dates=tuple(pd.Timestamp(d).date() for d in sessions) if sessions is not None else session_dates(date)
    if len(dates)!=2 or dates[0]>=dates[1]: raise ValueError('Provide two ordered session dates')
    tickers=list(dict.fromkeys([*RATES.values(),*(v[0] for v in CROSS.values()),*SECTORS.values()]))
    data=demo_daily(tickers,dates) if demo else bql_daily(tickers,dates)
    if demo: basis=f'DEMO {close} NY (synthetic)'
    elif snapshot_provider is not None:
        snap=snapshot_provider(list(RATES.values()),dates,close).reindex(index=list(dates),columns=list(RATES.values()))
        data.loc[:,list(RATES.values())]=snap.apply(pd.to_numeric,errors='coerce')
        basis=f'{close} NY snapshot'
    else:
        basis='Daily PX_LAST (time unverified)'
        warnings.warn(f'{close} NY rates snapshot unavailable: chart labeled daily PX_LAST, not {close}.')
    missing=data.isna()
    if missing.any().any(): warnings.warn(f'Missing observations: {int(missing.sum().sum())}; not forward-filled.')
    figures={'ust_curve':curve_figure(data,dates,basis),'cross_asset_sectors':market_figure(data,dates)}
    if demo: figures['cross_asset_sectors'].update_layout(title='DEMO — synthetic data')
    else: figures['cross_asset_sectors'].update_layout(title='Daily PX_LAST · instrument-specific close')
    output=Path(output_dir); output.mkdir(parents=True,exist_ok=True)
    for name,fig in figures.items():
        prefix=output/f'{dates[1]}_{close}_{name}'
        fig.write_html(str(prefix)+'.html',include_plotlyjs=True)
        try: fig.write_image(str(prefix)+'.png',scale=2)
        except Exception as exc: warnings.warn(f'PNG export unavailable for {name}: {exc}. HTML saved.')
        if show: fig.show()
    return figures

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--date'); p.add_argument('--close',choices=['3pm','5pm'],default='5pm'); p.add_argument('--demo',action='store_true'); p.add_argument('--output-dir',default='morning_output'); p.add_argument('--show',action='store_true')
    a=p.parse_args(); run(a.date,a.close,demo=a.demo,output_dir=a.output_dir,show=a.show)
