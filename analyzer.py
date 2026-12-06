import os
import json
import urllib.parse
from datetime import datetime, timezone, timedelta
import requests
import feedparser
import yfinance as yf
import pandas as pd

# ===== 1. 기본 설정 =====
KST = timezone(timedelta(hours=9))
NOW_KST = datetime.now(KST)

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
# 필요 시 Google AI Studio에서 확인한 최신 무료 모델명으로 한 줄만 교체하면 됩니다.
MODEL_MAIN = os.environ.get("GEMINI_MODEL_MAIN", "gemini-2.5-flash")
MODEL_LITE = os.environ.get("GEMINI_MODEL_LITE", "gemini-2.5-flash-lite")

def detect_mode():
    """실행 시각(KST) 또는 수동 입력에 따라 분석 모드와 모델 결정"""
    manual_mode = os.environ.get("RUN_MODE", "auto")
    if manual_mode != "auto":
        return manual_mode
    hour = NOW_KST.hour
    if hour < 9:
        return "pre_market"      # 07:00 장전 2시간 전
    elif hour < 12:
        return "intraday_am"     # 10:00 장 시작 1시간 후
    elif hour < 15:
        return "intraday_pm"     # 13:00 장 시작 4시간 후
    else:
        return "post_market"     # 16:00 장 마감 30분 후

# ===== 2. 무료 데이터 수집 =====
def get_macro_data():
    """미국 주요 지수, 환율, 코스피 수집"""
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
            hist = yf.Ticker(sym).history(period="5d")
            if len(hist) >= 2:
                curr = float(hist["Close"].iloc[-1])
                prev = float(hist["Close"].iloc[-2])
                chg = ((curr - prev) / prev) * 100
                macro[label] = {"price": round(curr, 2), "change_pct": round(chg, 2)}
        except Exception as e:
            macro[label] = {"error": str(e)}
    return macro

def calc_rsi(series, period=14):
    delta = series.diff()
    gain = delta.clip(lower=0).rolling(window=period).mean()
    loss = -delta.clip(upper=0).rolling(window=period).mean()
    rs = gain / loss.replace(0, 1e-9)
    return round(float((100 - (100 / (1 + rs))).iloc[-1]), 1)

def get_news_headlines(query, limit=3):
    """Google News RSS에서 무료로 최신 뉴스 헤드라인 수집"""
    try:
        q = urllib.parse.quote(f"{query} 주가")
        url = f"https://news.google.com/rss/search?q={q}&hl=ko&gl=KR&ceid=KR:ko"
        feed = feedparser.parse(url)
        return [entry.title for entry in feed.entries[:limit]]
    except Exception:
        return []

def collect_stock_metrics(item):
    """종목별 시세·기술적 지표·재무지표·최신 뉴스 수집"""
    ticker = item["ticker"]
    try:
        t = yf.Ticker(ticker)
        hist = t.history(period="3mo")
        if len(hist) < 2:
            return None

        curr = float(hist["Close"].iloc[-1])
        prev = float(hist["Close"].iloc[-2])
        chg_pct = round(((curr - prev) / prev) * 100, 2)
        ma20 = round(float(hist["Close"].tail(20).mean()), 0)
        ma60 = round(float(hist["Close"].tail(60).mean()), 0)
        rsi = calc_rsi(hist["Close"])
        vol_avg = float(hist["Volume"].tail(20).mean()) or 1
        vol_ratio = round(float(hist["Volume"].iloc[-1]) / vol_avg, 2)

        info = t.info or {}
        per = info.get("trailingPE") or info.get("forwardPE")
        pbr = info.get("priceToBook")
        roe = info.get("returnOnEquity")

        return {
            "name": item["name"],
            "ticker": ticker,
            "sector": item.get("sector", ""),
            "price": round(curr, 0),
            "change_pct": chg_pct,
            "ma20": ma20,
            "ma60": ma60,
            "rsi14": rsi,
            "vol_ratio": vol_ratio,
            "per": round(per, 2) if isinstance(per, (int, float)) else None,
            "pbr": round(pbr, 2) if isinstance(pbr, (int, float)) else None,
            "roe_pct": round(roe * 100, 1) if isinstance(roe, (int, float)) else None,
            "news": get_news_headlines(item["name"], limit=3)
        }
    except Exception:
        return None

def screen_pool(pool_metrics, top_n=4):
    """1차 코드 스크리닝: 저평가 + 과매도/거래량 유입 기준 상위 종목 추출"""
    def score(s):
        pts = 0
        if s["pbr"] and 0 < s["pbr"] <= 1.2: pts += 2
        if s["per"] and 0 < s["per"] <= 15: pts += 2
        if s["roe_pct"] and s["roe_pct"] >= 8: pts += 2
        if s["rsi14"] <= 40: pts += 2
        if s["vol_ratio"] >= 1.3 and s["change_pct"] > 0: pts += 2
        return pts

    ranked = sorted(pool_metrics, key=score, reverse=True)
    return ranked[:top_n]

# ===== 3. Gemini API 호출 (자동 Fallback 포함) =====
def call_gemini(prompt, model_name):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={GEMINI_API_KEY}"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.3,
            "responseMimeType": "application/json"
        }
    }
    resp = requests.post(url, json=payload, timeout=90)
    if resp.status_code == 429 and model_name != MODEL_LITE:
        print(f"[안내] {model_name} 한도 초과 → {MODEL_LITE}로 자동 전환")
        return call_gemini(prompt, MODEL_LITE)
    resp.raise_for_status()
    text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
    return json.loads(text)

def build_prompt(mode, macro, my_stocks, screened_stocks):
    mode_desc = {
        "pre_market": "장 시작 2시간 전 (미국장 마감·환율·야간 뉴스 중심 코스피 예상 흐름 분석)",
        "intraday_am": "장 시작 1시간 후 (시초가 흐름 및 변동 종목 빠른 점검)",
        "intraday_pm": "장 시작 4시간 후 (오후장 추세 유지 여부 및 수급 점검)",
        "post_market": "장 마감 30분 후 (확정 종가 기반 투트랙 심층 분석, 목표가 산출 및 추천)"
    }.get(mode, "수시 점검")

    return f"""
당신은 한국 주식(코스피/코스닥) 스윙·중장기 투자 전문 AI 애널리스트입니다.
반드시 아래에 제공된 실제 시세·재무·뉴스 데이터만 사실 근거로 삼고, 없는 뉴스나 수치를 지어내지 마세요.
단, 산업 구조·밸류체인·역사적 시장 패턴 해석에는 학습된 지식을 적극 활용하세요.

[실행 시점]: {NOW_KST.strftime('%Y-%m-%d %H:%M KST')} / 모드: {mode_desc}
[거시·시장 데이터]: {json.dumps(macro, ensure_ascii=False)}
[내 관심 종목 데이터]: {json.dumps(my_stocks, ensure_ascii=False)}
[1차 스크리닝 후보 종목]: {json.dumps(screened_stocks, ensure_ascii=False)}

아래 JSON 스키마를 정확히 지켜 한국어로 응답하세요:
{{
  "market_summary": {{
    "kospi_outlook": "코스피 향후 흐름 및 미국장 영향 요약 (3~4문장)",
    "market_mode": "공격 / 중립 / 방어 중 택1",
    "key_drivers": ["핵심 변수 1", "핵심 변수 2", "핵심 변수 3"]
  }},
  "top_picks": [
    {{
      "name": "종목명",
      "ticker": "티커",
      "consensus": "강력 추천 / 선제적 관심 / 관망 / 가치 함정 경계 중 택1",
      "current_price": 0,
      "target_1": 0,
      "target_2": 0,
      "stop_loss": 0,
      "reason": "핵심 추천/선정 사유 2문장"
    }}
  ],
  "stock_analyses": [
    {{
      "name": "종목명",
      "ticker": "티커",
      "is_my_stock": true,
      "consensus": "강력 추천 / 선제적 관심 / 관망 / 가치 함정 경계",
      "track_a_masters": {{
        "score": 0,
        "verdict": "매수 / 관망 / 주의",
        "comment": "버핏(가치/안전마진)·린치(성장)·오닐(추세)·달리오(거시) 관점 요약"
      }},
      "track_b_pure_ai": {{
        "score": 0,
        "verdict": "매수 / 관망 / 주의",
        "comment": "공식에 얽매이지 않은 산업·업황·밸류체인·수주 모멘텀 종합 의견"
      }},
      "targets": {{
        "target_1_conservative": 0,
        "target_2_optimistic": 0,
        "stop_loss_review": 0
      }},
      "outlook": "향후 1~3개월 주가 흐름 시나리오 (상승/하락 조건 포함)",
      "risk": "가장 주의해야 할 핵심 리스크 1가지"
    }}
  ]
}}
"""

def main():
    mode = detect_mode()
    use_model = MODEL_MAIN if mode in ("pre_market", "post_market") else MODEL_LITE
    print(f"실행 모드: {mode} / 사용 모델: {use_model}")

    with open("watchlist.json", "r", encoding="utf-8") as f:
        wl = json.load(f)

    macro = get_macro_data()
    my_metrics = [m for m in (collect_stock_metrics(s) for s in wl["my_stocks"]) if m]
    pool_metrics = [m for m in (collect_stock_metrics(s) for s in wl["kospi_pool"]) if m]
    screened = screen_pool(pool_metrics, top_n=4)

    prompt = build_prompt(mode, macro, my_metrics, screened)
    ai_result = call_gemini(prompt, use_model)

    output = {
        "updated_at": NOW_KST.strftime("%Y-%m-%d %H:%M KST"),
        "mode": mode,
        "model_used": use_model,
        "macro": macro,
        "raw_metrics": {s["ticker"]: s for s in (my_metrics + screened)},
        "analysis": ai_result
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    print("data.json 저장 완료!")

if __name__ == "__main__":
    main()
