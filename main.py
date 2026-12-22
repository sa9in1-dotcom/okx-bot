 import asyncio, aiohttp, os, json, time
from datetime import datetime

TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
GROWTH_MIN = 15
COOLDOWN = 7200
STATE = "alerted.json"
BASE = "https://www.okx.com"

async def get_tickers(s):
    async with s.get(f"{BASE}/api/v5/market/tickers?instType=SWAP") as r:
        data = await r.json()
    out = []
    for t in data.get("data", []):
        if not t.get("instId", "").endswith("USDT-SWAP"):
            continue
        try:
            last = float(t["last"]); o = float(t["open24h"])
            out.append({"id": t["instId"], "last": last, "chg": (last - o) / o * 100})
        except Exception:
            continue
    return out

async def get_candles(s, inst, bar):
    async with s.get(f"{BASE}/api/v5/market/candles",
                     params={"instId": inst, "bar": bar, "limit": 100}) as r:
        data = await r.json()
    closes, opens = [], []
    for c in reversed(data.get("data", [])):
        try:
            opens.append(float(c[1])); closes.append(float(c[4]))
        except Exception:
            continue
    return closes, opens

def rsi(closes, p):
    if len(closes) < p + 1:
        return None
    g, l = [], []
    for i in range(1, len(closes)):
        d = closes[i] - closes[i-1]
        g.append(max(d, 0)); l.append(max(-d, 0))
    ag = sum(g[:p]) / p; al = sum(l[:p]) / p
    for i in range(p, len(g)):
        ag = (ag * (p-1) + g[i]) / p
        al = (al * (p-1) + l[i]) / p
    if al == 0:
        return 100.0
    return round(100 - 100 / (1 + ag / al), 2)

def slope(closes, p=6, back=3):
    if len(closes) < p + back + 1:
        return None
    now = rsi(closes, p)
    before = rsi(closes[:-back], p)
    if now is None or before is None:
        return None
    return now - before

async def tg(s, text):
    async with s.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                      json={"chat_id": CHAT_ID, "text": text, "parse_mode": "HTML"}) as r:
        await r.read()

def load():
    try:
        with open(STATE) as f:
            return json.load(f)
    except Exception:
        return {}

async def main():
    state = load()
    now = time.time()
    timeout = aiohttp.ClientTimeout(total=20)
    async with aiohttp.ClientSession(timeout=timeout) as s:
        cands = [t for t in await get_tickers(s) if t["chg"] >= GROWTH_MIN]
        print(f"Кандидатов: {len(cands)}")
        for c in cands:
            if now - state.get(c["id"], 0) < COOLDOWN:
                continue
            c1, o1 = await get_candles(s, c["id"], "1H")
            c4, _ = await get_candles(s, c["id"], "4H")
            r1 = [rsi(c1, p) for p in (6, 12, 24)]
            r4 = [rsi(c4, p) for p in (6, 12, 24)]
            sl = slope(c1)
            rsi_ok = any(x and x >= th for arr in (r1, r4)
                         for x, th in zip(arr, (80, 75, 70)))
            green = bool(c1) and c1[-1] > o1[-1]
            if rsi_ok and sl and sl > 0 and green:
                p = c["last"]
                sym = c["id"].replace("-USDT-SWAP", "")
                msg = (
                    f"🔴 <b>ШОРТ СЕТАП — {sym}</b>\n\n"
                    f"💰 Цена: <b>${p:,.4f}</b>\n"
                    f"📈 Рост за 24ч: <b>+{c['chg']:.1f}%</b>\n\n"
                    f"<b>1H:</b> RSI6: {r1[0]} | RSI12: {r1[1]} | RSI24: {r1[2]}\n"
                    f"<b>4H:</b> RSI6: {r4[0]} | RSI12: {r4[1]} | RSI24: {r4[2]}\n"
                    f"📊 Импульс: ↑{sl:.1f}\n\n"
                    f"🎯 Цели: ${p*0.93:,.4f} → ${p*0.85:,.4f} → ${p*0.78:,.4f}\n"
                    f"🛑 Стоп: выше ${p*1.05:,.4f}\n\n"
                    f"⏰ {datetime.utcnow().strftime('%H:%M')} UTC"
                )
                await tg(s, msg)
                state[c["id"]] = now
                print("Алерт:", c["id"])
            await asyncio.sleep(0.1)
    with open(STATE, "w") as f:
        json.dump(state, f)

asyncio.run(main())
