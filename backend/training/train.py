"""Train on operator-supplied, independently labelled CSV. Never generates labels."""
import argparse,csv,json,hashlib
from pathlib import Path
FEATURES=['density','density_change','speed','direction_conflict','blocked_fraction']
def main():
 p=argparse.ArgumentParser();p.add_argument('csv');p.add_argument('--out',default='models/forecast');p.add_argument('--horizon',type=int,choices=[30,60,120],default=30);a=p.parse_args()
 import numpy as np, joblib
 from sklearn.ensemble import RandomForestRegressor
 from sklearn.metrics import mean_absolute_error
 raw=Path(a.csv).read_bytes(); rows=list(csv.DictReader(raw.decode('utf-8-sig').splitlines()))
 # A venue is held out in its entirety; timestamps must be numeric seconds.
 venues=sorted({r['venue'] for r in rows})
 if len(venues)<2: raise SystemExit('At least two independent venues required for venue holdout')
 test_venue=venues[-1]; train=[];test=[]
 for r in rows:
  if int(r['horizon'])!=a.horizon:continue
  x=[float(r[f]) for f in FEATURES];y=float(r['target_density']);t=float(r['timestamp'])
  if not np.isfinite(x+[y,t]).all() or y<0:raise ValueError('Invalid numeric data')
  (test if r['venue']==test_venue else train).append((x,y))
 if len(train)<20 or len(test)<5:raise SystemExit('Need >=20 training and >=5 held-out observations for selected horizon')
 X,y=zip(*train);Xt,yt=zip(*test)
 m=RandomForestRegressor(n_estimators=150,random_state=42,n_jobs=1,min_samples_leaf=3).fit(X,y)
 out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
 joblib.dump(m,out/'model.joblib')
 meta={'features':FEATURES,'horizon':a.horizon,'held_out_venue':test_venue,'mae':mean_absolute_error(yt,m.predict(Xt)),'train_n':len(train),'test_n':len(test),'seed':42,'sha256':hashlib.sha256(raw).hexdigest(),'target':'future density, not injury probability'}
 (out/'metadata.json').write_text(json.dumps(meta,indent=2));print(json.dumps(meta,indent=2))
if __name__=='__main__':main()
