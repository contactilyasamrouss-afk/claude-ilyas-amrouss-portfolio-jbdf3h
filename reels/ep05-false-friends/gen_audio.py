"""Synthesise the voiceover with Piper, lay the lines out back to back, stretch the
pauses so the whole thing lands on DUR seconds, and estimate word timings for the
captions -> build/timings.json + build/vo.wav"""
import json, re, subprocess, sys, wave, os

MODEL = sys.argv[1]
OUT = "build"
os.makedirs(OUT, exist_ok=True)
SPEED = 0.95   # piper length_scale (<1 = faster)
DUR = 120.0
END_PAD = 1.2  # silence after the last line

# (key, scene, display text, tts text or None, hold) – hold = extra pause after the line, in "slack" units
LINES = [
    ("h1", "hook", "'In my meaning, social media is dangerous.'", "In my meaning, social media is dangerous.", 0),
    ("h2", "hook", "Sounds fine? Your teacher sees a big red mistake.", None, 1),
    ("i1", "intro", "German and English look similar – but some words are traps.", "German and English look similar, but some words are traps.", 0),
    ("i2", "intro", "They're called false friends. Here are five that cost you points.", None, 1),

    ("a0", "t1", "Trap number one: 'become'.", "Trap number one: become.", 0),
    ("a1", "t1", "It looks like a German word you know – but it means 'to turn into'.", "It looks like a German word you know, but it means, to turn into.", 0),
    ("a2", "t1", "So don't write: 'Many students become bad grades.'", "So don't write: Many students become bad grades.", 0),
    ("a3", "t1", "Write: 'Many students get bad grades.'", "Write: Many students get bad grades.", 1),
    ("a4", "t1", "'Get' is your friend: get bad grades, get a job, get help.", "Get, is your friend: get bad grades, get a job, get help.", 2),

    ("b0", "t2", "Trap number two: 'meaning'.", "Trap number two: meaning.", 0),
    ("b1", "t2", "It looks like a German word too – but it means what something stands for.", "It looks like a German word too, but it means what something stands for.", 0),
    ("b2", "t2", "So never write 'in my meaning'. Write: 'In my opinion'.", "So never write, in my meaning. Write: In my opinion.", 1),
    ("b3", "t2", "Or try: 'I believe that…' or 'I am convinced that…'", "Or try: I believe that, or, I am convinced that.", 2),

    ("c0", "t3", "Trap number three: 'actual'.", "Trap number three: actual.", 0),
    ("c1", "t3", "'Actual' means 'real'. What you want is 'current'.", "Actual, means real. What you want is, current.", 0),
    ("c2", "t3", "'This is a current problem' – not 'an actual problem'.", "This is a current problem, not an actual problem.", 1),
    ("c3", "t3", "And 'actually' means 'in fact' – not 'at the moment'.", "And actually, means in fact, not at the moment.", 2),

    ("d0", "t4", "Trap number four: 'eventually'.", "Trap number four: eventually.", 0),
    ("d1", "t4", "'Eventually' means 'in the end' – not 'maybe'.", "Eventually, means in the end, not maybe.", 0),
    ("d2", "t4", "If you mean 'maybe', write 'perhaps' or 'possibly'.", "If you mean maybe, write perhaps, or possibly.", 1),
    ("d3", "t4", "'Eventually, the author changes his mind' – that means: in the end.", "Eventually, the author changes his mind. That means: in the end.", 2),

    ("e0", "t5", "Trap number five: 'sensible'.", "Trap number five: sensible.", 0),
    ("e1", "t5", "'Sensible' means 'reasonable'. What you want is 'sensitive'.", "Sensible, means reasonable. What you want is, sensitive.", 0),
    ("e2", "t5", "'Teenagers are very sensitive to criticism.'", "Teenagers are very sensitive to criticism.", 1),
    ("e3", "t5", "And 'sensible' is a compliment: 'That's a sensible idea.'", "And sensible, is a compliment: That's a sensible idea.", 2),

    ("x1", "bonus", "Bonus round!", None, 0),
    ("x2", "bonus", "Your 'Handy' is a mobile phone, your 'Chef' is your boss –", "Your handy, is a mobile phone, your chef, is your boss,", 0),
    ("x3", "bonus", "and 'also' means 'too' – not 'so'.", "and also, means too, not so.", 1),

    ("r1", "recap", "Quick recap:", None, 0),
    ("r2", "recap", "get, in my opinion, current,", None, 0),
    ("r3", "recap", "perhaps, and sensitive.", None, 1),
    ("o1", "outro", "Save this – and follow for more Road to Abi!", "Save this, and follow for more, Road to Abby!", 0),
]
GAP_LINE = 0.30    # base pause between lines in a scene
GAP_SCENE = 0.90   # base pause between scenes

def dur(p):
    with wave.open(p) as w:
        return w.getnframes() / w.getframerate()

def silences(p):
    r = subprocess.run(["ffmpeg", "-i", p, "-af", "silencedetect=n=-35dB:d=0.09", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    st = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", r)]
    en = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r)]
    return list(zip(st, en))

clips = []
for i, (key, scene, disp, tts, hold) in enumerate(LINES):
    path = f"{OUT}/line{i:02d}.wav"
    subprocess.run([sys.executable, "-m", "piper", "-m", MODEL, "--length-scale", str(SPEED), "-f", path],
                   input=(tts or disp).encode(), check=True, capture_output=True)
    clips.append(dict(key=key, scene=scene, disp=disp, tts=tts, hold=hold, path=path, d=dur(path)))

# layout: base gaps, then share the slack between scene changes (weight 2) and holds
base = 0.3 + sum(c["d"] for c in clips) + END_PAD
weights = []
for k, c in enumerate(clips[:-1]):
    change = clips[k + 1]["scene"] != c["scene"]
    base += GAP_SCENE if change else GAP_LINE
    weights.append(c["hold"] + (2 if change else 0))
slack = DUR - base
print(f"speech+base gaps {base:.2f}s, slack {slack:.2f}s")
if slack < 0:
    sys.exit("too long: lower SPEED or trim the script")
unit = slack / max(1, sum(weights))
t = 0.3
for k, c in enumerate(clips):
    c["start"] = round(t, 3)
    t += c["d"]
    if k < len(clips) - 1:
        change = clips[k + 1]["scene"] != c["scene"]
        t += (GAP_SCENE if change else GAP_LINE) + weights[k] * unit

words_out = []
for i, c in enumerate(clips):
    d, start, disp, tts = c["d"], c["start"], c["disp"], c["tts"]
    sil = silences(c["path"])
    s0 = sil[0][1] if sil and sil[0][0] < 0.02 else 0.0
    s1 = sil[-1][0] if sil and sil[-1][1] > d - 0.05 else d
    internal = [(a, b) for a, b in sil if a > s0 + 0.05 and b < s1 - 0.05]
    toks = [x for x in disp.split() if x != "–"]
    ref = (tts or disp).split()
    if len(ref) != len(toks):
        ref = toks
    punct_idx = [k for k, x in enumerate(ref[:-1]) if re.search(r"[,.:?!]$", x)]
    w = [len(re.sub(r"\W", "", x)) + 2.2 for x in toks]
    segs = []
    if internal and len(internal) == len(punct_idx):
        anchors = [s0] + [x for a, b in internal for x in (a, b)] + [s1]
        cuts = [-1] + punct_idx + [len(toks) - 1]
        for j in range(len(cuts) - 1):
            segs.append((cuts[j] + 1, cuts[j + 1], anchors[2 * j], anchors[2 * j + 1]))
    else:
        segs.append((0, len(toks) - 1, s0, s1))
    for a, b, ta, tb in segs:
        tot = sum(w[a:b + 1]); tt = ta
        for k in range(a, b + 1):
            dt = (tb - ta) * w[k] / tot
            words_out.append({"w": toks[k], "s": round(start + tt, 3), "e": round(start + tt + dt, 3), "line": i})
            tt += dt
    print(f"{c['key']:3s} {c['scene']:6s} {start:6.2f}-{start+d:6.2f}  {disp}")

# scene windows: start a little before their first line, end where the next begins
scenes, order = {}, []
for c in clips:
    if c["scene"] not in scenes:
        scenes[c["scene"]] = [max(0.0, c["start"] - 0.4), None]; order.append(c["scene"])
for a, b in zip(order, order[1:]):
    scenes[a][1] = scenes[b][0]
scenes[order[-1]][1] = DUR + 1

json.dump({"words": words_out, "lines": [c["disp"] for c in clips], "keys": [c["key"] for c in clips],
           "scenes": [[s, *scenes[s]] for s in order], "dur": DUR}, open(f"{OUT}/timings.json", "w"), indent=1)

inputs, filt = [], []
for k, c in enumerate(clips):
    inputs += ["-i", c["path"]]
    ms = int(c["start"] * 1000)
    filt.append(f"[{k}]adelay={ms}|{ms}[a{k}]")
filt.append("".join(f"[a{k}]" for k in range(len(clips))) + f"amix=inputs={len(clips)}:normalize=0,apad=whole_dur={DUR},atrim=0:{DUR},"
            "highpass=f=70,acompressor=threshold=-18dB:ratio=3:attack=5:release=80,loudnorm=I=-14:TP=-1.5:LRA=7[out]")
subprocess.run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filt), "-map", "[out]", "-ar", "48000", "-ac", "2", f"{OUT}/vo.wav"], check=True)
print("ok", dur(f"{OUT}/vo.wav"))
