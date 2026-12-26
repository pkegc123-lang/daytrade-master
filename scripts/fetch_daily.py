#!/usr/bin/env python3
"""自動抓取前一交易日台股 5 分鐘盤中走勢，依實際振幅挑選 5 檔寫入 data/daily_stages.json。"""
import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import yfinance as yf

# 流動性高且單張價格多數低於本金 100 萬元的台股候選池
CANDIDATES = {
    "2609": "陽明",
    "2603": "長榮",
    "2615": "萬海",
    "0050": "元大台灣50",
    "0056": "元大高股息",
    "00878": "國泰永續高股息",
    "2317": "鴻海",
    "2382": "廣達",
    "3231": "緯創",
    "2356": "英業達",
    "2881": "富邦金",
    "2882": "國泰金",
    "2891": "中信金",
    "2886": "兆豐金",
    "2303": "聯電",
    "2409": "友達",
    "3481": "群創",
    "2618": "長榮航",
    "2610": "華航",
    "1605": "華新",
}

STAGE_CONFIGS = [
    {"desc": "第 1 關｜新手熱身（真實股價）", "stars": "★☆☆☆☆", "targetB": 0.05, "targetA": 0.15, "targetS": 0.3, "bonusA": 5000, "bonusS": 15000},
    {"desc": "第 2 關｜權值波動（真實股價）", "stars": "★★☆☆☆", "targetB": 0.15, "targetA": 0.35, "targetS": 0.6, "bonusA": 10000, "bonusS": 25000},
    {"desc": "第 3 關｜題材急拉（真實股價）", "stars": "★★★☆☆", "targetB": 0.25, "targetA": 0.55, "targetS": 1.0, "bonusA": 20000, "bonusS": 45000},
    {"desc": "第 4 關｜熱門震盪（真實股價）", "stars": "★★★★☆", "targetB": 0.35, "targetA": 0.8, "targetS": 1.5, "bonusA": 35000, "bonusS": 75000},
    {"desc": "第 5 關｜魔王洗盤（真實股價）", "stars": "★★★★★", "targetB": 0.45, "targetA": 1.1, "targetS": 2.0, "bonusA": 60000, "bonusS": 120000},
]

OUT_PATH = os.path.join("data", "daily_stages.json")


def round_tw_tick(price: float) -> float:
    if price >= 1000:
        return round(price / 5) * 5
    if price >= 500:
        return round(price)
    if price >= 100:
        return round(price * 2) / 2
    if price >= 50:
        return round(price, 1)
    return round(round(price * 20) / 20, 2)


def main():
    tz = ZoneInfo("Asia/Taipei")
    collected = []
    latest_date = None

    for sym, name in CANDIDATES.items():
        ticker = f"{sym}.TW"
        try:
            tk = yf.Ticker(ticker)
            df = tk.history(period="5d", interval="5m", auto_adjust=False)
            if df is None or df.empty:
                continue
            df.index = df.index.tz_convert(tz)
            dates = sorted(set(df.index.date))
            if not dates:
                continue
            target_day = dates[-1]
            day_df = df[df.index.date == target_day]
            if len(day_df) < 20:
                continue

            # 排除單張超過 100 萬元的高價股
            last_price = float(day_df["Close"].iloc[-1])
            if last_price * 1000 > 950000:
                continue

            prev_days = [d for d in dates if d < target_day]
            if prev_days:
                last_close = float(df[df.index.date == prev_days[-1]]["Close"].iloc[-1])
            else:
                last_close = float(day_df["Open"].iloc[0])

            prices = [round_tw_tick(float(p)) for p in day_df["Close"].tolist()]
            times = [ts.strftime("%H:%M") for ts in day_df.index]
            hi, lo = max(prices), min(prices)
            amp = ((hi - lo) / max(0.01, last_close)) * 100
            vol_lots = int(round(day_df["Volume"].sum() / 1000))

            day_str = target_day.isoformat()
            if latest_date is None or day_str > latest_date:
                latest_date = day_str

            collected.append({
                "tradeDate": day_str,
                "symbol": sym,
                "name": name,
                "lastClose": round_tw_tick(last_close),
                "open": round_tw_tick(float(day_df["Open"].iloc[0])),
                "high": hi,
                "low": lo,
                "volumeLots": vol_lots,
                "amp": amp,
                "times": times,
                "prices": prices,
            })
        except Exception as exc:
            print(f"Skip {sym}: {exc}")

    # 只保留最新交易日且筆數足夠的個股
    same_day = [c for c in collected if c["tradeDate"] == latest_date]
    if len(same_day) < 5:
        print(f"Not enough stocks for {latest_date} (found {len(same_day)}). Keeping existing JSON.")
        return

    # 依振幅排序，從中挑出均勻分佈的 5 檔（由低波動到高波動）
    same_day.sort(key=lambda x: x["amp"])
    n = len(same_day)
    idxs = sorted(set([0, n // 4, n // 2, (3 * n) // 4, n - 1]))
    while len(idxs) < 5:
        for i in range(n):
            if i not in idxs:
                idxs.append(i)
                if len(idxs) == 5:
                    break
        idxs.sort()
    picked = [same_day[i] for i in idxs[:5]]

    # 統一以第一檔時間軸作為標準（補齊長度）
    ref_times = max((p["times"] for p in picked), key=len)
    stages = []
    for idx, (item, cfg) in enumerate(zip(picked, STAGE_CONFIGS)):
        t_map = dict(zip(item["times"], item["prices"]))
        aligned = []
        last_val = item["open"]
        for tm in ref_times:
            if tm in t_map:
                last_val = t_map[tm]
            aligned.append(last_val)
        stages.append({
            "stage": idx + 1,
            "symbol": item["symbol"],
            "name": item["name"],
            "desc": cfg["desc"],
            "volStars": f"{cfg['stars']}（振幅 {item['amp']:.2f}%）",
            "lastClose": item["lastClose"],
            "open": item["open"],
            "high": max(aligned),
            "low": min(aligned),
            "volumeLots": item["volumeLots"],
            "targetB": cfg["targetB"],
            "targetA": cfg["targetA"],
            "targetS": cfg["targetS"],
            "bonusA": cfg["bonusA"],
            "bonusS": cfg["bonusS"],
            "prices": aligned,
        })

    # 若與現有 JSON 交易日相同則跳過覆寫（一天只更新一次）
    if os.path.exists(OUT_PATH):
        try:
            old = json.load(open(OUT_PATH, encoding="utf-8"))
            if old.get("tradeDate") == latest_date:
                print(f"Already up to date for {latest_date}. Skip write.")
                return
        except Exception:
            pass

    os.makedirs("data", exist_ok=True)
    out = {
        "tradeDate": latest_date,
        "updatedAt": datetime.now(tz).isoformat(timespec="seconds"),
        "timestamps": ref_times,
        "stages": stages,
    }
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"Updated {OUT_PATH} for {latest_date} with {[s['symbol'] for s in stages]}")


if __name__ == "__main__":
    main()
