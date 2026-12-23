import os
import re
import time
import json
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
import requests
import feedparser
import yfinance as yf
import pandas as pd

KST = timezone(timedelta(hours=9))
NOW_KST = datetime.now(KST)

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
DART_API_KEY = os.environ.get("DART_API_KEY", "").strip()
CYCLE_STATE_FILE = "cycle_state.json"
KAKAO_NOTIFY = os.environ.get("KAKAO_NOTIFY", "false").strip().lower() == "true"
KAKAO_REST_API_KEY = os.environ.get("KAKAO_REST_API_KEY", "").strip()
KAKAO_REFRESH_TOKEN = os.environ.get("KAKAO_REFRESH_TOKEN", "").strip()
DASHBOARD_URL = os.environ.get("DASHBOARD_URL", "https://apollo121712-del.github.io/my-stoc/").strip()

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

BATCH_SIZE = 5
SECTOR_MAX_STOCKS = 3

MODE_LABELS = {
    "pre_market": "장전 브리핑",
    "intraday_am": "장중 오전 점검",
    "intraday_pm": "장중 오후 점검",
    "post_market": "장마감 심층 리포트"
}

DEFAULT_NEW_SECTORS = {
    "반도체": [
        {"name": "삼성전자", "ticker": "005930.KS"},
        {"name": "SK하이닉스", "ticker": "000660.KS"},
        {"name": "한미반도체", "ticker": "042700.KS"},
        {"name": "리노공업", "ticker": "058470.KQ"},
        {"name": "HPSP", "ticker": "403870.KQ"},
        {"name": "DB하이텍", "ticker": "000990.KS"}
    ],
    "조선": [
        {"name": "HD현대중공업", "ticker": "329180.KS"},
        {"name": "삼성중공업", "ticker": "010140.KS"},
        {"name": "한화오션", "ticker": "042660.KS"},
        {"name": "한화엔진", "ticker": "082740.KS"},
        {"name": "HD한국조선해양", "ticker": "009540.KS"},
        {"name": "HD현대미포", "ticker": "010620.KS"}
    ],
    "로봇": [
        {"name": "레인보우로보틱스", "ticker": "277810.KQ"},
        {"name": "두산로보틱스", "ticker": "454910.KS"},
        {"name": "에스피지", "ticker": "058610.KQ"},
        {"name": "로보티즈", "ticker": "108490.KQ"},
        {"name": "뉴로메카", "ticker": "348340.KQ"},
        {"name": "유일로보틱스", "ticker": "388720.KQ"}
    ],
    "2차전지": [
        {"name": "LG에너지솔루션", "ticker": "373220.KS"},
        {"name": "POSCO퓨처엠", "ticker": "003670.KS"},
        {"name": "에코프로비엠", "ticker": "247540.KQ"},
        {"name": "삼성SDI", "ticker": "006400.KS"},
        {"name": "에코프로", "ticker": "086520.KQ"},
        {"name": "엘앤에프", "ticker": "066970.KS"}
    ],
    "자동차": [
        {"name": "현대차", "ticker": "005380.KS"},
        {"name": "기아", "ticker": "000270.KS"},
        {"name": "현대모비스", "ticker": "012330.KS"},
        {"name": "현대위아", "ticker": "011210.KS"},
        {"name": "한온시스템", "ticker": "018880.KS"}
    ],
    "방산": [
        {"name": "한화에어로스페이스", "ticker": "012450.KS"},
        {"name": "LIG넥스원", "ticker": "079550.KS"},
        {"name": "현대로템", "ticker": "064350.KS"},
        {"name": "한국항공우주", "ticker": "047810.KS"},
        {"name": "한화시스템", "ticker": "272210.KS"}
    ],
    "원전·에너지": [
        {"name": "두산에너빌리티", "ticker": "034020.KS"},
        {"name": "HD현대일렉트릭", "ticker": "267260.KS"},
        {"name": "효성중공업", "ticker": "298040.KS"},
        {"name": "LS ELECTRIC", "ticker": "010120.KS"},
        {"name": "한전기술", "ticker": "052690.KS"}
    ],
    "바이오": [
        {"name": "삼성바이오로직스", "ticker": "207940.KS"},
        {"name": "셀트리온", "ticker": "068270.KS"},
        {"name": "알테오젠", "ticker": "196170.KQ"},
        {"name": "유한양행", "ticker": "000100.KS"},
        {"name": "리가켐바이오", "ticker": "141080.KQ"}
    ],
    "인터넷·AI": [
        {"name": "NAVER", "ticker": "035420.KS"},
        {"name": "카카오", "ticker": "035720.KS"},
        {"name": "삼성SDS", "ticker": "018260.KS"},
        {"name": "더존비즈온", "ticker": "012510.KS"},
        {"name": "크래프톤", "ticker": "259960.KS"}
    ],
    "항공우주": [
        {"name": "한국항공우주", "ticker": "047810.KS"},
        {"name": "한화에어로스페이스", "ticker": "012450.KS"},
        {"name": "인텔리안테크", "ticker": "189300.KQ"},
        {"name": "쎄트렉아이", "ticker": "099320.KQ"},
        {"name": "AP위성", "ticker": "211270.KQ"}
    ],
    "건설": [
        {"name": "현대건설", "ticker": "000720.KS"},
        {"name": "GS건설", "ticker": "006360.KS"},
        {"name": "아이에스동서", "ticker": "010780.KS"},
        {"name": "DL이앤씨", "ticker": "375500.KS"},
        {"name": "대우건설", "ticker": "047040.KS"}
    ],
    "철강": [
        {"name": "POSCO홀딩스", "ticker": "005490.KS"},
        {"name": "현대제철", "ticker": "004020.KS"},
        {"name": "세아베스틸지주", "ticker": "001430.KS"},
        {"name": "동국제강", "ticker": "460860.KS"},
        {"name": "고려아연", "ticker": "010130.KS"}
    ],
    "석유화학": [
        {"name": "LG화학", "ticker": "051910.KS"},
        {"name": "롯데케미칼", "ticker": "011170.KS"},
        {"name": "금호석유", "ticker": "011780.KS"},
        {"name": "한화솔루션", "ticker": "009830.KS"},
        {"name": "대한유화", "ticker": "006650.KS"}
    ],
    "통신": [
        {"name": "SK텔레콤", "ticker": "017670.KS"},
        {"name": "KT", "ticker": "030200.KS"},
        {"name": "LG유플러스", "ticker": "032640.KS"},
        {"name": "KTcs", "ticker": "058850.KS"}
    ],
    "금융": [
        {"name": "KB금융", "ticker": "105560.KS"},
        {"name": "신한지주", "ticker": "055550.KS"},
        {"name": "메리츠금융지주", "ticker": "138040.KS"},
        {"name": "하나금융지주", "ticker": "086790.KS"},
        {"name": "우리금융지주", "ticker": "316140.KS"}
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

def normalize_verdict(score):
    """점수 구간과 의견을 100% 일치시킴"""
    sc = parse_num(score)
    if sc is None:
        return "관망"
    if sc >= 80:
        return "강력 매수"
    if sc >= 70:
        return "매수"
    if sc >= 55:
        return "관망"
    return "주의"

def round_krx_tick(price):
    """한국거래소(KRX) 호가 단위에 맞춰 목표가/손절가 반올림"""
    if price is None or price <= 0:
        return 0
    p = float(price)
    if p < 2000:
        tick = 1
    elif p < 5000:
        tick = 5
    elif p < 20000:
        tick = 10
    elif p < 50000:
        tick = 50
    elif p < 200000:
        tick = 100
    elif p < 500000:
        tick = 500
    else:
        tick = 1000
    return int(round(p / tick) * tick)

def _extract_zone_bounds(zone_str):
    if not zone_str or not isinstance(zone_str, str):
        return None, None
    nums = [parse_num(x) for x in re.findall(r"[\d,]+", zone_str)]
    nums = [n for n in nums if n and n >= 100]
    if len(nums) >= 2:
        return min(nums[0], nums[1]), max(nums[0], nums[1])
    if len(nums) == 1:
        return nums[0], nums[0]
    return None, None

def determine_target_mode(sa, rm=None):
    """종목의 투자 의견/점수에 따라 가격 가이드 모드('buy' | 'hold' | 'caution') 결정"""
    if not isinstance(sa, dict):
        return "hold"
    cons = str(sa.get("consensus") or "")
    stage = str(sa.get("cycle_stage") or "")
    if sa.get("is_structural_decline") or ("⑥" in stage) or ("사양" in stage) or ("쇠퇴" in stage) or ("함정" in cons) or ("주의" in cons):
        return "caution"

    ta = sa.get("track_a_masters") or {}
    tb = sa.get("track_b_pure_ai") or {}
    sc_a = parse_num(ta.get("score"))
    sc_b = parse_num(tb.get("score"))
    v_a = str(ta.get("verdict") or "")
    v_b = str(tb.get("verdict") or "")

    is_buy_cons = ("강력" in cons) or ("선제" in cons) or ("추천" in cons) or ("관심" in cons)
    has_caution = (v_a == "주의") or (v_b == "주의") or (sc_a is not None and sc_a < 55) or (sc_b is not None and sc_b < 55)
    if has_caution and not is_buy_cons:
        return "caution"

    scores = [x for x in (sc_a, sc_b) if x is not None]
    avg_sc = (sum(scores) / len(scores)) if scores else 60.0
    if is_buy_cons or avg_sc >= 70.0:
        return "buy"
    return "hold"

def sanitize_stock_targets(sa, rm):
    """투자의견('buy'|'hold'|'caution')에 맞춰 목표가/반등매도가/하방지지선을 일관되게 산출·교정"""
    if not isinstance(sa, dict) or not isinstance(rm, dict):
        return
    curr = parse_num(rm.get("price"))
    if not curr or curr <= 0:
        return

    tg = sa.get("targets")
    if not isinstance(tg, dict):
        tg = {}
        sa["targets"] = tg

    tmode = determine_target_mode(sa, rm)
    t1 = parse_num(tg.get("target_1_conservative"))
    t2 = parse_num(tg.get("target_2_optimistic"))
    sl = parse_num(tg.get("stop_loss_review"))

    def _fix_scale(val):
        if val is None or val <= 0:
            return None
        if val > curr * 5.0 and curr * 0.75 <= (val / 10.0) <= curr * 2.0:
            return val / 10.0
        if val < curr * 0.25 and curr * 0.75 <= (val * 10.0) <= curr * 2.0:
            return val * 10.0
        return val

    t1 = _fix_scale(t1)
    t2 = _fix_scale(t2)
    sl = _fix_scale(sl)

    vp = rm.get("volume_profile") or {}
    _, res_hi = _extract_zone_bounds(vp.get("resistance_zone"))
    sup_lo, sup_hi = _extract_zone_bounds(vp.get("support_zone"))
    high_10y = parse_num(rm.get("high_10y"))

    if tmode == "caution":
        # 주의·경계 종목: 상승 목표가 대신 [반등 매도가(비중축소) / 1차 하방 지지선 / 2차 하방 위험선] 산출
        if t1 is None or t1 < curr * 1.015 or t1 > curr * 1.08:
            t1 = curr * 1.04
        t1 = round_krx_tick(t1)
        if t1 <= curr:
            t1 = round_krx_tick(curr * 1.03)

        if t2 is None or t2 >= curr * 0.96 or t2 < curr * 0.84:
            if sup_hi and curr * 0.87 <= sup_hi <= curr * 0.95:
                t2 = sup_hi
            else:
                t2 = curr * 0.91
        t2 = round_krx_tick(t2)
        if t2 >= curr:
            t2 = round_krx_tick(curr * 0.91)

        if sl is None or sl >= t2 * 0.96 or sl < curr * 0.72:
            if sup_lo and curr * 0.76 <= sup_lo < t2 * 0.95:
                sl = sup_lo
            else:
                sl = min(t2 * 0.91, curr * 0.83)
        sl = round_krx_tick(sl)
        if sl >= t2:
            sl = round_krx_tick(t2 * 0.92)

    elif tmode == "hold":
        # 관망 종목: [단기 반등 상단 / 눌림목 재진입가 / 이탈 주의(손절)] 산출
        if t1 is None or t1 < curr * 1.03 or t1 > curr * 1.15:
            if res_hi and curr * 1.04 <= res_hi <= curr * 1.14:
                t1 = res_hi
            else:
                t1 = curr * 1.08
        t1 = round_krx_tick(t1)
        if t1 <= curr:
            t1 = round_krx_tick(curr * 1.05)

        if t2 is None or t2 >= curr * 0.985 or t2 < curr * 0.88:
            if sup_hi and curr * 0.90 <= sup_hi <= curr * 0.97:
                t2 = sup_hi
            else:
                t2 = curr * 0.94
        t2 = round_krx_tick(t2)
        if t2 >= curr:
            t2 = round_krx_tick(curr * 0.94)

        if sl is None or sl >= t2 * 0.97 or sl < curr * 0.80:
            if sup_lo and curr * 0.82 <= sup_lo < t2 * 0.96:
                sl = sup_lo
            else:
                sl = min(t2 * 0.94, curr * 0.88)
        sl = round_krx_tick(sl)
        if sl >= t2:
            sl = round_krx_tick(t2 * 0.94)

    else:
        # 매수 우위 종목: [1차 목표(보수) / 2차 목표(낙관) / 재검토(손절)]
        if t1 is None or t1 < curr * 1.05 or t1 > curr * 1.38:
            if res_hi and curr * 1.06 <= res_hi <= curr * 1.30:
                t1 = res_hi
            elif high_10y and curr * 1.08 <= high_10y <= curr * 1.35:
                t1 = high_10y
            else:
                t1 = curr * 1.14
        t1 = round_krx_tick(t1)
        if t1 <= curr:
            t1 = round_krx_tick(curr * 1.08)

        min_t2 = max(t1 * 1.06, curr * 1.14)
        if t2 is None or t2 < min_t2 or t2 > curr * 1.75:
            t2 = max(t1 * 1.12, curr * 1.26)
        t2 = round_krx_tick(t2)
        if t2 <= t1:
            t2 = round_krx_tick(t1 * 1.10)

        if sl is None or sl >= curr * 0.965 or sl < curr * 0.80:
            if sup_lo and curr * 0.84 <= sup_lo <= curr * 0.95:
                sl = sup_lo
            else:
                sl = curr * 0.91
        sl = round_krx_tick(sl)
        if sl >= curr:
            sl = round_krx_tick(curr * 0.92)

    tg["target_mode"] = tmode
    tg["target_1_conservative"] = t1
    tg["target_2_optimistic"] = t2
    tg["stop_loss_review"] = sl

def calc_earnings_supply_score(m):
    """데이터 새로고침 시 모든 섹터 상위 3개 자동 선정을 위한 정량 실적 점수 + 수급 점수 계산"""
    # 1. 실적 점수 (0~100, 기본 50)
    e_pts = 50.0
    op_yoy = m.get("op_yoy_pct")
    rev_yoy = m.get("rev_yoy_pct")
    roe = m.get("roe_pct")
    opm = m.get("op_margin_pct")
    per_st = str(m.get("per_status") or "")
    decl_sc = m.get("decline_risk_score") or 0

    if op_yoy is not None:
        if op_yoy >= 50:
            e_pts += 22
        elif op_yoy >= 25:
            e_pts += 16
        elif op_yoy >= 10:
            e_pts += 11
        elif op_yoy >= 0:
            e_pts += 5
        elif op_yoy <= -30:
            e_pts -= 18
        else:
            e_pts -= 8
    elif rev_yoy is not None:
        if rev_yoy >= 20:
            e_pts += 14
        elif rev_yoy >= 5:
            e_pts += 7
        elif rev_yoy < -10:
            e_pts -= 10

    if rev_yoy is not None:
        if rev_yoy >= 25:
            e_pts += 12
        elif rev_yoy >= 10:
            e_pts += 8
        elif rev_yoy >= 3:
            e_pts += 4
        elif rev_yoy <= -15:
            e_pts -= 10
        elif rev_yoy < 0:
            e_pts -= 4

    if roe is not None:
        if roe >= 18:
            e_pts += 10
        elif roe >= 12:
            e_pts += 7
        elif roe >= 7:
            e_pts += 4
        elif roe < 0:
            e_pts -= 10

    if opm is not None:
        if opm >= 20:
            e_pts += 6
        elif opm >= 10:
            e_pts += 4
        elif opm >= 5:
            e_pts += 2
        elif opm < 0:
            e_pts -= 6

    if "저평가" in per_st or "정당화" in per_st:
        e_pts += 6
    elif "적정" in per_st:
        e_pts += 3
    elif "피크아웃" in per_st:
        e_pts -= 8

    if decl_sc >= 65:
        e_pts -= 30
    elif decl_sc >= 45:
        e_pts -= 12

    earnings_score = int(round(max(0, min(100, e_pts))))

    # 2. 수급 점수 (0~100, 기본 50)
    s_pts = 50.0
    sup = m.get("supply") or {}
    f20 = sup.get("foreign_20d_eok")
    i20 = sup.get("inst_20d_eok")
    f5 = sup.get("foreign_5d_eok")
    i5 = sup.get("inst_5d_eok")
    f_strk = sup.get("foreign_streak") or 0
    i_strk = sup.get("inst_streak") or 0
    trend = str(m.get("trend") or "")
    vol_ratio = m.get("vol_ratio") or 1.0
    chg_pct = m.get("change_pct") or 0.0

    if f20 is not None and i20 is not None:
        if f20 > 0 and i20 > 0:
            s_pts += 20
            if (f20 + i20) >= 500:
                s_pts += 5
        elif f20 < 0 and i20 < 0:
            s_pts -= 16
        elif (f20 + i20) > 0:
            s_pts += 10
        else:
            s_pts += 2

    if f5 is not None and i5 is not None:
        if f5 > 0 and i5 > 0:
            s_pts += 10
        elif (f5 + i5) > 0:
            s_pts += 5
        elif f5 < 0 and i5 < 0:
            s_pts -= 8

    if f_strk >= 3:
        s_pts += 6
    elif f_strk <= -3:
        s_pts -= 6

    if i_strk >= 3:
        s_pts += 6
    elif i_strk <= -3:
        s_pts -= 6

    if "장기 정배열" in trend:
        s_pts += 8
    elif "바닥권 단기 반등" in trend or "장기 상승 중 단기 조정" in trend:
        s_pts += 3
    elif "장기 역배열" in trend:
        s_pts -= 8

    if vol_ratio >= 1.5 and chg_pct > 0:
        s_pts += 4

    supply_score = int(round(max(0, min(100, s_pts))))
    es_total_score = round((earnings_score + supply_score) / 2.0, 1)
    return earnings_score, supply_score, es_total_score

SECTOR_PER_BANDS = {
    "바이오": (30.0, 55.0),
    "로봇": (30.0, 55.0),
    "인터넷·AI": (25.0, 50.0),
    "인터넷": (25.0, 50.0),
    "AI": (25.0, 50.0),
    "2차전지": (25.0, 45.0),
    "반도체": (15.0, 28.0),
    "조선": (15.0, 28.0),
    "항공우주": (18.0, 32.0),
    "방산": (18.0, 32.0),
    "원전·에너지": (15.0, 28.0),
    "원전": (15.0, 28.0),
    "전력기기": (15.0, 28.0),
    "기계": (12.0, 22.0),
    "철강": (6.0, 12.0),
    "석유화학": (6.0, 12.0),
    "건설": (6.0, 12.0),
    "자동차": (6.0, 12.0),
    "금융": (5.0, 10.0),
    "통신": (6.0, 11.0),
    "유틸리티": (6.0, 11.0),
}
CYCLICAL_LOW_PER_SECTORS = {"철강", "석유화학", "건설", "자동차"}

def evaluate_sector_per(sector, per, op_yoy_pct=None, rev_yoy_pct=None):
    """업종별 적정 PER 밴드 및 PEG(이익성장률 대비 주가수준) 평가"""
    sec = str(sector or "").strip()
    low, high = SECTOR_PER_BANDS.get(sec, (8.0, 16.0))
    if sec not in SECTOR_PER_BANDS:
        for k, band in SECTOR_PER_BANDS.items():
            if k in sec or sec in k:
                low, high = band
                break
    band_str = f"{int(low)}~{int(high)}배"
    if per is None:
        return {"sector_per_band": band_str, "per_status": "정보 없음", "peg": None}
    if per <= 0:
        return {"sector_per_band": band_str, "per_status": "적자(N/A)", "peg": None}

    growth = op_yoy_pct if (op_yoy_pct is not None and op_yoy_pct > 5.0) else (
        rev_yoy_pct if (rev_yoy_pct is not None and rev_yoy_pct > 5.0) else None
    )
    peg = round(per / growth, 2) if growth else None

    if sec in CYCLICAL_LOW_PER_SECTORS and per < low and (op_yoy_pct is not None and op_yoy_pct <= -15.0):
        status = "피크아웃 경계"
    elif per < low:
        status = "업종 저평가"
    elif per <= high:
        status = "업종 적정"
    elif peg is not None and peg <= 1.25:
        status = "성장 정당화"
    else:
        status = "업종 대비 부담"

    return {
        "sector_per_band": band_str,
        "per_status": status,
        "peg": peg
    }

def fetch_naver_index_basic(index_code="KOSPI"):
    """네이버 증권 지수 API로 KOSPI 등 국내 지수 실시간/마감 종가 우선 조회"""
    for _ in range(2):
        try:
            url = f"https://m.stock.naver.com/api/index/{index_code}/basic"
            resp = requests.get(url, headers=NAVER_HEADERS, timeout=8)
            if resp.status_code != 200:
                time.sleep(0.5)
                continue
            d = resp.json()
            curr = parse_num(d.get("closePrice"))
            diff = parse_num(d.get("compareToPreviousClosePrice"))
            ratio = parse_num(d.get("fluctuationsRatio"))
            if curr is None:
                time.sleep(0.5)
                continue
            cmp_code = str((d.get("compareToPreviousPrice") or {}).get("code", ""))
            if cmp_code in ("4", "5"):
                if diff is not None and diff > 0:
                    diff = -diff
                if ratio is not None and ratio > 0:
                    ratio = -ratio
            prev_close = round(curr - diff, 2) if diff is not None else None
            if ratio is None and prev_close:
                ratio = round(((curr - prev_close) / max(prev_close, 1e-9)) * 100, 2)
            return {
                "price": round(curr, 2),
                "prev_close": prev_close,
                "change_pct": round(ratio, 2) if ratio is not None else 0.0,
                "source": "naver"
            }
        except Exception:
            time.sleep(0.5)
    return None

def get_macro_data():
    symbols = {
        "KOSPI": "^KS11",
        "KOSDAQ": "^KQ11",
        "S&P500": "^GSPC",
        "NASDAQ": "^IXIC",
        "SOX_반도체": "^SOX",
        "USD_KRW": "KRW=X"
    }

    def _fetch_yf_one(sym):
        last_err = "no data"
        for _ in range(2):
            try:
                hist = yf.Ticker(sym).history(period="1y")
                if len(hist) >= 2:
                    curr = float(hist["Close"].iloc[-1])
                    prev = float(hist["Close"].iloc[-2])
                    chg = ((curr - prev) / prev) * 100
                    high_1y = float(hist["Close"].max())
                    low_1y = float(hist["Close"].min())
                    pos_1y = round(((curr - low_1y) / max(high_1y - low_1y, 1e-9)) * 100, 1)
                    return {
                        "price": round(curr, 2),
                        "prev_close": round(prev, 2),
                        "change_pct": round(chg, 2),
                        "pos_52w_pct": pos_1y
                    }
            except Exception as e:
                last_err = str(e)
            time.sleep(0.8)
        return {"error": last_err}

    def _fetch_one(label, sym):
        if label in ("KOSPI", "KOSDAQ"):
            nv = fetch_naver_index_basic(label)
            yf_res = _fetch_yf_one(sym)
            if nv:
                if isinstance(yf_res, dict) and yf_res.get("pos_52w_pct") is not None:
                    nv["pos_52w_pct"] = yf_res["pos_52w_pct"]
                return label, nv
            return label, yf_res
        return label, _fetch_yf_one(sym)

    results = {}
    with ThreadPoolExecutor(max_workers=5) as ex:
        futs = [ex.submit(_fetch_one, k, v) for k, v in symbols.items()]
        for f in futs:
            label, res = f.result()
            results[label] = res

    return {k: results[k] for k in symbols.keys() if k in results}

def fetch_naver_realtime_price(krx_code):
    if not krx_code:
        return None
    try:
        url = f"https://m.stock.naver.com/api/stock/{krx_code}/basic"
        resp = requests.get(url, headers=NAVER_HEADERS, timeout=8)
        if resp.status_code != 200:
            return None
        d = resp.json()
        curr = parse_num(d.get("closePrice"))
        diff = parse_num(d.get("compareToPreviousClosePrice"))
        ratio = parse_num(d.get("fluctuationsRatio"))
        if curr is None:
            return None
        cmp_code = str((d.get("compareToPreviousPrice") or {}).get("code", ""))
        if cmp_code in ("4", "5"):
            if diff is not None and diff > 0:
                diff = -diff
            if ratio is not None and ratio > 0:
                ratio = -ratio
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
        "op_margin_pct": None, "debt_ratio_pct": None, "div_yield_pct": None,
        "rev_yoy_pct": None, "op_yoy_pct": None,
        "foreign_ratio_pct": None, "major_shareholder_pct": None,
        "financial_trend": []
    }
    if not krx_code:
        return result
    try:
        url = f"https://m.stock.naver.com/api/stock/{krx_code}/integration"
        resp = requests.get(url, headers=NAVER_HEADERS, timeout=10)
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
                elif code == "dividendYieldRatio" or "배당수익률" in key:
                    result["div_yield_pct"] = round(val, 2)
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
        resp = requests.get(url, headers=NAVER_HEADERS, timeout=10)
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
                ni = get_row_val(["당기순이익"], c_key)
                opm = get_row_val(["영업이익률"], c_key)
                if opm is None and rev and op is not None and rev != 0:
                    opm = round((op / rev) * 100, 1)
                roe = get_row_val(["ROE"], c_key)
                debt = get_row_val(["부채비율"], c_key)
                div_y = get_row_val(["시가배당률", "배당수익률"], c_key)
                per = get_row_val(["PER"], c_key)
                pbr = get_row_val(["PBR"], c_key)
                if any(v is not None for v in (rev, op, ni, roe, per, pbr)):
                    trend.append({
                        "period": c_title,
                        "revenue": round(rev, 0) if rev is not None else None,
                        "op_profit": round(op, 0) if op is not None else None,
                        "net_income": round(ni, 0) if ni is not None else None,
                        "op_margin": round(opm, 1) if opm is not None else None,
                        "roe": round(roe, 1) if roe is not None else None,
                        "debt_ratio": round(debt, 1) if debt is not None else None,
                        "div_yield": round(div_y, 2) if div_y is not None else None,
                        "per": round(per, 2) if per is not None else None,
                        "pbr": round(pbr, 2) if pbr is not None else None
                    })
            result["financial_trend"] = trend

            for item in reversed(trend):
                if result["roe_pct"] is None and item.get("roe") is not None:
                    result["roe_pct"] = item["roe"]
                if result["op_margin_pct"] is None and item.get("op_margin") is not None:
                    result["op_margin_pct"] = item["op_margin"]
                if result["debt_ratio_pct"] is None and item.get("debt_ratio") is not None:
                    result["debt_ratio_pct"] = item["debt_ratio"]
                if result["div_yield_pct"] is None and item.get("div_yield") is not None:
                    result["div_yield_pct"] = item["div_yield"]
                if result["pbr"] is None and item.get("pbr") is not None:
                    result["pbr"] = item["pbr"]
                if result["per"] is None and item.get("per") is not None:
                    result["per"] = item["per"]

            revs = [x["revenue"] for x in trend if x.get("revenue") is not None]
            if len(revs) >= 2 and revs[-2] > 0:
                result["rev_yoy_pct"] = round(((revs[-1] - revs[-2]) / abs(revs[-2])) * 100, 1)
            ops = [x["op_profit"] for x in trend if x.get("op_profit") is not None]
            if len(ops) >= 2 and ops[-2] != 0:
                result["op_yoy_pct"] = round(((ops[-1] - ops[-2]) / abs(ops[-2])) * 100, 1)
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
        resp = requests.get(url, headers=NAVER_HEADERS, timeout=10)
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
    close = hist_df["Close"].dropna()
    if len(close) < 10:
        return None
    try:
        monthly = close.resample("ME").last().dropna()
    except Exception:
        monthly = close.resample("M").last().dropna()
    if len(monthly) < 4:
        return None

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

    last_ma36 = ma36s[-1]
    ma36_diff_pct = round(((closes[-1] - last_ma36) / max(last_ma36, 1e-9)) * 100, 1) if last_ma36 else None
    slope_6m_pct = None
    if len(closes) >= 7 and closes[-7] > 0:
        slope_6m_pct = round(((closes[-1] - closes[-7]) / closes[-7]) * 100, 1)

    return {
        "dates": dates, "close": closes, "ma12": ma12s, "ma36": ma36s,
        "max_idx": max_idx, "min_idx": min_idx,
        "max_date": dates[max_idx], "min_date": dates[min_idx],
        "ma36_diff_pct": ma36_diff_pct, "slope_6m_pct": slope_6m_pct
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

def assess_structural_decline(naver_fin, supply_full, curr, ma200, pos_10y):
    """⑤ 하락·조정기 이후 ① 침체·바닥기 전환 vs ⑥ 사양·구조적 쇠퇴기 1차 정량 심사"""
    pts = 0
    reasons = []
    trend = naver_fin.get("financial_trend") or []
    # 추정치(E) 제외한 확정 결산 우선, 부족하면 전체 사용
    actuals = [x for x in trend if "(E)" not in str(x.get("period", ""))]
    seq = actuals if len(actuals) >= 2 else trend

    revs = [x["revenue"] for x in seq if x.get("revenue") is not None]
    ops = [x["op_profit"] for x in seq if x.get("op_profit") is not None]
    opms = [x["op_margin"] for x in seq if x.get("op_margin") is not None]

    if len(revs) >= 3 and revs[-1] < revs[-2] < revs[-3]:
        pts += 30
        reasons.append("매출 2년 연속 역성장")
    elif len(revs) >= 3 and revs[-3] > 0 and ((revs[-1] - revs[-3]) / abs(revs[-3])) <= -0.15:
        pts += 25
        reasons.append("3개년 매출 15% 이상 축소")
    elif (naver_fin.get("rev_yoy_pct") is not None) and naver_fin["rev_yoy_pct"] <= -10.0:
        pts += 15
        reasons.append(f"최근 매출 급감({naver_fin['rev_yoy_pct']}%)")

    if len(ops) >= 2 and ops[-1] < 0 and ops[-2] < 0:
        pts += 25
        reasons.append("연속 영업적자 고착")
    elif len(opms) >= 3 and opms[-1] < opms[-2] < opms[-3]:
        pts += 20
        reasons.append("영업이익률 추세적 하락")
    elif (naver_fin.get("op_margin_pct") is not None) and naver_fin["op_margin_pct"] <= 2.0:
        pts += 10
        reasons.append(f"저마진 고착({naver_fin['op_margin_pct']}%)")

    roe = naver_fin.get("roe_pct")
    if roe is not None:
        if roe < 0:
            pts += 15
            reasons.append(f"ROE 마이너스({roe}%)")
        elif roe < 5.0:
            pts += 10
            reasons.append(f"ROE 5% 미만 저수익({roe}%)")

    debt = naver_fin.get("debt_ratio_pct")
    if debt is not None and debt >= 200:
        pts += 10
        reasons.append(f"부채비율 과다({debt}%)")

    f60 = (supply_full or {}).get("foreign_60d_eok")
    if pos_10y <= 35 and curr < ma200 and (f60 is not None and f60 < 0):
        pts += 15
        reasons.append("10년 하단 장기 역배열·외인 이탈")

    return min(100, pts), reasons

def classify_long_cycle(curr, ma20, ma60, ma200, w_ma120, pos_10y, mdd_10y, decline_risk_score=0):
    if decline_risk_score >= 65 and pos_10y <= 40 and curr < ma200:
        return "⑥ 사양·구조적 쇠퇴기"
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
    if (m.get("decline_risk_score") or 0) >= 60:
        signals.append(f"[주의] 구조적 실적·매출 역성장 위험({m['decline_risk_score']}점 · 가치함정 경계)")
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

def fetch_naver_daily_history(krx_code, count=2500):
    """yfinance 실패/지연 시 네이버 증권 일봉 차트 XML로 10년치 시세 복원"""
    if not krx_code:
        return pd.DataFrame()
    try:
        url = f"https://fchart.stock.naver.com/sise.nhn?symbol={krx_code}&timeframe=day&count={count}&requestType=0"
        resp = requests.get(url, headers=NAVER_HEADERS, timeout=12)
        if resp.status_code != 200:
            return pd.DataFrame()
        rows = []
        for m in re.finditer(r'<item data="([^"]+)"', resp.text):
            parts = m.group(1).split("|")
            if len(parts) < 6:
                continue
            dt_s, o_s, h_s, l_s, c_s, v_s = parts[:6]
            c_val = parse_num(c_s)
            if c_val is None or c_val <= 0:
                continue
            dt_obj = pd.to_datetime(dt_s, format="%Y%m%d", errors="coerce")
            if pd.isna(dt_obj):
                continue
            rows.append({
                "Date": dt_obj,
                "Open": parse_num(o_s) or c_val,
                "High": parse_num(h_s) or c_val,
                "Low": parse_num(l_s) or c_val,
                "Close": c_val,
                "Volume": parse_num(v_s) or 0.0
            })
        if not rows:
            return pd.DataFrame()
        df = pd.DataFrame(rows).set_index("Date").sort_index()
        return df
    except Exception:
        return pd.DataFrame()

DART_CORP_CACHE = {}

def load_dart_corp_map():
    """Open DART API 키가 설정된 경우 상장사 고유번호(corp_code) 매핑 로드"""
    global DART_CORP_CACHE
    if DART_CORP_CACHE or not DART_API_KEY:
        return DART_CORP_CACHE
    try:
        import zipfile, io, xml.etree.ElementTree as ET
        url = f"https://opendart.fss.or.kr/api/corpCode.xml?crtfc_key={DART_API_KEY}"
        resp = requests.get(url, timeout=20)
        if resp.status_code == 200 and resp.content[:2] == b"PK":
            zf = zipfile.ZipFile(io.BytesIO(resp.content))
            xml_bytes = zf.read(zf.namelist()[0])
            root = ET.fromstring(xml_bytes)
            for item in root.findall("list"):
                sc = (item.findtext("stock_code") or "").strip()
                cc = (item.findtext("corp_code") or "").strip()
                if sc and cc and len(sc) == 6:
                    DART_CORP_CACHE[sc] = cc
    except Exception:
        pass
    return DART_CORP_CACHE

def classify_disclosure_impact(title):
    """공시 제목을 긍정/주의/일정·중립으로 분류"""
    t = str(title or "")
    pos_kw = ["단일판매", "공급계약", "수주", "잠정실적", "매출액또는손익구조", "자기주식취득", "소각", "현금ㆍ현물배당", "무상증자", "신규시설투자"]
    neg_kw = ["유상증자", "전환사채", "신주인수권부사채", "감자", "횡령", "배임", "상장적격성", "불성실공시", "거래정지", "정정신고", "소송"]
    sched_kw = ["주주총회", "기업설명회", "IR", "결산실적공시예고", "배당기준일"]
    if any(k in t for k in neg_kw):
        return "주의"
    if any(k in t for k in pos_kw):
        return "긍정"
    if any(k in t for k in sched_kw):
        return "일정"
    return "일반"

def fetch_dart_disclosures(krx_code, stock_name="", days=60, limit=5):
    """최근 60일 DART/KIND 공식 공시 목록 조회 (Open DART API 우선 + KIND/네이버 공시 자동 폴백)"""
    if not krx_code:
        return []
    disclosures = []
    bgn_de = (NOW_KST - timedelta(days=days)).strftime("%Y%m%d")
    end_de = NOW_KST.strftime("%Y%m%d")

    # 1) Open DART 공식 API (DART_API_KEY가 있을 때)
    if DART_API_KEY:
        try:
            corp_map = load_dart_corp_map()
            corp_code = corp_map.get(krx_code)
            if corp_code:
                url = (
                    f"https://opendart.fss.or.kr/api/list.json"
                    f"?crtfc_key={DART_API_KEY}&corp_code={corp_code}&bgn_de={bgn_de}&end_de={end_de}&page_count=15"
                )
                resp = requests.get(url, timeout=10)
                if resp.status_code == 200:
                    j = resp.json()
                    for row in (j.get("list") or [])[:limit]:
                        r_nm = (row.get("report_nm") or "").strip()
                        r_dt = (row.get("rcept_dt") or "").strip()
                        r_no = (row.get("rcept_no") or "").strip()
                        dt_fmt = f"{r_dt[:4]}-{r_dt[4:6]}-{r_dt[6:8]}" if len(r_dt) == 8 else r_dt
                        if r_nm:
                            disclosures.append({
                                "date": dt_fmt,
                                "title": r_nm,
                                "impact": classify_disclosure_impact(r_nm),
                                "link": f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={r_no}" if r_no else "",
                                "source": "OpenDART"
                            })
                    if disclosures:
                        return disclosures[:limit]
        except Exception:
            pass

    # 2) API 키 미설정 시 KIND / 네이버 증권 모바일 공시 API 자동 폴백 (무료·키 불필요)
    try:
        url = f"https://m.stock.naver.com/api/stock/{krx_code}/disclosure?pageSize=12&page=1"
        resp = requests.get(url, headers=NAVER_HEADERS, timeout=10)
        if resp.status_code == 200:
            rows = resp.json()
            if isinstance(rows, dict):
                rows = rows.get("result") or rows.get("list") or rows.get("disclosures") or []
            if isinstance(rows, list):
                for row in rows[:limit]:
                    title = str(row.get("title") or row.get("reportName") or row.get("subj") or "").strip()
                    raw_dt = str(row.get("date") or row.get("rceptDt") or row.get("dt") or "").strip()
                    clean_dt = re.sub(r"[^0-9]", "", raw_dt)
                    dt_fmt = f"{clean_dt[:4]}-{clean_dt[4:6]}-{clean_dt[6:8]}" if len(clean_dt) >= 8 else raw_dt
                    link = str(row.get("url") or row.get("link") or "").strip()
                    if not link and row.get("rceptNo"):
                        link = f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={row['rceptNo']}"
                    if not link:
                        link = f"https://m.stock.naver.com/domestic/stock/{krx_code}/notice"
                    if title:
                        disclosures.append({
                            "date": dt_fmt,
                            "title": title,
                            "impact": classify_disclosure_impact(title),
                            "link": link,
                            "source": "KIND/공시"
                        })
    except Exception:
        pass

    return disclosures[:limit]

def fetch_earnings_schedule_and_consensus(krx_code, naver_fin, disclosures):
    """분기/연간 컨센서스(E) 방향 및 다음 실적 발표 시즌·D-day 경계 정보 산출"""
    info = {
        "next_earnings_window": "",
        "earnings_alert": "",
        "consensus_trend": "추정치 미확인",
        "forward_rev_yoy": None,
        "forward_op_yoy": None
    }
    # 1) 한국 상장사 법정 결산·분기보고서 제출 마감일 기반 실적 발표 시즌 계산
    y = NOW_KST.year
    deadlines = [
        (datetime(y, 3, 31, tzinfo=KST), f"{y-1}년 사업보고서·4Q 확정 시즌"),
        (datetime(y, 5, 15, tzinfo=KST), f"{y}년 1Q 실적 발표 시즌"),
        (datetime(y, 8, 14, tzinfo=KST), f"{y}년 2Q(반기) 실적 발표 시즌"),
        (datetime(y, 11, 14, tzinfo=KST), f"{y}년 3Q 실적 발표 시즌"),
        (datetime(y + 1, 3, 31, tzinfo=KST), f"{y}년 사업보고서·4Q 확정 시즌"),
    ]
    for dl_dt, label in deadlines:
        diff_days = (dl_dt.date() - NOW_KST.date()).days
        if diff_days >= -3:
            if diff_days < 0:
                info["next_earnings_window"] = f"{label} 마감 직후"
            elif diff_days <= 14:
                info["next_earnings_window"] = f"{label} (마감 D-{diff_days})"
                info["earnings_alert"] = f"실적 발표 임박(D-{diff_days}) · 단기 변동성 경계"
            else:
                info["next_earnings_window"] = f"{label} (약 {diff_days}일 전)"
            break

    # 공시 목록에 '잠정실적' 또는 '결산실적공시예고'가 있으면 최우선 반영
    for d in (disclosures or []):
        dt_s = d.get("date", "")
        tl = d.get("title", "")
        if "잠정실적" in tl or "매출액또는손익구조" in tl:
            info["earnings_alert"] = f"최근 실적 공시 반영({dt_s}: {tl[:24]})"
            break
        if "실적공시예고" in tl or "기업설명회" in tl:
            info["next_earnings_window"] = f"IR/실적 예고 공시({dt_s})"

    # 2) 네이버 연간 재무의 추정치(E) 기반 컨센서스 방향 산출
    trend = (naver_fin or {}).get("financial_trend") or []
    est_items = [x for x in trend if "(E)" in str(x.get("period", ""))]
    act_items = [x for x in trend if "(E)" not in str(x.get("period", ""))]
    if est_items and act_items:
        latest_est = est_items[-1]
        latest_act = act_items[-1]
        e_rev, a_rev = latest_est.get("revenue"), latest_act.get("revenue")
        e_op, a_op = latest_est.get("op_profit"), latest_act.get("op_profit")
        if e_rev and a_rev and a_rev > 0:
            info["forward_rev_yoy"] = round(((e_rev - a_rev) / abs(a_rev)) * 100, 1)
        if e_op is not None and a_op is not None and a_op != 0:
            info["forward_op_yoy"] = round(((e_op - a_op) / abs(a_op)) * 100, 1)

        if a_op is not None and a_op < 0 and (e_op is not None and e_op > 0):
            info["consensus_trend"] = f"{latest_est.get('period')} 흑자 전환 컨센서스"
        elif info["forward_op_yoy"] is not None:
            if info["forward_op_yoy"] >= 15:
                info["consensus_trend"] = f"{latest_est.get('period')} 영업이익 +{info['forward_op_yoy']}% 성장 전망"
            elif info["forward_op_yoy"] <= -15:
                info["consensus_trend"] = f"{latest_est.get('period')} 영업이익 {info['forward_op_yoy']}% 역성장 우려"
            else:
                info["consensus_trend"] = f"{latest_est.get('period')} 실적 완만한 흐름 ({info['forward_op_yoy']:+}%)"

    return info

def deduplicate_and_tag_news(news_items):
    """유사 중복 뉴스 제거 및 [실적/수주/정책/일반] 맥락 태그 부여"""
    if not news_items:
        return []
    seen_prefixes = set()
    cleaned = []
    for n in news_items:
        if not isinstance(n, dict):
            continue
        title = str(n.get("title") or "").strip()
        link = str(n.get("link") or "").strip()
        if not title or not link:
            continue
        # 언론사 꼬리표 제거 후 앞 14글자로 중복 기사 필터링
        core = re.sub(r"\s*-\s*[^-]+$", "", title).strip()
        norm_key = re.sub(r"[^가-힣a-zA-Z0-9]", "", core)[:14]
        if norm_key and norm_key in seen_prefixes:
            continue
        if norm_key:
            seen_prefixes.add(norm_key)

        tag = "동향"
        if any(k in core for k in ["실적", "영업이익", "흑자", "적자", "컨센서스", "어닝", "매출"]):
            tag = "실적"
        elif any(k in core for k in ["수주", "계약", "공급", "납품", "양산", "출시", "특허"]):
            tag = "수주·사업"
        elif any(k in core for k in ["유상증자", "CB", "공매도", "하락", "급락", "우려", "소송", "리콜"]):
            tag = "리스크"
        cleaned.append({"title": title, "link": link, "tag": tag})
    return cleaned

def load_cycle_state():
    """직전 실행에서 확정된 종목별 6단계 국면 상태(히스테리시스용) 로드"""
    if not os.path.exists(CYCLE_STATE_FILE):
        return {}
    try:
        with open(CYCLE_STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}

def save_cycle_state(state_dict):
    try:
        with open(CYCLE_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state_dict, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

def apply_cycle_hysteresis(all_stock_analyses, raw_by_tk, prev_state):
    """
    [국면 안정화 규칙 (Hysteresis)]
    - 하루·1회성 데이터 노이즈로 인해 6단계 국면이 급변하는 것을 방지.
    - 1) 직전 확정 국면과 다른 국면이 제시되면 '후보(pending_stage)'로 기록하고 1회 유예(기존 확정 국면 유지).
    - 2) 연속 2회 이상 동일 신규 국면이 확인되거나, 펀더멘털/장기추세선(36개월선)이 15% 이상 급변한 중대 이벤트일 때만 즉시 국면 전환 확정.
    """
    next_state = dict(prev_state or {})
    for sa in all_stock_analyses:
        tk = str(sa.get("ticker") or "").strip().upper()
        if not tk:
            continue
        rm = raw_by_tk.get(tk) or {}
        proposed = str(sa.get("cycle_stage") or rm.get("cycle_stage_auto") or "② 회복·초기 상승기").strip()
        rec = prev_state.get(tk)

        if not rec or not rec.get("confirmed_stage"):
            next_state[tk] = {
                "confirmed_stage": proposed,
                "pending_stage": "",
                "pending_count": 0,
                "updated_at": NOW_KST.strftime("%Y-%m-%d %H:%M KST")
            }
            sa["cycle_stability"] = "신규 확정"
            continue

        confirmed = rec["confirmed_stage"]
        if proposed == confirmed:
            next_state[tk] = {
                "confirmed_stage": confirmed,
                "pending_stage": "",
                "pending_count": 0,
                "updated_at": NOW_KST.strftime("%Y-%m-%d %H:%M KST")
            }
            sa["cycle_stage"] = confirmed
            sa["cycle_stability"] = "국면 유지(안정)"
            continue

        # 중대 돌파/붕괴 예외(36개월 장기추세선 대비 ±18% 이상 괴리 급변) 시 즉시 전환 허용
        ma36_diff = ((rm.get("chart_10y") or {}).get("ma36_diff_pct"))
        major_break = (ma36_diff is not None and abs(float(ma36_diff)) >= 18.0)

        prev_pending = rec.get("pending_stage", "")
        prev_cnt = int(rec.get("pending_count") or 0)
        new_cnt = (prev_cnt + 1) if prev_pending == proposed else 1

        if major_break or new_cnt >= 2:
            next_state[tk] = {
                "confirmed_stage": proposed,
                "pending_stage": "",
                "pending_count": 0,
                "updated_at": NOW_KST.strftime("%Y-%m-%d %H:%M KST")
            }
            sa["cycle_stage"] = proposed
            sa["cycle_stability"] = f"국면 전환 확정({'장기선 돌파/이탈' if major_break else '2회 연속 확인'})"
        else:
            # 1회성 변동은 보류하고 직전 확정 국면 유지
            next_state[tk] = {
                "confirmed_stage": confirmed,
                "pending_stage": proposed,
                "pending_count": new_cnt,
                "updated_at": NOW_KST.strftime("%Y-%m-%d %H:%M KST")
            }
            sa["cycle_stage"] = confirmed
            sa["cycle_stability"] = f"국면 유지(전환 후보 1/2회 관찰: {proposed})"

    return next_state

def collect_stock_metrics(item):
    ticker = item["ticker"]
    krx_code = ticker.split(".")[0] if (".KS" in ticker or ".KQ" in ticker) and ticker.split(".")[0].isdigit() else None
    try:
        t = yf.Ticker(ticker)
        hist = pd.DataFrame()
        for attempt in range(2):
            try:
                hist = t.history(period="10y")
                if len(hist) < 5:
                    hist = t.history(period="max")
                if len(hist) >= 5:
                    break
            except Exception:
                pass
            time.sleep(0.6 * (attempt + 1))

        if len(hist) < 5 and krx_code:
            hist = fetch_naver_daily_history(krx_code, count=2500)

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

        rsi = calc_rsi(close)
        vol_avg = float(hist["Volume"].tail(20).mean()) or 1
        vol_ratio = round(float(hist["Volume"].iloc[-1]) / vol_avg, 2)
        volume_profile = calc_volume_profile(hist, curr, bins=8)
        naver_fin = fetch_naver_fundamentals(krx_code)
        supply_full = fetch_naver_investor_trend(krx_code, curr)
        decline_risk_score, decline_reasons = assess_structural_decline(naver_fin, supply_full, curr, ma200, pos_10y)
        cycle_stage_auto = classify_long_cycle(curr, ma20, ma60, ma200, w_ma120, pos_10y, mdd_10y, decline_risk_score)
        daily_supply_map = supply_full.pop("daily_map", {})
        chart_60d = build_chart_series(hist, daily_supply_map, days=60)
        chart_10y = build_long_cycle_series(hist, curr)

        per = naver_fin["per"]
        pbr = naver_fin["pbr"]
        roe_pct = naver_fin["roe_pct"]

        if per is None or pbr is None or roe_pct is None:
            info = {}
            try:
                info = t.info or {}
            except Exception:
                pass
            if per is None:
                yf_per = info.get("trailingPE") or info.get("forwardPE")
                per = round(yf_per, 2) if isinstance(yf_per, (int, float)) else None
            if pbr is None:
                yf_pbr = info.get("priceToBook")
                if isinstance(yf_pbr, (int, float)) and yf_pbr > 0:
                    pbr = round(yf_pbr, 2)
                else:
                    bv = info.get("bookValue")
                    if isinstance(bv, (int, float)) and bv > 0:
                        pbr = round(curr / bv, 2)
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
            "decline_risk_score": decline_risk_score, "decline_reasons": decline_reasons,
            "pos_52w_pct": pos_52w, "pos_10y_pct": pos_10y, "mdd_10y_pct": mdd_10y,
            "ret_1y_pct": ret_1y, "ret_10y_pct": ret_10y,
            "high_10y": round(high_10y, 0), "low_10y": round(low_10y, 0),
            "yearly_returns": yearly_returns, "rsi14": rsi, "vol_ratio": vol_ratio,
            "per": per, "pbr": pbr, "roe_pct": roe_pct,
            **evaluate_sector_per(item.get("sector", ""), per, naver_fin.get("op_yoy_pct"), naver_fin.get("rev_yoy_pct")),
            "op_margin_pct": naver_fin.get("op_margin_pct"),
            "debt_ratio_pct": naver_fin.get("debt_ratio_pct"),
            "div_yield_pct": naver_fin.get("div_yield_pct"),
            "rev_yoy_pct": naver_fin.get("rev_yoy_pct"),
            "op_yoy_pct": naver_fin.get("op_yoy_pct"),
            "foreign_ratio_pct": supply_full.get("foreign_ratio_pct") or naver_fin.get("foreign_ratio_pct"),
            "major_shareholder_pct": naver_fin.get("major_shareholder_pct"),
            "financial_trend": naver_fin.get("financial_trend", []),
            "supply": supply_full, "volume_profile": volume_profile,
            "chart_60d": chart_60d, "chart_10y": chart_10y,
            "disclosures": fetch_dart_disclosures(krx_code, item["name"], days=60, limit=5),
            "news": deduplicate_and_tag_news(get_news_with_links(item["name"], limit=5))
        }
        metrics["earnings_meta"] = fetch_earnings_schedule_and_consensus(krx_code, naver_fin, metrics["disclosures"])
        metrics["pre_signals"] = pre_detect_signals(metrics)
        e_sc, s_sc, es_tot = calc_earnings_supply_score(metrics)
        metrics["earnings_score"] = e_sc
        metrics["supply_score"] = s_sc
        metrics["es_total_score"] = es_tot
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
        resp = requests.get(url, timeout=20)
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
        for attempt in range(1, 5):
            try:
                resp = requests.post(url, json=payload, timeout=90)
            except Exception as e:
                last_error = str(e)
                time.sleep(min(2 * attempt, 8))
                continue
            if resp.status_code in (429, 500, 502, 503, 504):
                last_error = f"HTTP {resp.status_code}: {resp.text[:300]}"
                wait_sec = min(4 * (2 ** (attempt - 1)), 25)
                time.sleep(wait_sec)
                continue
            if resp.status_code != 200:
                last_error = f"HTTP {resp.status_code}: {resp.text[:300]}"
                break
            try:
                raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                return safe_parse_json(raw_text), model_name
            except Exception as e:
                last_error = f"JSON 파싱 실패: {e}"
                break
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
            "cycle_stage_auto": m["cycle_stage_auto"],
            "decline_risk_score": m.get("decline_risk_score", 0),
            "decline_reasons": m.get("decline_reasons", []),
            "rsi14": m["rsi14"], "vol_ratio": m["vol_ratio"],
            "per": m["per"], "sector_per_band": m.get("sector_per_band"),
            "per_status": m.get("per_status"), "peg": m.get("peg"),
            "pbr": m["pbr"], "roe_pct": m["roe_pct"],
            "op_margin_pct": m.get("op_margin_pct"), "debt_ratio_pct": m.get("debt_ratio_pct"),
            "div_yield_pct": m.get("div_yield_pct"), "rev_yoy_pct": m.get("rev_yoy_pct"),
            "op_yoy_pct": m.get("op_yoy_pct"),
            "foreign_ratio_pct": m["foreign_ratio_pct"], "financial_trend": m["financial_trend"],
            "supply_summary": sup.get("summary"), "foreign_5d_eok": sup.get("foreign_5d_eok"),
            "inst_5d_eok": sup.get("inst_5d_eok"), "foreign_20d_eok": sup.get("foreign_20d_eok"),
            "inst_20d_eok": sup.get("inst_20d_eok"), "indiv_20d_eok": sup.get("indiv_20d_eok"),
            "foreign_streak": sup.get("foreign_streak"), "inst_streak": sup.get("inst_streak"),
            "support_zone": vp.get("support_zone"), "resistance_zone": vp.get("resistance_zone"),
            "poc_price": vp.get("poc_price"), "pre_signals": m.get("pre_signals", []),
            "disclosures": m.get("disclosures", []),
            "earnings_meta": m.get("earnings_meta", {}),
            "prev_confirmed_stage": m.get("prev_confirmed_stage", ""),
            "news": m.get("news", [])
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
6. [필수 점수·의견 통일 기준표] Track A(거장 기준: 실적·매출·영업이익·ROE·밸류에이션)와 Track B(순수 AI: 수급·차트·모멘텀·매물대) 모두 아래 점수 구간에 따라 verdict를 정확히 일치시키세요:
   - 80~100점: '강력 매수'
   - 70~79점: '매수'
   - 55~69점: '관망'
   - 0~54점: '주의'
7. [⑤단계 이후 분기 심사: ① 침체·바닥기 vs ⑥ 사양·구조적 쇠퇴기 (오판 엄금)]
   - 주가가 고점 대비 크게 하락(MDD -50% 이상)했더라도, 아래 경우엔 절대 '⑥ 사양·구조적 쇠퇴기'로 분류하지 마세요:
     (a) 우주항공·위성통신·방산·반도체·로봇·바이오·원전·AI 등 구조적 성장 산업에 속한 기업
     (b) decline_risk_score가 55점 미만이거나, 최근·예상 매출(rev_yoy_pct > 0) 또는 영업이익(op_yoy_pct > 0)이 흑자 전환·턴어라운드 중인 기업 -> 이 경우 반드시 '① 침체·바닥기' 또는 '② 회복·초기 상승기'로 분류하고 cycle_comment·track_a_masters 의견과 모순되지 않게 작성하세요.
   - '⑥ 사양·구조적 쇠퇴기'(is_structural_decline: true)는 기술 대체·시장 소멸로 인한 비되돌림 축소와 decline_risk_score 55점 이상의 다년간 매출·이익 역성장이 동시에 확인될 때만 제한적으로 적용하세요.
8. [업종별 적정 PER & PEG 기준 평가 (Track A 필수)]
   - 절대 PER 숫자 하나만으로 고평가·저평가를 단정하지 말고, 각 종목 데이터에 제공된 업종 적정 밴드(sector_per_band), 판정(per_status), 이익성장률 대비 PER(peg)을 기준으로 평가하세요.
   - 바이오·로봇·AI 등 고성장·고해자 업종은 PER 30~55배가 정상 범위이며, PER이 40배대라도 매출·영업이익 YoY가 15~20% 이상 성장 중이면 '업종 적정' 또는 '성장 정당화'로 긍정 반영하세요.
   - 반대로 철강·석유화학·건설·자동차 등 경기민감 업종은 PER 6~12배가 적정 기준이며, 실적 역성장 중 PER만 낮아 보이는 경우(피크아웃 경계)는 보수적으로 평가하세요.
9. [투자의견별 목표가·리스크 기준선 산출 규칙 (모순 금지)]
   - 반드시 각 종목 데이터에 전달된 현재가(price)와 저항·지지 매물대를 기준으로 계산하세요.
   - (a) 매수 우위('강력 추천'/'선제적 관심'): stop_loss_review(-5%~-14%) < price < target_1_conservative(+8%~+25%) < target_2_optimistic(+18%~+45%)
   - (b) 관망('관망'): stop_loss_review(-8%~-14%, 이탈손절) < target_2_optimistic(-3%~-9%, 눌림목 재진입가) < price < target_1_conservative(+4%~+12%, 단기 반등상단)
   - (c) 주의·경계('가치 함정 경계' 또는 Track A/B '주의'): 상승 목표가를 제시하지 말고, stop_loss_review(-14%~-24%, 2차 하방위험선) < target_2_optimistic(-6%~-13%, 1차 하방지지선) < price < target_1_conservative(+2%~+7%, 기술적 반등 비중축소가) 순서로 제시하세요.
10. [DART 공시·실적 발표 일정·국면 안정화 반영 규칙]
   - 각 종목 데이터의 disclosures(최근 60일 공식 공시)와 earnings_meta(컨센서스 방향 및 다음 실적 발표 시즌)를 반드시 분석에 반영하세요. 수주·잠정실적 호조 공시는 긍정 요인으로, 유상증자·CB·정정·불성실 공시는 리스크로 명시하세요.
   - prev_confirmed_stage(직전 확정 국면)가 있을 경우, 하루치 가격·수급 노이즈만으로 국면을 성급히 바꾸지 말고 다년간 실적·36개월 추세선·공시 팩트 변화가 분명할 때만 국면 전환을 제시하세요.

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
      "is_structural_decline": false,
      "consensus": "강력 추천 / 선제적 관심 / 관망 / 가치 함정 경계",
      "cycle_stage": "① 침체·바닥기 / ② 회복·초기 상승기 / ③ 본격 확장기 / ④ 성숙·고점 경계기 / ⑤ 하락·조정기 / ⑥ 사양·구조적 쇠퇴기 중 택1",
      "cycle_comment": "10년 파동 흐름(고점·저점 시점, 36개월 추세선 위치, 최근 6개월 파동 기울기)과 실전 대응 전략 2문장",
      "detected_patterns": [
        {{"type": "매수 / 주의 / 관망 중 택1", "name": "구체적 패턴명", "detail": "수치적 근거 1문장"}}
      ],
      "supply_forecast": {{"direction": "상승 우세 / 횡보·탐색 / 하락 압력 중 택1", "comment": "수급 기반 방향 예측 1~2문장"}},
      "track_a_masters": {{"score": 0, "verdict": "강력 매수 / 매수 / 관망 / 주의", "comment": "거장 관점(매출·영업이익·ROE·PER/PBR) 요약 1~2문장"}},
      "track_b_pure_ai": {{"score": 0, "verdict": "강력 매수 / 매수 / 관망 / 주의", "comment": "순수 AI 종합 의견(수급·차트·모멘텀) 1~2문장"}},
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
1단계 분석 결과({len(stock_summaries)}개)를 종합하여 거시 브리핑, 선택 섹터별 분석·추천(섹터별 최대 3종목), 전체 통합 TOP 4 종목을 선정하세요.
단, cycle_stage가 '⑥ 사양·구조적 쇠퇴기'이거나 is_structural_decline이 true인 종목은 추천 종목(recommended_stocks, top_picks)에서 절대 제외하세요.
문자열 안에 쌍따옴표(") 금지, 작은따옴표(')만 사용하세요.

[거시 데이터]: {json.dumps(macro, ensure_ascii=False)}
[관심 섹터]: {json.dumps(selected_sectors, ensure_ascii=False)}
[종목 요약]: {json.dumps(stock_summaries, ensure_ascii=False)}

{{
  "market_summary": {{
    "kospi_outlook": "코스피 및 코스닥 시장 향후 흐름 요약 (2~3문장)",
    "market_mode": "공격 / 중립 / 방어 중 택1",
    "cycle_diagnosis": "장기 사이클 진단 1~2문장",
    "key_drivers": ["변수 1", "변수 2", "변수 3"]
  }},
  "sector_analyses": [
    {{
      "sector": "섹터명",
      "cycle_stage": "① 침체·바닥기 / ② 회복·초기 상승기 / ③ 본격 확장기 / ④ 성숙·고점 경계기 / ⑤ 하락·조정기 / ⑥ 사양·구조적 쇠퇴기 중 택1",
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

def publish_report(output):
    """시간대별 마크다운 리포트 발행 및 reports/index.json 갱신"""
    os.makedirs("reports", exist_ok=True)
    mode = output.get("mode", "post_market")
    mode_label = MODE_LABELS.get(mode, mode)
    ts_file = NOW_KST.strftime("%Y-%m-%d_%H%M")
    filename = f"{ts_file}_{mode}.md"
    filepath = os.path.join("reports", filename)

    a = output.get("analysis", {})
    ms = a.get("market_summary", {})
    raw = output.get("raw_metrics", {})
    macro = output.get("macro", {})
    top_picks = a.get("top_picks", [])
    stocks = a.get("stock_analyses", [])
    sectors = a.get("sector_analyses", [])

    def fmt_n(v):
        if v is None:
            return "-"
        try:
            return f"{int(round(float(v))):,}"
        except Exception:
            return str(v)

    lines = [
        f"# 📊 AI 투트랙 주식 리포트 — {mode_label}",
        f"- **발행 시각:** {output.get('updated_at', '-')}",
        f"- **시장 모드:** {ms.get('market_mode', '-')}",
        "",
        "## 1. 거시 지표 & 시황 브리핑",
        "| 지표 | 현재가 | 등락률 |",
        "| :--- | ---: | ---: |"
    ]
    for k, v in macro.items():
        if isinstance(v, dict) and not v.get("error"):
            chg = v.get("change_pct", 0)
            sign = "+" if chg > 0 else ""
            lines.append(f"| {k} | {v.get('price', '-'):,} | {sign}{chg}% |")
    lines += [
        "",
        f"**코스피 전망:** {ms.get('kospi_outlook', '-')}",
        f"**장기 사이클 진단:** {ms.get('cycle_diagnosis', '-')}",
        "",
        "## 2. 전체 통합 추천 TOP",
    ]
    for idx, p in enumerate(top_picks, 1):
        curr = (raw.get(p.get("ticker", ""), {}) or {}).get("price") or p.get("current_price")
        lines.append(f"{idx}. **{p.get('name')}** ({p.get('ticker')}) · `{p.get('consensus')}` | 현재가 {fmt_n(curr)}원 → 1차 {fmt_n(p.get('target_1'))}원 / 손절 {fmt_n(p.get('stop_loss'))}원")
        lines.append(f"   - {p.get('reason', '')}")

    lines += [
        "",
        "## 3. 전 종목 요약표",
        "| 종목명 | 구분 | 현재가 | 등락률 | 5단계 국면 | Track A(거장) | Track B(AI) | 1차 목표 | 손절가 |",
        "| :--- | :---: | ---: | ---: | :--- | :---: | :---: | ---: | ---: |"
    ]
    for s in stocks:
        m = raw.get(s.get("ticker", ""), {})
        ta = s.get("track_a_masters", {})
        tb = s.get("track_b_pure_ai", {})
        tg = s.get("targets", {})
        chg = m.get("change_pct")
        chg_str = f"{'+' if chg and chg > 0 else ''}{chg}%" if chg is not None else "-"
        mine_str = "⭐관심" if s.get("is_my_stock") else s.get("sector", "-")
        lines.append(
            f"| {s.get('name')} | {mine_str} | {fmt_n(m.get('price'))}원 | {chg_str} | {s.get('cycle_stage', '-')} | "
            f"{ta.get('score', '-')}({ta.get('verdict', '-')}) | {tb.get('score', '-')}({tb.get('verdict', '-')}) | "
            f"{fmt_n(tg.get('target_1_conservative'))}원 | {fmt_n(tg.get('stop_loss_review'))}원 |"
        )

    if sectors:
        lines += ["", "## 4. 관심 섹터별 요약"]
        for sec in sectors:
            lines.append(f"- **{sec.get('sector')} ({sec.get('cycle_stage', '-')})**: {sec.get('outlook', '')} *(모멘텀: {sec.get('key_catalyst', '-')})*")

    lines += ["", "## 5. 종목별 주요 실적·수급·리스크"]
    for s in stocks:
        m = raw.get(s.get("ticker", ""), {})
        sup = m.get("supply", {})
        ft = m.get("financial_trend", [])
        latest_f = ft[-1] if ft else {}
        rev_s = f"{fmt_n(latest_f.get('revenue'))}억" if latest_f.get("revenue") is not None else "-"
        op_s = f"{fmt_n(latest_f.get('op_profit'))}억" if latest_f.get("op_profit") is not None else "-"
        opm_s = f"{m.get('op_margin_pct')}%" if m.get("op_margin_pct") is not None else "-"
        lines.append(f"### {s.get('name')} ({s.get('ticker')}) — {s.get('consensus')}")
        lines.append(f"- **실적({latest_f.get('period', '최근')}):** 매출 {rev_s} / 영업이익 {op_s} (영업이익률 {opm_s}) · ROE {m.get('roe_pct', '-')}% · 부채비율 {m.get('debt_ratio_pct', '-')}%")
        lines.append(f"- **수급:** {sup.get('summary', '-')}")
        lines.append(f"- **전망:** {s.get('outlook', '-')}")
        risk_url = s.get("risk_article_url", "")
        risk_line = f"- **리스크:** {s.get('risk', '-')}"
        if risk_url:
            risk_line += f" ([관련 기사]({risk_url}))"
        lines.append(risk_line)
        lines.append("")

    md_content = "\n".join(lines)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(md_content)

    idx_path = os.path.join("reports", "index.json")
    history = []
    if os.path.exists(idx_path):
        try:
            with open(idx_path, "r", encoding="utf-8") as f:
                history = json.load(f)
        except Exception:
            history = []

    entry = {
        "id": f"{ts_file}_{mode}",
        "filename": filename,
        "created_at": output.get("updated_at", ""),
        "mode": mode,
        "mode_label": mode_label,
        "title": f"[{NOW_KST.strftime('%m/%d %H:%M')}] {mode_label}",
        "market_mode": ms.get("market_mode", "-"),
        "top_picks": [p.get("name") for p in top_picks[:3] if p.get("name")],
        "stock_count": len(stocks)
    }
    history = [h for h in history if h.get("filename") != filename]
    history.insert(0, entry)
    history = history[:30]
    with open(idx_path, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)

    return entry

def send_kakao_notification(output, report_entry):
    """카카오톡 '나에게 보내기' 알림 발송 (KAKAO_NOTIFY=true 일 때만 실행)"""
    if not KAKAO_NOTIFY:
        print("[Kakao] 알림 꺼짐(KAKAO_NOTIFY != true). 건너뜁니다.")
        return
    if not KAKAO_REST_API_KEY or not KAKAO_REFRESH_TOKEN:
        print("[Kakao] KAKAO_REST_API_KEY 또는 KAKAO_REFRESH_TOKEN 미설정. 건너뜁니다.")
        return
    try:
        token_resp = requests.post(
            "https://kauth.kakao.com/oauth/token",
            data={
                "grant_type": "refresh_token",
                "client_id": KAKAO_REST_API_KEY,
                "refresh_token": KAKAO_REFRESH_TOKEN
            },
            timeout=15
        )
        if token_resp.status_code != 200:
            print(f"[Kakao] 토큰 갱신 실패: {token_resp.text[:200]}")
            return
        access_token = token_resp.json().get("access_token")
        if not access_token:
            return

        ms = output.get("analysis", {}).get("market_summary", {})
        kospi = output.get("macro", {}).get("KOSPI", {})
        kosdaq = output.get("macro", {}).get("KOSDAQ", {})
        kospi_str = f"{kospi.get('price', '-')} ({kospi.get('change_pct', 0):+}%)" if not kospi.get("error") else "-"
        kosdaq_str = f"{kosdaq.get('price', '-')} ({kosdaq.get('change_pct', 0):+}%)" if isinstance(kosdaq, dict) and not kosdaq.get("error") and kosdaq.get("price") else "-"
        picks_str = ", ".join(report_entry.get("top_picks", [])) or "없음"

        msg_text = (
            f"📊 {report_entry['title']}\n"
            f"• 시장 모드: {ms.get('market_mode', '-')}\n"
            f"• KOSPI: {kospi_str} / KOSDAQ: {kosdaq_str}\n"
            f"• AI 추천 TOP: {picks_str}\n"
            f"• 분석 종목: {report_entry.get('stock_count', 0)}개 완료"
        )
        template_obj = {
            "object_type": "text",
            "text": msg_text[:200],
            "link": {"web_url": DASHBOARD_URL, "mobile_web_url": DASHBOARD_URL},
            "button_title": "전체 리포트 보기"
        }
        send_resp = requests.post(
            "https://kapi.kakao.com/v2/api/talk/memo/default/send",
            headers={"Authorization": f"Bearer {access_token}"},
            data={"template_object": json.dumps(template_obj, ensure_ascii=False)},
            timeout=15
        )
        print(f"[Kakao] 발송 결과: HTTP {send_resp.status_code}")
    except Exception as e:
        print(f"[Kakao] 알림 발송 중 예외(무시하고 계속 진행): {e}")

def _sanitize_json_value(obj):
    if isinstance(obj, float):
        if obj != obj or obj == float("inf") or obj == float("-inf"):
            return None
        return obj
    if isinstance(obj, dict):
        return {k: _sanitize_json_value(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_json_value(v) for v in obj]
    return obj

def main():
    mode = detect_mode()
    candidates = MODEL_CANDIDATES_MAIN if mode in ("pre_market", "post_market") else MODEL_CANDIDATES_LITE
    with open("watchlist.json", "r", encoding="utf-8") as f:
        wl = json.load(f)

    selected_sectors = wl.get("selected_sectors", [])
    raw_catalog = wl.get("sector_catalog", {})
    sector_catalog = {}

    # 기존 watchlist.json 섹터 + 기본 15개 섹터 후보군 통합
    all_sector_names = list(dict.fromkeys(list(raw_catalog.keys()) + list(DEFAULT_NEW_SECTORS.keys())))
    for sec_name in all_sector_names:
        merged_list = []
        seen_tks = set()
        for item in (raw_catalog.get(sec_name, []) or []) + (DEFAULT_NEW_SECTORS.get(sec_name, []) or []):
            tk = str(item.get("ticker", "")).strip().upper()
            if tk and tk not in seen_tks:
                seen_tks.add(tk)
                merged_list.append({"name": item["name"], "ticker": tk})
        sector_catalog[sec_name] = merged_list

    my_stocks_raw = [s for s in wl.get("my_stocks", []) if s.get("active", True)]
    my_stock_map = {}
    for s in my_stocks_raw:
        ticker = s["ticker"].strip().upper()
        my_stock_map[ticker] = {"name": s["name"], "ticker": ticker, "sector": s.get("sector", "기타"), "is_my_stock": True}

    # 모든 섹터 후보군 + 내 관심종목 정량 수집 대상 구성
    all_candidate_map = dict(my_stock_map)
    for sec_name, cand_list in sector_catalog.items():
        for s in cand_list:
            tk = s["ticker"].strip().upper()
            if tk in all_candidate_map:
                if not all_candidate_map[tk].get("sector") or all_candidate_map[tk]["sector"] == "기타":
                    all_candidate_map[tk]["sector"] = sec_name
            else:
                all_candidate_map[tk] = {"name": s["name"], "ticker": tk, "sector": sec_name, "is_my_stock": False}

    macro = get_macro_data()

    metrics_by_tk = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        fut_map = {ex.submit(collect_stock_metrics, s): s["ticker"] for s in all_candidate_map.values()}
        for fut in as_completed(fut_map):
            res_m = fut.result()
            if res_m:
                metrics_by_tk[res_m["ticker"]] = res_m

    # 모든 섹터에 대해 실적·수급 점수로 상위 3개 자동 선정 및 교체
    sector_top3_map = {}
    updated_sector_catalog = {}
    for sec_name, cand_list in sector_catalog.items():
        scored_cands = []
        unscored_cands = []
        for s in cand_list:
            tk = s["ticker"].strip().upper()
            m = metrics_by_tk.get(tk)
            if m:
                is_decl = (m.get("decline_risk_score") or 0) >= 65 or ("⑥" in str(m.get("cycle_stage_auto", "")))
                sort_key = (
                    0 if is_decl else 1,
                    m.get("es_total_score", 50.0),
                    m.get("earnings_score", 50),
                    m.get("supply_score", 50)
                )
                scored_cands.append((sort_key, {"name": m["name"], "ticker": tk}, m))
            else:
                unscored_cands.append(s)

        scored_cands.sort(key=lambda x: x[0], reverse=True)
        top3_items = []
        for rank_idx, (_, item_obj, m) in enumerate(scored_cands[:SECTOR_MAX_STOCKS], 1):
            top3_items.append({
                "rank": rank_idx,
                "name": item_obj["name"],
                "ticker": item_obj["ticker"],
                "earnings_score": m.get("earnings_score", 50),
                "supply_score": m.get("supply_score", 50),
                "es_total_score": m.get("es_total_score", 50.0)
            })
        sector_top3_map[sec_name] = top3_items
        updated_sector_catalog[sec_name] = [x[1] for x in scored_cands] + unscored_cands

    # watchlist.json의 sector_catalog도 최신 상위 3개 순으로 갱신 저장
    try:
        wl["sector_catalog"] = updated_sector_catalog
        with open("watchlist.json", "w", encoding="utf-8") as f:
            json.dump(wl, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

    # AI 심층 분석 대상 = 내 활성 관심종목 + 모든 섹터의 실적·수급 상위 3개
    ai_target_map = dict(my_stock_map)
    for sec_name, top3_list in sector_top3_map.items():
        for item_obj in top3_list:
            tk = item_obj["ticker"]
            if tk in ai_target_map:
                if not ai_target_map[tk].get("sector") or ai_target_map[tk]["sector"] == "기타":
                    ai_target_map[tk]["sector"] = sec_name
            else:
                ai_target_map[tk] = {"name": item_obj["name"], "ticker": tk, "sector": sec_name, "is_my_stock": False}

    target_list = list(ai_target_map.values())
    all_metrics = [metrics_by_tk[s["ticker"]] for s in target_list if s["ticker"] in metrics_by_tk]

    all_stock_analyses = []
    used_model = ""
    by_tk_metric = {m["ticker"].strip().upper(): m for m in all_metrics}
    by_name_metric = {m["name"].strip(): m for m in all_metrics}

    def _normalize_sa_ticker(sa):
        tk = str(sa.get("ticker", "")).strip().upper()
        if tk in by_tk_metric:
            sa["ticker"] = tk
            return tk
        if tk.isdigit() and len(tk) == 6:
            for sfx in (".KS", ".KQ"):
                if (tk + sfx) in by_tk_metric:
                    sa["ticker"] = tk + sfx
                    return tk + sfx
        nm = str(sa.get("name", "")).strip()
        if nm in by_name_metric:
            matched_tk = by_name_metric[nm]["ticker"]
            sa["ticker"] = matched_tk
            return matched_tk
        return tk

    prev_cycle_state = load_cycle_state()
    for m in all_metrics:
        st_rec = prev_cycle_state.get(m["ticker"]) or {}
        m["prev_confirmed_stage"] = st_rec.get("confirmed_stage", "")

    total_batches = (len(all_metrics) + BATCH_SIZE - 1) // BATCH_SIZE
    for b_idx in range(total_batches):
        batch = all_metrics[b_idx * BATCH_SIZE : (b_idx + 1) * BATCH_SIZE]
        res, model_name = call_gemini(build_batch_stock_prompt(mode, macro, compact_metrics_for_prompt(batch)), candidates)
        used_model = model_name
        batch_out = res.get("stock_analyses", []) or []
        seen_in_batch = set()
        for sa in batch_out:
            norm_tk = _normalize_sa_ticker(sa)
            if norm_tk:
                seen_in_batch.add(norm_tk)
        all_stock_analyses.extend(batch_out)

        # 배치 내 누락된 종목이 있으면 1회 자동 재호출
        missing_in_batch = [m for m in batch if m["ticker"] not in seen_in_batch]
        if missing_in_batch:
            try:
                time.sleep(1.0)
                retry_res, _ = call_gemini(build_batch_stock_prompt(mode, macro, compact_metrics_for_prompt(missing_in_batch)), candidates)
                for sa in (retry_res.get("stock_analyses", []) or []):
                    _normalize_sa_ticker(sa)
                    all_stock_analyses.append(sa)
            except Exception:
                pass

        if b_idx < total_batches - 1:
            time.sleep(1.2)

    # 최종 중복 제거 및 그래도 빠진 종목이 있으면 정량 데이터 기반 폴백 카드 생성
    dedup_analyses = []
    final_seen = set()
    for sa in all_stock_analyses:
        tk = _normalize_sa_ticker(sa)
        if tk and tk not in final_seen:
            final_seen.add(tk)
            dedup_analyses.append(sa)

    for m in all_metrics:
        tk = m["ticker"]
        if tk not in final_seen:
            curr_p = m.get("price") or 0
            dedup_analyses.append({
                "name": m["name"],
                "ticker": tk,
                "sector": m.get("sector", "기타"),
                "is_my_stock": bool(m.get("is_my_stock", False)),
                "is_structural_decline": (m.get("decline_risk_score") or 0) >= 65,
                "consensus": "관망",
                "cycle_stage": m.get("cycle_stage_auto", "② 회복·초기 상승기"),
                "cycle_comment": f"최근 {m.get('period_years', 10)}년 파동 위치 {m.get('pos_10y_pct', '-')}% 구간이며 {m.get('trend', '추세 탐색')} 흐름입니다. 분할 접근 및 주요 이평선 지지 여부를 확인하세요.",
                "detected_patterns": [{"type": "관망", "name": "정량 지표 요약", "detail": ", ".join(m.get("pre_signals") or ["특이 신호 없음"])}],
                "supply_forecast": {"direction": "횡보·탐색", "comment": (m.get("supply") or {}).get("summary", "수급 추이 관찰 필요")},
                "track_a_masters": {"score": 60, "verdict": "관망", "comment": f"PER {m.get('per') or '-'}배, PBR {m.get('pbr') or '-'}배, ROE {m.get('roe_pct') or '-'}% 수준의 기본 재무 지표입니다."},
                "track_b_pure_ai": {"score": 60, "verdict": "관망", "comment": f"RSI {m.get('rsi14') or '-'} 및 최근 수급·거래량 비율({m.get('vol_ratio') or '-'}배) 기준 중립 구간입니다."},
                "targets": {
                    "target_1_conservative": round(curr_p * 1.12, 0) if curr_p else 0,
                    "target_2_optimistic": round(curr_p * 1.25, 0) if curr_p else 0,
                    "stop_loss_review": round(curr_p * 0.92, 0) if curr_p else 0
                },
                "outlook": "단기 수급 방향성과 지지 매물대 안착 여부에 따라 추세 전환이 결정될 전망입니다.",
                "risk": "시장 전반의 변동성 확대 및 수급 이탈 가능성에 유의하세요.",
                "risk_article_title": "",
                "risk_article_url": ""
            })
            final_seen.add(tk)

    # 원래 target_list 순서대로 정렬 유지
    order_map = {m["ticker"]: idx for idx, m in enumerate(all_metrics)}
    dedup_analyses.sort(key=lambda x: order_map.get(x.get("ticker", ""), 9999))
    all_stock_analyses = dedup_analyses

    STRUCTURAL_GROWTH_SECTORS = {"항공우주", "방산", "반도체", "로봇", "바이오", "원전·에너지", "인터넷·AI", "2차전지"}
    raw_by_tk = {m["ticker"]: m for m in all_metrics}
    declining_tickers = set()
    for sa in all_stock_analyses:
        tk = sa.get("ticker", "")
        rm = raw_by_tk.get(tk, {})
        if tk in raw_by_tk:
            sa["is_my_stock"] = bool(rm.get("is_my_stock", False))
        stage_txt = str(sa.get("cycle_stage", ""))
        llm_claimed_decl = bool(sa.get("is_structural_decline")) or ("⑥" in stage_txt) or ("사양" in stage_txt) or ("쇠퇴" in stage_txt)

        decl_score = rm.get("decline_risk_score") or 0
        rev_yoy = rm.get("rev_yoy_pct")
        op_yoy = rm.get("op_yoy_pct")
        sec_name = str(sa.get("sector") or rm.get("sector") or "")
        is_turnaround = (rev_yoy is not None and rev_yoy >= 8.0) or (op_yoy is not None and op_yoy >= 15.0)
        min_req_score = 75 if sec_name in STRUCTURAL_GROWTH_SECTORS else 55

        # 정량 근거(decline_risk_score)가 뒷받침되고 실적 턴어라운드가 아닐 때만 ⑥ 사양·쇠퇴 확정
        is_decl = False
        if decl_score >= 75 and (rm.get("pos_10y_pct") or 50) <= 35 and not is_turnaround:
            is_decl = True
        elif llm_claimed_decl and decl_score >= min_req_score and not is_turnaround:
            is_decl = True

        # AI가 성장/턴어라운드 종목을 잘못 ⑥단계로 분류한 경우 자동 복원
        if llm_claimed_decl and not is_decl:
            fallback_stage = rm.get("cycle_stage_auto") or "② 회복·초기 상승기"
            if "⑥" in fallback_stage:
                fallback_stage = "② 회복·초기 상승기"
            sa["cycle_stage"] = fallback_stage
            if sa.get("consensus") == "가치 함정 경계":
                sa["consensus"] = "선제적 관심"
        ta = sa.get("track_a_masters")
        tb = sa.get("track_b_pure_ai")
        if is_decl:
            declining_tickers.add(tk)
            sa["is_structural_decline"] = True
            sa["cycle_stage"] = "⑥ 사양·구조적 쇠퇴기"
            sa["consensus"] = "가치 함정 경계"
            if isinstance(ta, dict):
                sc_a = parse_num(ta.get("score"))
                ta["score"] = int(min(sc_a if sc_a is not None else 45, 54))
                ta["verdict"] = "주의"
            if isinstance(tb, dict):
                sc_b = parse_num(tb.get("score"))
                tb["score"] = int(min(sc_b if sc_b is not None else 45, 54))
                tb["verdict"] = "주의"
        else:
            sa["is_structural_decline"] = False
            if isinstance(ta, dict) and ta.get("score") is not None:
                ta["verdict"] = normalize_verdict(ta["score"])
            if isinstance(tb, dict) and tb.get("score") is not None:
                tb["verdict"] = normalize_verdict(tb["score"])
        sanitize_stock_targets(sa, rm)

    updated_cycle_state = apply_cycle_hysteresis(all_stock_analyses, raw_by_tk, prev_cycle_state)
    save_cycle_state(updated_cycle_state)

    summaries_for_step2 = []
    for sa in all_stock_analyses:
        tk = sa.get("ticker", "")
        rm = raw_by_tk.get(tk, {})
        summaries_for_step2.append({
            "name": sa.get("name"), "ticker": tk, "sector": sa.get("sector") or rm.get("sector"),
            "is_my_stock": sa.get("is_my_stock", False), "price": rm.get("price"), "change_pct": rm.get("change_pct"),
            "consensus": sa.get("consensus"), "cycle_stage": sa.get("cycle_stage"),
            "is_structural_decline": sa.get("is_structural_decline", False),
            "track_a_score": sa.get("track_a_masters", {}).get("score"),
            "track_b_score": sa.get("track_b_pure_ai", {}).get("score"),
            "targets": sa.get("targets"), "outlook": sa.get("outlook")
        })

    time.sleep(1.5)
    summary_res, used_model = call_gemini(build_summary_prompt(mode, macro, selected_sectors, summaries_for_step2), candidates)

    sa_by_tk = {sa.get("ticker", ""): sa for sa in all_stock_analyses}

    def _sync_pick_targets(item_obj):
        tk = str(item_obj.get("ticker", "")).strip().upper()
        item_obj["ticker"] = tk
        rm = raw_by_tk.get(tk)
        sa = sa_by_tk.get(tk)
        if rm and rm.get("price"):
            item_obj["current_price"] = rm["price"]
        if sa and isinstance(sa.get("targets"), dict):
            tg = sa["targets"]
            if tg.get("target_1_conservative"):
                item_obj["target_1"] = tg["target_1_conservative"]
            if tg.get("target_2_optimistic"):
                item_obj["target_2"] = tg["target_2_optimistic"]
            if tg.get("stop_loss_review"):
                item_obj["stop_loss"] = tg["stop_loss_review"]
        return item_obj

    # 1. top_picks와 sector_analyses 간 일관성 보장:
    #    - top_picks에 선정된 종목은 해당 섹터 recommended_stocks에도 포함되도록 보완
    #    - 섹터 recommended_stocks가 비어있거나 부족하면 해당 섹터의 고점수 종목(실적·수급/거장·AI 점수 순)으로 자동 채움
    sec_candidates_map = {}
    for sa in all_stock_analyses:
        tk = str(sa.get("ticker", "")).strip().upper()
        if not tk or tk in declining_tickers:
            continue
        rm = raw_by_tk.get(tk) or {}
        sec_nm = str(sa.get("sector") or rm.get("sector") or "").strip()
        if not sec_nm:
            continue
        ta_sc = parse_num((sa.get("track_a_masters") or {}).get("score")) or 0
        tb_sc = parse_num((sa.get("track_b_pure_ai") or {}).get("score")) or 0
        es_sc = parse_num(rm.get("es_total_score")) or 0
        rank_tuple = (es_sc, (ta_sc + tb_sc) / 2.0)
        sec_candidates_map.setdefault(sec_nm, []).append((rank_tuple, sa, rm))

    for sec_nm in sec_candidates_map:
        sec_candidates_map[sec_nm].sort(key=lambda x: x[0], reverse=True)

    def _build_rec_from_sa(sa, rm, sec_nm, reason_fallback=""):
        tg = sa.get("targets") if isinstance(sa.get("targets"), dict) else {}
        ta_c = (sa.get("track_a_masters") or {}).get("comment") or ""
        tb_c = (sa.get("track_b_pure_ai") or {}).get("comment") or ""
        auto_reason = sa.get("outlook") or reason_fallback or f"{tb_c} {ta_c}".strip() or "실적·수급 및 추세 지표 기준 유망 종목입니다."
        top_pat = ""
        pats = sa.get("detected_patterns") or []
        if pats and isinstance(pats[0], dict):
            top_pat = pats[0].get("name") or ""
        return _sync_pick_targets({
            "name": sa.get("name"),
            "ticker": str(sa.get("ticker", "")).strip().upper(),
            "sector": sec_nm,
            "current_price": (rm or {}).get("price") or 0,
            "target_1": tg.get("target_1_conservative") or 0,
            "target_2": tg.get("target_2_optimistic") or 0,
            "stop_loss": tg.get("stop_loss_review") or 0,
            "consensus": sa.get("consensus") or "선제적 관심",
            "pattern_tag": top_pat,
            "reason": auto_reason[:160]
        })

    clean_top_picks = [
        _sync_pick_targets(dict(p))
        for p in (summary_res.get("top_picks") or [])
        if str(p.get("ticker", "")).strip().upper() not in declining_tickers
    ]

    top_picks_by_sec = {}
    for p in clean_top_picks:
        p_tk = str(p.get("ticker", "")).strip().upper()
        p_sec = str(p.get("sector") or (raw_by_tk.get(p_tk) or {}).get("sector") or "").strip()
        if not p_sec and p_tk in sa_by_tk:
            p_sec = str(sa_by_tk[p_tk].get("sector") or "").strip()
        if p_sec:
            top_picks_by_sec.setdefault(p_sec, []).append(p)

    clean_sector_analyses = []
    seen_sec_names = set()
    for sec in (summary_res.get("sector_analyses") or []):
        sec_nm = str(sec.get("sector") or "").strip()
        if sec_nm:
            seen_sec_names.add(sec_nm)
        recs = [
            _sync_pick_targets(dict(r))
            for r in (sec.get("recommended_stocks") or [])
            if str(r.get("ticker", "")).strip().upper() not in declining_tickers
        ]
        # 해당 섹터의 top_picks 종목이 누락되었으면 앞에 우선 포함
        existing_rec_tks = {str(r.get("ticker", "")).strip().upper() for r in recs}
        for tp in reversed(top_picks_by_sec.get(sec_nm, [])):
            tp_tk = str(tp.get("ticker", "")).strip().upper()
            if tp_tk and tp_tk not in existing_rec_tks:
                recs.insert(0, _sync_pick_targets(dict(tp)))
                existing_rec_tks.add(tp_tk)

        # 추천 종목이 3개 미만이면 해당 섹터의 고점수 후보로 자동 보충
        for _, cand_sa, cand_rm in sec_candidates_map.get(sec_nm, []):
            if len(recs) >= SECTOR_MAX_STOCKS:
                break
            c_tk = str(cand_sa.get("ticker", "")).strip().upper()
            if c_tk and c_tk not in existing_rec_tks:
                recs.append(_build_rec_from_sa(cand_sa, cand_rm, sec_nm))
                existing_rec_tks.add(c_tk)

        clean_sector_analyses.append({**sec, "recommended_stocks": recs[:SECTOR_MAX_STOCKS]})

    # top_picks에 포함된 섹터가 sector_analyses에 누락된 경우 자동 생성
    for p_sec, p_list in top_picks_by_sec.items():
        if p_sec and p_sec not in seen_sec_names:
            recs = [_sync_pick_targets(dict(x)) for x in p_list[:SECTOR_MAX_STOCKS]]
            existing_rec_tks = {str(r.get("ticker", "")).strip().upper() for r in recs}
            for _, cand_sa, cand_rm in sec_candidates_map.get(p_sec, []):
                if len(recs) >= SECTOR_MAX_STOCKS:
                    break
                c_tk = str(cand_sa.get("ticker", "")).strip().upper()
                if c_tk and c_tk not in existing_rec_tks:
                    recs.append(_build_rec_from_sa(cand_sa, cand_rm, p_sec))
                    existing_rec_tks.add(c_tk)
            clean_sector_analyses.append({
                "sector": p_sec,
                "cycle_stage": (sa_by_tk.get(recs[0]["ticker"], {}) or {}).get("cycle_stage", "② 회복·초기 상승기"),
                "outlook": f"{p_sec} 섹터 주요 선도주 중심의 추세 및 수급 점검이 진행 중입니다.",
                "key_catalyst": "핵심 수주 및 실적 모멘텀 지속 여부",
                "recommended_stocks": recs[:SECTOR_MAX_STOCKS]
            })
            seen_sec_names.add(p_sec)

    output = {
        "updated_at": NOW_KST.strftime("%Y-%m-%d %H:%M KST"),
        "mode": mode, "mode_label": MODE_LABELS.get(mode, mode),
        "model_used": used_model,
        "selected_sectors": selected_sectors,
        "all_sectors": all_sector_names,
        "sector_top3": sector_top3_map,
        "macro": macro, "raw_metrics": raw_by_tk,
        "analysis": {
            "market_summary": summary_res.get("market_summary", {}),
            "sector_analyses": clean_sector_analyses,
            "top_picks": clean_top_picks,
            "stock_analyses": all_stock_analyses
        }
    }
    clean_output = _sanitize_json_value(output)
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(clean_output, f, ensure_ascii=False, indent=2, allow_nan=False)

    report_entry = publish_report(output)
    send_kakao_notification(output, report_entry)

if __name__ == "__main__":
    main()
