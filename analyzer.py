import os
import re
import time
import json
import urllib.parse
from datetime import datetime, timezone, timedelta
import requests
import feedparser
import yfinance as yf
import pandas as pd

KST = timezone(timedelta(hours=9))
NOW_KST = datetime.now(KST)

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")

MODEL_CANDIDATES_MAIN = [
    os.environ.get("GEMINI_MODEL_MAIN", "gemini-4-hydrogen"),
    "gemini-3.8-flash",
    "gemini-2.5-flash",
    "gemini-2.0-flash",
]
MODEL_CANDIDATES_LITE = [
    os.environ.get("GEMINI_MODEL_LITE", "gemini-4-hydrogen"),
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash",
    "gemini-2.0-flash-lite",
    "gemini-2.0-flash",
]

NAVER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-S918N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
    "Referer": "https://m.stock.naver.com/"
}

BATCH_SIZE = 7

DEFAULT_NEW_SECTORS = {
    "항공우주": [
        {"name": "한국항공우주", "ticker": "047810.KS"},
        {"name": "한화에어로스페이스", "ticker": "012450.KS"},
        {"name": "인텔리안테크", "ticker": "189300.KQ"}
    ],
    "건설": [
        {"name": "현대건설", "ticker": "000720.KS"},
        {"name": "GS건설", "ticker": "006360.KS"},
        {"name": "아이에스동서", "ticker": "010780.KS"}
    ],
    "철강": [
        {"name": "POSCO홀딩스", "ticker": "005490.KS"},
        {"name": "현대제철", "ticker": "004020.KS"},
        {"name": "세아베스틸지주", "ticker": "001430.KS"}
    ],
    "석유화학": [
        {"name": "LG화학", "ticker": "051910.KS"},
        {"name": "롯데케미칼", "ticker": "011170.KS"},
        {"name": "금호석유", "ticker": "011780.KS"}
    ],
    "통신": [
        {"name": "SK텔레콤", "ticker": "017670.KS"},
        {"name": "KT", "ticker": "030200.KS"},
        {"name": "LG유플러스", "ticker": "032640.KS"}
    ],
    "금융": [
        {"name": "KB금융", "ticker": "105560.KS"},
        {"name": "신한지주", "ticker": "055550.KS"},
        {"name": "메리츠금융지주", "ticker": "138040.KS"}
    ]
}

def detect_mode():
    manual_mode = os.environ.get("RUN_MODE", "auto")
    if manual_mode != "auto":
        return manual_mode
    hour = NOW_KST.hour
    if hour < 9:
        return "pre_market"
    elif hour < 12:
        return "intraday_am"
    elif hour < 15:
        return "intraday_pm"
    else:
        return "post_market"

def parse_num(val):
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    if not s or s in ("-", "N/A", "nan", "None"):
        return None
    m = re.search(r"[-+]?\d[\d,]*(?:\.\d+)?", s)
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except Exception:
        return None

def get_macro_data():
    symbols = {
        "KOSPI": "^KS11",
        "S&P500": "^GSPC",
        "NASDAQ": "^IXIC",
        "SOX_반도체": "^SOX",
        "USD_KRW": "KRW=X"
    }
    macro = {}
    for label, sym in symbols.items():
        try:
            hist = yf.Ticker(sym).history(period="1y")
            if len(hist) >= 2:
                curr = float(hist["Close"].iloc[-1])
                prev = float(hist["Close"].iloc[-2])
                chg = ((curr - prev) / prev) * 100
                high_1y = float(hist["Close"].max())
                low_1y = float(hist["Close"].min())
                pos_1y = round(((curr - low_1y) / max(high_1y - low_1y, 1e-9)) * 100, 1)
                macro[label] = {
                    "price": round(curr, 2),
                    "prev_close": round(prev, 2),
                    "change_pct": round(chg, 2),
                    "pos_52w_pct": pos_1y
                }
        except Exception as e:
            macro[label] = {"error": str(e)}
    return macro

def fetch_naver_realtime_price(krx_code):
    if not krx_code:
        return None
    try:
        url = f"https://m.stock.naver.com/api/stock/{krx_code}/basic"
        resp = requests.get(url, headers=NAVER_HEADERS, timeout=10)
        if resp.status_code != 200:
            return None
        d = resp.json()
        curr = parse_num(d.get("closePrice"))
        diff = parse_num(d.get("compareToPreviousClosePrice"))
        ratio = parse_num(d.get("fluctuationsRatio"))
        if curr is None:
            return None
        prev_close = round(curr - diff, 0) if diff is not None else None
        return {
            "price": round(curr, 0),
            "prev_close": prev_close,
            "change_pct": round(ratio, 2) if ratio is not None else None,
            "market_status": d.get("marketStatus", ""),
            "traded_at": d.get("localTradedAt", "")
        }
    except Exception:
        return None

def fetch_naver_fundamentals(krx_code):
    result = {
        "per": None, "pbr": None, "roe_pct": None,
        "foreign_ratio_pct": None, "major_shareholder_pct": None,
        "financial_trend": []
    }
    if not krx_code:
        return result
    try:
        url = f"https://m.stock.naver.com/api/stock/{krx_code}/integration"
        resp = requests.get(url, headers=NAVER_HEADERS, timeout=12)
        if resp.status_code == 200:
            data = resp.json()
            for info in data.get("totalInfos", []):
                code = info.get("code", "")
                key = info.get("key", "")
                val = parse_num(info.get("value"))
                if val is None:
                    continue
                if code == "per" or key == "PER":
                    result["per"] = round(val, 2)
                elif code == "pbr" or key == "PBR":
                    result["pbr"] = round(val, 2)
                elif code == "foreignRate" or "외인소진율" in key or "외국인" in key:
                    result["foreign_ratio_pct"] = round(val, 2)
            holders = data.get("majorShareholders") or data.get("shareholders") or []
            if isinstance(holders, list) and holders:
                top_pct = parse_num(holders[0].get("shareRatio") or holders[0].get("ratio"))
                if top_pct is not None:
                    result["major_shareholder_pct"] = round(top_pct, 1)
    except Exception:
        pass
    try:
        url = f"https://m.stock.naver.com/api/stock/{krx_code}/finance/annual"
        resp = requests.get(url, headers=NAVER_HEADERS, timeout=12)
        if resp.status_code == 200:
            fin = resp.json().get("financeInfo", {})
            cols = fin.get("trTitleList", [])
            rows = fin.get("rowList", [])
            col_keys = [(c.get("key"), c.get("title", "")) for c in cols[-4:]]
            row_map = {r.get("title", ""): r.get("columns", {}) for r in rows}

            def get_row_val(title_keywords, col_key):
                for t, cols_dict in row_map.items():
                    if any(k in t for k in title_keywords):
                        cell = cols_dict.get(col_key, {})
                        return parse_num(cell.get("value"))
                return None

            trend = []
            for c_key, c_title in col_keys:
                rev = get_row_val(["매출액", "영업수익"], c_key)
                op = get_row_val(["영업이익"], c_key)
                roe = get_row_val(["ROE"], c_key)
                per = get_row_val(["PER"], c_key)
                pbr = get_row_val(["PBR"], c_key)
                if any(v is not None for v in (rev, op, roe, per, pbr)):
                    trend.append({"period": c_title, "revenue": rev, "op_profit": op, "roe": roe, "per": per, "pbr": pbr})
            result["financial_trend"] = trend
            for item in reversed(trend):
                if result["roe_pct"] is None and item.get("roe") is not None:
                    result["roe_pct"] = round(item["roe"], 1)
                if result["pbr"] is None and item.get("pbr") is not None:
                    result["pbr"] = round(item["pbr"], 2)
                if result["per"] is None and item.get("per") is not None:
                    result["per"] = round(item["per"], 2)
    except Exception:
        pass
    return result

def fetch_naver_investor_trend(krx_code, curr_price):
    empty = {
        "foreign_5d_eok": None, "inst_5d_eok": None, "indiv_5d_eok": None,
        "foreign_20d_eok": None, "inst_20d_eok": None, "indiv_20d_eok": None,
        "foreign_60d_eok": None, "inst_60d_eok": None, "indiv_60d_eok": None,
        "foreign_streak": 0, "inst_streak": 0,
        "foreign_ratio_pct": None, "leader_20d": "정보 없음",
        "summary": "수급 데이터 없음", "daily_map": {}
    }
    if not krx_code:
        return empty
    try:
        url = f"https://m.stock.naver.com/api/stock/{krx_code}/trend?pageSize=60&page=1"
        resp = requests.get(url, headers=NAVER_HEADERS, timeout=12)
        if resp.status_code != 200:
            return empty
        rows = resp.json()
        if not isinstance(rows, list) or not rows:
            return empty
        f_list, i_list, p_list = [], [], []
        daily_map = {}
        latest_frgn_ratio = None
        for idx, r in enumerate(rows[:60]):
            f_vol = parse_num(r.get("foreignerPureBuyQuant")) or 0.0
            i_vol = parse_num(r.get("organPureBuyQuant")) or 0.0
            p_vol = parse_num(r.get("individualPureBuyQuant"))
            if p_vol is None:
                p_vol = -(f_vol + i_vol)
            day_price = parse_num(r.get("closePrice")) or curr_price or 0.0
            raw_dt = str(r.get("bizdate", "")).strip()
            dt_key = f"{raw_dt[:4]}-{raw_dt[4:6]}-{raw_dt[6:8]}" if len(raw_dt) == 8 and raw_dt.isdigit() else raw_dt
            f_eok = round((f_vol * day_price) / 1e8, 2) if day_price else 0.0
            i_eok = round((i_vol * day_price) / 1e8, 2) if day_price else 0.0
            p_eok = round((p_vol * day_price) / 1e8, 2) if day_price else 0.0
            if dt_key:
                daily_map[dt_key] = {"f": f_eok, "i": i_eok, "p": p_eok, "m": round(f_eok + i_eok, 2)}
            f_list.append(f_vol)
            i_list.append(i_vol)
            p_list.append(p_vol)
            if idx == 0:
                latest_frgn_ratio = parse_num(r.get("foreignerHoldRatio"))

        def calc_streak(arr):
            if not arr or arr[0] == 0:
                return 0
            sign = 1 if arr[0] > 0 else -1
            cnt = 0
            for v in arr:
                if (sign > 0 and v > 0) or (sign < 0 and v < 0):
                    cnt += 1
                else:
                    break
            return cnt * sign

        def to_eok(shares):
            return round((shares * curr_price) / 1e8, 1) if curr_price else 0.0

        f5, i5, p5 = sum(f_list[:5]), sum(i_list[:5]), sum(p_list[:5])
        f20, i20, p20 = sum(f_list[:20]), sum(i_list[:20]), sum(p_list[:20])
        f60, i60, p60 = sum(f_list[:60]), sum(i_list[:60]), sum(p_list[:60])

        if f20 > 0 and i20 > 0:
            leader = "외국인+기관 쌍끌이 매수"
        elif f20 < 0 and i20 < 0 and p20 > 0:
            leader = "개인 단독 매수 (외인·기관 매도)"
        elif f20 > 0 and f20 >= abs(i20):
            leader = "외국인 매수 주도"
        elif i20 > 0 and i20 >= abs(f20):
            leader = "기관 매수 주도"
        elif p20 > 0:
            leader = "개인 순매수 우위"
        else:
            leader = "혼조세"

        return {
            "foreign_5d_eok": to_eok(f5), "inst_5d_eok": to_eok(i5), "indiv_5d_eok": to_eok(p5),
            "foreign_20d_eok": to_eok(f20), "inst_20d_eok": to_eok(i20), "indiv_20d_eok": to_eok(p20),
            "foreign_60d_eok": to_eok(f60), "inst_60d_eok": to_eok(i60), "indiv_60d_eok": to_eok(p60),
            "foreign_streak": calc_streak(f_list), "inst_streak": calc_streak(i_list),
            "foreign_ratio_pct": round(latest_frgn_ratio, 2) if latest_frgn_ratio is not None else None,
            "leader_20d": leader,
            "summary": f"20일 누적 외인 {to_eok(f20):+}억 / 기관 {to_eok(i20):+}억 / 개인 {to_eok(p20):+}억 ({leader})",
            "daily_map": daily_map
        }
    except Exception:
        return empty

def calc_rsi(series, period=14):
    delta = series.diff()
    gain = delta.clip(lower=0).rolling(window=period).mean()
    loss = -delta.clip(upper=0).rolling(window=period).mean()
    rs = gain / loss.replace(0, 1e-9)
    val = (100 - (100 / (1 + rs))).iloc[-1]
    return round(float(val), 1) if pd.notna(val) else 50.0

def build_chart_series(hist_df, daily_supply_map, days=60):
    df = hist_df.copy()
    df["ma20"] = df["Close"].rolling(20).mean()
    df["ma60"] = df["Close"].rolling(60).mean()
    sub = df.tail(days)
    dates, closes, ma20s, ma60s, turnovers = [], [], [], [], []
    cum_f, cum_i, cum_p, cum_m = [], [], [], []
    sf = si = sp = sm = 0.0
    has_supply_points = False

    for dt_idx, row in sub.iterrows():
        dt_str = dt_idx.strftime("%Y-%m-%d")
        c = round(float(row["Close"]), 0)
        v = float(row["Volume"]) if pd.notna(row["Volume"]) else 0.0
        dates.append(dt_idx.strftime("%m/%d"))
        closes.append(c)
        ma20s.append(round(float(row["ma20"]), 0) if pd.notna(row["ma20"]) else None)
        ma60s.append(round(float(row["ma60"]), 0) if pd.notna(row["ma60"]) else None)
        turnovers.append(round((c * v) / 1e8, 1))
        sup = daily_supply_map.get(dt_str)
        if sup:
            has_supply_points = True
            sf += sup["f"]
            si += sup["i"]
            sp += sup["p"]
            sm += sup["m"]
        cum_f.append(round(sf, 1))
        cum_i.append(round(si, 1))
        cum_p.append(round(sp, 1))
        cum_m.append(round(sm, 1))

    return {
        "dates": dates, "close": closes, "ma20": ma20s, "ma60": ma60s,
        "turnover_eok": turnovers, "has_supply": has_supply_points,
        "cum_foreign": cum_f, "cum_inst": cum_i, "cum_indiv": cum_p, "cum_major": cum_m
    }

def build_long_cycle_series(hist_df, curr_price):
    """최근 10년(최대 120개월) 월봉 주가 파동 + 12개월/36개월 장기 추세선 + 주요 고점/저점 변곡점"""
    close = hist_df["Close"].dropna()
    if len(close) < 10:
        return None
    monthly = close.resample("ME").last().dropna() if hasattr(pd.Series.resample, "__call__") else close.resample("M").last().dropna()
    if len(monthly) < 4:
        return None

    # 마지막 월봉 종가를 최신 현재가로 동기화
    monthly = monthly.copy()
    monthly.iloc[-1] = float(curr_price)

    m_ma12 = monthly.rolling(12, min_periods=3).mean()
    m_ma36 = monthly.rolling(36, min_periods=6).mean()

    dates = [d.strftime("%y.%m") for d in monthly.index]
    closes = [round(float(v), 0) for v in monthly.values]
    ma12s = [round(float(v), 0) if pd.notna(v) else None for v in m_ma12.values]
    ma36s = [round(float(v), 0) if pd.notna(v) else None for v in m_ma36.values]

    max_idx = int(pd.Series(closes).idxmax())
    min_idx = int(pd.Series(closes).idxmin())

    # 36개월선 대비 이격률 및 최근 6개월 기울기(파동 방향)
    last_ma36 = ma36s[-1]
    ma36_diff_pct = round(((closes[-1] - last_ma36) / max(last_ma36, 1e-9)) * 100, 1) if last_ma36 else None
    slope_6m_pct = None
    if len(closes) >= 7 and closes[-7] > 0:
        slope_6m_pct = round(((closes[-1] - closes[-7]) / closes[-7]) * 100, 1)

    return {
        "dates": dates,
        "close": closes,
        "ma12": ma12s,
        "ma36": ma36s,
        "max_idx": max_idx,
        "min_idx": min_idx,
        "max_date": dates[max_idx],
        "min_date": dates[min_idx],
        "ma36_diff_pct": ma36_diff_pct,
        "slope_6m_pct": slope_6m_pct
    }

def calc_volume_profile(hist_df, curr_price, bins=8):
    df = hist_df.tail(250).copy()
    if len(df) < 10:
        return {"bins": [], "support_zone": None, "resistance_zone": None, "poc_price": None}
    p_min, p_max = float(df["Low"].min()), float(df["High"].max())
    if p_max <= p_min:
        return {"bins": [], "support_zone": None, "resistance_zone": None, "poc_price": round(curr_price, 0)}
    step = (p_max - p_min) / bins
    vol_buckets = [0.0] * bins
    for _, row in df.iterrows():
        c = float(row["Close"])
        v = float(row["Volume"]) if pd.notna(row["Volume"]) else 0.0
        idx = max(0, min(bins - 1, int((c - p_min) / step)))
        vol_buckets[idx] += v
    total_vol = sum(vol_buckets) or 1.0
    max_vol = max(vol_buckets) or 1.0
    curr_bin_idx = max(0, min(bins - 1, int((curr_price - p_min) / step)))
    profile_bins = []
    for i in range(bins):
        lo = round(p_min + i * step, 0)
        hi = round(p_min + (i + 1) * step, 0)
        pct = round((vol_buckets[i] / total_vol) * 100, 1)
        rel = round((vol_buckets[i] / max_vol) * 100, 0)
        profile_bins.append({"low": lo, "high": hi, "mid": round((lo + hi) / 2, 0), "pct": pct, "rel_width": rel, "is_current": (i == curr_bin_idx)})
    poc_bin = max(profile_bins, key=lambda b: b["pct"])
    below_bins = [b for idx, b in enumerate(profile_bins) if idx < curr_bin_idx]
    above_bins = [b for idx, b in enumerate(profile_bins) if idx > curr_bin_idx]
    sup_bin = max(below_bins, key=lambda b: b["pct"]) if below_bins else None
    res_bin = max(above_bins, key=lambda b: b["pct"]) if above_bins else None
    return {
        "bins": profile_bins,
        "poc_price": poc_bin["mid"],
        "support_zone": f"{int(sup_bin['low']):,}~{int(sup_bin['high']):,}원 ({sup_bin['pct']}%)" if sup_bin else "하단 지지 매물대 없음",
        "resistance_zone": f"{int(res_bin['low']):,}~{int(res_bin['high']):,}원 ({res_bin['pct']}%)" if res_bin else "상단 저항 매물대 없음(신고가 구간)"
    }

def classify_long_cycle(curr, ma20, ma60, ma200, w_ma120, pos_10y, mdd_10y):
    if pos_10y >= 75 and curr >= ma60:
        return "④ 성숙·고점 경계기"
    if pos_10y <= 28:
        return "② 회복·초기 상승기" if (curr > ma20 and curr > ma60) else "① 침체·바닥기"
    if mdd_10y <= -25 and curr < ma60 and curr < ma200:
        return "⑤ 하락·조정기"
    if curr > ma60 and curr > ma200 and (w_ma120 is None or curr >= w_ma120):
        return "② 회복·초기 상승기" if pos_10y < 52 else "③ 본격 확장기"
    if curr < ma60 and curr < ma200:
        return "⑤ 하락·조정기"
    return "② 회복·초기 상승기" if curr > ma20 else "⑤ 하락·조정기"

def pre_detect_signals(m):
    signals = []
    sup = m.get("supply", {})
    f20, i20, p20 = sup.get("foreign_20d_eok") or 0, sup.get("inst_20d_eok") or 0, sup.get("indiv_20d_eok") or 0
    if f20 > 0 and i20 > 0:
        signals.append("[매수] 외국인+기관 20일 쌍끌이")
    elif f20 < 0 and i20 < 0 and p20 > 0:
        signals.append("[주의] 외인·기관 이탈 & 개인 단독 매수")
    if (sup.get("foreign_streak") or 0) >= 3:
        signals.append(f"[매수] 외국인 {sup['foreign_streak']}일 연속 순매수")
    elif (sup.get("foreign_streak") or 0) <= -3:
        signals.append(f"[주의] 외국인 {abs(sup['foreign_streak'])}일 연속 순매도")
    if m["trend"] == "장기 정배열(상승 추세)":
        signals.append("[매수] 이평선 장기 정배열")
    elif m["trend"] == "장기 역배열(하락 추세)":
        signals.append("[주의] 이평선 장기 역배열")
    if m["rsi14"] <= 35:
        signals.append("[매수] RSI 과매도 반등권")
    elif m["rsi14"] >= 70:
        signals.append("[주의] RSI 단기 과열권")
    if m["vol_ratio"] >= 1.8 and m["change_pct"] > 1.5:
        signals.append("[매수] 거래량 급증 돌파")
    if m.get("pbr") is not None and 0 < m["pbr"] <= 0.9:
        signals.append(f"[매수] 저PBR 구간 ({m['pbr']}배)")
    if m["pos_10y_pct"] >= 85:
        signals.append("[주의] 10년 장기 고점권(성숙기)")
    elif m["pos_10y_pct"] <= 20:
        signals.append("[매수] 10년 장기 바닥권")
    return signals[:5]

def get_news_with_links(query, limit=3):
    try:
        q = urllib.parse.quote(f"{query} 주가")
        url = f"https://news.google.com/rss/search?q={q}&hl=ko&gl=KR&ceid=KR:ko"
        feed = feedparser.parse(url)
        items = []
        for entry in feed.entries[:limit]:
            title = entry.title.replace('"', "'").strip()
            link = getattr(entry, "link", "").strip()
            if title and link:
                items.append({"title": title, "link": link})
        return items
    except Exception:
        return []

def collect_stock_metrics(item):
    ticker = item["ticker"]
    krx_code = ticker.split(".")[0] if (".KS" in ticker or ".KQ" in ticker) and ticker.split(".")[0].isdigit() else None
    try:
        t = yf.Ticker(ticker)
        hist = t.history(period="10y")
        if len(hist) < 5:
            hist = t.history(period="max")
        if len(hist) < 5:
            return None
        close = hist["Close"]
        curr = float(close.iloc[-1])
        prev = float(close.iloc[-2])
        chg_pct = round(((curr - prev) / prev) * 100, 2)
        market_status = "CLOSE"
        price_updated_at = NOW_KST.strftime("%H:%M")

        rt = fetch_naver_realtime_price(krx_code)
        if rt and rt.get("price"):
            curr = float(rt["price"])
            if rt.get("prev_close"):
                prev = float(rt["prev_close"])
            chg_pct = rt["change_pct"] if rt.get("change_pct") is not None else round(((curr - prev) / max(prev, 1e-9)) * 100, 2)
            market_status = rt.get("market_status", "CLOSE")

        ma20 = round(float(close.tail(20).mean()), 0)
        ma60 = round(float(close.tail(60).mean()), 0)
        ma200 = round(float(close.tail(200).mean()), 0) if len(close) >= 200 else ma60
        weekly = close.resample("W").last().dropna()
        w_ma60 = round(float(weekly.tail(60).mean()), 0) if len(weekly) >= 60 else None
        w_ma120 = round(float(weekly.tail(120).mean()), 0) if len(weekly) >= 120 else None
        w_ma200 = round(float(weekly.tail(200).mean()), 0) if len(weekly) >= 200 else None

        span_days = (hist.index[-1] - hist.index[0]).days
        period_years = round(max(span_days / 365.25, 0.1), 1)
        c1y = close.tail(250)
        low_52w, high_52w = float(c1y.min()), float(c1y.max())
        pos_52w = round(((curr - low_52w) / max(high_52w - low_52w, 1e-9)) * 100, 1)
        low_10y, high_10y = min(float(close.min()), curr), max(float(close.max()), curr)
        pos_10y = round(((curr - low_10y) / max(high_10y - low_10y, 1e-9)) * 100, 1)
        mdd_10y = round(((curr - high_10y) / max(high_10y, 1e-9)) * 100, 1)
        ret_1y = round(((curr - float(c1y.iloc[0])) / max(float(c1y.iloc[0]), 1e-9)) * 100, 1)
        ret_10y = round(((curr - float(close.iloc[0])) / max(float(close.iloc[0]), 1e-9)) * 100, 1)

        yearly_returns = {}
        try:
            by_year = close.groupby(close.index.year)
            for y in sorted(by_year.groups.keys())[-5:]:
                yc = by_year.get_group(y)
                if len(yc) >= 2:
                    yearly_returns[str(y)] = round(((float(yc.iloc[-1]) - float(yc.iloc[0])) / max(float(yc.iloc[0]), 1e-9)) * 100, 1)
        except Exception:
            pass

        if curr > ma20 > ma60 > ma200:
            trend = "장기 정배열(상승 추세)"
        elif curr < ma20 < ma60 < ma200:
            trend = "장기 역배열(하락 추세)"
        elif curr > ma200 and curr < ma20:
            trend = "장기 상승 중 단기 조정"
        elif curr < ma200 and curr > ma20:
            trend = "바닥권 단기 반등 시도"
        else:
            trend = "횡보/혼조"

        cycle_stage_auto = classify_long_cycle(curr, ma20, ma60, ma200, w_ma120, pos_10y, mdd_10y)
        rsi = calc_rsi(close)
        vol_avg = float(hist["Volume"].tail(20).mean()) or 1
        vol_ratio = round(float(hist["Volume"].iloc[-1]) / vol_avg, 2)
        volume_profile = calc_volume_profile(hist, curr, bins=8)
        naver_fin = fetch_naver_fundamentals(krx_code)
        supply_full = fetch_naver_investor_trend(krx_code, curr)
        daily_supply_map = supply_full.pop("daily_map", {})
        chart_60d = build_chart_series(hist, daily_supply_map, days=60)
        chart_10y = build_long_cycle_series(hist, curr)

        info = {}
        try:
            info = t.info or {}
        except Exception:
            pass

        per = naver_fin["per"]
        if per is None:
            yf_per = info.get("trailingPE") or info.get("forwardPE")
            per = round(yf_per, 2) if isinstance(yf_per, (int, float)) else None
        pbr = naver_fin["pbr"]
        if pbr is None:
            yf_pbr = info.get("priceToBook")
            if isinstance(yf_pbr, (int, float)) and yf_pbr > 0:
                pbr = round(yf_pbr, 2)
            else:
                bv = info.get("bookValue")
                if isinstance(bv, (int, float)) and bv > 0:
                    pbr = round(curr / bv, 2)
        roe_pct = naver_fin["roe_pct"]
        if roe_pct is None:
            yf_roe = info.get("returnOnEquity")
            roe_pct = round(yf_roe * 100, 1) if isinstance(yf_roe, (int, float)) else None

        metrics = {
            "name": item["name"], "ticker": ticker, "sector": item.get("sector", ""),
            "is_my_stock": bool(item.get("is_my_stock", False)),
            "price": round(curr, 0), "prev_close": round(prev, 0), "change_pct": chg_pct,
            "market_status": market_status, "price_updated_at": price_updated_at,
            "ma20": ma20, "ma60": ma60, "ma200": ma200,
            "w_ma60": w_ma60, "w_ma120": w_ma120, "w_ma200": w_ma200,
            "trend": trend, "period_years": period_years, "cycle_stage_auto": cycle_stage_auto,
            "pos_52w_pct": pos_52w, "pos_10y_pct": pos_10y, "mdd_10y_pct": mdd_10y,
            "ret_1y_pct": ret_1y, "ret_10y_pct": ret_10y,
            "high_10y": round(high_10y, 0), "low_10y": round(low_10y, 0),
            "yearly_returns": yearly_returns, "rsi14": rsi, "vol_ratio": vol_ratio,
            "per": per, "pbr": pbr, "roe_pct": roe_pct,
            "foreign_ratio_pct": supply_full.get("foreign_ratio_pct") or naver_fin.get("foreign_ratio_pct"),
            "major_shareholder_pct": naver_fin.get("major_shareholder_pct"),
            "financial_trend": naver_fin.get("financial_trend", []),
            "supply": supply_full, "volume_profile": volume_profile,
            "chart_60d": chart_60d, "chart_10y": chart_10y,
            "news": get_news_with_links(item["name"], limit=3)
        }
        metrics["pre_signals"] = pre_detect_signals(metrics)
        return metrics
    except Exception:
        return None

def safe_parse_json(raw_text):
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end != -1 and end > start:
        text = text[start:end + 1]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        cleaned = re.sub(r",\s*([}\]])", r"\1", text)
        cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", cleaned)
        return json.loads(cleaned)

def discover_available_models():
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models?key={GEMINI_API_KEY}"
        resp = requests.get(url, timeout=30)
        if resp.status_code != 200:
            return []
        usable = []
        for m in resp.json().get("models", []):
            methods = m.get("supportedGenerationMethods", [])
            name = m.get("name", "").replace("models/", "")
            if "generateContent" in methods and ("flash" in name or "hydrogen" in name):
                if "image" not in name and "tts" not in name and "audio" not in name:
                    usable.append(name)
        return usable
    except Exception:
        return []

def call_gemini(prompt, candidate_models):
    tried = []
    queue = list(dict.fromkeys(candidate_models))
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 24576, "responseMimeType": "application/json"}
    }
    last_error = None
    discovered = False
    while queue:
        model_name = queue.pop(0)
        if model_name in tried:
            continue
        tried.append(model_name)
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={GEMINI_API_KEY}"
        for attempt in range(1, 3):
            try:
                resp = requests.post(url, json=payload, timeout=180)
            except Exception as e:
                last_error = str(e)
                break
            if resp.status_code == 429:
                time.sleep(8)
                continue
            if resp.status_code != 200:
                last_error = f"HTTP {resp.status_code}: {resp.text[:300]}"
                break
            try:
                raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                return safe_parse_json(raw_text), model_name
            except Exception as e:
                last_error = f"JSON 파싱 실패: {e}"
        if not queue and not discovered:
            discovered = True
            for am in discover_available_models():
                if am not in tried:
                    queue.append(am)
    raise RuntimeError(f"모든 Gemini 모델 호출 실패: {last_error}")

def compact_metrics_for_prompt(metrics_list):
    compact = []
    for m in metrics_list:
        vp = m.get("volume_profile", {})
        sup = m.get("supply", {})
        c10 = m.get("chart_10y") or {}
        compact.append({
            "name": m["name"], "ticker": m["ticker"], "sector": m["sector"],
            "is_my_stock": m["is_my_stock"], "price": m["price"], "prev_close": m["prev_close"],
            "change_pct": m["change_pct"], "period_years": m["period_years"],
            "pos_10y_pct": m["pos_10y_pct"], "mdd_10y_pct": m["mdd_10y_pct"],
            "ret_1y_pct": m["ret_1y_pct"], "ret_10y_pct": m["ret_10y_pct"],
            "max_date_10y": c10.get("max_date"), "min_date_10y": c10.get("min_date"),
            "ma36_diff_pct": c10.get("ma36_diff_pct"), "slope_6m_pct": c10.get("slope_6m_pct"),
            "yearly_returns": m["yearly_returns"], "ma20": m["ma20"], "ma60": m["ma60"],
            "ma200": m["ma200"], "w_ma120": m["w_ma120"], "trend": m["trend"],
            "cycle_stage_auto": m["cycle_stage_auto"], "rsi14": m["rsi14"], "vol_ratio": m["vol_ratio"],
            "per": m["per"], "pbr": m["pbr"], "roe_pct": m["roe_pct"],
            "foreign_ratio_pct": m["foreign_ratio_pct"], "financial_trend": m["financial_trend"],
            "supply_summary": sup.get("summary"), "foreign_5d_eok": sup.get("foreign_5d_eok"),
            "inst_5d_eok": sup.get("inst_5d_eok"), "foreign_20d_eok": sup.get("foreign_20d_eok"),
            "inst_20d_eok": sup.get("inst_20d_eok"), "indiv_20d_eok": sup.get("indiv_20d_eok"),
            "foreign_streak": sup.get("foreign_streak"), "inst_streak": sup.get("inst_streak"),
            "support_zone": vp.get("support_zone"), "resistance_zone": vp.get("resistance_zone"),
            "poc_price": vp.get("poc_price"), "pre_signals": m.get("pre_signals", []), "news": m.get("news", [])
        })
    return compact

def build_batch_stock_prompt(mode, macro, batch_compact):
    return f"""
당신은 한국 주식(코스피/코스닥) 스윙·중장기 투자 전문 AI 애널리스트입니다.
전달된 모든 종목({len(batch_compact)}개)을 빠짐없이 심층 분석하세요.

[작성 규칙]
1. 문법 오류가 없는 완벽한 JSON 객체 하나만 출력하세요.
2. 문자열 값 안에 쌍따옴표(") 금지, 작은따옴표(')만 사용하세요.
3. risk_article_url은 반드시 해당 종목의 news 배열에 실제 존재하는 link만 그대로 복사하세요. 없으면 "".
4. is_my_stock은 각 종목 데이터에 전달된 is_my_stock(true/false) 값을 그대로 유지하세요.
5. cycle_comment는 10년(전체) 파동 궤적(고점/저점 시점, 36개월 장기추세선 대비 위치, 최근 6개월 파동 방향)과 현재 국면에서의 구체적 매매 전략을 2문장으로 작성하세요.

[실행 시점]: {NOW_KST.strftime('%Y-%m-%d %H:%M KST')} / 모드: {mode}
[거시 참고]: {json.dumps(macro, ensure_ascii=False)}
[분석 대상 종목 데이터]: {json.dumps(batch_compact, ensure_ascii=False)}

{{
  "stock_analyses": [
    {{
      "name": "종목명",
      "ticker": "티커",
      "sector": "섹터명",
      "is_my_stock": false,
      "consensus": "강력 추천 / 선제적 관심 / 관망 / 가치 함정 경계",
      "cycle_stage": "① 침체·바닥기 / ② 회복·초기 상승기 / ③ 본격 확장기 / ④ 성숙·고점 경계기 / ⑤ 하락·조정기 중 택1",
      "cycle_comment": "10년 파동 흐름(고점·저점 시점, 36개월 추세선 위치, 최근 6개월 파동 기울기)과 실전 대응 전략 2문장",
      "detected_patterns": [
        {{"type": "매수 / 주의 / 관망 중 택1", "name": "구체적 패턴명", "detail": "수치적 근거 1문장"}}
      ],
      "supply_forecast": {{"direction": "상승 우세 / 횡보·탐색 / 하락 압력 중 택1", "comment": "수급 기반 방향 예측 1~2문장"}},
      "track_a_masters": {{"score": 0, "verdict": "매수 / 관망 / 주의", "comment": "거장 관점 요약 1~2문장"}},
      "track_b_pure_ai": {{"score": 0, "verdict": "매수 / 관망 / 주의", "comment": "순수 AI 종합 의견 1~2문장"}},
      "targets": {{"target_1_conservative": 0, "target_2_optimistic": 0, "stop_loss_review": 0}},
      "outlook": "향후 1~3개월 주가 흐름 시나리오 1~2문장",
      "risk": "핵심 리스크 1문장",
      "risk_article_title": "",
      "risk_article_url": ""
    }}
  ]
}}
"""

def build_summary_prompt(mode, macro, selected_sectors, stock_summaries):
    return f"""
당신은 한국 주식 포트폴리오 수석 애널리스트입니다.
1단계 분석 결과({len(stock_summaries)}개)를 종합하여 거시 브리핑, 선택 섹터별 분석·추천, 전체 통합 TOP 4 종목을 선정하세요.
문자열 안에 쌍따옴표(") 금지, 작은따옴표(')만 사용하세요.

[거시 데이터]: {json.dumps(macro, ensure_ascii=False)}
[관심 섹터]: {json.dumps(selected_sectors, ensure_ascii=False)}
[종목 요약]: {json.dumps(stock_summaries, ensure_ascii=False)}

{{
  "market_summary": {{
    "kospi_outlook": "코스피 향후 흐름 요약 (2~3문장)",
    "market_mode": "공격 / 중립 / 방어 중 택1",
    "cycle_diagnosis": "장기 사이클 진단 1~2문장",
    "key_drivers": ["변수 1", "변수 2", "변수 3"]
  }},
  "sector_analyses": [
    {{
      "sector": "섹터명",
      "cycle_stage": "① 침체·바닥기 / ② 회복·초기 상승기 / ③ 본격 확장기 / ④ 성숙·고점 경계기 / ⑤ 하락·조정기 중 택1",
      "outlook": "섹터 업황 분석 (2문장)",
      "key_catalyst": "핵심 모멘텀 1문장",
      "recommended_stocks": [
        {{"name": "종목명", "ticker": "티커", "current_price": 0, "target_1": 0, "target_2": 0, "stop_loss": 0, "consensus": "강력 추천 / 선제적 관심 / 관망 중 택1", "pattern_tag": "패턴명", "reason": "추천 이유 1~2문장"}}
      ]
    }}
  ],
  "top_picks": [
    {{"name": "종목명", "ticker": "티커", "sector": "섹터명", "consensus": "강력 추천 / 선제적 관심 / 관망 / 가치 함정 경계 중 택1", "pattern_tag": "패턴명", "current_price": 0, "target_1": 0, "target_2": 0, "stop_loss": 0, "reason": "추천 사유 1~2문장"}}
  ]
}}
"""

def main():
    mode = detect_mode()
    candidates = MODEL_CANDIDATES_MAIN if mode in ("pre_market", "post_market") else MODEL_CANDIDATES_LITE
    with open("watchlist.json", "r", encoding="utf-8") as f:
        wl = json.load(f)

    selected_sectors = wl.get("selected_sectors", [])
    sector_catalog = wl.get("sector_catalog", {})
    for sec_name, default_list in DEFAULT_NEW_SECTORS.items():
        if sec_name not in sector_catalog:
            sector_catalog[sec_name] = default_list

    my_stocks_raw = [s for s in wl.get("my_stocks", []) if s.get("active", True)]
    target_map = {}
    for s in my_stocks_raw:
        ticker = s["ticker"].strip().upper()
        target_map[ticker] = {"name": s["name"], "ticker": ticker, "sector": s.get("sector", "기타"), "is_my_stock": True}

    for sec in selected_sectors:
        for s in sector_catalog.get(sec, []):
            tk = s["ticker"].strip().upper()
            if tk in target_map:
                if not target_map[tk].get("sector") or target_map[tk]["sector"] == "기타":
                    target_map[tk]["sector"] = sec
            else:
                target_map[tk] = {"name": s["name"], "ticker": tk, "sector": sec, "is_my_stock": False}

    target_list = list(target_map.values())
    macro = get_macro_data()
    all_metrics = [m for m in (collect_stock_metrics(s) for s in target_list) if m]

    all_stock_analyses = []
    used_model = ""
    total_batches = (len(all_metrics) + BATCH_SIZE - 1) // BATCH_SIZE
    for b_idx in range(total_batches):
        batch = all_metrics[b_idx * BATCH_SIZE : (b_idx + 1) * BATCH_SIZE]
        res, model_name = call_gemini(build_batch_stock_prompt(mode, macro, compact_metrics_for_prompt(batch)), candidates)
        used_model = model_name
        all_stock_analyses.extend(res.get("stock_analyses", []))
        if b_idx < total_batches - 1:
            time.sleep(3)

    raw_by_tk = {m["ticker"]: m for m in all_metrics}
    for sa in all_stock_analyses:
        tk = sa.get("ticker", "")
        if tk in raw_by_tk:
            sa["is_my_stock"] = bool(raw_by_tk[tk].get("is_my_stock", False))

    summaries_for_step2 = []
    for sa in all_stock_analyses:
        tk = sa.get("ticker", "")
        rm = raw_by_tk.get(tk, {})
        summaries_for_step2.append({
            "name": sa.get("name"), "ticker": tk, "sector": sa.get("sector") or rm.get("sector"),
            "is_my_stock": sa.get("is_my_stock", False), "price": rm.get("price"), "change_pct": rm.get("change_pct"),
            "consensus": sa.get("consensus"), "cycle_stage": sa.get("cycle_stage"),
            "track_a_score": sa.get("track_a_masters", {}).get("score"),
            "track_b_score": sa.get("track_b_pure_ai", {}).get("score"),
            "targets": sa.get("targets"), "outlook": sa.get("outlook")
        })

    time.sleep(3)
    summary_res, used_model = call_gemini(build_summary_prompt(mode, macro, selected_sectors, summaries_for_step2), candidates)

    output = {
        "updated_at": NOW_KST.strftime("%Y-%m-%d %H:%M KST"),
        "mode": mode, "model_used": used_model, "selected_sectors": selected_sectors,
        "macro": macro, "raw_metrics": raw_by_tk,
        "analysis": {
            "market_summary": summary_res.get("market_summary", {}),
            "sector_analyses": summary_res.get("sector_analyses", []),
            "top_picks": summary_res.get("top_picks", []),
            "stock_analyses": all_stock_analyses
        }
    }
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
