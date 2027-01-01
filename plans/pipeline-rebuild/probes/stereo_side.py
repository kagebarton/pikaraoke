"""How much of a vocal stem differs between left and right, per song: stereo_side.py NAME_PART... CPU only."""
import subprocess, sys
import numpy as np
from copies import LIB
for p in (p for k in sys.argv[1:] for p in sorted((LIB / "vocal").glob("*---vocal.m4a")) if k in p.name):
    x = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-ac", "2", "-ar", "16000", "-f", "f32le", "-"], capture_output=True).stdout, "float32").reshape(-1, 2)
    n = len(x) // 8000; energy = lambda y: (y[: n * 8000].reshape(n, -1) ** 2).mean(1) + 1e-12  # half seconds
    both, side = energy(x.mean(1)), energy((x[:, 0] - x[:, 1]) / 2); r = 10 * np.log10(side / both)[both + side > 1e-4]
    print(f"{p.stem[:-11][:60]:60s} side against middle: median {np.median(r):6.1f} dB; within 10 dB in {np.mean(r > -10):.0%} of sung half-seconds")
