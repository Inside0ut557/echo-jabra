"""Local, experimental few-shot openWakeWord enrollment for ECHO-X01."""
import argparse
import json
import os
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

import numpy as np

N = 10
ROOT = Path.home() / 'echo/linux-voice-assistant'
DEST = ROOT / 'wakewords/custom/openwakeword'


def model(w, bias):
    # Forward-only FlatBuffer writer for one float32 fully connected layer
    # and a logistic output. Only 32-bit or narrower scalar fields are used.
    b = bytearray(b'\0\0\0\0TFL3')
    def align():
        b.extend(bytes(-len(b) % 4))
    def put(x):
        b.extend(struct.pack('<i', x))
    def ref(pos, fn):
        target = fn()
        struct.pack_into('<I', b, pos, target-pos)
    def fields(values):
        refs = []
        for v in values:
            if callable(v):
                refs.append((len(b), v))
                put(0)
            else:
                put(v or 0)
        for pos, fn in refs:
            ref(pos, fn)
    def tab(*vals):
        def make():
            align()
            vt = len(b)
            offsets = [0 if v is None else 4+i*4 for i,v in enumerate(vals)]
            b.extend(struct.pack('<'+'H'*(2+len(vals)), 4+2*len(vals), 4+4*len(vals), *offsets))
            align()
            p = len(b)
            put(p-vt)
            fields(vals)
            return p
        return make
    def vec(*vals):
        def make():
            align()
            p = len(b)
            put(len(vals))
            fields(vals)
            return p
        return make
    def buf(data):
        def make():
            align()
            p = len(b)
            raw = np.asarray(data, dtype='<f4').tobytes()
            put(len(raw))
            b.extend(raw)
            return p
        return make
    tensors = vec(tab(vec(1,N,96),0,0), tab(vec(1,N*96),0,1),
                  tab(vec(1),0,2),tab(vec(1,1),0,0),tab(vec(1,1),0,0))
    ops = vec(tab(0,vec(0,1,2),vec(3),8,tab(0,0,0)),tab(1,vec(3),vec(4)))
    graph = tab(tensors,vec(0),vec(4),ops)
    codes = vec(tab(9,None,1,9),tab(14,None,1,14))
    ref(0,tab(3,codes,vec(graph),None,vec(tab(),tab(buf(w)),tab(buf([bias])))))
    align()
    return bytes(b)


def fit(pos, neg):
    x = np.vstack((pos,neg)).astype(float)
    y = np.r_[np.ones(len(pos)), -np.ones(len(neg))]
    weight = np.where(y>0, 1/len(pos), 2/len(neg))
    mean = np.average(x, axis=0, weights=weight)
    center = np.average(y, weights=weight)
    a = (x-mean)*np.sqrt(weight[:,None])
    gram = a.T @ a
    gram.flat[::len(gram)+1] += max(1e-7, np.trace(gram)*0.003)
    w = np.linalg.solve(gram, a.T @ ((y-center)*np.sqrt(weight)))
    return w, center-mean@w


def windows(e):
    return np.stack([e[i-N:i].ravel() for i in range(N,len(e)+1)])


def capture(prompt):
    input('Enter when ready for ' + prompt + ' ')
    if shutil.which('parec'):
        cmd = ['parec','--raw','--rate=16000','--channels=1','--format=s16le','--latency-msec=40']
    elif shutil.which('pw-record'):
        cmd = ['pw-record','--rate=16000','--channels=1','--format=s16','-']
    else:
        cmd = ['arecord','-q','-D','pulse','-t','raw','-f','S16_LE','-r','16000','-c','1']
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as p:
        try:
            p.stdout.read(16000)
            print('NOW  ' + prompt, flush=True)
            raw = p.stdout.read(80000)
        finally:
            p.terminate()
    if len(raw)!=80000:
        raise SystemExit('Microphone unavailable. Check wpctl status.')
    return np.frombuffer(raw,dtype='<i2').astype(float)


def main():
    from pyopen_wakeword import OpenWakeWordFeatures, OpenWakeWord
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--fresh', action='store_true', help='Start a new enrollment')
    args = cli.parse_args()
    os.umask(0o077)
    dest = DEST/'hey_lexi.tflite'
    meta = dest.with_suffix('.json')
    if any(os.path.lexists(f) for f in (dest,meta)):
        raise SystemExit('Existing Hey Lexi files left untouched.')
    engine = OpenWakeWordFeatures.from_builtin()
    def features(pcm):
        raw = np.asarray(pcm,dtype='<i2').tobytes()
        rows = [e.reshape(-1,96).copy() for i in range(0,len(raw),2560)
                for e in engine.process_streaming(raw[i:i+2560])]
        return np.vstack(rows)
    def verify(path,w,bias):
        classifier = OpenWakeWord.from_model(path)
        x = np.random.default_rng(5).normal(size=(N,96)).astype('f')
        scores = list(classifier.process_streaming(x.reshape(1,1,N,96)))
        predicted = 1/(1+np.exp(-np.clip(x.ravel()@w+bias,-40,40)))
        if len(scores)!=1 or not np.isclose(scores[0], predicted, atol=.001):
            raise SystemExit('Native model check failed. Nothing installed.')
        return classifier
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/dest.name
        w = np.linspace(-.03,.03,N*96)
        path.write_bytes(model(w,.35))
        verify(path,w,.35)
        print('Native model check passed. Pause music and unmute the Jabra.')
        print('Speak once after NOW. Vary your distance and tone. Audio stays in RAM.')
        features(np.zeros(32000))
        def sample(label, full=False):
            while True:
                pcm = capture(label)
                level = np.mean(pcm.reshape(-1,320)**2,axis=1)**.5
                if label=='[quiet room]':
                    break
                hits = np.where(level>max(35,np.percentile(level,15)*2.5,level.max()*.085))[0]
                if len(hits):
                    print(f'Peak {20*np.log10(max(abs(pcm))/32768):.1f} dBFS, '
                          f'speech span {(hits[-1]-hits[0]+1)*20} ms')
                if (len(hits)>=5 and hits[0]>=1 and hits[-1]<120
                        and np.mean(abs(pcm)>=32765)<0.001):
                    break
                print('Too quiet, noisy, clipped or cut off. Repeat.')
            # Isolate each example from earlier speech and align the phrase ending.
            e = features(np.r_[np.zeros(32000),pcm,np.zeros(12800)])
            a = windows(e)
            if label=='Hey Lexi':
                k = len(a)-1-round((165-hits[-1]-1)/4)
                aligned = a[max(0,k):k+5]
                return (a, aligned) if full else aligned
            return a
        negatives = ['[quiet room]','Hey Jarvis','Lexi','Hey Lucy','Hey','What time is it?',
                     'Hey Alexa','Turn on the light','Hey Leslie','Play the music']
        folder = Path.home()/'.local/state/echo-lexi'
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        checkpoint = folder/'enrollment-v2.npz'
        def save(**arrays):
            with tempfile.NamedTemporaryFile(dir=folder, delete=False) as f:
                np.savez_compressed(f, **arrays)
            os.replace(f.name, checkpoint)
        print('Private checkpoint contains voice features and model weights, no audio.')
        print(checkpoint)
        w = None
        if checkpoint.exists() and not args.fresh:
            with np.load(checkpoint, allow_pickle=False) as data:
                pos,neg = data['pos'],data['neg']
                if 'w' in data:
                    w,bias = data['w'],data['bias'].item()
            print('Resumed saved enrollment.')
        else:
            neg = np.vstack([sample(s) for s in negatives])
            pos = np.vstack([sample('Hey Lexi') for _ in range(10)])
            save(pos=pos,neg=neg)
        while True:
            if w is None:
                w,c = fit(pos,neg)
                print('Fresh examples for calibration')
                misses = [sample(s) for s in ['Hey Jessie','Lexi','Hey Alex','What day is it?']]
                wakes = [sample('Hey Lexi') for _ in range(4)]
                bad = max((a@w+c).max() for a in misses)
                good = sorted((a@w+c).max() for a in wakes)
                print('Strongest near miss',round(bad,3),'wake scores',np.round(good,3))
                gap = good[1]-bad
                if gap < .12:
                    save(pos=np.vstack([pos,*wakes]),neg=np.vstack([neg,*misses]))
                    raise SystemExit('Overlap. Added these features. Rerun for fresh calibration.')
                scale = 6/gap
                w,bias = w*scale,(c-(good[1]+bad)/2)*scale
            path.write_bytes(model(w,bias))
            classifier = verify(path,w,bias)
            save(pos=pos,neg=neg,w=w,bias=bias)
            print('Candidate saved. Final check with fresh speech.')
            missed, false = [], []
            for label in ['Hey Lucy','Hey Lexi','Lexi','Hey Lexi','Hey Alexa','Hey Lexi','Hey Lexi','Hey Lexi']:
                x = sample(label, full=True)
                a = x[0] if label=='Hey Lexi' else x
                classifier.reset()
                seq = np.vstack([a[0].reshape(N,96),a[1:,-96:]])
                score = max(prob for row in seq for prob in
                            classifier.process_streaming(row.reshape(1,1,1,96)))
                print(label,round(score,3))
                if label=='Hey Lexi':
                    if not score>.7:
                        missed.append(x[1])
                elif not score<=.7:
                    false.append(a)
            print(f'Wake hits {5-len(missed)}/5, false triggers {len(false)}/3')
            if len(missed)<=1 and not false:
                break
            print('No installation. Enter A to learn from misses and recalibrate,')
            choice = input('R to retry on fresh speech, or Enter to save and exit: ').strip().lower()
            if choice=='a':
                pos,neg = np.vstack([pos,*missed]),np.vstack([neg,*false])
                save(pos=pos,neg=neg)
                w = None
            elif choice!='r':
                raise SystemExit('Candidate saved. Rerun to validate.')
        DEST.mkdir(parents=True,exist_ok=True)
        with dest.open('xb') as out:
            out.write(path.read_bytes())
        try:
            with meta.open('x') as out:
                json.dump(dict(type='openWakeWord',wake_word='Hey Lexi',model=dest.name),out)
        except BaseException:
            dest.unlink()
            raise
        print('Installed',dest,'and',meta)
        checkpoint.unlink(missing_ok=True)
        print('Private checkpoint removed. Restart echo.service and select Hey Lexi in Home Assistant.')


if __name__=='__main__':
    main()
