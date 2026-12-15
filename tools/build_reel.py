"""Build a vertical Instagram Reel (1080x1920 MP4, ~12-25 s) from a reel JSON spec.

Usage:
  python3 tools/build_reel.py reels/reel-69.json posts/2026-12-16-reel-69
  -> posts/.../reel.mp4 and posts/.../cover.jpg (cover = first scene, for videoThumbnailUrl)

Spec format (Russian text, plain strings):
{
  "lesson": 69,
  "hook": "Почему ваши деньги тают?",     # big text pinned at the top of EVERY scene (the hook; up to ~45 chars)
  "scenes": [
    {"type": "comic", "panels": [...], "reveal": true, "duration": 4},
    {"type": "receipt", ...},
    ...
  ]
}
Scene types: any slide type of build_lesson.py (comic, statement, explain, receipt, steps,
compare, term, checklist, truth, final, cover) plus:
  big      lines: [..] (1-4 short lines, huge text), sub?        -- a punchline / myth / number
  end      cta: "Отправьте тому, кто…", sub?                      -- last scene: share + save + "подробнее в карусели"
Options per scene:
  duration  seconds (default: by text length, 2.5-6 s)
  reveal    comic only: show bubbles one by one (each bubble becomes a step)
The first scene is the hook: Instagram shows it in the first second, so put the pain/situation there.
Safe zones: the top 200 px and bottom 420 px are covered by Instagram UI; content stays inside.
"""
import json, pathlib, subprocess, sys, html, copy
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import build_lesson as bl  # noqa: E402

BG, INK, GREEN, SUB, RED, CARD = bl.BG, bl.INK, bl.GREEN, bl.SUB, bl.RED, bl.CARD
e = html.escape


def body_big(s):
    lines = "".join(f"<span>{e(t)}</span>" for t in s["lines"])
    longest = max(len(t) for t in s["lines"])
    size = 132 if longest <= 11 else 104 if longest <= 15 else 84 if longest <= 20 else 70
    out = f'<div style="display:flex;flex-direction:column;gap:10px;font-size:{size}px;line-height:1.05;font-weight:800;letter-spacing:-0.02em">{lines}</div>'
    if s.get("sub"):
        out += f'<p style="margin:0;font-size:48px;line-height:1.3;font-weight:600;color:{SUB}">{e(s["sub"])}</p>'
    return bl.center(out, 40)


def body_end(s):
    out = (f'<div style="background:{GREEN};color:{BG};border-radius:32px;padding:56px 52px;display:flex;flex-direction:column;gap:18px">'
           f'<span style="font-size:64px;line-height:1.15;font-weight:800">{e(s["cta"])}</span>'
           + (f'<span style="font-size:42px;line-height:1.3;font-weight:500;color:#D9E3DC">{e(s["sub"])}</span>' if s.get("sub") else "") + "</div>")
    out += f'<p style="margin:0;font-size:46px;line-height:1.3;font-weight:700;color:{INK}">{e(s.get("more", "Полный разбор с примером — в карусели в профиле @o_finansah_"))}</p>'
    return bl.center(out, 48)


BUILDERS = dict(bl.BUILDERS, big=body_big, end=body_end)


def frame(spec, s):
    red = s["type"] == "truth"
    bg, fg = (RED, "#FBF4EE") if red else (BG, INK)
    hook_c = "#FBF4EE" if red else INK
    hook = (f'<div style="font-size:{76 if len(spec["hook"]) <= 30 else 64}px;line-height:1.08;font-weight:800;letter-spacing:-0.02em;color:{hook_c};'
            f'border-bottom:4px solid {"#F6DCD6" if red else GREEN};padding-bottom:36px">{e(spec["hook"])}</div>') if spec.get("hook") else ""
    tag = f'<div style="font-size:28px;font-weight:700;letter-spacing:0.08em;color:{"#F6DCD6" if red else GREEN}">ФИНАНСЫ ДЛЯ ЧАЙНИКОВ{" · УРОК " + str(spec["lesson"]) if spec.get("lesson") else ""}</div>'
    body = BUILDERS[s["type"]](s)
    return (f'<div style="width:1080px;height:1920px;box-sizing:border-box;padding:210px 84px 430px;background:{bg};color:{fg};font-family:Manrope,sans-serif;'
            f'display:flex;flex-direction:column;gap:40px">{tag}{hook}<div data-ov="1" style="flex:1;min-height:0;display:flex;flex-direction:column">{body}</div></div>')


def auto_duration(s):
    text = json.dumps(s, ensure_ascii=False)
    words = sum(len(str(v)) for v in [text]) / 7
    return max(2.5, min(6.0, 1.0 + words / 10))


def expand(scenes):
    """Turn reveal-comics into several steps; return [(scene, duration)]."""
    out = []
    for s in scenes:
        if s["type"] == "comic" and s.get("reveal"):
            bubbles = s["panels"][0].get("bubbles", [])
            for k in range(1, len(bubbles) + 1):
                step = copy.deepcopy(s)
                step["panels"][0]["bubbles"] = bubbles[:k]
                out.append((step, s.get("duration", 1.2 + len(bubbles[k - 1]["text"]) / 16) if k == len(bubbles) else 0.7 + len(bubbles[k - 1]["text"]) / 22))
        else:
            out.append((s, s.get("duration", auto_duration(s))))
    return out


def main():
    spec_path, out = pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(sys.argv[2]).resolve()
    fontpkg = pathlib.Path(__file__).resolve().parent.parent / "fonts" / "manrope"
    spec = json.loads(spec_path.read_text())
    out.mkdir(parents=True, exist_ok=True)
    tmpdir = out / "_frames"
    tmpdir.mkdir(exist_ok=True)
    font_css = "\n".join((fontpkg / f"{w}.css").read_text().replace("url(./files/", f"url(file://{fontpkg}/files/") for w in (400, 500, 600, 700, 800))
    steps = expand(spec["scenes"])
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1080, "height": 1920})
        for i, (s, d) in enumerate(steps, 1):
            tmp = tmpdir / "f.html"
            tmp.write_text(f"<!doctype html><html><head><meta charset='utf-8'><style>{font_css}\nbody{{margin:0}}</style></head><body>{frame(spec, s)}</body></html>")
            pg.goto(f"file://{tmp}")
            pg.evaluate("document.fonts.ready")
            pg.wait_for_timeout(200)
            overflow = pg.evaluate("(() => [...document.querySelectorAll('body > div, [data-ov]')].some(x => x.scrollHeight > x.clientHeight + 1))()")
            pg.locator("body > div").first.screenshot(path=str(tmpdir / f"{i:02d}.png"))
            print(f"frame {i}: {s['type']} {d:.1f}s" + ("  !! TEXT OVERFLOWS — shorten it" if overflow else ""))
        b.close()
    (tmpdir / "f.html").unlink()
    # concat with short crossfades, silent audio track (Instagram expects one)
    fade = 0.3
    inputs, filters = [], []
    for i, (_, d) in enumerate(steps, 1):
        inputs += ["-loop", "1", "-t", f"{d + fade:.2f}", "-i", str(tmpdir / f"{i:02d}.png")]
    prev, offset = "0:v", 0.0
    for i in range(1, len(steps)):
        offset += steps[i - 1][1]
        filters.append(f"[{prev}][{i}:v]xfade=transition=fade:duration={fade}:offset={offset:.2f}[v{i}]")
        prev = f"v{i}"
    total = sum(d for _, d in steps) + fade
    fc = ";".join(filters) + (";" if filters else "") + f"[{prev}]format=yuv420p,fps=30[vout]"
    cmd = (["ffmpeg", "-y", "-loglevel", "error"] + inputs + ["-f", "lavfi", "-t", f"{total:.2f}", "-i", "anullsrc=r=44100:cl=stereo",
           "-filter_complex", fc, "-map", "[vout]", "-map", f"{len(steps)}:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
           "-c:a", "aac", "-b:a", "64k", "-shortest", "-movflags", "+faststart", str(out / "reel.mp4")])
    subprocess.run(cmd, check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmpdir / "01.png"), "-q:v", "3", str(out / "cover.jpg")], check=True)
    for f in tmpdir.iterdir():
        f.unlink()
    tmpdir.rmdir()
    print(f"reel: {out / 'reel.mp4'}  {total:.1f}s, {len(steps)} frames")


if __name__ == "__main__":
    main()
