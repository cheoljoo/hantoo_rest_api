"""두 일일 리포트 사이의 총자산 변동을 원인별로 나눈다 (저장된 DB만 사용, API 호출 없음).

원인:
- price: 남아 있는 수량의 시세 변동 (외화 종목은 외화 가격 변동분)
- fx: 남아 있는 수량의 원/달러 변동 (보유 항목의 통화가 USD인 경우)
- trade: 수량 증감 (매수·매도·신규·전량 제거), 직전 평가단가 기준
- cash: 수량이 없는 현금 항목의 증감
- other: 수량이 없는 비현금 항목(수동 펀드 등)의 금액 변동
- account: 한쪽 날짜에 조회 실패했거나 새로 생기거나 없어진 계좌
- residual: 계좌 합계와 보유 항목 합의 차이

원인별 금액의 합은 총자산 변동(성공 조회 계좌 합계 기준)과 같다.

`uv run python -m hantoo_rest_api.daily_diff [YYYY-MM-DD]`로 터미널에서도 볼 수 있다.
"""

from __future__ import annotations

import sys

from . import daily_db

CAUSES = {
    "price": "시세 변동",
    "fx": "환율 변동",
    "trade": "수량 증감 (매수·매도)",
    "cash": "현금 증감",
    "other": "기타 금액 변동",
    "account": "계좌 조회 실패·추가·삭제",
    "residual": "항목에 안 잡힌 차이",
}
_EPS = 0.5  # 원


def _items(positions: list[dict]) -> dict[tuple, dict]:
    """(계좌, 구분, 코드 또는 이름, 통화)별 수량·평가 합계."""
    out: dict[tuple, dict] = {}
    for p in positions:
        name = p["name"].replace(" (수량 추정)", "")
        key = (p["account"], p["kind"], p["code"] or name.replace(" ", ""), p["currency"])
        it = out.setdefault(key, {"name": name, "quantity": 0.0, "eval": 0.0, "price": p["price"]})
        it["quantity"] += p["quantity"] or 0
        it["eval"] += p["eval"] or 0
    return out


def _split(old: dict | None, new: dict | None, kind: str, usd: bool, fx0: float, fx1: float) -> dict[str, float]:
    e0, e1 = old["eval"] if old else 0.0, new["eval"] if new else 0.0
    q0, q1 = old["quantity"] if old else 0.0, new["quantity"] if new else 0.0
    whole = "cash" if kind == "현금" else "other"
    if old is None or new is None:
        return {"trade" if q0 or q1 else whole: e1 - e0}
    if not (q0 and q1):
        return {whole: e1 - e0}
    trade = (q1 - q0) * e0 / q0
    rest = e1 - e0 - trade
    # 가격이 없는 달러 표시 항목(수동 원화 장부)은 환율로 재평가한 값이 아니라 환율분이 없다
    revalued = usd and old["price"] and new["price"]
    fx = e1 * (1 - fx0 / fx1) if revalued and fx0 and fx1 else 0.0
    return {"trade": trade, "fx": fx, "price": rest - fx}


def _describe(old: dict | None, new: dict | None, parts: dict[str, float], usd: bool) -> str:
    if old is None:
        return f"신규 (수량 {new['quantity']:,.4g})" if new["quantity"] else "신규"
    if new is None:
        return f"없어짐 (직전 수량 {old['quantity']:,.4g})" if old["quantity"] else "없어짐"
    notes = []
    if old["quantity"] != new["quantity"]:
        notes.append(f"수량 {old['quantity']:,.10g} → {new['quantity']:,.10g}")
    if old["price"] and new["price"] and old["price"] != new["price"]:
        f = (lambda v: f"${v:,.2f}") if usd else (lambda v: f"{v:,.0f}원")
        notes.append(f"가격 {f(old['price'])} → {f(new['price'])} ({(new['price'] / old['price'] - 1) * 100:+.2f}%)")
    if abs(parts.get("fx", 0)) >= _EPS:
        notes.append(f"환율분 {parts['fx']:+,.0f}원")
    if not notes:
        notes.append("현금 잔액 변동" if "cash" in parts else "평가금액 변동")
    return ", ".join(notes)


def compare(old: dict, new: dict) -> dict:
    """`daily_db.load_run` 결과 두 개(직전, 선택 날짜)를 비교한다."""
    fx0, fx1 = old["stats"].get("fx_usdkrw") or 0.0, new["stats"].get("fx_usdkrw") or 0.0
    a0 = {a["label"]: a for a in old["accounts"]}
    a1 = {a["label"]: a for a in new["accounts"]}
    i0, i1 = _items(old["positions"]), _items(new["positions"])
    causes = dict.fromkeys(CAUSES, 0.0)
    accounts, items = [], []
    for label in dict.fromkeys([*a1, *a0]):
        o, n = a0.get(label), a1.get(label)
        ok0, ok1 = bool(o and not o["error"]), bool(n and not n["error"])
        t0, t1 = o["total"] if ok0 else 0.0, n["total"] if ok1 else 0.0
        mine = dict.fromkeys(CAUSES, 0.0)
        note = ""
        if not (ok0 and ok1):
            mine["account"] = t1 - t0
            if n and n["error"]:
                note = f"이번 조회 실패로 합계에서 빠짐: {n['error'][:80]}"
            elif o and o["error"]:
                note = "직전에는 조회 실패, 이번에 다시 포함"
            elif not n:
                note = "이번 리포트에 없는 계좌"
            elif not o:
                note = "새로 추가된 계좌"
        else:
            for key in dict.fromkeys([*(k for k in i1 if k[0] == label), *(k for k in i0 if k[0] == label)]):
                p0, p1 = i0.get(key), i1.get(key)
                _, kind, _, currency = key
                usd = currency == "USD"
                parts = _split(p0, p1, kind, usd, fx0, fx1)
                for c, v in parts.items():
                    mine[c] += v
                delta = sum(parts.values())
                if abs(delta) >= _EPS or (p0 and p1 and p0["quantity"] != p1["quantity"]):
                    items.append({"account": label, "kind": kind, "name": (p1 or p0)["name"],
                                  "before": p0["eval"] if p0 else 0.0, "after": p1["eval"] if p1 else 0.0,
                                  "delta": delta, "detail": _describe(p0, p1, parts, usd)})
            mine["residual"] = (t1 - t0) - sum(mine.values())
        for c, v in mine.items():
            causes[c] += v
        accounts.append({"account": label, "before": t0, "after": t1, "delta": t1 - t0, "causes": mine, "note": note})
    accounts.sort(key=lambda a: a["delta"])
    items.sort(key=lambda i: i["delta"])
    return {"prev_date": old["run"]["date"], "date": new["run"]["date"], "fx_before": fx0, "fx_after": fx1,
            "before": sum(a["before"] for a in accounts), "after": sum(a["after"] for a in accounts),
            "delta": sum(a["delta"] for a in accounts), "causes": causes, "accounts": accounts, "items": items}


def compare_dates(date: str, path=daily_db.DB_PATH) -> dict | None:
    """`date` 리포트를 직전 리포트와 비교. 둘 중 하나가 없으면 None."""
    prev = daily_db.previous_run(date, path)
    if not prev:
        return None
    old, new = daily_db.load_run(prev["date"], path), daily_db.load_run(date, path)
    return compare(old, new) if old and new else None


def main() -> None:
    dates = daily_db.list_dates()
    date = sys.argv[1] if len(sys.argv) > 1 else (dates[0] if dates else "")
    d = compare_dates(date) if date else None
    if not d:
        sys.exit("비교할 리포트가 2일치 이상 필요합니다.")
    print(f"{d['prev_date']} → {d['date']}: {d['before']:,.0f}원 → {d['after']:,.0f}원 ({d['delta']:+,.0f}원)")
    print(f"원/달러 {d['fx_before']:,.2f} → {d['fx_after']:,.2f}")
    print("\n[원인별]")
    for c, v in d["causes"].items():
        if abs(v) >= _EPS:
            print(f"  {CAUSES[c]}: {v:+,.0f}원")
    print("\n[계좌별]")
    for a in d["accounts"]:
        print(f"  {a['account']}: {a['delta']:+,.0f}원 {a['note']}")
    print("\n[항목별]")
    for i in d["items"]:
        print(f"  {i['delta']:+,.0f}원  {i['account']} · {i['name']} — {i['detail']}")


if __name__ == "__main__":
    main()
