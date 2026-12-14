"""C1 supplement: count rows excluded by each eligibility criterion (Week 5 revision).
Usage: python3 -I data_prep/count_exclusions.py <Charging_Data.csv> > results/raw/C1_exclusion_counts.txt
Same parsing and rule as sample_stratified.py: is_abnormal == 0 AND energy_wh > 0 AND actual_payment_fen >= 0."""
import hashlib, json, subprocess, sys
from datetime import date
from pathlib import Path
import pandas as pd, numpy as np
src=Path(sys.argv[1])
sha=hashlib.sha256(src.read_bytes()).hexdigest()
want=json.loads((Path(__file__).resolve().parent/"manifest.json").read_text())["source_sha256"]
if sha!=want: sys.exit(f"source SHA-256 {sha} differs from data_prep/manifest.json {want}")
try: commit=subprocess.run(["git","rev-parse","--short","HEAD"],capture_output=True,text=True,cwd=Path(__file__).resolve().parent).stdout.strip()
except Exception: commit="unknown"
print("# source_sha256",sha,"(equals data_prep/manifest.json)"); print("# git_commit",commit,"(script committed after this run if HEAD lacks it)"); print("# run_date",date.today().isoformat())
from decimal import Decimal, ROUND_HALF_UP
raw = pd.read_csv(src, encoding="gb18030", dtype=str, keep_default_na=False)
df = raw.apply(lambda s: s.str.strip(" \t\r\n"))
def to_int(s,m): return s.map(lambda v:int((Decimal(v)*m).to_integral_value(ROUND_HALF_UP)))
df["e"]=to_int(df["Transaction power/kwh"],1000)
df["g"]=to_int(df["Transaction Amount/Yuan"],100)
df["p"]=to_int(df["Actual Payment/Yuan"],100)
df["abn"]=df["is_abnormal"].astype(int)
st=pd.to_datetime(df["Start Time"]); en=pd.to_datetime(df["End Time"]); pt=pd.to_datetime(df["Payment time"],errors="coerce")
N=len(df); print("rows",N)
a=df.abn==1; z=df.e<=0; n=df.p<0
print("abnormal",a.sum()); print("energy<=0",z.sum(),"energy==0",(df.e==0).sum()); print("paid<0",n.sum())
# sequential
r1=a; r2=~a&z; r3=~a&~z&n
print("seq: abnormal",r1.sum(),"then energy<=0",r2.sum(),"then paid<0",r3.sum(),"eligible",(~a&~z&~n).sum())
print("abn&energy0",(a&z).sum())
el=~a&~z&~n
print("all rows: paid<gross",(df.p<df.g).sum(),"paid before end",(pt<en).sum())
print("eligible: paid<gross",(el&(df.p<df.g)).sum(),"paid before end",(el&(pt<en)).sum())
