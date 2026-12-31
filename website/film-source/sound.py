"""The film's music and noises, made from nothing. 120 beats a minute, a bar is two seconds."""
import numpy as np; from scipy.signal import butter,sosfilt,fftconvolve; from scipy.io import wavfile
R=44100; LEN=74; N=LEN*R; rnd=np.random.default_rng(4); t=np.arange(N)/R; mix=np.zeros((N,2)); wet=np.zeros((N,2)); drums=np.zeros((N,2))
f=lambda n:440*2**((n-69)/12)
def lp(x,c,b="low",o=2): return sosfilt(butter(o,np.array(c)/(R/2),b,output="sos"),x,axis=0)
def add(at,x,g=1,pan=0,rev=0,bus=None):
    i=int(at*R); 
    if i<0: x=x[-i:]; i=0
    x=x[:max(0,N-i)]; s=np.stack([x*np.cos((pan+1)*np.pi/4),x*np.sin((pan+1)*np.pi/4)],1)*g*1.41; (mix if bus is None else bus)[i:i+len(x)]+=s
    if rev: wet[i:i+len(x)]+=s*rev
T=lambda d:np.arange(int(d*R))/R
def saw(fr,d,det=.004,v=5): x=T(d); return sum(2*((x*fr*(1+det*(k-(v-1)/2)/v*2)+rnd.random())%1)-1 for k in range(v))/v
def env(n,a,r_): e=np.ones(n); a=int(a*R); r_=int(r_*R); e[:a]=np.linspace(0,1,a); e[-r_:]*=np.linspace(1,0,r_)**1.5; return e
def kick(): x=T(.32); return np.sin(2*np.pi*(48*x+ (150-48)*(1-np.exp(-x*32))/32))*np.exp(-x*11)+.25*rnd.normal(size=len(x))*np.exp(-x*260)
def snare(): x=T(.25); return lp(rnd.normal(size=len(x)),[900,9000],"band")*np.exp(-x*20)*1.1+.5*np.sin(2*np.pi*190*x)*np.exp(-x*28)
def hat(o=0): x=T(.22 if o else .06); return lp(rnd.normal(size=len(x)),7500,"high")*np.exp(-x*(16 if o else 70))
def clank(p): x=T(.9); return sum(a*np.sin(2*np.pi*p*m*x)*np.exp(-x*d) for m,a,d in ((1,.6,7),(2.76,.45,10),(5.4,.3,16),(8.9,.18,26)))+.35*lp(rnd.normal(size=len(x)),2500,"high")*np.exp(-x*90)
def whoosh(d,up=1): x=T(d); n=rnd.normal(size=len(x)); k=x/d; e=(k**2.2*np.exp(-((k-.72)/.16)**2*.5)) ; a=lp(n,[250,1400],"band"); b=lp(n,[1400,6500],"band"); return (a*(1-k)+b*k)*e*2.4
def ping(p,d=.9): x=T(d); return (np.sin(2*np.pi*p*x+1.5*np.sin(2*np.pi*p*2.01*x)*np.exp(-x*9)))*np.exp(-x*5)
chords=[(45,[57,60,64,71]),(41,[57,60,65,67]),(48,[55,60,64,71]),(43,[55,59,62,69])]
on=lambda a,s:any(x<=a<y for x,y in s)
full=[(7,19),(22,57),(60,66.5),(67,72)]; pads=[(0.2,19),(21.7,67),(67,72)]
def click(): x=T(.05); return lp(rnd.normal(size=len(x)),[1800,7000],"band")*np.exp(-x*150)*1.5+.6*np.sin(2*np.pi*900*x)*np.exp(-x*160)
def tick(p): x=T(.12); return np.sin(2*np.pi*p*x)*np.exp(-x*55)
for bar in range(37):
    a=bar*2; root,ch=chords[bar%4]
    if a>=67: root,ch=(45,[57,61,64,71])
    if on(a,pads) or a==0:
        d=2.25; e=env(int(d*R),.25,.3); x=sum(saw(f(n),d,.007)[:len(e)] for n in ch)/4; add(a,lp(x,750+900*min(1,a/24))*e,.15,-.35,.5); add(a+.01,lp(sum(saw(f(n)*1.003,d,.007)[:len(e)] for n in ch)/4,1000)*e,.15,.35,.5)
    for i in range(8):
        b=a+i*.25
        if on(b,full):
            d=.22; x=lp(saw(f(root-12 if i%4!=3 else root),d,.002,2)+.7*np.sign(np.sin(2*np.pi*f(root-12)*T(d))),420)*env(int(d*R),.004,.06); add(b,x,.32)
        if on(b,[(8,19),(24,57),(62,72)]): add(b,hat(i%2),.10 if i%2 else .07,.2)
    for i in range(4):
        b=a+i*.5
        if on(b,full) or (i%2==0 and on(b,[(2,7),(57,60)])): add(b,kick(),.78 if on(b,full) else .4,bus=drums)
        if i%2 and on(b,full) and b>=13: add(b,snare(),.27,0,.18)
    for i in range(16):                                                           # the melody runs ahead of the beat while the subtitles do
        b=a+i*.125
        if on(b,[(7,19),(24,57),(62,72)]) and (i*3+bar)%8 not in (2,5):
            off=-.105 if 33<=b<37.4 else 0; n=ch[(i*5+bar)%4]+12*(1+(i%8==6)); add(b+off,lp(saw(f(n),.16,.003,3),3200)*env(int(.16*R),.003,.12),.14 if off==0 else .2,.5*np.sin(b*2.1),.35)
for at,g in ((.2,.9),(4.9,.5),(6.5,.55),(12.9,.8),(24.0,.7),(31.9,.75),(35.3,.45),(37.0,.4),(39.7,.5),(43.9,.75),(50.9,.75),(56.9,.75),(61.7,.5),(66.6,.95)): add(at,whoosh(1.1 if g>.6 else .8),g*.75,.25,.3)
for at in (6.35,29.4,36.85): add(at,click(),.6,.2,.12); add(at+.09,click(),.28,.2,.12)
for i in range(5): add(6.9+i*.34,tick(f(76+(0,2,4,7,9)[i])),.2,.4,.3); add(6.9+i*.34,click(),.16,.4,.1)
add(29.62,ping(f(76)),.18,-.2,.5); add(29.76,ping(f(81)),.2,.2,.6)
add(37.4,lp(rnd.normal(size=int(1.2*R)),[500,3000],"band")*np.sin(np.pi*np.arange(int(1.2*R))/(1.2*R))**1.3,.16,.3,.15); add(38.65,ping(f(81)),.2,.3,.6); add(38.77,ping(f(88)),.15,-.3,.6)
for i in range(4): add(45.9+i*.11,tick(f((88,86,83,81)[i])),.17,.1+.2*i,.5)
for i,n in enumerate((69,72,76,81)): add(52.2+i*.75,click(),.22,-.4+i*.3,.2); add(52.2+i*.75,ping(f(n)),.2,-.4+i*.3,.5)
x=T(1.0); add(19.0,(np.sin(2*np.pi*(150*x-50*x**2)))*np.exp(-x*3.2),.24,0,.3)
for i in range(6): add(66.8+i*.09,click(),.14,-.7+.28*i,.2)
for n in (45-12,45,52,57,61,64,69,76): d=4.6; add(68.4,lp(saw(f(n),d,.006),2500)*env(int(d*R),.02,3.4),.085,rnd.uniform(-.5,.5),.7)
add(68.4,ping(f(81),2),.13,.2,.8); add(68.52,ping(f(88),2),.11,-.2,.8)
x=T(2.2); ir=np.stack([rnd.normal(size=len(x))*np.exp(-x*3.4) for _ in (0,1)],1); ir=lp(ir,5000); w=np.stack([fftconvolve(wet[:,c],ir[:,c])[:N] for c in (0,1)],1); w*=.5/np.abs(w).max()
duck=np.ones(N)
for k in range(int(LEN/.5)):
    b=k*.5
    if on(b,full): i=int(b*R); n=min(int(.3*R),N-i); duck[i:i+n]=np.minimum(duck[i:i+n],.42+.58*(np.arange(n)/n)**.7)
out=mix*duck[:,None]*.9+w*.55*duck[:,None]+drums
out*=np.interp(t,[0,.3,72.4,74],[0,1,1,0])[:,None]; out=np.tanh(out*1.15/np.percentile(np.abs(out),99.7)*.8); wavfile.write("sound.wav",R,(out/np.abs(out).max()*.93*32767).astype(np.int16)); print("rms per 4 s",[float(round(20*np.log10(np.sqrt((out[i*4*R:(i+1)*4*R]**2).mean())+1e-9),1)) for i in range(18)])
