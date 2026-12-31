"""The film's music and noises, made from nothing. 120 beats a minute, a bar is two seconds."""
import numpy as np; from scipy.signal import butter,sosfilt,fftconvolve; from scipy.io import wavfile
R=44100; LEN=53; N=LEN*R; rnd=np.random.default_rng(4); t=np.arange(N)/R; mix=np.zeros((N,2)); wet=np.zeros((N,2)); drums=np.zeros((N,2))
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
full=[(6,13),(16,18),(19.5,33.9),(34,39),(41,48.95)]; pads=[(0,13),(14.5,39),(41,49)]
for bar in range(27):
    a=bar*2; root,ch=chords[(bar+1)%4 if a>=6 else 0]
    if a>=49-1: root,ch=(45,[57,61,64,71])
    if a<48.9 and on(a,pads):                                                     # pad
        d=2.25; e=env(int(d*R),.25,.3); x=sum(saw(f(n),d,.007)[:len(e)] for n in ch)/4; add(a,lp(x,700+900*min(1,a/20))*e,.17,-.35,.5); add(a+.01,lp(sum(saw(f(n)*1.003,d,.007)[:len(e)] for n in ch)/4,900)*e,.17,.35,.5)
    for i in range(8):
        b=a+i*.25
        if on(b,full):                                                            # bass in eighths
            d=.22; x=lp(saw(f(root-12 if i%4!=3 else root),d,.002,2)+.7*np.sign(np.sin(2*np.pi*f(root-12)*T(d))),420)*env(int(d*R),.004,.06); add(b,x,.34)
        if on(b,[(6,13),(16,18),(21.5,39),(41,48.95)]): add(b+.125 if 0 else b,hat(i%2),.13 if i%2 else .09,.2)
    for i in range(4):
        b=a+i*.5
        if on(b,full) or b in (0,1,2,3): add(b,kick(),.85 if b>=6 else .5,bus=drums)
        if i%2 and on(b,full) and b>=8: add(b,snare(),.33,0,.18)
    for i in range(16):                                                           # the melody: ahead of the beat while the subtitles are
        b=a+i*.125
        if on(b,[(8,12.9),(16,17.9),(21.5,33.9),(35.75,39),(41,48.9)]) and (i*3+bar)%8 not in (2,5):
            off=-.105 if 23.4<=b<25.75 else 0; n=ch[(i*5+bar)%4]+12*(1+(i%8==6)); add(b+off,lp(saw(f(n),.16,.003,3),3200)*env(int(.16*R),.003,.12),.16 if off==0 else .22,.5*np.sin(b*2.1),.35)
# engine and road
road=lp(rnd.normal(size=N),[60,420],"band"); lv=np.interp(t,[0,1.9,3.1,7,8.1,11.7,13,15.1,16.3,18.2,20.7,21.8,33.2,35.6,38.6,39.5,40.3,41.3,43.6,46.4,47.2,49.2,53],[.5,.35,.12,.12,.8,.8,.05,.05,.7,.12,.12,.6,.6,.2,.2,1,1,.9,.12,.12,.9,.1,0]); mix+=np.stack([road,np.roll(road,300)],1)*lv[:,None]*.16
for k in range(7): add(3.5+k*.25,whoosh(.2),.1); add(3.5+k*.25+.56+.05*(k%3),clank([620,540,700,480,660,510,430][k]),.2,[-.5,.6,0,.4,-.3,.7,-.1][k],.35)
add(5.55,whoosh(.7),.9,0,.3); add(6.08,clank(210),.42,0,.6)
for x,p in ((8.33,.6),(9.08,-.6),(9.83,.6),(10.58,-.6)): add(x-.35,whoosh(.5),.6,p,.2); add(x+.02,clank(380),.2,p,.4); add(x+.62,whoosh(.45),.7,p*1.3)
x=T(.85); add(12.05,lp(rnd.normal(size=len(x)),[700,3200],"band")*np.exp(-((x-.4)/.22)**2),.16)      # brakes
for k in range(5): add(13.0+k*.5,ping(1250,.09),.16,-.4 if k%2 else .4,.2)
add(14.45,clank(260),.3,0,.4); d=1.5; x=T(d); add(14.5,lp(rnd.normal(size=len(x)),[900,7000],"band")*(x/d)**2.5,.3,0,.3); add(14.5,np.sin(2*np.pi*(110*x+110*x**2/d*1.5))*(x/d)**2,.14)
for k in range(3): add(18.0+k*.5,ping(880,.12),.13,0,.3)
add(19.5,ping(f(76)),.2,0,.5); add(19.62,ping(f(81)),.24,.3,.6)
add(25.3,whoosh(.6),.8,.4,.2); add(26.0,ping(f(81)),.18,.3,.6); add(26.0,ping(f(88)),.14,-.3,.6)
for e in (5,9,10,11): add(28.7+e*.33-1.15,ping(f(88 if e!=11 else 91),.5),.17,.6 if e%2 else -.6,.6)
for i,n in enumerate((69,72,76,81)): add(34.75+i*.25,clank(300+60*i),.13,-.6+i*.4,.3); add(34.75+i*.25,ping(f(n)),.2,-.6+i*.4,.5)
add(37.5,whoosh(.35),.5,.6); add(43.0,clank(230),.32,-.4,.5); add(44.0,clank(300),.26,.5,.5); add(44.05,ping(f(83)),.12,.5,.5); add(48.4,whoosh(.8),.8,0,.3)
for n in (45-12,45,52,57,61,64,69,76): d=4.0; add(49,lp(saw(f(n),d,.006),2600)*env(int(d*R),.01,3.2),.11,rnd.uniform(-.5,.5),.7)
add(49,kick(),1,bus=drums); add(49,ping(f(81),2),.14,.2,.8); add(49.12,ping(f(88),2),.12,-.2,.8)
x=T(2.2); ir=np.stack([rnd.normal(size=len(x))*np.exp(-x*3.4) for _ in (0,1)],1); ir=lp(ir,5000); w=np.stack([fftconvolve(wet[:,c],ir[:,c])[:N] for c in (0,1)],1); w*=.5/np.abs(w).max()
duck=np.ones(N)
for k in range(int(LEN/.5)):
    b=k*.5
    if on(b,full): i=int(b*R); n=min(int(.3*R),N-i); duck[i:i+n]=np.minimum(duck[i:i+n],.42+.58*(np.arange(n)/n)**.7)
out=mix*duck[:,None]*.9+w*.55*duck[:,None]+drums
a,b=int(39.1*R),int(40.85*R); src=out[int((39.1-5.6)*R):a][::-1]; idx=(np.arange(b-a)/(b-a)); idx=(idx**1.25*(len(src)-1)).astype(int); rew=src[idx]*.9; fade=np.minimum(1,np.minimum(np.arange(b-a),np.arange(b-a)[::-1])/900)[:,None]; out[a:b]=rew*fade      # the tape goes back
out*=np.interp(t,[0,.4,51,53],[0,1,1,0])[:,None]; out=np.tanh(out*1.15/np.percentile(np.abs(out),99.7)*.8); wavfile.write("sound.wav",R,(out/np.abs(out).max()*.93*32767).astype(np.int16)); print("rms per 4 s",[round(20*np.log10(np.sqrt((out[i*4*R:(i+1)*4*R]**2).mean())+1e-9),1) for i in range(13)])
