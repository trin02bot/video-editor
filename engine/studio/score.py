"""Original trailer score, generated procedurally (no licensing): low drone bed, risers with a split
second of silence before each big moment, BRAAM + impact hits from the second act on, staccato strings
and war drums that grow toward the end, a snare roll and a final hit on the title card.
Ported from the Episode 3 trailer score that the client approved."""
from __future__ import annotations

import numpy as np
import scipy.signal as ss
import scipy.io.wavfile as wavfile

SR = 48000


def trailer_score(st: list[float], out_path, title_seconds: float = 3.2, seed: int = 3) -> str:
    """st: bite start times (seconds) followed by the time the title card starts."""
    global RNG
    RNG = np.random.default_rng(seed)
    n_b = len(st) - 1
    i_act2 = max(1, round(n_b * 0.45)); i_lift = max(i_act2 + 1, round(n_b * 0.78))
    VEND = st[-1]; ACT2 = st[i_act2]; LIFT = st[min(i_lift, n_b - 1)]; DUR = VEND + title_seconds
    N = int(DUR * SR); t = np.arange(N) / SR
    mtof=lambda m:440*2**((m-69)/12)
    def lp(x,fc,o=2): return ss.sosfilt(ss.butter(o,fc,'lp',fs=SR,output='sos'),x)
    def hp(x,fc,o=2): return ss.sosfilt(ss.butter(o,fc,'hp',fs=SR,output='sos'),x)
    def bp(x,a,b): return ss.sosfilt(ss.butter(2,[a,b],'bp',fs=SR,output='sos'),x)
    def saw(f,n,kmax=30):
        tt=np.arange(n)/SR; x=np.zeros(n)
        for k in range(1,kmax+1):
            if f*k>14000: break
            x+=np.sin(2*np.pi*f*k*tt+k*1.3)/k
        return x
    def add(buf,x,t0,g=1.0):
        i0=int(round(t0*SR)); a=max(0,-i0); i0=max(0,i0); i1=min(len(buf),i0+len(x)-a)
        if i1>i0: buf[i0:i1]+=x[a:a+i1-i0]*g
    L=int(3.5*SR); ir=RNG.standard_normal(L)*np.exp(-np.arange(L)/SR*1.6); ir=lp(ir,5000); ir/=np.sqrt((ir**2).sum())
    def verb(x,mix): return x*(1-mix)+ss.fftconvolve(x,ir)[:len(x)]*mix
    # ---------- sound design elements
    def impact(big=1.0):
        n=int(3.0*SR); tt=np.arange(n)/SR
        sub=np.sin(2*np.pi*np.cumsum(32+90*np.exp(-tt*9))/SR)*np.exp(-tt*1.4)
        body=lp(RNG.standard_normal(n),700)*np.exp(-tt*9)*0.9
        crack=hp(RNG.standard_normal(n),2500)*np.exp(-tt*40)*0.5
        tom=np.sin(2*np.pi*np.cumsum(70+60*np.exp(-tt*20))/SR)*np.exp(-tt*5)*0.7
        return np.tanh((sub*1.2+body+crack+tom)*1.4)*big
    def whoosh(d=0.55):
        n=int(d*SR); tt=np.arange(n)/SR; nz=RNG.standard_normal(n); o=np.zeros(n); fs=np.geomspace(300,6000,n)
        for j in range(0,n,1200): o[j:j+1200]=bp(nz[j:j+1200],fs[j]*0.7,min(fs[j]*1.4,20000))
        return o*(tt/d)**2.5*0.7
    def braam(root=38,d=3.2):
        n=int(d*SR); tt=np.arange(n)/SR; x=np.zeros(n)
        for m,g in ((root,1.0),(root+12,0.8),(root+19,0.45),(root+24,0.35)):
            for det in (-0.15,-0.05,0.05,0.15): x+=saw(mtof(m+det),n)*g
        env=np.minimum(1,tt/0.06)*np.exp(-tt*0.9)
        out=np.zeros(n); blk=2400
        for j in range(0,n,blk):
            fc=300+2600*np.exp(-(j/SR)*1.8)*min(1,(j/SR)/0.08+0.2); out[j:j+blk]=lp(x[max(0,j-2048):j+blk],fc)[-len(x[j:j+blk]):]
        out=np.tanh(out*0.35)*env
        out+=np.sin(2*np.pi*mtof(root-12)*tt)*env*0.9
        return out*0.9
    def taiko(g=1.0):
        n=int(0.8*SR); tt=np.arange(n)/SR
        x=np.sin(2*np.pi*np.cumsum(60+80*np.exp(-tt*25))/SR)*np.exp(-tt*6)+lp(RNG.standard_normal(n),500)*np.exp(-tt*18)*0.6
        return x*g
    def tick(g=1.0):
        n=int(0.05*SR); tt=np.arange(n)/SR; return (bp(RNG.standard_normal(n),2500,9000)*0.6+np.sin(2*np.pi*3200*tt)*0.3)*np.exp(-tt*90)*g
    drone=np.zeros(N); perc=np.zeros(N); strings=np.zeros(N); sfx=np.zeros(N); ticks=np.zeros(N); rise=np.zeros(N)
    SUCK=0.22
    # ---------- drone bed with crescendo + opening filter across whole trailer
    n=int(VEND*SR); tt=np.arange(n)/SR; d=np.zeros(n)
    for m,g in ((26,1.0),(38,0.6),(45,0.3),(50,0.15)):
        for det in (-0.08,0.08): d+=saw(mtof(m+det),n,16)*g
    out=np.zeros(n); blk=4800
    for j in range(0,n,blk):
        fc=320; out[j:j+blk]=lp(d[max(0,j-4096):j+blk],fc)[-len(d[j:j+blk]):]
    d=out*0.8+lp(RNG.standard_normal(n),200)*0.2
    add(drone,d*np.minimum(1,tt/1.5),0,0.10)
    # ---------- risers into each big moment (+ suck-out silence)
    def riser(t_end,d,g):
        i0,i1=int((t_end-d)*SR),int(t_end*SR); nz=RNG.standard_normal(i1-i0); tt=np.arange(i1-i0)/SR; o=np.zeros_like(nz); fs=np.geomspace(200,9000,len(nz))
        for j in range(0,len(nz),2400): o[j:j+2400]=bp(nz[j:j+2400],fs[j]*0.7,min(fs[j]*1.4,20000))
        f=np.geomspace(110,880,i1-i0)
        sfx[i0:i1]+=(o*0.7+np.sin(2*np.pi*np.cumsum(f)/SR)*0.18)*(tt/tt[-1])**2.3*g
    gate=np.ones(N)
    for T0,dd,g in ((ACT2,3.2,0.8),(LIFT,3.0,0.9),(VEND,4.0,1.0)):
        riser(T0-SUCK,dd,g)
        i0=int((T0-SUCK)*SR); i1=int(T0*SR); gate[i0:i1]=0.0
    gate[int(VEND*SR):]=0.0
    # ---------- endless rising layer (shepard-style) act2 -> title
    i0,i1=int(ACT2*SR),int((VEND-SUCK)*SR); tt=np.arange(i1-i0)/SR; T=tt[-1]; x=np.zeros(i1-i0)
    for o in range(4):
        ph=(tt/6.0+o/4)%1.0; f=55*2**(ph*4); amp=np.sin(np.pi*ph)**2
        x+=np.sin(2*np.pi*np.cumsum(f)/SR)*amp
    rise[i0:i1]+=lp(x,2500)*(0.3+0.7*(tt/T))*0.06
    # ---------- act2/lift: staccato strings (filter opens, gets denser) + war drums building
    B=0.5; s16=B/4; PAT=[0,0,0,3,0,0,5,0, 0,0,0,3,0,7,5,3]
    tc=ACT2; k=0
    while tc<VEND-SUCK-0.02:
        lift=tc>=LIFT-0.01
        if (not lift) and tc<ACT2+4*B and k%2==1: tc+=s16; k+=1; continue      # starts in 8ths, then 16ths
        m=38+PAT[k%16]+(12 if lift else 0); n=int(s16*0.8*SR)
        x=(saw(mtof(m),n,20)+saw(mtof(m+0.1),n,20)+0.6*saw(mtof(m+12),n,14))*np.exp(-np.arange(n)/SR*18)
        prog=(tc-ACT2)/(VEND-ACT2)
        add(strings,x,tc,(0.08+0.07*prog)*(1.0 if k%4==0 else 0.7)); tc+=s16; k+=1
    out=np.zeros(N); blk=4800
    for j in range(int(ACT2*SR)-blk,N,blk):
        tcj=j/SR; fc=1400+3400*min(1,max(0,(tcj-ACT2)/(VEND-ACT2))); out[j:j+blk]=lp(strings[max(0,j-4096):j+blk],fc)[-len(strings[j:j+blk]):]
    strings=out
    tb=ACT2; q=0
    while tb<VEND-SUCK-0.05:
        lift=tb>=LIFT-0.01; prog=(tb-ACT2)/(VEND-ACT2)
        add(perc,taiko((0.9 if q%4==0 else 0.55)*(0.75+0.4*prog)),tb)
        if lift or q%2==1: add(perc,taiko(0.45),tb+B/2)
        if lift: add(perc,taiko(0.35),tb+B*0.75)
        tb+=B; q+=1
    # ---------- accelerating snare roll into the title
    def snare(g):
        n=int(0.15*SR); tt=np.arange(n)/SR; return (bp(RNG.standard_normal(n),1500,7000)*0.8+np.sin(2*np.pi*200*tt)*0.4)*np.exp(-tt*26)*g
    tr=VEND-SUCK-3.0; iv=0.25
    while tr<VEND-SUCK-0.03:
        frac=1-(VEND-SUCK-tr)/3.0; add(perc,snare(0.15+0.45*frac**1.5),tr); iv=max(0.045,0.25*(1-frac)**1.6); tr+=iv
    # ---------- hits on every cut (big ones get BRAAM)
    for i in range(i_act2,len(st)-1):
        tcut=st[i]; big=i in (i_act2,i_lift)
        add(sfx,whoosh(0.5),tcut-0.5-(SUCK if big else 0),0.8)
        add(sfx,impact(1.2 if big else 0.7),tcut)
        if big: add(sfx,braam(38 if i==i_act2 else 41),tcut,1.1)
    final=np.zeros(N); add(final,impact(1.5),VEND); add(final,braam(38,3.2),VEND,1.3)
    ramp=np.ones(N)
    for a_,b_ in ((0,ACT2),(ACT2,LIFT),(LIFT,VEND)):
        i0,i1=int(a_*SR),int(b_*SR); ramp[i0:i1]=1.0
    mix=((verb(drone,0.2)+verb(perc,0.25)+verb(strings,0.25)+verb(rise,0.3))*ramp)*gate+verb(sfx,0.3)*np.where(gate>0,1,0.0)+verb(final,0.3)
    mix=hp(mix,28); mix[-int(0.8*SR):]*=np.linspace(1,0,int(0.8*SR))
    mix = hp(mix, 28); mix[-int(0.8 * SR):] *= np.linspace(1, 0, int(0.8 * SR))
    mix /= np.max(np.abs(mix)) * 1.08
    wavfile.write(str(out_path), SR, np.stack([mix, mix], 1).astype(np.float32))
    return str(out_path)


def beat_score(out_path, total: float, bpm: float, hero_start: float, title_start: float, seed: int = 5) -> str:
    """Original drum-and-bass bed for the beat montage: kick on every beat, snare on 2 and 4, eighth hats and a pulsing
    bass up to a riser; everything drops out under the hero line (soft pad only); a boom on the title."""
    rng = np.random.default_rng(seed)
    N = int(total * SR); L = np.zeros(N); beat = 60.0 / bpm
    def at(x, t0, g=1.0):
        i0 = int(round(t0 * SR)); i1 = min(N, i0 + len(x))
        if 0 <= i0 < N:
            L[i0:i1] += x[:i1 - i0] * g
    tt = lambda d: np.arange(int(d * SR)) / SR
    def kick():
        t = tt(0.35); f = 45 + 90 * np.exp(-t * 28)
        return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 9)
    def snare():
        t = tt(0.25); n = rng.standard_normal(len(t))
        n = ss.sosfilt(ss.butter(2, [1500, 7000], "bp", fs=SR, output="sos"), n)
        return (0.7 * n + 0.4 * np.sin(2 * np.pi * 190 * t)) * np.exp(-t * 18)
    def hat():
        t = tt(0.05); n = ss.sosfilt(ss.butter(2, 8000, "hp", fs=SR, output="sos"), rng.standard_normal(len(t)))
        return n * np.exp(-t * 90)
    def bass(f, d):
        t = tt(d); x = sum(np.sin(2 * np.pi * f * k * t) / k for k in range(1, 6))
        return ss.sosfilt(ss.butter(2, 400, "lp", fs=SR, output="sos"), x) * np.minimum(1, t * 60) * np.exp(-t * 3)
    roots = [55.0, 55.0, 65.41, 49.0]                       # A, A, C, G
    end_beats = hero_start - 0.01
    k = 0; t = 0.0
    while t < end_beats:
        at(kick(), t, 0.9)
        if k % 2 == 1:
            at(snare(), t, 0.55)
        at(hat(), t, 0.18); at(hat(), t + beat / 2, 0.12)
        at(bass(roots[(k // 4) % 4], beat * 0.9), t, 0.35)
        k += 1; t = k * beat
    r0 = max(0.0, hero_start - 2.0)                         # riser into the drop
    t = tt(hero_start - r0); n = rng.standard_normal(len(t))
    sweep = ss.sosfilt(ss.butter(2, 3000, "hp", fs=SR, output="sos"), n) * (t / max(t[-1], 1e-3)) ** 2
    at(sweep, r0, 0.35)
    if title_start > hero_start:                            # soft pad under the hero line
        t = tt(title_start - hero_start)
        pad = sum(np.sin(2 * np.pi * f * t) for f in (220.0, 261.63, 329.63)) / 3
        at(pad * np.minimum(1, t / 0.8) * np.minimum(1, (t[-1] - t) / 0.4 + 0.001), hero_start, 0.12)
    t = tt(2.5); boom = np.sin(2 * np.pi * np.cumsum(30 + 60 * np.exp(-t * 6)) / SR) * np.exp(-t * 1.6)
    noise = ss.sosfilt(ss.butter(2, 2000, "lp", fs=SR, output="sos"), rng.standard_normal(len(t))) * np.exp(-t * 4)
    at(boom + 0.3 * noise, title_start, 0.9)
    L /= max(1e-6, np.abs(L).max()) / 0.8
    wavfile.write(str(out_path), SR, np.stack([L, L], 1).astype(np.float32))
    return str(out_path)


# ---------------------------------------------------------------- one bed per trailer format (all generated, no samples)
def _bus(total):
    return np.zeros(int(total * SR) + SR)


def _put(buf, x, t0, g=1.0):
    i0 = int(round(t0 * SR))
    if i0 < 0 or i0 >= len(buf):
        return
    i1 = min(len(buf), i0 + len(x)); buf[i0:i1] += x[:i1 - i0] * g


def _t(d):
    return np.arange(int(d * SR)) / SR


def _reverb(x, secs=2.5, mix=0.35, seed=1):
    r = np.random.default_rng(seed); n = int(secs * SR)
    ir = r.standard_normal(n) * np.exp(-np.arange(n) / SR * (3.0 / secs)); ir /= np.sqrt((ir ** 2).sum())
    return x * (1 - mix) + ss.fftconvolve(x, ir)[:len(x)] * mix


def _pluck(f, d=1.2, bright=6):
    t = _t(d); x = sum(np.sin(2 * np.pi * f * k * t) * np.exp(-t * (2.5 + k * bright * 0.4)) / k for k in range(1, 7))
    return x * np.minimum(1, t * 400)


def _piano(f, d=3.0):
    t = _t(d); x = sum(np.sin(2 * np.pi * f * k * t + k) * np.exp(-t * (0.9 + 0.7 * k)) / (k ** 1.3) for k in range(1, 8))
    return x * np.minimum(1, t * 300)


def _boom(d=2.5, seed=9):
    r = np.random.default_rng(seed); t = _t(d)
    sub = np.sin(2 * np.pi * np.cumsum(28 + 70 * np.exp(-t * 7)) / SR) * np.exp(-t * 1.5)
    n = ss.sosfilt(ss.butter(2, 1800, "lp", fs=SR, output="sos"), r.standard_normal(len(t))) * np.exp(-t * 5)
    return sub + 0.35 * n


def _save(buf, out_path, peak=0.8):
    buf = buf / max(1e-6, np.abs(buf).max()) * peak
    wavfile.write(str(out_path), SR, np.stack([buf, buf], 1).astype(np.float32))
    return str(out_path)


def tension_score(out_path, total: float, picture_at: float, cliff_at: float, title_at: float, seed: int = 11) -> str:
    """Thriller bed (cold open): a heartbeat that speeds up, a ticking clock and a dissonant drone that keeps
    climbing; dead silence on the cliffhanger; a deep boom on the title."""
    r = np.random.default_rng(seed); buf = _bus(total)
    end = cliff_at if cliff_at > 0 else title_at
    t = _t(end); drone = sum(np.sin(2 * np.pi * f * t + r.uniform(0, 6)) for f in (55.0, 58.27, 82.41, 87.31)) / 4
    drone *= np.clip(t / max(end, 1), 0.05, 1) ** 1.5 * (0.6 + 0.4 * np.sin(t * 0.7))
    _put(buf, ss.sosfilt(ss.butter(2, 900, "lp", fs=SR, output="sos"), drone), 0, 0.5)
    beat = 1.0; x = 0.3
    while x < end - 0.2:                                      # lub-dub, getting faster
        th = _t(0.18); thump = np.sin(2 * np.pi * 48 * th) * np.exp(-th * 22)
        _put(buf, thump, x, 0.9); _put(buf, thump, x + 0.22, 0.6)
        x += beat; beat = max(0.45, beat * 0.965)
    x = picture_at                                            # clock ticks once the picture is in
    while x < end - 0.1:
        tk = _t(0.02); _put(buf, ss.sosfilt(ss.butter(2, 4000, "hp", fs=SR, output="sos"), r.standard_normal(len(tk))) * np.exp(-tk * 300), x, 0.25)
        x += 0.5
    sw = _t(min(3.0, end)); swell = ss.sosfilt(ss.butter(2, [300, 3000], "bp", fs=SR, output="sos"), r.standard_normal(len(sw))) * (sw / sw[-1]) ** 3
    _put(buf, swell, end - len(sw) / SR, 0.35)
    i = int(end * SR); buf[i:int(title_at * SR)] = 0                     # silence on the cliff
    _put(buf, _reverb(_boom()), title_at, 1.0)
    return _save(buf, out_path)


def upbeat_score(out_path, total: float, title_at: float, bpm: float = 100, seed: int = 12) -> str:
    """Warm, bright talk-show groove (questions): plucked piano chords I-V-vi-IV, claps on 2 and 4, a soft kick;
    a bright chime on the title."""
    buf = _bus(total); beat = 60 / bpm
    chords = [(261.63, 329.63, 392.0), (196.0, 246.94, 293.66), (220.0, 261.63, 329.63), (174.61, 220.0, 261.63)]
    r = np.random.default_rng(seed); k = 0; x = 0.0
    while x < title_at - 0.05:
        ch = chords[(k // 4) % 4]
        _put(buf, _pluck(ch[k % 3] * (2 if k % 2 else 1), 0.9), x, 0.35)
        if k % 2 == 0:
            _put(buf, _pluck(ch[0] / 2, 1.6, 2), x, 0.4)
            tk = _t(0.25); _put(buf, np.sin(2 * np.pi * np.cumsum(60 + 60 * np.exp(-tk * 30)) / SR) * np.exp(-tk * 14), x, 0.55)
        else:
            tc = _t(0.12); clap = ss.sosfilt(ss.butter(2, [900, 5000], "bp", fs=SR, output="sos"), r.standard_normal(len(tc))) * np.exp(-tc * 30)
            _put(buf, clap, x, 0.35)
        k += 1; x = k * beat
    for i, f in enumerate((523.25, 659.25, 783.99, 1046.5)):
        _put(buf, _reverb(_pluck(f, 2.5, 1)), title_at + i * 0.07, 0.4)
    return _save(_reverb(buf, 1.2, 0.18), out_path)


def ambient_score(out_path, total: float, acts: list[float], title_at: float, seed: int = 13) -> str:
    """Documentary bed (three acts): a slow, sparse piano over a soft pad (Am-F-C-G), opening up in the last act
    and resolving on the title."""
    buf = _bus(total); r = np.random.default_rng(seed)
    prog = [(110.0, 220.0, 261.63, 329.63), (87.31, 174.61, 220.0, 261.63), (130.81, 196.0, 261.63, 329.63), (98.0, 196.0, 246.94, 293.66)]
    dur = 2.4; x = 0.0; k = 0
    last = acts[-1] if acts else title_at * 0.66
    while x < title_at:
        ch = prog[k % 4]; t = _t(dur + 1.0)
        pad = sum(np.sin(2 * np.pi * f * t) for f in ch[1:]) / 3 * np.minimum(1, t / 0.8) * np.minimum(1, np.maximum(0, (dur + 1.0 - t)) / 0.8)
        _put(buf, pad, x, 0.18 if x < last else 0.28)
        notes = ch[1:] if x < last else ch[1:] + (ch[1] * 2,)
        for j, f in enumerate(r.permutation(notes)[:2 if x < last else 4]):
            _put(buf, _piano(f * 2), x + j * dur / 4, 0.32)
        k += 1; x += dur
    for f in (110.0, 220.0, 261.63, 329.63, 440.0):
        _put(buf, _piano(f, 5.0), title_at, 0.3)
    return _save(_reverb(buf, 3.5, 0.45), out_path)


def pulse_score(out_path, total: float, hits: list[float], title_at: float, bpm: float = 124, seed: int = 14) -> str:
    """Driving electronic pulse (countdown): four-on-the-floor kick, off-beat bass, a 16th-note arpeggio; a riser
    into each number card and a hit when it lands; a final hit on the title."""
    buf = _bus(total); beat = 60 / bpm; r = np.random.default_rng(seed)
    arp = [220.0, 261.63, 329.63, 440.0, 329.63, 261.63, 196.0, 246.94]
    x = 0.0; k = 0
    while x < title_at - 0.05:
        tk = _t(0.3); _put(buf, np.sin(2 * np.pi * np.cumsum(50 + 100 * np.exp(-tk * 35)) / SR) * np.exp(-tk * 10), x, 0.8)
        tb = _t(beat / 2); bass = np.sign(np.sin(2 * np.pi * 55 * tb)) * np.exp(-tb * 6)
        _put(buf, ss.sosfilt(ss.butter(2, 300, "lp", fs=SR, output="sos"), bass), x + beat / 2, 0.35)
        for q in range(4):
            ta = _t(beat / 4); f = arp[(k * 4 + q) % len(arp)] * 2
            saw = sum(np.sin(2 * np.pi * f * h * ta) / h for h in range(1, 8)) * np.exp(-ta * 18)
            _put(buf, ss.sosfilt(ss.butter(2, 2500, "lp", fs=SR, output="sos"), saw), x + q * beat / 4, 0.12)
        k += 1; x = k * beat
    for h in hits + [title_at]:
        tr = _t(1.2); rise = ss.sosfilt(ss.butter(2, 2000, "hp", fs=SR, output="sos"), r.standard_normal(len(tr))) * (tr / tr[-1]) ** 2
        _put(buf, rise, h - 1.2, 0.3); _put(buf, _boom(1.5), h, 0.7)
    return _save(buf, out_path)


def sfx_track(out_path, total: float, events: list[tuple[str, float]], riser_to: float | None = None, seed: int = 21) -> str:
    """Trailer sound design: deep booms on the big cuts, quick whooshes on wipes, a riser into the first line."""
    r = np.random.default_rng(seed); buf = _bus(total)
    for kind, t in events:
        if kind == "boom":
            _put(buf, _reverb(_boom(2.2, seed + int(t * 10))), t, 0.9)
        elif kind == "whoosh":
            tw = _t(0.45); n = r.standard_normal(len(tw)); env = np.sin(np.pi * tw / tw[-1]) ** 2
            sweep = ss.sosfilt(ss.butter(2, [600, 6000], "bp", fs=SR, output="sos"), n) * env
            _put(buf, sweep, t - 0.22, 0.45)
    if riser_to and riser_to > 1.0:
        tr = _t(min(2.5, riser_to)); n = ss.sosfilt(ss.butter(2, 1500, "hp", fs=SR, output="sos"), r.standard_normal(len(tr)))
        tone = np.sin(2 * np.pi * np.cumsum(200 + 900 * (tr / tr[-1]) ** 2) / SR) * 0.3
        _put(buf, (n * 0.6 + tone) * (tr / tr[-1]) ** 2.5, riser_to - len(tr) / SR, 0.5)
    if not np.abs(buf).max():
        buf[0] = 1e-6
    buf = buf / max(1e-6, np.abs(buf).max()) * 0.8
    wavfile.write(str(out_path), SR, np.stack([buf, buf], 1).astype(np.float32))
    return str(out_path)
