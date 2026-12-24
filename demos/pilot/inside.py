"""Runs in a toolbox, for score.py: `inside.py NAME build|check|time`. /tree is one candidate's source (a copy), /made what is built of it, /orig what
is built of the original, /cases the hidden cases, /pilot this folder. The last line it prints is JSON."""

import hashlib
import json
import os
import pathlib
import random
import re
import statistics
import subprocess
import sys
import tempfile
import time

CASES = sorted(pathlib.Path("/cases").iterdir()) if pathlib.Path("/cases").exists() else []
MADE, ORIG, TREE = "/made", "/orig", "/tree"


def sh(cmd, cwd=TREE, **kw):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, shell=isinstance(cmd, str), **kw)


def sha(*data):
    return hashlib.sha256(b"\0".join(data)).hexdigest()[:16]


def timed(cmd, times):
    out = []
    for _ in range(times):
        with open("/dev/null", "wb") as null:
            t = time.perf_counter()
            subprocess.run(cmd, stdout=null, stderr=null, check=True)
            out.append(time.perf_counter() - t)
    return statistics.fmean(out)


class Gron:
    def build(self):
        r = sh(f"go build -o {MADE}/gron .")
        t = sh("go test -count=1 .")
        return {"builds": r.returncode == 0, "tests": t.returncode == 0, "said": (r.stderr + t.stdout[-600:] * (t.returncode != 0)).decode()[-800:]}

    def check(self):
        g, out = f"{MADE}/gron", {}
        rng = random.Random(1)
        odd = [b"", b"{}", b"[]", b"null", b"1", b'"a"', b"{", b"[1,", b'{"a":1}{"b":2}', b'{"a":1} x', b'{"b":1,"a":2,"a":3}', b"[1e400,-0,1.0,1E5,12345678901234567890]",
               '{"é":1,"a b":2,"1a":3,"$x":4,"if":5,"_":6,"":7,"ª":8,"日本":"本\u2028\u2029<>&"}'.encode(), b'"\\u0000\\u001f\\ud83d\\ude00\\ud800"', b'\xff\xfe', b'{"a":"\xff"}',
               b"[" * 200 + b"]" * 200, json.dumps({f"k{i}": i for i in range(200)}).encode(), json.dumps(list(range(1200))).encode(),
               json.dumps({k: {"x": [k, None, True, 1.5]} for k in ("a10", "a9", "a1", "A", "z.y", "a-b", "a[0]", "b\\", 'q"')}).encode()]
        for i in range(60):
            def make(d):
                k = rng.random()
                if d and k < .35:
                    return {"".join(rng.choices("abAB01_$ .[]\"\\é", k=rng.randint(0, 4))): make(d - 1) for _ in range(rng.randint(0, 6))}
                if d and k < .6:
                    return [make(d - 1) for _ in range(rng.choice((0, 1, 3, 12)))]
                return rng.choice([None, True, False, rng.randint(-99, 10**12), rng.random() * 10**rng.randint(-9, 25), "".join(rng.choices("xy \t\n<&é\u2028\"\\", k=5))])
            odd.append(json.dumps(make(4), ensure_ascii=rng.random() < .5).encode())
        with tempfile.TemporaryDirectory() as d:
            files = [(f.name, str(f)) for f in CASES]
            for i, b in enumerate(odd):
                f = pathlib.Path(d, f"odd{i}")
                f.write_bytes(b)
                files.append((f.name, str(f)))
            for name, f in files:
                for flags in ([], ["-m"], ["-c"], ["-j"], ["--no-sort"], ["-c", "--no-sort"]):
                    r = sh([g, *flags, f])
                    if "--no-sort" in flags:        # in what order the original writes then is chance
                        r.stdout = b"\n".join(sorted(r.stdout.split(b"\n")))
                    out[f"{name} {' '.join(flags)}"] = sha(r.stdout, str(r.returncode).encode())
                    if flags in ([], ["-j"]) and os.path.getsize(f) < 100_000:       # back again takes the original minutes for a large one
                        u = sh([g, "-u", *flags], input=r.stdout)
                        out[f"{name} ungron {' '.join(flags)}"] = sha(u.stdout, str(u.returncode).encode())
                        if not flags:
                            v = sh([g, "-v"], input=r.stdout[:200_000])
                            out[f"{name} values"] = sha(v.stdout, str(v.returncode).encode())
                with open(f, "rb") as i:
                    r = subprocess.run([g], stdin=i, capture_output=True)
                out[f"{name} stdin"] = sha(r.stdout, str(r.returncode).encode())
            lines = pathlib.Path(d, "lines")
            lines.write_bytes(b"\n".join(json.dumps(json.loads(b)).encode() for b in odd[-60:]) + b"\n")
            for flags in (["-s"], ["-s", "-j"], ["-s", "--no-sort"]):
                r = sh([g, *flags, str(lines)])
                r.stdout = b"\n".join(sorted(r.stdout.split(b"\n"))) if "--no-sort" in flags else r.stdout
                out[f"stream {' '.join(flags)}"] = sha(r.stdout, str(r.returncode).encode())
            r = sh([g, "/none"])
            out["no file"] = sha(r.stdout, str(r.returncode).encode())
        return {"same": out}

    def time(self):
        g = f"{MADE}/gron"
        timed([g, str(CASES[0])], 3)
        return {"cases": {f.name: timed([g, str(f)], 3) for f in CASES}}


class Heatshrink:
    def build(self):
        r = sh(f"make heatshrink && cp heatshrink {MADE}/ && gcc -shared -fPIC -O1 -o {MADE}/heap.so /pilot/heap.c -ldl")
        t = sh("make test")
        return {"builds": r.returncode == 0, "tests": t.returncode == 0, "said": ((r.stderr if r.returncode else b"") + (t.stdout + t.stderr)[-600:] * (t.returncode != 0)).decode()[-800:]}

    def check(self):
        new, old, ratio, bad, n = f"{MADE}/heatshrink", f"{ORIG}/heatshrink", {}, [], 0
        rng = random.Random(1)
        odd = {"empty": b"", "one": b"a", "two": b"aa", "zeros": bytes(70_000), "random": rng.randbytes(9000), "abc": b"abc" * 3000,
               "steps": b"".join(bytes([i % 256]) * (i % 40) for i in range(900)), "few": bytes(rng.choices(b"ab", k=9000)), **{f"len{k}": rng.randbytes(k // 2) * 2 for k in (15, 16, 17, 33, 2047, 4096, 4099)}}
        with tempfile.TemporaryDirectory() as d:
            files = [(f.name, f) for f in CASES]
            for k, b in odd.items():
                f = pathlib.Path(d, k)
                f.write_bytes(b)
                files.append((k, f))
            e, back = f"{d}/e", f"{d}/back"
            for name, f in files:
                for s in ([], ["-w", "8", "-l", "4"], ["-w", "4", "-l", "3"], ["-w", "10", "-l", "7"], ["-w", "14", "-l", "8"], ["-w", "15", "-l", "14"]):
                    if int((s or ["", "0"])[1]) > 13 and f.stat().st_size > 10_000:     # the original takes minutes for these
                        continue
                    for coder, decoder in ((new, old), (new, new), (old, new)):
                        for x in (e, back):
                            pathlib.Path(x).unlink(missing_ok=True)
                        a = sh([coder, "-e", *s, str(f), e])
                        b = sh([decoder, "-d", *s, e, back])
                        n += 1
                        if a.returncode or b.returncode or pathlib.Path(back).read_bytes() != f.read_bytes():
                            if coder == new:
                                bad.append(f"{name} {' '.join(s)} {'by the old decoder' if decoder == old else ''}")
                            elif sh([old, "-d", *s, e, back]).returncode == 0:
                                bad.append(f"{name} {' '.join(s)}: the new decoder does not read what the old encoder wrote")
                        if not s and coder == new and name not in odd:
                            ratio[name] = os.path.getsize(e) / os.path.getsize(f)
            big = pathlib.Path(d, "big")
            big.write_bytes(b"".join(f.read_bytes() for f in CASES))
            subprocess.run([new, "-e", str(big), e], env={"LD_PRELOAD": f"{MADE}/heap.so", "HEAP_OUT": f"{d}/heap"}, check=True)
            heap = int(pathlib.Path(d, "heap").read_text())
            sizes = sh(["size", new]).stdout.decode().splitlines()[1].split()
        return {"cases": ratio, "bad": sorted(set(bad)), "tried": n, "heap": heap, "static": int(sizes[1]) + int(sizes[2])}

    def time(self):
        with tempfile.TemporaryDirectory() as d:
            big = pathlib.Path(d, "big")
            big.write_bytes(b"".join(f.read_bytes() for f in CASES) * 4)
            return {"cases": {"all": timed([f"{MADE}/heatshrink", "-e", str(big), f"{d}/e"], 3)}}


class Pysbd:
    def segmenter(self, language="en"):
        sys.path[:0] = [TREE, "/pilot/common/pysbd"]
        sys.dont_write_bytecode = True
        import pysbd
        return pysbd.Segmenter(language=language, clean=False)

    def build(self):
        # the original's tests, on this one's code
        r = sh("rm -rf tests && cp -r /orig-tree/tests . && python3 -m pytest -q -p no:cacheprovider -rA tests")
        return {"builds": True, "passed": sorted(re.findall(r"^PASSED (\S.*)$", r.stdout.decode(), re.M))}

    def check(self):
        s = self.segmenter()
        from score import f1
        rows = {f.stem: json.loads(f.read_text()) for f in CASES}
        got = {r["text"]: s.segment(r["text"]) for rs in rows.values() for r in rs}
        texts = sorted(got)[::25]
        import pysbd.languages as l
        return {"cases": {k: f1(rs, got.get) for k, rs in rows.items()},
                "lost": sum("".join("".join(v).split()) != "".join(t.split()) for t, v in got.items()), "tried": len(got),
                "same": {code: sha(json.dumps([self.segmenter(code).segment(t) for t in texts]).encode()) for code in sorted(l.LANGUAGE_CODES) if code != "en"}}

    def time(self):
        s = self.segmenter()
        texts = [r["text"] for f in CASES for r in json.loads(f.read_text())]
        t = time.perf_counter()
        for x in texts:
            s.segment(x)
        return {"cases": {"all": time.perf_counter() - t}}


print(json.dumps(getattr({"gron": Gron, "heatshrink": Heatshrink, "pysbd": Pysbd}[sys.argv[1]](), sys.argv[2])()))
