#!/usr/bin/env python3
"""
Deterministic Solana 1h paper-trading bot.

Strategy (deliberately unlike a momentum bot): buy oversold deviations
from the 20-bar mean (z-score + RSI), trim as price reverts to/above the
mean, refuse to catch a knife in a strong downtrend (price far below the
50-bar mean with a steep 24h drop), and scale size down when hourly
volatility is high. Long only, total weight <= 1, no network, no random,
no lookahead: decide() uses only the bars it is given.

Interface (maximally compatible, spec not published):
  decide(bars, state=None) -> float target weight in [0, 1]
      bars: [bar, ...] or {"bars": [...]}; a bar is a dict with
      close/c (also o/h/l/v/t), a [t,o,h,l,c,v] list, or a bare number.
      {symbol: bars, ...} -> {symbol: weight} with weights summing <= 1.
      state may carry the current weight ("target_weight"/"weight"/
      "position_weight"); small changes (<0.05) are held to save fees.
  CLI: reads /input/*.in JSON ({symbol:[bars]} / [bars] / {"bars":[...]}),
      writes /output/*.out JSON action logs; or reads JSON from stdin and
      prints the log. With no input it runs a built-in synthetic series
      and writes /output/entry.txt (falling back to ./output/entry.txt
      when /output is not writable).
"""
__all__ = ["decide", "run_payload"]
import json, math, os, sys, glob

def closes(bars):
    out=[]
    for b in bars or []:
        if isinstance(b,(int,float)): out.append(float(b))
        elif isinstance(b,dict):
            for k in ("close","c","Close","price","p"):
                if k in b: out.append(float(b[k])); break
        elif isinstance(b,(list,tuple)) and len(b)>=5: out.append(float(b[4]))
    return [x for x in out if x>0 and math.isfinite(x)]

def mean(xs): return sum(xs)/len(xs) if xs else 0.0
def std(xs):
    m=mean(xs); return math.sqrt(mean([(x-m)**2 for x in xs])) if xs else 0.0
def rsi(cs,n=14):
    if len(cs)<=n: return 50.0
    gains=losses=0.0
    for a,b in zip(cs[-n-1:-1],cs[-n:]):
        d=b-a; gains+=max(d,0); losses+=max(-d,0)
    if losses==0: return 100.0
    return 100-100/(1+(gains/n)/(losses/n))

def decide(bars,state=None):
    if isinstance(bars,dict) and "bars" not in bars:
        raw={s:decide(b,state) for s,b in bars.items()}
        total=sum(raw.values())
        return {s:(w/total if total>1 else w) for s,w in raw.items()}
    if isinstance(bars,dict): bars=bars.get("bars",[])
    cs=closes(bars)
    if len(cs)<20: return 0.0
    price,sma20=cs[-1],mean(cs[-20:])
    sma50=mean(cs[-50:]) if len(cs)>=50 else mean(cs)
    sd=std(cs[-20:]) or price*0.01
    z=(price-sma20)/sd; r=rsi(cs)
    ret24=price/cs[-25]-1 if len(cs)>=25 else 0.0
    # Strong *sustained* downtrend: do not catch a falling knife. A sharp
    # 1-2 bar dip (flat 20-bar mean) is the oversold entry, not a knife.
    sma20_ago=mean(cs[-44:-24]) if len(cs)>=44 else sma20
    if (price<sma50*0.90 and sma20<sma50 and ret24<-0.12
            and sma20<sma20_ago*0.95): return 0.0
    if z>1.0: w=0.0
    elif z>0.5: w=0.10
    elif z<-2.0 and r<30: w=1.0
    elif z<-1.5 and r<38: w=0.80
    elif z<-1.0 and r<45: w=0.55
    elif z<-0.5: w=0.35
    elif price>sma50: w=0.30  # mild uptrend participation
    else: w=0.10
    # Soft trend filter: below the 50-bar mean, only deep oversold earns size.
    if price<sma50 and z>-1.0: w=min(w,0.15)
    rets=[cs[i]/cs[i-1]-1 for i in range(max(1,len(cs)-20),len(cs))]
    vol=std(rets)
    if vol>0: w*=max(0.35,min(1.0,0.025/vol))
    w=max(0.0,min(1.0,w))
    # Hysteresis: ignore tiny rebalances; net PnL pays fees/slippage.
    if isinstance(state,dict):
        cur=next((state[k] for k in ("target_weight","weight","position_weight")
                  if isinstance(state.get(k),(int,float))),None)
        if cur is not None and abs(w-cur)<0.05: return round(float(cur),6)
    return round(w,6)

def parse(data):
    if isinstance(data,dict) and "bars" in data:
        return {str(data.get("symbol","SOL")):data["bars"]}
    if isinstance(data,list): return {"SOL":data}
    if isinstance(data,dict): return data
    return {"SOL":[]}

def run_payload(data):
    series=parse(data); actions=[]; prev={}
    # Walk bar-by-bar so the log is a genuine paper-trading action history.
    maxlen=max((len(v) if isinstance(v,list) else 0) for v in series.values()) if series else 0
    for i in range(maxlen):
        snapshot={s:(v[:i+1] if isinstance(v,list) else v) for s,v in series.items()}
        if len(series)>1:
            weights=decide(snapshot)
        else:
            sym0=next(iter(series))
            weights={sym0:decide(snapshot[sym0],{"target_weight":prev.get(sym0,0.0)})}
        for sym,w in weights.items():
            p=prev.get(sym,0.0)
            bar=series[sym][i] if isinstance(series[sym],list) and i<len(series[sym]) else None
            cs=closes([bar]) if bar is not None else []
            actions.append({"index":i,"symbol":sym,
                            "t":bar.get("t",bar.get("time",bar.get("timestamp"))) if isinstance(bar,dict) else None,
                            "close":cs[0] if cs else None,"target_weight":w,
                            "action":"buy" if w>p+1e-9 else "sell" if w<p-1e-9 else "hold",
                            "delta":round(w-p,6)})
            prev[sym]=w
    return {"strategy":"mean-reversion+trend-filter","long_only":True,
            "final_weights":prev,"actions":actions}

def out_dir():
    for d in ("/output","output"):
        try: os.makedirs(d,exist_ok=True); return d
        except OSError: pass
    return "."

def main():
    files=sorted(glob.glob("/input/*.in"))
    if files:
        od=out_dir()
        for f in files:
            with open(f) as fh: data=json.load(fh)
            stem=os.path.splitext(os.path.basename(f))[0]
            with open(os.path.join(od,stem+".out"),"w") as fh:
                json.dump(run_payload(data),fh,indent=2)
        return
    if not sys.stdin.isatty():
        import select
        # Non-blocking: an open-but-empty stdin must not hang the demo.
        if select.select([sys.stdin],[],[],0.2)[0]:
            raw=sys.stdin.read().strip()
            if raw:
                print(json.dumps(run_payload(json.loads(raw)),indent=2)); return
    # Synthetic demo: deterministic mean-reverting series, no network/random.
    bars=[]; price=150.0
    for i in range(120):
        price*=1+0.012*math.sin(i/7.0)-0.004*math.cos(i/3.0)
        bars.append({"t":i,"o":price,"h":price*1.005,"l":price*0.995,"c":price,"v":1000+i})
    result=run_payload({"SOL":bars})
    od=out_dir(); path=os.path.join(od,"entry.txt")
    with open(path,"w") as fh: json.dump(result,fh,indent=2)
    print(f"demo: final_weights={result['final_weights']} actions={len(result['actions'])} -> {path}")

if __name__=="__main__": main()
