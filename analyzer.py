import os
import re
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

# ===== 2. 무료 데이터 수집 (3년 장기 사이클 포함) =====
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
                    "change_pct": round(chg, 2),
                    "pos_52w_pct": pos_1y
                }
        except Exception as e:
            macro[label] = {"error": str(e)}
    return macro

def calc_rsi(series, period=14):
    delta = series.diff()
    gain = delta.clip(lower=0).rolling(window=period).mean()
    loss = -delta.clip(upper=0).rolling(window=period).mean()
    rs = gain / loss.replace(0, 1e-9)
    val = (100 - (100 / (1 + rs))).iloc[-1]
    return round(float(val), 1) if pd.notna(val) else 50.0

def get_news_headlines(query, limit=2):
    try:
        q = urllib.parse.quote(f"{query} 주가")
        url = f"https://news.google.com/rss/search?q={q}&hl=ko&gl=KR&ceid=KR:ko"
        feed = feedparser.parse(url)
        # 뉴스 제목 내 쌍따옴표 제거하여 JSON 안정성 확보
        return [entry.title.replace('"', "'") for entry in feed.entries[:limit]]
    except Exception:
        return []

def collect_stock_metrics(item):
    """종목별 최근 3년 장기 사이클 지표 + 단기 기술적 지표 + 재무 + 뉴스 수집"""
    ticker = item["ticker"]
    try:
        t = yf.Ticker(ticker)
        hist = t.history(period="3y")
        if len(hist) < 5:
            return None

        close = hist["Close"]
        curr = float(close.iloc[-1])
        prev = float(close.iloc[-2])
        chg_pct = round(((curr - prev) / prev) * 100, 2)

        ma20 = round(float(close.tail(20).mean()), 0)
        ma60 = round(float(close.tail(60).mean()), 0)
        ma200 = round(float(close.tail(200).mean()), 0) if len(close) >= 200 else ma60

        c1y = close.tail(250)
        low_52w, high_52w = float(c1y.min()), float(c1y.max())
        pos_52w = round(((curr - low_52w) / max(high_52w - low_52w, 1e-9)) * 100, 1)

        low_3y, high_3y = float(close.min()), float(close.max())
        pos_3y = round(((curr - low_3y) / max(high_3y - low_3y, 1e-9)) * 100, 1)

        ret_1y = round(((curr - float(c1y.iloc[0])) / max(float(c1y.iloc[0]), 1e-9)) * 100, 1)
        ret_3y = round(((curr - float(close.iloc[0])) / max(float(close.iloc[0]), 1e-9)) * 100, 1)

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

        rsi = calc_rsi(close)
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
            "is_my_stock": item.get("is_my_stock", False),
            "price": round(curr, 0),
            "change_pct": chg_pct,
            "ma20": ma20,
            "ma60": ma60,
            "ma200": ma200,
            "trend": trend,
            "pos_52w_pct": pos_52w,
            "pos_3y_pct": pos_3y,
            "ret_1y_pct": ret_1y,
            "ret_3y_pct": ret_3y,
            "high_3y": round(high_3y, 0),
            "low_3y": round(low_3y, 0),
            "rsi14": rsi,
            "vol_ratio": vol_ratio,
            "per": round(per, 2) if isinstance(per, (int, float)) else None,
            "pbr": round(pbr, 2) if isinstance(pbr, (int, float)) else None,
            "roe_pct": round(roe * 100, 1) if isinstance(roe, (int, float)) else None,
            "news": get_news_headlines(item["name"], limit=2)
        }
    except Exception:
        return None

# ===== 3. JSON 안전 파싱 및 Gemini API 호출 =====
def safe_parse_json(raw_text):
    """AI 응답에서 코드블록/후행 쉼표/제어문자를 정리해 안전하게 JSON 파싱"""
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        text = text[start:end + 1]

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    cleaned = re.sub(r",\s*([}\]])", r"\1", text)
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", cleaned)
    return json.loads(cleaned)

def discover_available_models():
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models?key={GEMINI_API_KEY}"
        resp = requests.get(url, timeout=30)
        if resp.status_code != 200:
            return []
        models = resp.json().get("models", [])
        usable = []
        for m in models:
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
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": 16384,
            "responseMimeType": "application/json"
        }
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
            print(f"[AI 호출 시도 {attempt}/2] 모델: {model_name}")
            try:
                resp = requests.post(url, json=payload, timeout=150)
            except Exception as e:
                print(f"[안내] {model_name} 네트워크 오류: {e}")
                last_error = str(e)
                break

            if resp.status_code != 200:
                print(f"[안내] {model_name} 실패 (HTTP {resp.status_code}): {resp.text[:200]}")
                last_error = f"HTTP {resp.status_code}: {resp.text[:300]}"
                break

            try:
                cand = resp.json()["candidates"][0]
                finish_reason = cand.get("finishReason", "")
                raw_text = cand["content"]["parts"][0]["text"]
                parsed = safe_parse_json(raw_text)
                print(f"[성공] 모델: {model_name} (finishReason={finish_reason}, 길이={len(raw_text)}자)")
                return parsed, model_name
            except Exception as e:
                print(f"[안내] {model_name} JSON 파싱 실패 (시도 {attempt}/2): {e}")
                last_error = f"JSON 파싱 실패: {e}"

        if not queue and not discovered:
            discovered = True
            auto_models = discover_available_models()
            print(f"[자동 탐색된 모델]: {auto_models}")
            for am in auto_models:
                if am not in tried:
                    queue.append(am)

    raise RuntimeError(f"모든 Gemini 모델 호출 실패 (시도: {tried}) / 마지막 오류: {last_error}")

def build_prompt(mode, macro, selected_sectors, all_metrics):
    mode_desc = {
        "pre_market": "장 시작 2시간 전 (미국장 마감·환율·야간 뉴스 중심 코스피 예상 흐름 분석)",
        "intraday_am": "장 시작 1시간 후 (시초가 흐름 및 변동 종목 빠른 점검)",
        "intraday_pm": "장 시작 4시간 후 (오후장 추세 유지 여부 및 수급 점검)",
        "post_market": "장 마감 30분 후 (확정 종가 및 3년 사이클 기반 투트랙 심층 분석·섹터별 추천)"
    }.get(mode, "수시 점검")

    return f"""
당신은 한국 주식(코스피/코스닥) 스윙·중장기 투자 전문 AI 애널리스트입니다.
반드시 아래 제공된 실제 시세·3년 장기 사이클 위치(pos_3y_pct, ma200, ret_1y_pct 등)·재무·뉴스 데이터만 사실 근거로 삼고, 없는 뉴스나 수치를 지어내지 마세요.
단, 산업별 사이클(반도체·조선·로봇·방산 등), 밸류체인, 역사적 상승/하락 패턴 해석에는 학습된 지식을 적극 활용하세요.

[작성 규칙 - 매우 중요]
1. 반드시 문법 오류가 없는 완벽한 JSON 객체 하나만 출력하세요.
2. 문자열 값 안에는 쌍따옴표(")를 쓰지 말고 작은따옴표(')만 사용하세요.
3. 마지막 항목 뒤에 쉼표(,)를 붙이지 마세요.
4. 각 항목의 설명은 핵심만 담아 1~2문장으로 간결하게 작성하세요.

[실행 시점]: {NOW_KST.strftime('%Y-%m-%d %H:%M KST')} / 모드: {mode_desc}
[거시·시장 데이터]: {json.dumps(macro, ensure_ascii=False)}
[사용자 선택 관심 섹터]: {json.dumps(selected_sectors, ensure_ascii=False)}
[수집된 종목별 3년 사이클·재무·뉴스 데이터]: {json.dumps(all_metrics, ensure_ascii=False)}

아래 JSON 스키마를 정확히 지켜 한국어로 응답하세요:
{{
  "market_summary": {{
    "kospi_outlook": "코스피 향후 흐름 및 미국장 영향 요약 (2~3문장)",
    "market_mode": "공격 / 중립 / 방어 중 택1",
    "cycle_diagnosis": "현재 코스피 및 거시경제 사이클 위치 진단 1~2문장",
    "key_drivers": ["핵심 변수 1", "핵심 변수 2", "핵심 변수 3"]
  }},
  "sector_analyses": [
    {{
      "sector": "선택된 관심 섹터명",
      "cycle_stage": "바닥권 / 회복 초기 / 본격 확장 / 과열 경계 / 조정기 중 택1",
      "outlook": "해당 섹터의 업황 사이클 및 향후 3~6개월 흐름 분석 (2문장)",
      "key_catalyst": "핵심 상승 모멘텀 1문장",
      "recommended_stocks": [
        {{
          "name": "종목명",
          "ticker": "티커",
          "current_price": 0,
          "target_1": 0,
          "target_2": 0,
          "stop_loss": 0,
          "consensus": "강력 추천 / 선제적 관심 / 관망 중 택1",
          "reason": "이 섹터에서 이 종목을 추천하는 핵심 이유 1~2문장"
        }}
      ]
    }}
  ],
  "top_picks": [
    {{
      "name": "종목명",
      "ticker": "티커",
      "sector": "섹터명",
      "consensus": "강력 추천 / 선제적 관심 / 관망 / 가치 함정 경계 중 택1",
      "current_price": 0,
      "target_1": 0,
      "target_2": 0,
      "stop_loss": 0,
      "reason": "전체 종목 중 최우선 추천 사유 1~2문장"
    }}
  ],
  "stock_analyses": [
    {{
      "name": "종목명",
      "ticker": "티커",
      "sector": "섹터명",
      "is_my_stock": true,
      "consensus": "강력 추천 / 선제적 관심 / 관망 / 가치 함정 경계",
      "cycle_comment": "최근 3년 주가 위치(pos_3y_pct)와 200일선 기준 사이클 해석 1문장",
      "track_a_masters": {{
        "score": 0,
        "verdict": "매수 / 관망 / 주의",
        "comment": "버핏·린치·오닐·달리오 관점 핵심 요약 1~2문장"
      }},
      "track_b_pure_ai": {{
        "score": 0,
        "verdict": "매수 / 관망 / 주의",
        "comment": "산업 사이클·밸류체인·수주 모멘텀 종합 의견 1~2문장"
      }},
      "targets": {{
        "target_1_conservative": 0,
        "target_2_optimistic": 0,
        "stop_loss_review": 0
      }},
      "outlook": "향후 1~3개월 주가 흐름 시나리오 1~2문장",
      "risk": "핵심 리스크 1문장"
    }}
  ]
}}
"""

def main():
    mode = detect_mode()
    candidates = MODEL_CANDIDATES_MAIN if mode in ("pre_market", "post_market") else MODEL_CANDIDATES_LITE
    print(f"실행 모드: {mode} / 후보 모델: {candidates}")

    with open("watchlist.json", "r", encoding="utf-8") as f:
        wl = json.load(f)

    selected_sectors = wl.get("selected_sectors", [])
    sector_catalog = wl.get("sector_catalog", {})
    my_stocks_raw = [s for s in wl.get("my_stocks", []) if s.get("active", True)]

    target_map = {}
    for s in my_stocks_raw:
        target_map[s["ticker"]] = {
            "name": s["name"],
            "ticker": s["ticker"],
            "sector": s.get("sector", "기타"),
            "is_my_stock": True
        }

    for sec in selected_sectors:
        for s in sector_catalog.get(sec, []):
            if s["ticker"] in target_map:
                target_map[s["ticker"]]["sector"] = sec
            else:
                target_map[s["ticker"]] = {
                    "name": s["name"],
                    "ticker": s["ticker"],
                    "sector": sec,
                    "is_my_stock": False
                }

    # 응답 길이 안정화를 위해 최대 14개 종목으로 제한
    target_list = list(target_map.values())[:14]
    print(f"분석 대상 종목 수: {len(target_list)}개 / 관심 섹터: {selected_sectors}")

    macro = get_macro_data()
    all_metrics = [m for m in (collect_stock_metrics(s) for s in target_list) if m]

    prompt = build_prompt(mode, macro, selected_sectors, all_metrics)
    ai_result, used_model = call_gemini(prompt, candidates)

    output = {
        "updated_at": NOW_KST.strftime("%Y-%m-%d %H:%M KST"),
        "mode": mode,
        "model_used": used_model,
        "selected_sectors": selected_sectors,
        "macro": macro,
        "raw_metrics": {s["ticker"]: s for s in all_metrics},
        "analysis": ai_result
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    print(f"data.json 저장 완료! (사용 모델: {used_model})")

if __name__ == "__main__":
    main()
