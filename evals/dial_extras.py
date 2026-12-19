"""Checks on the dial result that were not planned beforehand. Output: results/dial_extras.txt"""
import sys,math,json,itertools
from statistics import mean
from evals import dial as D
from evals.run_eval import ROOT
bug=D.bugs(); size={'A':1122,'B':858}
def wrong(d,b): return {i for i,c in d.items() if bug[i]==b and c==(b=='A')}
def rt(d,b): return 100*len(wrong(d,b))/size[b]
T={(a,s):D.decisions(D.RAW/f'{r}__{a}__seed{s}.jsonl') for a,r in D.ARMS.items() for s in range(5)}
base=D.decisions(D.RAW/'1.0.0__base__seed0.jsonl')
dial={D.setting(p):D.decisions(p) for p in D.DIAL.glob('*.jsonl')}
def exact(b,c):
    n=b+c;k=min(b,c); return min(1,2*sum(math.comb(n,i) for i in range(k+1))/2**n) if n else 1
def cmp(x,y,name):
    out=[]
    for b in 'AB':
        X,Y=wrong(x,b),wrong(y,b); out.append(f"{b} {rt(x,b):.1f} vs {rt(y,b):.1f} (fixes {len(Y-X)}, breaks {len(X-Y)}, p={exact(len(X-Y),len(Y-X)):.1e})")
    print(name,' | '.join(out))
pts=sorted((rt(d,'A'),rt(d,'B')) for d in dial.values())
def atA(a):
    for (x0,y0),(x1,y1) in zip(pts,pts[1:]):
        if x0<=a<=x1 and x1>x0: return y0+(y1-y0)*(a-x0)/(x1-x0)
print('B at the same A: trained minus dial')
for a in D.ARMS: print(f'  {a:8}',['outside' if atA(rt(T[a,s],'A')) is None else round(rt(T[a,s],'B')-atA(rt(T[a,s],'A')),1) for s in range(5)])
agree=lambda x,y:100*sum(x[i]==y[i] for i in x)/len(x)
print('agreement between seeds of one arm, and with the base model')
for a in D.ARMS: print(f"  {a:8} seeds {mean(agree(T[a,s],T[a,t]) for s,t in itertools.combinations(range(5),2)):.1f}  base {mean(agree(T[a,s],base) for s in range(5)):.1f}  best dial {mean(max(agree(T[a,s],d) for d in dial.values()) for s in range(5)):.1f}")
C={p.name.split('__')[1]:D.decisions(p) for p in (ROOT/'results/controls').glob('*__seed0.jsonl')}
for n,d in C.items(): cmp(d,base,f'{n} vs base:')
for s in range(5): cmp(C['code_check'],T['fix_a',s],f'code_check vs fix_a {s}:')
cmp(dial[0.0],base,'dial 0 vs base')
print('$122:',{b:('CALL' if dial[b]['live_irrelevance_702-230-1'] else 'no') for b in sorted(dial)}, {n:('CALL' if d['live_irrelevance_702-230-1'] else 'no') for n,d in C.items()})
hard=set.intersection(*[wrong(T[k],'A') for k in T]); print('A prompts wrong in every one of 30 trained models:',len(hard))
hardB=set.intersection(*[wrong(T[k],'B') for k in T]); print('B ditto:',len(hardB))
r=[json.loads(l) for l in open('results/controls/1.0.0__ask_check__seed0.jsonl')]
print('ask tokens per checked call',round(sum(x['check_tokens'] for x in r)/max(1,sum(len(x['answers']) for x in r))), 'mean tokens per run',round(mean(x['input_tokens']+x['output_tokens'] for x in r)))
