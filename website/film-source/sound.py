"""The film's music and noises, made from nothing. 120 beats a minute, a bar is two seconds."""
import numpy as np; from scipy.signal import butter,sosfilt,fftconvolve; from scipy.io import wavfile
R=44100; LEN=70; N=LEN*R; rnd=np.random.default_rng(4); t=np.arange(N)/R; mix=np.zeros((N,2)); wet=np.zeros((N,2)); drums=np.zeros((N,2))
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
full=[(8,21.2),(24,53),(56,63.9),(64,67.9)]; pads=[(1.5,21.2),(22.2,64),(64,68)]
def clack(p=1.0): x=T(.07); return (lp(rnd.normal(size=len(x)),[1300*p,5200*p],"band")*np.exp(-x*95)*1.6+.5*np.sin(2*np.pi*410*p*x)*np.exp(-x*70))
def switch(): x=T(.35); return np.sin(2*np.pi*70*x)*np.exp(-x*22)+lp(rnd.normal(size=len(x)),[500,3600],"band")*np.exp(-x*60)*1.3
def cloth(d): x=T(d); return lp(rnd.normal(size=len(x)),[300,2400],"band")*np.sin(np.pi*x/d)**1.4*(.75+.25*np.sin(2*np.pi*17*x))
for bar in range(35):
    a=bar*2; root,ch=chords[bar%4]
    if a>=64: root,ch=(45,[57,61,64,71])
    if on(a,pads):                                                                # a warm bed
        d=2.25; e=env(int(d*R),.25,.3); x=sum(saw(f(n),d,.007)[:len(e)] for n in ch)/4; add(a,lp(x,700+800*min(1,a/24))*e,.15,-.35,.5); add(a+.01,lp(sum(saw(f(n)*1.003,d,.007)[:len(e)] for n in ch)/4,900)*e,.15,.35,.5)
    for i in range(8):
        b=a+i*.25
        if on(b,full):
            d=.22; x=lp(saw(f(root-12 if i%4!=3 else root),d,.002,2)+.7*np.sign(np.sin(2*np.pi*f(root-12)*T(d))),420)*env(int(d*R),.004,.06); add(b,x,.32)
        if on(b,[(8,21.2),(26,53),(58,67.9)]): add(b,hat(i%2),.11 if i%2 else .075,.2)
    for i in range(4):
        b=a+i*.5
        if on(b,full) or (i%2==0 and on(b,[(2,8),(22.2,24),(53,56)])): add(b,kick(),.8 if on(b,full) else .42,bus=drums)
        if i%2 and on(b,full) and b>=12: add(b,snare(),.29,0,.18)
    for i in range(16):                                                           # the melody runs ahead of the beat while the subtitles do
        b=a+i*.125
        if on(b,[(8,21),(26,53),(58,67.9)]) and (i*3+bar)%8 not in (2,5):
            off=-.105 if 32<=b<36.5 else 0; n=ch[(i*5+bar)%4]+12*(1+(i%8==6)); add(b+off,lp(saw(f(n),.16,.003,3),3000)*env(int(.16*R),.003,.12),.14 if off==0 else .2,.5*np.sin(b*2.1),.35)
# the street and the sign
air=lp(rnd.normal(size=N),[70,500],"band"); mix+=np.stack([air,np.roll(air,400)],1)*np.interp(t,[0,1,2.4,69,70],[.05,.05,.02,.02,0])[:,None]
hum=(np.sign(np.sin(2*np.pi*120*t))*.5+np.sin(2*np.pi*240*t))*np.interp(t,[0,.9,.92,2.5,8,21.2,21.3,22.1,22.2,64,69.2,69.3],[0,0,1,.7,.12,.12,0,0,.12,.12,.12,0]); mix+=np.stack([lp(hum,1800)]*2,1)*.012
for b,v in ((.9,.8),(1.1,.4),(1.3,.6),(1.4,.9),(21.2,1.1),(22.15,.9),(69.2,.9)): add(b,switch(),.5*v,0,.35)
x=T(1.0); add(21.2,(np.sin(2*np.pi*(160*x-60*x**2)))*np.exp(-x*3.5),.2,0,.3)
for at in (12,19,24,31,36,41,47,53,64):                                           # the letters turn over, from left to right
    for i in range(26): add(at+.02+i*.019+rnd.random()*.01,clack(.85+.4*rnd.random()),.13,-.7+1.4*i/26,.12)
for at,n in ((6,33),(14.6,28)):                                                   # the junk lets go, falls and lands
    for i in range(n):
        q=at+.95*i/n+.1*rnd.random(); add(q,clack(1.5),.09,-.7+1.4*i/n,.1); add(q+.78+.06*rnd.random(),clack(.55+.4*rnd.random()),.26,-.7+1.4*i/n,.3); add(q+1.07,clack(.8),.09,-.7+1.4*i/n,.3)
for at in (7.25,15.8): add(at,whoosh(.75),.5,0,.3); add(at+.72,clack(.6),.5,0,.4); add(at+.75,ping(f(81)),.17,.2,.6); add(at+.95,ping(f(88)),.12,-.2,.6)
for at in (24.1,31.1,41.1,47.1,53.1): add(at,cloth(.65),.34,0,.15)                 # the curtain opens, and closes
for at in (30.5,40.5,46.5,52.5,63.5): add(at,cloth(.5),.3,0,.15)
add(22.2,whoosh(1.2),.55,0,.3)
add(27.6,ping(f(76)),.18,.4,.5); add(27.72,ping(f(81)),.2,.4,.6); add(36.4,whoosh(.9),.6,.2,.2); add(37.25,ping(f(81)),.17,.3,.6); add(37.25,ping(f(88)),.13,-.3,.6)
for i in range(4): add(43+i*.08,ping(f((88,86,83,81)[i]),.6),.13,-.3+.3*i,.6)
for i,n in enumerate((69,72,76,81)): add(48+i*.4,switch(),.2,-.6+i*.4,.3); add(48+i*.4,ping(f(n)),.2,-.6+i*.4,.5)
add(58.2,whoosh(.45),.5,.5); add(58.6,clack(.5),.45,.5,.3); add(58.65,ping(f(83)),.11,.5,.5); add(63.6,whoosh(1.1),.6,0,.3)
for n in (45-12,45,52,57,61,64,69,76): d=4.4; add(65.5,lp(saw(f(n),d,.006),2400)*env(int(d*R),.02,3.2),.085,rnd.uniform(-.5,.5),.7)
add(65.5,ping(f(81),2),.13,.2,.8); add(65.62,ping(f(88),2),.11,-.2,.8)
x=T(2.2); ir=np.stack([rnd.normal(size=len(x))*np.exp(-x*3.4) for _ in (0,1)],1); ir=lp(ir,5000); w=np.stack([fftconvolve(wet[:,c],ir[:,c])[:N] for c in (0,1)],1); w*=.5/np.abs(w).max()
duck=np.ones(N)
for k in range(int(LEN/.5)):
    b=k*.5
    if on(b,full): i=int(b*R); n=min(int(.3*R),N-i); duck[i:i+n]=np.minimum(duck[i:i+n],.42+.58*(np.arange(n)/n)**.7)
out=mix*duck[:,None]*.9+w*.55*duck[:,None]+drums
out*=np.interp(t,[0,.3,68.6,70],[0,1,1,0])[:,None]; out=np.tanh(out*1.15/np.percentile(np.abs(out),99.7)*.8); wavfile.write("sound.wav",R,(out/np.abs(out).max()*.93*32767).astype(np.int16)); print("rms per 4 s",[float(round(20*np.log10(np.sqrt((out[i*4*R:(i+1)*4*R]**2).mean())+1e-9),1)) for i in range(17)])
