"""모드 2 — 매일 새벽 2시(`hantoo-daily`)에 저장한 일일 리포트 보기.

순서: 날짜 선택 → 매크로 위치 + 지표 → 계좌 탭 → 계좌 분석(통계 + AI 분석).
API를 호출하지 않고 `data/reports.db`만 읽으므로 즉시 뜬다.
"""

from __future__ import annotations

import importlib

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from hantoo_rest_api import daily_db, daily_diff
from hantoo_rest_api.daily_analysis import MACRO_PHASES
from hantoo_rest_api.indicators import ALERT_PCT, STALE_DAYS
from ui_style import inject_tab_css, pct_delta, styled_pl, tab_marker

_MACRO_ORDER = ["성장", "물가", "금리", "신용·위험", "유동성", "환율·달러", "원자재", "주식시장"]
_MACRO_HELP = {
    "성장": "GDP·고용·생산·소비 — 경기 모멘텀",
    "물가": "CPI·PCE·기대인플레 — 긴축/완화 압력",
    "금리": "기준금리·국채 수익률·장단기차 — 할인율과 경기 선행",
    "신용·위험": "VIX·MOVE·하이일드 스프레드 — 시장 스트레스",
    "유동성": "M2·연준 자산·역레포·가상자산 — 돈의 양",
    "환율·달러": "원/달러·DXY — 외국인 수급과 해외자산 평가",
    "원자재": "유가·금·구리 — 인플레/수요 신호",
    "주식시장": "주요 지수·업종·대표 종목 — 위험선호",
}


def _won(v) -> str:
    return "-" if v is None else f"{v:,.0f}원"


def _price(p: dict, fx: float) -> str:
    """가격 표시: 미국 주식은 `$284.78 (≈386,224원)`, 국내는 `188,700원` (3자리마다 쉼표)."""
    if not p["price"]:
        return "-"
    if p["currency"] == "USD":
        return f"${p['price']:,.2f} (≈{p['price'] * fx:,.0f}원)"
    return f"{p['price']:,.0f}원"


def _avg(p: dict, fx: float) -> str:
    if not p["avg_price"]:
        return "-"
    if p["currency"] == "USD":
        return f"${p['avg_price']:,.2f} (≈{p['avg_price'] * fx:,.0f}원)"
    return f"{p['avg_price']:,.0f}원"


_PHASE_DESC = {
    1: "바닥을 지나 경기가 되살아나는 구간. 금리 인하 효과가 나타나고 선행지표(주가·신용스프레드)가 먼저 개선된다. 실물지표는 아직 약하다.",
    2: "성장률·고용·소비가 함께 좋아지는 구간. 물가는 안정적이고 금리는 낮거나 완만하게 오른다. 위험자산(주식)에 가장 우호적이다.",
    3: "성장이 정점에 가까워지며 과열 신호(물가·임금·자산가격 상승)가 나온다. 중앙은행이 긴축으로 돌아서기 시작한다.",
    4: "금리가 높은 수준에서 성장이 꺾이는 구간. 장단기 금리 역전, 기업 이익 둔화, 변동성 확대가 흔하다.",
    5: "생산·소비·고용이 줄어드는 침체 구간. 실업률이 오르고 물가는 내려가며 중앙은행이 완화로 돌아선다.",
    6: "악화 속도가 멈추고 정책 완화·유동성 공급이 효과를 내기 시작하는 구간. 주가는 실물보다 먼저 저점을 만든다.",
}
_PHASE_COLORS = {1: "#4aa36c", 2: "#2b9d8f", 3: "#d9b02b", 4: "#d9822b", 5: "#c0392b", 6: "#7b5ea7"}


def _cycle_svg(phase: int, past: list[tuple[str, int]]) -> str:
    """경기 순환 곡선(6구간). y = 100 + 62·cos(2π(x-30)/460): 왼쪽 끝=바닥, 가운데=정점. ●=오늘, ○=최근 판단."""
    import math

    def y(x: float) -> float:
        return 100 + 62 * math.cos(2 * math.pi * (x - 30) / 460)

    seg = 460 / 6
    parts = ['<svg viewBox="0 0 520 232" width="100%" style="max-width:640px" role="img" aria-label="매크로 주기 곡선">',
             '<line x1="30" y1="100" x2="490" y2="100" stroke="currentColor" stroke-dasharray="4 4" opacity=".35"/>',
             '<text x="492" y="104" font-size="10" fill="currentColor" opacity=".6">평균</text>',
             '<text x="30" y="22" font-size="10" fill="currentColor" opacity=".6">▲ 과열·정점</text>',
             '<text x="30" y="198" font-size="10" fill="currentColor" opacity=".6">▼ 침체·저점</text>']
    for k in range(1, 7):
        x0 = 30 + seg * (k - 1)
        pts = " ".join(f"{x0 + seg * t / 16:.1f},{y(x0 + seg * t / 16):.1f}" for t in range(17))
        cur = k == phase
        parts.append(
            f'<polyline points="{pts}" fill="none" stroke="{_PHASE_COLORS[k]}" stroke-width="{9 if cur else 5}" '
            f'stroke-linecap="round" opacity="{1 if cur else 0.6}"/>')
        parts.append(
            f'<text x="{x0 + seg / 2:.0f}" y="222" text-anchor="middle" font-size="11" fill="currentColor" '
            f'font-weight="{700 if cur else 400}">{k}. {MACRO_PHASES[k]}</text>')
    for i, (d, k) in enumerate(past):
        x = 30 + seg * (k - 0.5) + (i % 3 - 1) * 5
        parts.append(f'<circle cx="{x:.1f}" cy="{y(x):.1f}" r="5" fill="none" stroke="currentColor" opacity=".45">'
                     f'<title>{d} {MACRO_PHASES[k]}</title></circle>')
    x = 30 + seg * (phase - 0.5)
    arrow = "↗ 상승 국면" if phase <= 3 else "↘ 하락 국면"
    ty = y(x) + (30 if phase in (3, 4) else -14)
    parts.append(f'<circle cx="{x:.1f}" cy="{y(x):.1f}" r="9" fill="{_PHASE_COLORS[phase]}" stroke="#fff" stroke-width="3"/>')
    parts.append(f'<text x="{x:.0f}" y="{ty:.0f}" text-anchor="middle" font-size="12" font-weight="700" '
                 f'fill="currentColor">현재: {MACRO_PHASES[phase]} {arrow}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _macro_basis(analysis: str) -> str:
    """분석 본문의 '1. 매크로 위치' 섹션(다음 ## 전까지) — 근거 상세."""
    import re

    m = re.search(r"^##\s*(?:1\.\s*)?매크로 위치[^\n]*\n(.*?)(?=^##\s|\Z)", analysis, flags=re.S | re.M)
    return m.group(1).strip() if m else ""


def _render_phase(run: dict) -> None:
    import html

    phase = run["phase"]
    if not phase:
        st.info("이 날짜에는 AI 매크로 판단이 없습니다 (AI 분석 생략/실패).")
        return
    st.markdown("**🧭 매크로 주기와 현재 위치**")
    st.caption("곡선은 경기 순환을 단순화한 모형입니다. ●는 이 날짜에 판단한 위치, ○는 최근 판단(마우스를 올리면 날짜).")
    st.markdown(_cycle_svg(phase, daily_db.phase_history(run["date"])), unsafe_allow_html=True)
    st.markdown(
        f"<details open><summary><b>위치 판단 근거</b> <span style='opacity:.6'>({run['date']} · 🤖 {html.escape(run['engine'])})"
        f"</span></summary><p>{html.escape(run['phase_reason'])}</p></details>", unsafe_allow_html=True)
    basis = _macro_basis(run["analysis"])
    if basis:
        with st.expander("축별 지표 근거 (AI 분석 1절)"):
            st.markdown(basis)
    rows = []
    for k in range(1, 7):
        mark = " <b style='color:" + _PHASE_COLORS[k] + "'>← 현재</b>" if k == phase else ""
        weight = "700" if k == phase else "400"
        rows.append(
            f"<div style='margin:.35rem 0;opacity:{1 if k == phase else .7}'><span style='font-weight:{weight};"
            f"border-left:4px solid {_PHASE_COLORS[k]};padding-left:.5rem'>{k}. {MACRO_PHASES[k]}</span>{mark}<br>"
            f"<span style='font-size:.9em'>{_PHASE_DESC[k]}</span></div>")
    st.markdown("".join(rows), unsafe_allow_html=True)


def _signal(i: dict, report_date: str) -> str:
    """신호 열: 이모지 + 이유 (🚨 급변: 전 관측 대비 변화율, 🕰️ 오래됨: 기준일 경과일)."""
    import datetime as dt

    parts = []
    if "🚨" in i["flag"] and i["change_pct"] is not None:
        parts.append(f"🚨 전 관측 대비 {i['change_pct']:+.1f}% 급변 (기준 ±{ALERT_PCT:g}%)"
                     + (f", 직전 {i['prev']:,.2f} → {i['value']:,.2f}" if i["prev"] is not None else ""))
    if "🕰️" in i["flag"]:
        try:
            days = (dt.date.fromisoformat(report_date) - dt.date.fromisoformat(i["as_of"])).days
            parts.append(f"🕰️ 기준일 {i['as_of']} ({days}일 전, {STALE_DAYS}일 초과) — 월·분기 발표 지표")
        except ValueError:
            parts.append("🕰️ 오래된 값")
    return " / ".join(parts)


def _render_indicators(inds: list[dict], report_date: str) -> None:
    inds = [i for i in inds if not i["error"]]
    alerts = [i for i in inds if i["flag"]]
    c1, c2, c3 = st.columns(3)
    c1.metric("수집된 지표", f"{len(inds)}개")
    c2.metric("🚨 급변/🕰️ 오래됨", f"{len(alerts)}개")
    only = c3.toggle("경고·급변만 보기", value=False, key="ind_alert_only")
    if only:
        inds = alerts
    tabs = st.tabs([f"{m}" for m in _MACRO_ORDER])
    for k, (t, m) in enumerate(zip(tabs, _MACRO_ORDER)):
        with t:
            tab_marker(k)
            st.caption(_MACRO_HELP[m])
            rows = [i for i in inds if i["macro"] == m]
            if not rows:
                st.write("표시할 지표가 없습니다.")
                continue
            st.dataframe(
                [{"구분": i["grp"], "지표": i["name"], "값": i["value"], "단위": i["unit"],
                  "변화(%)": None if i["change_pct"] is None else round(i["change_pct"], 2),
                  "1주": i["trend"], "신호·이유": _signal(i, report_date), "기준일": i["as_of"]} for i in rows],
                width="stretch", hide_index=True, key=f"ind_{m}",
            )


_HOLD_KINDS = ("주식", "금", "펀드")


def _holdings(positions: list[dict]) -> dict[str, dict]:
    """종목 이름별 평가·매입·손익 합계 (주식·ETF·금·펀드만; 현금·채권 제외)."""
    out: dict[str, dict] = {}
    for p in positions:
        if p["kind"] not in _HOLD_KINDS:
            continue
        h = out.setdefault(p["name"].replace(" ", ""), {"name": p["name"], "eval": 0.0, "purchase": 0.0, "pl": 0.0})
        h["eval"] += p["eval"]
        h["purchase"] += p["purchase"]
        h["pl"] += p["pl"]
    return out


def _stock_pl(positions: list[dict]) -> dict:
    """주식(ETF 포함, kind == '주식')만의 원금·평가·손익. 현금·채권·금·펀드는 뺀다."""
    pur = sum(p["purchase"] for p in positions if p["kind"] == "주식")
    ev = sum(p["eval"] for p in positions if p["kind"] == "주식")
    pl = sum(p["pl"] for p in positions if p["kind"] == "주식")
    return {"purchase": pur, "eval": ev, "pl": pl, "rate": pl / pur * 100 if pur else 0.0}


def _pie_slices(holds: dict[str, dict], top: int = 10) -> tuple[list[str], list[float]]:
    """평가액 상위 `top`개만 따로 두고 나머지는 '기타'로 묶는다."""
    ranked = sorted(holds.items(), key=lambda kv: -kv[1]["eval"])
    names = [h["name"] for _, h in ranked[:top]]
    vals = [h["eval"] for _, h in ranked[:top]]
    rest = sum(h["eval"] for _, h in ranked[top:])
    if rest > 0:
        names.append(f"기타 {len(ranked) - top}종목")
        vals.append(rest)
    return names, vals


def _trade_price(val: float, currency: str, fx: float) -> str:
    if not val:
        return "-"
    if currency == "USD":
        return f"${val:,.2f} (≈{val * fx:,.0f}원)" if fx else f"${val:,.2f}"
    return f"{val:,.0f}원"


def _render_recent_trades(label: str, trades: list[dict], fx: float) -> None:
    st.subheader("📒 최근 2주일 거래 내역")
    if not trades:
        st.caption("최근 2주일 거래 내역이 없습니다.")
        return
    rows = [
        {
            "일자": t["trade_date"],
            "시각": t["trade_time"] or "-",
            "구분": t["side"],
            "종목": t["name"],
            "코드": t["code"] or "-",
            "수량": f"{t['quantity']:,.4g}" if t["quantity"] < 1 else f"{t['quantity']:,.0f}",
            "단가": _trade_price(t["price"], t["currency"], fx),
            "거래금액": _trade_price(t["amount"], t["currency"], fx),
        }
        for t in trades
    ]
    st.dataframe(rows, width="stretch", hide_index=True, key=f"trades_{label}")
    if any("스냅샷 추정" in t["side"] for t in trades):
        st.caption("※ 금현물은 체결 API가 지원되지 않아 전일 대비 보유 수량(추정)·매입원금 증감으로 계산했습니다.")


def _prev_price_map(prev_rows: list[dict]) -> dict[tuple[str | None, str], float]:
    out: dict[tuple[str | None, str], float] = {}
    for r in prev_rows:
        pr = r.get("price") or 0.0
        if pr <= 0:
            continue
        if r.get("code"):
            out[(r["account"], r["code"])] = pr
            out.setdefault((None, r["code"]), pr)
        if r.get("name"):
            out[(r["account"], r["name"])] = pr
            out.setdefault((None, r["name"]), pr)
    return out


def _prev_diff(p: dict, prev_prices: dict[tuple[str | None, str], float]) -> tuple[str, str]:
    cur = p.get("price") or 0.0
    if cur <= 0:
        return "-", "-"
    acct = p.get("account")
    prev = (
        (prev_prices.get((acct, p["code"])) if p.get("code") else None)
        or prev_prices.get((acct, p["name"]))
        or (prev_prices.get((None, p["code"])) if p.get("code") else None)
        or prev_prices.get((None, p["name"]))
    )
    if not prev or prev <= 0:
        return "-", "-"
    diff = cur - prev
    pct = diff / prev * 100
    if p.get("currency") == "USD":
        diff_s = f"+${diff:,.2f}" if diff > 0 else (f"-${abs(diff):,.2f}" if diff < 0 else "$0.00")
    else:
        diff_s = f"{diff:+,.0f}원" if round(diff) != 0 else "0원"
    return diff_s, f"{pct:+.2f}%"


def _cash_breakdown(positions: list[dict]) -> tuple[float, float]:
    """(KODEX CD금리 등 CD 합계, 순수 예수금·현금 합계) 반환."""
    cd = sum(p["eval"] for p in positions if "CD금리" in p["name"].upper())
    cash = sum(p["eval"] for p in positions if _is_cash_or_cd(p) and "CD금리" not in p["name"].upper())
    return cd, cash


def _cash_metric_label(title: str, cd: float, cash: float) -> str:
    return f"{title}  \nCD:{cd:,.0f}+현금:{cash:,.0f}"


def _render_dividends_and_cashflow(
    label: str, broker: str, divs: list[dict], cf: dict | None
) -> None:
    st.subheader("💰 배당·분배금 및 현금 입출금")
    cf = cf or {"in_sum": 0.0, "in_cnt": 0, "out_sum": 0.0, "out_cnt": 0}
    if not divs and cf["in_cnt"] == 0 and cf["out_cnt"] == 0:
        if broker in ("한투", "토스"):
            st.caption(f"{broker} Open API는 배당금·입출금 내역 조회를 지원하지 않습니다. ({broker} 앱/HTS에서 확인 가능)")
        elif broker == "미래에셋":
            st.caption("수동 원장(mirae.csv)에 기록된 배당·입출금 내역이 없습니다.")
        else:
            st.caption("기록된 배당·분배금 및 현금 입출금 내역이 없습니다.")
        return

    total_div = sum(d["amount"] for d in divs)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("배당·분배금 총 입금", f"{total_div:,.0f}원", f"{len(divs)}건" if divs else None)
    m2.metric("현금 총 입금", f"{cf['in_sum']:,.0f}원", f"{cf['in_cnt']}건" if cf["in_cnt"] else None)
    m3.metric("현금 총 출금", f"{cf['out_sum']:,.0f}원", f"{cf['out_cnt']}건" if cf["out_cnt"] else None)
    m4.metric("순 입출금 (입금-출금)", f"{cf['in_sum'] - cf['out_sum']:+,.0f}원")

    if divs:
        st.dataframe(
            [
                {
                    "입금일": d["pay_date"],
                    "구분": d["kind"],
                    "종목": d["name"] or "-",
                    "코드": d["code"] or "-",
                    "입금액": f"{d['amount']:,.0f}원",
                }
                for d in divs
            ],
            width="stretch",
            height=min(260, 38 + 35 * len(divs)),
            hide_index=True,
            key=f"divs_{label}",
        )


def _render_account(
    label: str, acct: dict, positions: list[dict], idx: int, fx: float,
    trades: list[dict] | None = None,
    portfolio_positions: list[dict] | None = None,
    prev_prices: dict[tuple[str | None, str], float] | None = None,
    divs: list[dict] | None = None,
    cf: dict | None = None,
) -> None:
    tab_marker(idx)
    if acct["error"]:
        st.error(f"조회 실패: {acct['error']}")
        return
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("총평가", _won(acct["total"]))
    c2.metric("평가손익", _won(acct["pl"]), pct_delta(acct["pl"], acct["purchase"]))
    c3.metric("매입금액", _won(acct["purchase"]))
    cd_amt, cash_only = _cash_breakdown(positions)
    c4.metric(_cash_metric_label("예수금·현금", cd_amt, cash_only), _won(acct["cash"]))
    c5.metric("채권 (매수금액)", _won(acct["bond"]))
    sp = _stock_pl(positions)
    d1, d2, d3 = st.columns(3)
    d1.metric("주식 원금", _won(sp["purchase"]))
    d2.metric("주식 평가금액", _won(sp["eval"]))
    d3.metric("주식 평가손익", _won(sp["pl"]), f"{sp['rate']:+.2f}%")
    if acct["note"]:
        st.caption(acct["note"])
    if not positions:
        st.info("보유 항목이 없습니다.")
    else:
        pmap = prev_prices or {}
        pos_rows = []
        for p in sorted(positions, key=lambda p: -p["eval"]):
            diff_s, pct_s = _prev_diff(p, pmap)
            pos_rows.append({
                "구분": p["kind"], "종목": p["name"], "코드": p["code"],
                "수량": f"{p['quantity']:,.4g}" if p["quantity"] < 1 else f"{p['quantity']:,.0f}",
                "평균단가": _avg(p, fx), "현재가": _price(p, fx),
                "전일대비": diff_s, "등락률": pct_s,
                "매입(원)": f"{p['purchase']:,.0f}원", "평가(원)": f"{p['eval']:,.0f}원",
                "손익(원)": f"{p['pl']:,.0f}원", "손익률": f"{p['pl_rate']:+.2f}%",
            })
        st.dataframe(
            styled_pl(pos_rows, ["전일대비", "등락률", "손익(원)", "손익률"]),
            width="stretch", hide_index=True, key=f"pos_{label}",
        )
        if any(p["currency"] == "USD" and p["price"] for p in positions):
            st.caption(f"미국 주식은 달러 시세 × 당일 원/달러 {fx:,.2f}원으로 환산한 값입니다 (손익은 달러 기준 매입가 대비).")
        kinds: dict[str, float] = {}
        for p in positions:
            kinds[p["kind"]] = kinds.get(p["kind"], 0) + p["eval"]
        holds = _holdings(positions)
        left, right = st.columns(2)
        fig = px.pie(names=list(kinds), values=list(kinds.values()), hole=0.45, title="자산군 비중")
        fig.update_layout(height=320, margin=dict(t=40, b=0, l=0, r=0))
        left.plotly_chart(fig, width="stretch", key=f"pie_{label}")
        if holds:
            names, vals = _pie_slices(holds)
            fig = px.pie(names=names, values=vals, hole=0.45, title="종목별 비중 (주식·ETF·금·펀드)")
            fig.update_layout(height=320, margin=dict(t=40, b=0, l=0, r=0))
            right.plotly_chart(fig, width="stretch", key=f"pie_hold_{label}")
        else:
            right.caption("주식·ETF·금·펀드 보유가 없어 종목별 비중은 그리지 않습니다.")
    _render_recent_trades(label, trades or [], fx)
    _render_dividends_and_cashflow(label, acct.get("broker", ""), divs or [], cf)
    if portfolio_positions is not None:
        _render_portfolio_rebalance(label, portfolio_positions, fx)
    elif label == "키움 연금저축(Old)":
        st.subheader("🎯 목표 포트폴리오 점검 및 리밸런싱")
        st.info("포트폴리오 비중·추가 불입금 계산은 **키움 연금저축(New)** 탭에서 New + Old 합산 기준으로 확인할 수 있습니다.")


_PORTFOLIO_TARGETS_DEFAULT = [
    ("나스닥", 0.25),
    ("S&P500", 0.25),
    ("채권", 0.28),
    ("한국", 0.04),
    ("차이나", 0.04),
    ("기타", 0.14),
]
_PORTFOLIO_TARGETS_BY_ACCOUNT = {
    "한투 DC": [
        ("나스닥", 0.36),
        ("S&P500", 0.30),
        ("채권", 0.30),
        ("한국", 0.04),
        ("차이나", 0.00),
        ("기타", 0.00),
    ],
    "키움 연금저축(New)": [
        ("나스닥", 0.30),
        ("S&P500", 0.30),
        ("채권", 0.28),
        ("한국", 0.04),
        ("차이나", 0.04),
        ("기타", 0.04),
    ],
    "한투 ISA": [
        ("나스닥", 0.20),
        ("S&P500", 0.20),
        ("채권", 0.38),
        ("한국", 0.20),
        ("차이나", 0.01),
        ("기타", 0.01),
    ],
}


def _is_cash_or_cd(p: dict) -> bool:
    name = p["name"].upper()
    return p["kind"] == "현금" or "CD금리" in name or "예수금" in name


def _portfolio_cat(p: dict) -> str:
    if "200TR" in p["name"].upper().replace(" ", ""):
        return "한국"
    b = _bucket(p)
    if b == "나스닥(반도체 포함)":
        return "나스닥"
    if b == "S&P500":
        return "S&P500"
    if b in ("국채", "회사채"):
        return "채권"
    if b == "한국주식":
        return "한국"
    if b == "중국주식":
        return "차이나"
    return "기타"


def _render_portfolio_rebalance(label: str, positions: list[dict], fx: float) -> None:
    st.subheader("🎯 목표 포트폴리오 점검 및 리밸런싱")
    if label == "키움 연금저축(New)":
        st.caption("키움 연금저축(New) + 키움 연금저축(Old) 합산 기준 · KODEX CD금리액티브와 예수금은 전체 금액 및 채권에서 제외합니다.")
    else:
        st.caption("KODEX CD금리액티브와 예수금은 전체 금액 및 채권에서 제외합니다.")
    targets = _PORTFOLIO_TARGETS_BY_ACCOUNT.get(label, _PORTFOLIO_TARGETS_DEFAULT)

    cd_amt, cash_only = _cash_breakdown(positions)
    cash_cd_total = cd_amt + cash_only
    invested_positions = [p for p in positions if not _is_cash_or_cd(p)]
    invested_total = sum(p["eval"] for p in invested_positions)
    account_total = invested_total + cash_cd_total
    max_add = max(0, int(cash_cd_total))

    applied_key = f"pf_applied_{label}"
    default_val = min(int(st.session_state.get(applied_key, 0)), max_add)
    c_in, c_btn, c_gold, c_net = st.columns([2, 1, 1.5, 1.5])
    add_input = c_in.number_input(
        f"추가 반영 금액 (원 · 최대 {max_add:,.0f}원)",
        min_value=0,
        max_value=max_add,
        value=default_val,
        step=100_000,
        format="%d",
        key=f"pf_in_{label}",
    )
    c_btn.markdown("<div style='height:1.75rem'></div>", unsafe_allow_html=True)
    if c_btn.button("계산", key=f"pf_btn_{label}"):
        st.session_state[applied_key] = min(int(add_input), max_add)

    applied = min(int(st.session_state.get(applied_key, 0)), max_add)
    gold_amt = applied * 0.1
    port_add = applied * 0.9
    c_gold.metric("금 적립 (1/10)", f"{gold_amt:,.0f}원")
    c_net.metric("포트폴리오 반영 (9/10)", f"{port_add:,.0f}원")

    cat_eval: dict[str, float] = {name: 0.0 for name, _ in targets}
    rep_pos: dict[str, dict] = {}
    for p in invested_positions:
        cat = _portfolio_cat(p)
        cat_eval[cat] += p["eval"]
        if p["price"] > 0:
            prev = rep_pos.get(cat)
            if prev is None or p["eval"] > prev["eval"]:
                rep_pos[cat] = p

    new_total = invested_total + port_add
    if new_total <= 0:
        st.info("KODEX CD·예수금을 제외한 평가금액이 없어 포트폴리오를 계산할 수 없습니다.")
        return

    rows = []
    max_gap = 0.0
    for cat, w in targets:
        cur = cat_eval[cat]
        cur_pct = (cur / invested_total * 100) if invested_total else 0.0
        tgt = new_total * w
        diff = tgt - cur
        gap_pp = cur_pct - w * 100
        max_gap = max(max_gap, abs(gap_pp))
        rep = rep_pos.get(cat)
        if rep:
            unit_krw = rep["price"] * fx if rep["currency"] == "USD" and fx else rep["price"]
            shares = round(diff / unit_krw) if unit_krw > 0 else 0
            if shares > 0:
                action = f"{rep['name']} +{shares:,}주 (현재가 {unit_krw:,.0f}원)"
            elif shares < 0:
                action = f"{rep['name']} {shares:,}주 (현재가 {unit_krw:,.0f}원)"
            else:
                action = f"{rep['name']} 유지 (0주)"
        else:
            action = f"보유 종목 없음 ({diff:+,.0f}원)"
        rows.append({
            "분류": cat,
            "목표 비중": f"{w * 100:.0f}%",
            "현재 평가금액": f"{cur:,.0f}원",
            "현재 비중": f"{cur_pct:.1f}%",
            "괴리(%p)": f"{gap_pp:+.1f}%p",
            "목표 금액": f"{tgt:,.0f}원",
            "차이(원)": f"{diff:+,.0f}원",
            "매수(+)/매도(-) 주수": action,
        })

    status = (
        f"✅ 양호 (최대 {max_gap:.1f}%p)" if max_gap <= 3.0
        else f"⚠️ 소폭 이탈 (최대 {max_gap:.1f}%p)" if max_gap <= 5.0
        else f"🔄 리밸런싱 필요 (최대 {max_gap:.1f}%p)"
    )
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("현재 총액", f"{account_total:,.0f}원")
    m2.metric("CD·예수금 제외 금액", f"{invested_total:,.0f}원")
    m3.metric(_cash_metric_label("KODEX CD + 예수금", cd_amt, cash_only), f"{cash_cd_total:,.0f}원")
    m4.metric("추가 반영 후 총액", f"{new_total:,.0f}원", f"+{port_add:,.0f}원" if port_add else None)
    m5.metric("포트폴리오 상태", status)

    st.dataframe(
        styled_pl(rows, ["괴리(%p)", "차이(원)"]),
        width="stretch", hide_index=True, key=f"pf_tbl_{label}",
    )


# 투자처 분류 (표시 순서 = 이 순서). 모든 보유 항목은 반드시 이 중 하나에 들어간다.
_BUCKETS = ["국채", "회사채", "현금", "금", "S&P500", "나스닥(반도체 포함)", "직접 주식", "한국주식",
            "유럽주식", "인도주식", "중국주식", "기타"]
_ETF_BRANDS = ("KODEX", "TIGER", "PLUS", "RISE", "HANARO", "ACE", "SOL", "KOSEF", "KIWOOM", "ARIRANG",
               "KBSTAR", "TIMEFOLIO", "WON", "1Q", "마이티", "히어로즈")


def _is_etf(name: str) -> bool:
    return name.upper().startswith(_ETF_BRANDS)


def _bucket(p: dict) -> str:
    """보유 항목 하나의 투자처. 증권사 구분(kind)을 먼저 보고, ETF는 이름으로 나눈다."""
    name, kind = p["name"].upper(), p["kind"]

    def has(*words: str) -> bool:
        return any(w in name for w in words)

    if name == "IRP":  # 미래에셋 수동 장부의 IRP 잔액은 내용을 알 수 없다
        return "기타"
    if kind == "현금" or has("CD금리"):
        return "현금"
    if kind == "금" or has("금현물", "골드"):
        return "금"
    if has("회사채", "캐피탈") or has("카드채", "금융채"):
        return "회사채"
    if has("국채", "국고채", "미국채", "도시철도", "국민주택", "통안"):
        return "국채"
    if kind == "채권":
        return "회사채"
    if kind != "주식":
        return "기타"
    if not _is_etf(name):  # 개별 기업 (국내·해외)
        return "직접 주식"
    if has("S&P500"):
        return "S&P500"
    if has("나스닥", "미국반도체", "필라델피아"):
        return "나스닥(반도체 포함)"
    if has("유럽", "유로"):
        return "유럽주식"
    if has("인도", "니프티"):
        return "인도주식"
    if has("차이나", "중국", "항셍"):
        return "중국주식"
    if has("신흥국", "미국", "글로벌", "선진국", "일본", "MSCI"):
        return "기타"
    return "한국주식"


def _currency_of(p: dict, exposure: bool) -> str:
    """원/달러 구분. `exposure`면 원화로 산 환노출(비헤지) 미국 ETF도 달러로 본다."""
    if p["currency"] == "USD":
        return "달러"
    if exposure and _is_etf(p["name"]) and "(H" not in p["name"] and "합성 H" not in p["name"]:
        if "미국" in p["name"]:
            return "달러"
        if _bucket(p) in ("유럽주식", "인도주식", "중국주식") or "신흥국" in p["name"]:
            return "기타 외화"
    return "원"


def _group_rows(positions: list[dict], key, order: list[str]) -> list[dict]:
    """`key(p)`로 묶은 평가·매입·손익 합계. `order`에 있는 항목은 0원이어도 남긴다."""
    acc = {k: [0.0, 0.0, 0.0] for k in order}
    for p in positions:
        a = acc.setdefault(key(p), [0.0, 0.0, 0.0])
        a[0] += p["eval"]
        a[1] += p["purchase"]
        a[2] += p["pl"]
    return [{"name": k, "eval": v[0], "purchase": v[1], "pl": v[2]} for k, v in acc.items()]


def _group_table(rows: list[dict], head: str, key: str) -> None:
    total = {f: sum(r[f] for r in rows) for f in ("eval", "purchase", "pl")}
    st.dataframe(
        styled_pl([{head: r["name"], "평가(원)": f"{r['eval']:,.0f}원", "손익(원)": f"{r['pl']:,.0f}원",
                    "손익률": f"{r['pl'] / r['purchase'] * 100:+.2f}%" if r["purchase"] else "-",
                    "비율": f"{r['eval'] / total['eval'] * 100:.1f}%" if total["eval"] else "-"}
                   for r in [*rows, {"name": "합계", **total}]], ["손익(원)", "손익률"]),
        width="stretch", height="content", hide_index=True, key=key,
    )


def _group_pie(rows: list[dict], title: str, key: str) -> None:
    rows = [r for r in rows if r["eval"] > 0]
    fig = px.pie(names=[r["name"] for r in rows], values=[r["eval"] for r in rows], hole=0.45, title=title)
    fig.update_layout(height=320, margin=dict(t=40, b=0, l=0, r=0))
    st.plotly_chart(fig, width="stretch", key=key)


def _render_breakdown(data: dict) -> None:
    """자산군별·증권사별·투자처별·원/달러 비중: 파이 차트 + 손익 표."""
    pos = data["positions"]
    broker_of = {a["label"]: a["broker"] for a in data["accounts"]}
    left, right = st.columns(2)
    with left:
        rows = _group_rows(pos, lambda p: p["kind"], [])
        rows.sort(key=lambda r: -r["eval"])
        _group_pie(rows, "자산군별 비중", "an_kind")
        _group_table(rows, "자산군", "an_kind_tbl")
    with right:
        rows = _group_rows(pos, lambda p: broker_of.get(p["account"], p["account"]), [])
        rows.sort(key=lambda r: -r["eval"])
        _group_pie(rows, "증권사별 비중", "an_broker")
        _group_table(rows, "증권사", "an_broker_tbl")

    left, right = st.columns(2)
    with left:
        rows = _group_rows(pos, _bucket, _BUCKETS)
        _group_pie(rows, "투자처별 비중", "an_bucket")
        _group_table(rows, "투자처", "an_bucket_tbl")
    with right:
        mode = st.radio("원·달러 기준", ["결제 통화", "환노출"], horizontal=True, key="an_fx_mode",
                        help="결제 통화: 달러로 산 자산만 달러. 환노출: 원화로 산 환헤지 안 한 미국 ETF도 달러로 봅니다.")
        exposure = mode == "환노출"
        rows = _group_rows(pos, lambda p: _currency_of(p, exposure), ["원", "달러"])
        _group_pie(rows, f"원·달러 비율 ({mode} 기준)", "an_fx")
        _group_table(rows, "통화", "an_fx_tbl")
    with st.expander("투자처별로 어떤 종목이 들어갔는지 보기"):
        members: dict[str, dict[str, float]] = {}
        for p in pos:
            m = members.setdefault(_bucket(p), {})
            m[p["name"]] = m.get(p["name"], 0) + p["eval"]
        st.dataframe(
            [{"투자처": b, "종목": n, "평가(원)": f"{v:,.0f}원"}
             for b in _BUCKETS for n, v in sorted(members.get(b, {}).items(), key=lambda kv: -kv[1])],
            width="stretch", hide_index=True, key="an_bucket_members",
        )
    st.caption("손익률은 매입금액 대비, 비율은 평가금액 기준입니다. 채권과 미래에셋 원화 장부 항목은 매입=평가라 손익이 0입니다. "
               "직접 주식은 국내·해외 개별 기업이고, 서울도시철도채권(지방채)은 국채에 넣었습니다. "
               "원화로 합산돼 들어오는 예수금은 달러가 섞여 있어도 원으로 셉니다.")


def _render_change(date: str) -> None:
    """직전 리포트 대비 총자산이 왜 변했는지: 원인별 · 계좌별 · 항목별."""
    d = daily_diff.compare_dates(date)
    if not d:
        return
    word = "줄어든" if d["delta"] < 0 else "늘어난"
    title = f"🔎 총자산이 {word} 이유 · {d['prev_date']} → {d['date']} ({d['delta']:+,.0f}원)"
    with st.expander(title, expanded=d["delta"] < 0):
        causes = sorted(((k, v) for k, v in d["causes"].items() if abs(v) >= 0.5), key=lambda kv: kv[1])
        if not causes and not d["items"]:
            st.write("변동이 없습니다.")
            return
        for a in d["accounts"]:
            if a["note"]:
                st.warning(f"{a['account']}: {a['note']} ({a['delta']:+,.0f}원)")
        st.markdown("**원인별**")
        st.dataframe(
            styled_pl([{"원인": daily_diff.CAUSES[k], "금액": f"{v:+,.0f}원"} for k, v in causes]
                      + [{"원인": "합계", "금액": f"{d['delta']:+,.0f}원"}], ["금액"]),
            width="stretch", height="content", hide_index=True, key="chg_cause",
        )
        if d["fx_before"] and d["fx_after"]:
            st.caption(f"원/달러 {d['fx_before']:,.2f} → {d['fx_after']:,.2f}원")
        st.markdown("**계좌별**")
        st.dataframe(
            styled_pl([{"계좌": a["account"], "직전": f"{a['before']:,.0f}원", "이번": f"{a['after']:,.0f}원",
                        "증감": f"{a['delta']:+,.0f}원",
                        "주요 원인": ", ".join(
                            f"{daily_diff.CAUSES[k]} {v:+,.0f}원"
                            for k, v in sorted(a["causes"].items(), key=lambda kv: -abs(kv[1])) if abs(v) >= 0.5
                        ) or "변동 없음"} for a in d["accounts"]], ["증감"]),
            width="stretch", height="content", hide_index=True, key="chg_acct",
        )
        if d["items"]:
            st.markdown("**항목별 (많이 줄어든 순)**")
            st.dataframe(
                styled_pl([{"계좌": i["account"], "구분": i["kind"], "종목": i["name"], "증감": f"{i['delta']:+,.0f}원",
                            "무엇이 바뀌었나": i["detail"], "직전 평가": f"{i['before']:,.0f}원",
                            "이번 평가": f"{i['after']:,.0f}원"} for i in d["items"]], ["증감"]),
                width="stretch", hide_index=True, key="chg_items",
            )
        st.caption("수량 증감은 직전 평가단가 기준입니다. 매수·매도는 수량 증감과 현금 증감이 서로 상쇄되므로, "
                   "두 금액의 합이 남으면 입출금·배당·이자·수수료·체결가 차이·결제 시차일 수 있습니다. "
                   "원화로 합산해 들어오는 예수금(달러 포함)의 환율 영향은 현금 증감에 섞입니다.")


def _render_analysis(date: str, data: dict) -> None:
    s = data["stats"]
    st.subheader("📊 계좌 통계")
    c1, c2, c3, c4 = st.columns(4)
    delta = f"{s['change']:+,.0f}원 ({s['change_pct']:+.2f}%) vs {s['prev_date']}" if "change" in s else None
    c1.metric("총자산", _won(s["total"]), delta)
    c2.metric("평가손익 (미래에셋 제외 매입 대비)", _won(s["pl"]), f"{s['pl_rate']:+.2f}%")
    all_cd, all_cash = _cash_breakdown(data["positions"])
    c3.metric(_cash_metric_label("현금 비중", all_cd, all_cash), f"{s['cash_ratio']:.1f}%", f"합 {all_cd + all_cash:,.0f}원")
    c4.metric("달러 자산 비중", f"{s['usd_ratio']:.1f}%")
    _render_change(date)
    c1, c2, c3 = st.columns(3)
    c1.metric("보유 종목 수", f"{s['holding_count']}")
    c2.metric("집중도 (HHI)", f"{s['hhi']:.3f}", help="종목 비중 제곱합. 0.1 미만 분산, 0.25 이상 집중")
    top = s["top_holdings"][0] if s["top_holdings"] else None
    c3.metric("최대 종목 비중", f"{top['weight']:.1f}%" if top else "-", top["name"] if top else None)

    st.markdown("**주식 원금 · 평가손익 (현금·채권·금·펀드 제외)**")
    allpos, rows = data["positions"], []
    for a in data["accounts"]:
        mine = [p for p in allpos if p["account"] == a["label"]]
        if any(p["kind"] == "주식" for p in mine):
            rows.append((a["label"], _stock_pl(mine)))
    tot = _stock_pl(allpos)
    t1, t2, t3 = st.columns(3)
    t1.metric("전체 주식 원금", _won(tot["purchase"]))
    t2.metric("전체 주식 평가금액", _won(tot["eval"]))
    t3.metric("전체 주식 평가손익", _won(tot["pl"]), f"{tot['rate']:+.2f}%")
    rows.append(("전체", tot))
    st.dataframe(
        styled_pl([{"계좌": n, "주식 원금": f"{r['purchase']:,.0f}원", "주식 평가금액": f"{r['eval']:,.0f}원",
                    "주식 평가손익": f"{r['pl']:,.0f}원", "손익률": f"{r['rate']:+.2f}%"} for n, r in rows],
                  ["주식 평가손익", "손익률"]),
        width="stretch", hide_index=True, key="an_stock_pl",
    )
    st.caption("주식은 구분이 '주식'인 항목(개별주·ETF)입니다. 미국 주식은 달러 매입가 대비 손익이며 당일 환율로 환산합니다. "
               "미래에셋 수동 장부는 원화 항목의 매입=평가라 손익이 0입니다.")

    _render_breakdown(data)

    st.markdown("**상위 보유 종목**")
    holds = _holdings(data["positions"])
    total = s["total"] or 1
    top_rows = sorted(holds.items(), key=lambda kv: -kv[1]["eval"])[:10]
    if top_rows:
        st.dataframe(
            styled_pl(
                [{"종목": h["name"], "매입가(원)": f'{h["purchase"]:,.0f}원', "평가(원)": f'{h["eval"]:,.0f}원',
                  "손익(원)": f'{h["pl"]:,.0f}원',
                  "손익률": f'{h["pl"] / h["purchase"] * 100:+.2f}%' if h["purchase"] else "-",
                  "비중(%)": round(h["eval"] / total * 100, 2)} for n, h in top_rows],
                ["손익(원)", "손익률"]),
            width="stretch", hide_index=True, key="an_top",
        )
        st.caption("여러 계좌에 나뉜 같은 종목은 합산합니다. 매입가는 총 매입금액, 미래에셋 원화 장부 항목은 매입=평가라 손익이 0입니다.")
    names, vals = _pie_slices(holds)
    if names:
        fig = px.pie(names=names, values=vals, hole=0.45, title="종목별 비중 (전체 계좌 합산)")
        fig.update_layout(height=340, margin=dict(t=40, b=0, l=0, r=0))
        st.plotly_chart(fig, width="stretch", key="an_hold_pie")
    hist = daily_db.total_history()
    dates = sorted({h["date"] for h in hist})
    if len(dates) >= 2:
        tot = {d: sum(h["total"] for h in hist if h["date"] == d) for d in dates}
        fig = go.Figure(go.Scatter(x=dates, y=[tot[d] for d in dates], mode="lines+markers"))
        fig.update_layout(title="총자산 추이 (저장된 날짜별)", height=300, yaxis_tickformat=",.0f", yaxis_ticksuffix="원", margin=dict(t=40, b=0, l=0, r=0))
        st.plotly_chart(fig, width="stretch", key="an_hist")
    else:
        st.caption("총자산 추이는 2일치 이상 쌓이면 그려집니다.")
    if s.get("errors"):
        st.warning("조회 실패 계좌: " + ", ".join(f"{k} ({v[:60]})" for k, v in s["errors"].items()))

    st.subheader("🧠 AI 분석 · 뉴스 · 조언")
    run = data["run"]
    st.caption(f"생성 {run['created_at']} · 엔진 {run['engine']}")
    st.markdown(run["analysis"])
    st.caption("AI가 작성한 참고용 분석이며 투자 권유가 아닙니다. 뉴스·수치는 원문 확인이 필요합니다.")


def render_daily_report() -> None:
    # 서버가 오래 떠 있으면 `daily_db`가 예전 버전으로 import 캐시된 채 남아 새 함수가 없다고 나온다 — 다시 읽는다.
    importlib.reload(daily_db)
    dates = daily_db.list_dates()
    if not dates:
        st.info("저장된 일일 리포트가 없습니다. `uv run hantoo-daily`를 한 번 실행하거나 새벽 2시 cron을 기다려 주세요.")
        return
    date = st.selectbox("📅 리포트 날짜", dates, index=0, key="daily_date")
    data = daily_db.load_run(date)
    if not data:
        st.error("선택한 날짜의 리포트를 읽지 못했습니다.")
        return
    inject_tab_css()

    st.header("🧭 매크로 위치")
    _render_phase(data["run"])
    st.header("📈 지표")
    _render_indicators(data["indicators"], date)

    fx = data["stats"].get("fx_usdkrw") or next(
        (i["value"] for i in data["indicators"] if i["id"] == "usdkrw" and i["value"]), 0.0)
    st.header("💼 내 계좌")
    accounts = data["accounts"]
    pos_by = {}
    for p in data["positions"]:
        pos_by.setdefault(p["account"], []).append(p)
    recent_trades = daily_db.load_recent_trades(date, days=14) or data.get("trades", [])
    trades_by = {}
    for t in recent_trades:
        trades_by.setdefault(t["account"], []).append(t)
    divs_by = daily_db.load_dividends(as_of=date)
    cf_by = daily_db.load_cashflow_summary(as_of=date)
    _, prev_pos_rows = daily_db.previous_positions(date)
    prev_prices = _prev_price_map(prev_pos_rows)
    tabs = st.tabs([a["label"] for a in accounts])
    kiwoom_combined = pos_by.get("키움 연금저축(New)", []) + pos_by.get("키움 연금저축(Old)", [])
    for i, (tab, a) in enumerate(zip(tabs, accounts)):
        lbl = a["label"]
        pf_pos = (
            kiwoom_combined if lbl == "키움 연금저축(New)"
            else pos_by.get(lbl, []) if lbl in ("한투 DC", "한투 ISA")
            else None
        )
        with tab:
            _render_account(
                lbl, a, pos_by.get(lbl, []), i, fx,
                trades_by.get(lbl, []), pf_pos, prev_prices,
                divs_by.get(lbl, []), cf_by.get(lbl),
            )

    st.header("🔍 내 계좌 분석")
    _render_analysis(date, data)

    st.header("📉 보유 / 과거 보유 종목 차트")
    _render_charts(date, data["positions"], fx)


_RANGES = {"1개월": 31, "3개월": 92, "6개월": 183, "1년": 366, "3년": 1100, "5년": 1830, "전체": 99999}


def _render_charts(date: str, positions: list[dict], fx_today: float) -> None:
    secs = daily_db.list_securities()
    secs = [s for s in secs if s["n"]]
    if not secs:
        st.info("저장된 종목 시세가 없습니다. `uv run hantoo-daily`가 한 번 돌면 채워집니다.")
        return
    label = {f"{'🟢 보유' if s['held'] else '⚪ 과거'} · {s['name']} ({s['code']})": s for s in secs}
    c1, c2, c3 = st.columns([3, 1, 1])
    sel = c1.selectbox("종목 선택 (한 번에 1개)", list(label), key="chart_sec")
    rng = c2.selectbox("기간", list(_RANGES), index=3, key="chart_rng")
    sec = label[sel]
    usd = sec["currency"] == "USD"
    view = c3.radio("가격 단위", ["$ 달러", "원 환산"], horizontal=True, key="chart_cur") if usd else "원"
    series = daily_db.load_prices(sec["symbol"])
    if not series:
        st.warning("시세 데이터가 없습니다.")
        return
    cutoff = (__import__("datetime").date.fromisoformat(series[-1][0])
              - __import__("datetime").timedelta(days=_RANGES[rng])).isoformat()
    series = [(d, v) for d, v in series if d >= cutoff]
    fxmap = dict(daily_db.load_prices("KRW=X")) if usd else {}
    krw = usd and view.startswith("원")
    if krw:  # 그날 환율로 환산 (그날 환율이 없으면 가장 가까운 이전 값)
        fx_dates = sorted(fxmap)
        last = fx_dates[0] if fx_dates else None
        conv, j = [], 0
        for d, v in series:
            while j < len(fx_dates) and fx_dates[j] <= d:
                last = fx_dates[j]
                j += 1
            conv.append((d, v * fxmap[last] if last else v))
        series = conv
    xs, ys = [d for d, _ in series], [v for _, v in series]
    unit = "원" if (krw or not usd) else "$"
    fmt = (lambda v: f"{v:,.0f}원") if unit == "원" else (lambda v: f"${v:,.2f}")
    m1, m2, m3 = st.columns(3)
    m1.metric("최근 종가", fmt(ys[-1]) + (f" (≈{ys[-1] * fx_today:,.0f}원)" if unit == "$" and fx_today else ""),
              f"{(ys[-1] / ys[-2] - 1) * 100:+.2f}% 전일 대비" if len(ys) > 1 else None)
    m2.metric(f"{rng} 변화", f"{(ys[-1] / ys[0] - 1) * 100:+.1f}%")
    m3.metric(f"{rng} 고가 / 저가", f"{fmt(max(ys))} / {fmt(min(ys))}")
    fig = go.Figure(go.Scatter(x=xs, y=ys, mode="lines", name=sec["name"],
                               hovertemplate="%{x}<br>%{y:,.2f}<extra></extra>"))
    # 20·60일 이동평균
    for w, dash in ((20, "dot"), (60, "dash")):
        if len(ys) > w:
            ma = [sum(ys[max(0, i - w + 1):i + 1]) / min(w, i + 1) for i in range(len(ys))]
            fig.add_trace(go.Scatter(x=xs, y=ma, mode="lines", name=f"{w}일 평균", line=dict(width=1, dash=dash)))
    mine = [p for p in positions if p["code"] == sec["code"] and p["quantity"] > 0 and p["avg_price"]]
    if mine:
        qty = sum(p["quantity"] for p in mine)
        avg = sum(p["avg_price"] * p["quantity"] for p in mine) / qty
        if krw:
            avg *= fx_today
        fig.add_hline(y=avg, line_dash="dash", line_color="orange",
                      annotation_text=f"내 평균단가 {fmt(avg)}", annotation_position="top left")
    fig.update_layout(height=420, margin=dict(t=30, b=10, l=10, r=10), yaxis_title=unit,
                      yaxis_tickformat=",.2f" if unit == "$" else ",.0f")
    st.plotly_chart(fig, width="stretch", key="chart_main")
    held_txt = "현재 보유 중" if sec["held"] else "과거 보유(현재 0주)"
    st.caption(f"{held_txt} · 시세 {len(series)}일치 · 출처 Yahoo Finance(DB에 일일 증분 저장) · "
               f"{'달러 종목: 그날 원/달러로 환산' if krw else ''}")
