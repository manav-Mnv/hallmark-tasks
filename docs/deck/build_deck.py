"""Build the Hallmark deck on top of the organiser template (python-pptx)."""
import copy
import sys
from pathlib import Path
from pptx import Presentation
from pptx.util import Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.oxml.ns import qn
from lxml import etree

HERE = Path(__file__).resolve().parent
SRC = str(HERE / "template.pptx")
OUT = sys.argv[1] if len(sys.argv) > 1 else str(HERE / "Hallmark_Innodata_Track1.pptx")

INK = "202729"      # template body text colour
BLUE = "1C5BB0"     # Innodata blue
NAVY = "0E2240"
ORANGE = "E07B24"   # template accent orange
TINT = "EDF3FB"     # light blue card
OTINT = "FDF1E6"    # light orange card
GREY = "5B6573"
LINE = "C9D5E6"
GREEN = "1D8A57"
WHITE = "FFFFFF"
FONT = "Calibri"
MONO = "Courier New"


def rgb(h):
    return RGBColor.from_string(h)


prs = Presentation(SRC)
SL = list(prs.slides)
_names = {}


def name_of(slide, base):
    k = (id(slide), base)
    _names[k] = _names.get(k, 0) + 1
    return base if _names[k] == 1 else f"{base} {_names[k]}"


def text(slide, x, y, w, h, runs, size=14, color=INK, bold=False, align="l", anchor="t",
         font=FONT, margin=0, name="Text", spacing=None, line=None):
    """runs: str | list of paragraphs; paragraph = str | list of (text, {opts})."""
    tb = slide.shapes.add_textbox(Pt(x), Pt(y), Pt(w), Pt(h))
    tb.name = name_of(slide, name)
    tf = tb.text_frame
    tf.word_wrap = True
    for side in ("left", "right", "top", "bottom"):
        setattr(tf, f"margin_{side}", Pt(margin))
    tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[anchor]
    fill_tf(tf, runs, size, color, bold, align, font, spacing, line)
    return tb


def fill_tf(tf, runs, size, color, bold, align, font, spacing=None, line=None):
    paras = runs if isinstance(runs, list) else [runs]
    for i, para in enumerate(paras):
        pp = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        pp.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[align]
        if spacing is not None and i > 0:
            pp.space_before = Pt(spacing)
        if line is not None:
            pp.line_spacing = line
        segs = para if isinstance(para, list) else [(para, {})]
        for seg in segs:
            t, o = seg if isinstance(seg, tuple) else (seg, {})
            r = pp.add_run()
            r.text = t
            f = r.font
            f.name = o.get("font", font)
            f.size = Pt(o.get("size", size))
            f.bold = o.get("bold", bold)
            f.italic = o.get("italic", False)
            f.color.rgb = rgb(o.get("color", color))


def box(slide, x, y, w, h, fill=TINT, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.12,
        runs=None, size=12, color=INK, bold=False, align="c", anchor="m", margin=6, name="Box",
        line_w=1.0, dash=False):
    s = slide.shapes.add_shape(shape, Pt(x), Pt(y), Pt(w), Pt(h))
    s.name = name_of(slide, name)
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = radius
    if fill is None:
        s.fill.background()
    else:
        s.fill.solid()
        s.fill.fore_color.rgb = rgb(fill)
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = rgb(line)
        s.line.width = Pt(line_w)
        if dash:
            s.line.dash_style = 4  # dash
    # no theme shadow
    sp_pr = s._element.spPr
    if sp_pr.find(qn("a:effectLst")) is None:
        etree.SubElement(sp_pr, qn("a:effectLst"))
    tf = s.text_frame
    tf.word_wrap = True
    for side in ("left", "right", "top", "bottom"):
        setattr(tf, f"margin_{side}", Pt(margin))
    tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[anchor]
    if runs is not None:
        fill_tf(tf, runs, size, color, bold, align, FONT)
    return s


def circle(slide, x, y, d, label, fill=BLUE, color=WHITE, size=11, name="Badge"):
    return box(slide, x, y, d, d, fill=fill, shape=MSO_SHAPE.OVAL, runs=[[(label, {"bold": True})]],
               size=size, color=color, margin=0, name=name)


def arrow(slide, x1, y1, x2, y2, color=GREY, w=1.5, name="Arrow"):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Pt(x1), Pt(y1), Pt(x2), Pt(y2))
    c.name = name_of(slide, name)
    c.line.color.rgb = rgb(color)
    c.line.width = Pt(w)
    ln = c.line._get_or_add_ln()
    tail = etree.SubElement(ln, qn("a:tailEnd"))
    tail.set("type", "triangle")
    tail.set("w", "med")
    tail.set("len", "med")
    return c


def clear_body(slide, keep_ids):
    for sh in list(slide.shapes):
        if sh.shape_id not in keep_ids:
            sh._element.getparent().remove(sh._element)


def heading(slide, title, sub=None):
    text(slide, 25, 50, 670, 28, [[(title, {"bold": True})]], size=22, color=INK, name="Title")
    if sub:
        text(slide, 25, 79, 670, 20, sub, size=12.5, color=GREY, name="Subtitle")


# ------------------------------------------------------------------ slide 1
s = SL[0]
for sh in s.shapes:
    if not sh.has_text_frame:
        continue
    label = sh.text_frame.text.strip()
    value = {"Team Name :": "Hallmark",
             "Team Leader Name :": "Manav Sinh  (solo entry)",
             "Problem Statement :": "Track 1 \u2014 Coding Task Factory"}.get(label)
    if value:
        p0 = sh.text_frame.paragraphs[0]
        r = p0.add_run()
        r.text = "  " + value
        r.font.size = Pt(18)
        r.font.bold = True
        r.font.color.rgb = rgb(BLUE)
        sh.name = "Field " + label.rstrip(" :")
text(s, 470, 256, 225, 60,
     [[("A factory that turns a pinned repo into ", {}), ("proven", {"bold": True, "color": ORANGE}),
       (" new-feature coding tasks for Harbor.", {})]],
     size=12.5, color=GREY, name="Tagline")

# ------------------------------------------------------------------ slide 2  idea
s = SL[1]
clear_body(s, {64, 66})
heading(s, "Brief about the idea")
text(s, 25, 92, 330, 150, [
    [("Hallmark is a reusable factory. Point it at a repository and a pinned commit, "
      "and it produces Harbor 0.25 tasks that ask an AI agent to build a ", {}),
     ("new feature", {"bold": True, "color": BLUE}), (" that does not exist upstream yet.", {})],
    [("Every task ships only after it is ", {}), ("proven", {"bold": True, "color": ORANGE}),
     (": the untouched repo scores 0.0, the reference solution scores 1.0, and "
      "deliberately broken solutions are caught by the tests.", {})],
], size=14, spacing=10, name="Idea text")
# right: anatomy of one task
box(s, 380, 92, 315, 150, fill=TINT, radius=0.06, name="Task card")
text(s, 394, 100, 290, 18, [[("One generated task", {"bold": True})]], size=12, color=NAVY, name="Task card title")
rows = [("instruction.md", "feature spec the agent reads"),
        ("solution/", "reference patch (oracle)"),
        ("tests/", "new feature tests + 2,434 click tests"),
        ("task.toml", "pinned commit, repo, licence")]
for i, (k, v) in enumerate(rows):
    y = 124 + i * 28
    box(s, 394, y, 110, 22, fill=WHITE, line=LINE, radius=0.2,
        runs=[[(k, {"font": MONO, "bold": True})]], size=10, color=BLUE, margin=2, name="Task file")
    text(s, 512, y + 2, 178, 20, v, size=11, color=INK, anchor="m", name="Task file note")
# bottom stat band
stats = [("5", "new-feature tasks", BLUE), ("69", "feature tests written", BLUE),
         ("2,434", "regression tests per task", BLUE), ("$7.00", "total model cost", ORANGE)]
for i, (n, lab, col) in enumerate(stats):
    x = 25 + i * 172
    text(s, x, 262, 160, 48, [[(n, {"bold": True})]], size=36, color=col, name="Stat value")
    text(s, x, 310, 160, 20, lab, size=12, color=GREY, name="Stat label")
text(s, 25, 345, 670, 34,
     "Demonstrated on pallets/click 8.5.1 (commit cf19179). The same command works for another "
     "repository given a one-file profile.", size=12, color=GREY, name="Footnote")

# ------------------------------------------------------------------ slide 3  USP
s = SL[2]
clear_body(s, {72, 74})
heading(s, "Opportunity and USP",
        "Mined benchmarks reuse features that already shipped, so their solutions are public. "
        "We generate features that do not exist yet, and guard every task:")
guards = [
    ("Novelty and diversity", "New names are checked against upstream main, PRs and issues. "
                              "One feature axis per task; crowded themes rejected."),
    ("Tamper-proof verifier", "Tests and test config are restored from a root-owned snapshot. "
                              "7 reward-hack probes all score 0.0."),
    ("F2P isolation", "Every feature test fails on its own at the base commit and passes on its "
                      "own with the patch."),
    ("Spec\u2013test alignment", "A reviewer checks that every tested behaviour is in the "
                                 "instruction, and no test file is named."),
    ("Mutation testing", "Broken variants of the reference patch are graded by the tests. "
                         "Survivors are reported."),
    ("Replay mode", "Every model call is recorded, so judges re-run the whole pipeline with "
                    "no API key."),
]
cw, ch, gx, gy = 214, 118, 14, 14
for i, (t, d) in enumerate(guards):
    cx = 25 + (i % 3) * (cw + gx)
    cy = 122 + (i // 3) * (ch + gy)
    box(s, cx, cy, cw, ch, fill=TINT if i % 2 == 0 else OTINT, radius=0.08, name="Guard card")
    circle(s, cx + 12, cy + 12, 26, str(i + 1), fill=BLUE if i % 2 == 0 else ORANGE, name="Guard badge")
    text(s, cx + 46, cy + 12, cw - 56, 26, [[(t, {"bold": True})]], size=13.5, color=NAVY,
         anchor="m", name="Guard title")
    text(s, cx + 12, cy + 46, cw - 24, ch - 52, d, size=11.5, color=INK, name="Guard text")

# ------------------------------------------------------------------ slide 4  features
s = SL[3]
clear_body(s, {79, 81})
heading(s, "Features of the solution")
feats = [
    ("One command", "hallmark run --repo click --count 5; every stage resumable"),
    ("Repo-agnostic", "a repo is one profile: pinned commit, test command, avoid list"),
    ("Real feedback loop", "patch + tests iterate against the real suite in Docker"),
    ("Harbor-correct", "lint-clean, pinned deps, offline tests, LF-safe patches"),
    ("Evidence by default", "VALIDATION.md + validation_matrix.json per run"),
    ("Cost-aware", "per-stage model choice; every call's tokens and $ logged"),
]
for i, (t, d) in enumerate(feats):
    y = 92 + i * 48
    circle(s, 25, y + 4, 26, str(i + 1), fill=BLUE, name="Feature badge")
    text(s, 62, y, 300, 18, [[(t, {"bold": True})]], size=13.5, color=NAVY, name="Feature title")
    text(s, 62, y + 18, 300, 24, d, size=11, color=GREY, name="Feature text")
# right: tasks produced
box(s, 382, 92, 313, 290, fill=TINT, radius=0.05, name="Tasks panel")
text(s, 396, 100, 290, 20, [[("Tasks it produced for click 8.5.1", {"bold": True})]], size=13,
     color=NAVY, name="Tasks panel title")
tasks = [("Dynamic Choice", "types \u00b7 hard", "12", "#928"),
         ("Atomic skip_unchanged", "file I/O \u00b7 medium", "20", "#1378"),
         ("CliRunner.complete()", "testing API \u00b7 medium", "8", "#2299"),
         ("Context show_envvar", "context/help \u00b7 easy\u2013med", "16", "#2313"),
         ("%(prog)s in help", "help text \u00b7 easy", "13", "#2683")]
text(s, 640, 122, 48, 14, "F2P", size=9.5, color=GREY, bold=True, align="c", name="Tasks col head")
for i, (t, axis, f2p, iss) in enumerate(tasks):
    y = 138 + i * 48
    box(s, 396, y, 286, 40, fill=WHITE, line=LINE, radius=0.15, name="Task row")
    text(s, 406, y + 4, 220, 18, [[(t, {"bold": True})]], size=12, color=INK, name="Task name")
    text(s, 406, y + 21, 220, 15, f"{axis}  \u00b7  click issue {iss}", size=9.5, color=GREY, name="Task meta")
    circle(s, 648, y + 7, 26, f2p, fill=ORANGE, size=10.5, name="Task f2p")

# ------------------------------------------------------------------ slide 5  process flow
s = SL[4]
clear_body(s, {86, 88})
heading(s, "Process flow")
box(s, 25, 90, 250, 24, fill=WHITE, line=BLUE, radius=0.3,
    runs=[[("in: ", {"bold": True}), ("repos/click.toml  (pinned commit)", {"font": MONO, "size": 9.5})]],
    size=10.5, color=NAVY, margin=4, name="Input pill")
stages = [("Ingest", "clone at pinned commit, build repo map"),
          ("Ideate", "taxonomy axes + novelty gate"),
          ("Implement", "patch + tests, Docker repair loop"),
          ("Specify", "instruction.md + alignment review"),
          ("Package", "Harbor task dir, pinned image"),
          ("Validate", "lint, nop, oracle \u00d73, F2P isolation, tamper, mutation"),
          ("Harden", "kill surviving mutants, then re-validate"),
          ("Report", "VALIDATION.md + matrix")]
bw, gap, by, bh = 74, 10.4, 132, 44
xs = [25 + i * (bw + gap) for i in range(len(stages))]
arrow(s, 60, 114, 60, by, color=BLUE, name="Flow arrow")
for i, (t, d) in enumerate(stages):
    x = xs[i]
    hot = t in ("Ideate", "Validate", "Harden")
    box(s, x, by, bw, bh, fill=NAVY if not hot else BLUE, radius=0.18,
        runs=[[(f"{i+1}  ", {"color": ORANGE, "bold": True}), (t, {"bold": True})]], size=11,
        color=WHITE, margin=2, name="Stage")
    text(s, x, by + bh + 6, bw, 46, d, size=9, color=GREY, align="c", name="Stage note")
    if i < len(stages) - 1:
        arrow(s, x + bw + 1, by + bh / 2, xs[i + 1] - 1, by + bh / 2, color=GREY, name="Flow arrow")
# branches
br = [(1, "\u2717  rejected: bug fix, duplicate axis, crowded theme, exists upstream", OTINT, ORANGE),
      (2, "\u21ba  repair: up to 4 rounds until F2P fails at base and passes with patch", TINT, BLUE),
      (5, "\u2717  discarded: any gate fails (nop \u2260 0.0, oracle \u2260 1.0, a reward hack scores)", OTINT, ORANGE)]
bry = 262
for idx, label, fill, col in br:
    cx = xs[idx] + bw / 2
    x, w = {1: (25, 185), 2: (222, 185), 5: (470, 225)}[idx]
    arrow(s, cx, by + bh + 54, cx, bry, color=col, name="Branch arrow")
    box(s, x, bry, w, 50, fill=fill, line=col, radius=0.15, runs=label, size=10, color=INK,
        align="l", margin=7, name="Branch box")
box(s, 25, 336, 670, 40, fill=TINT, radius=0.2,
    runs=[[("out: ", {"bold": True, "color": BLUE}),
           ("tasks/<id>/", {"font": MONO, "bold": True, "size": 10.5}),
           ("  Harbor packages     ", {}),
           ("evidence/VALIDATION.md", {"font": MONO, "bold": True, "size": 10.5}),
           ("  proof     ", {}),
           ("runs/<id>/", {"font": MONO, "bold": True, "size": 10.5}),
           ("  logs, cost, replay cache", {})]],
    size=11.5, color=NAVY, margin=8, name="Output bar")

# ------------------------------------------------------------------ slide 6  wireframes
s = SL[5]
clear_body(s, {93, 95})
heading(s, "Wireframes", "What the operator sees: the CLI run, and the evidence report it writes.")
# terminal window
tx, ty, tw, th = 25, 104, 330, 272
box(s, tx, ty, tw, th, fill="111827", radius=0.04, name="Terminal window")
for i, c in enumerate(("EF5B5B", "F2B33D", "3DBE6B")):
    box(s, tx + 10 + i * 13, ty + 9, 8, 8, fill=c, shape=MSO_SHAPE.OVAL, name="Window dot")
text(s, tx + 60, ty + 5, 200, 14, "terminal", size=9, color="9CA3AF", name="Terminal label")
G, W_, D_, O_ = "7EE2A8", "E5E7EB", "9CA3AF", "F6B26B"
term = [
    [("$ hallmark run --repo click \\", {"color": W_})],
    [("    --seed F1 F2 F3 F4 F6 --run-id click-851-v1", {"color": W_})],
    [("run click-851-v1 repo=click@8.5.1", {"color": D_})],
    [("== ingest     ", {"color": O_}), ("repo map built", {"color": D_})],
    [("== ideate     ", {"color": O_}), ("5 accepted, novelty ok", {"color": G})],
    [("== implement  ", {"color": O_}), ("atomic-file: 2 repairs", {"color": D_})],
    [("== specify    ", {"color": O_}), ("5 drafts, aligned", {"color": G})],
    [("== package    ", {"color": O_}), ("tasks/click-* (5)", {"color": D_})],
    [("== validate   ", {"color": O_}), ("nop 0.0  oracle 1.0", {"color": G})],
    [("== harden     ", {"color": O_}), ("+8 tests, 17 equivalent", {"color": G})],
    [("== validate   ", {"color": O_}), ("5/5 PASS  oracle 15/15  hacks 0/35", {"color": G})],
    [("== report     ", {"color": O_}), ("evidence/VALIDATION.md", {"color": D_})],
    [("llm totals: ", {"color": D_}), ("$7.00", {"color": W_, "bold": True}), (" \u00b7 ~22 min", {"color": D_})],
]
text(s, tx + 12, ty + 28, tw - 20, th - 34, term, size=9.5, font=MONO, color=W_, spacing=2.5,
     name="Terminal text")
# report window
rx, ry, rw, rh = 370, 104, 325, 272
box(s, rx, ry, rw, rh, fill=WHITE, line=LINE, radius=0.04, name="Report window")
box(s, rx, ry, rw, 22, fill=TINT, shape=MSO_SHAPE.RECTANGLE, name="Report tab bar")
text(s, rx + 10, ry + 4, 250, 14, [[("evidence/VALIDATION.md", {"font": MONO})]], size=9, color=NAVY,
     name="Report tab")
text(s, rx + 12, ry + 30, rw - 24, 20, [[("Validation evidence", {"bold": True})]], size=14, color=INK,
     name="Report heading")
text(s, rx + 12, ry + 50, rw - 24, 14, "5 task packages \u00b7 one row per task", size=9.5,
     color=GREY, name="Report sub")
tbl = s.shapes.add_table(4, 5, Pt(rx + 12), Pt(ry + 72), Pt(rw - 24), Pt(88)).table
s.shapes[-1].name = "Report mock table"
hdr = ["task", "nop", "oracle \u00d73", "mutants", "verdict"]
body = [["atomic-file", "0.0", "1 / 1 / 1", "32/40", "PASS"],
        ["prog-in-help", "0.0", "1 / 1 / 1", "10/11", "PASS"],
        ["\u2026", "", "", "", ""]]
widths = [100, 34, 62, 50, 55]
for j, wdt in enumerate(widths):
    tbl.columns[j].width = Pt(wdt)
for i, row in enumerate([hdr] + body):
    for j, val in enumerate(row):
        cell = tbl.cell(i, j)
        cell.margin_left = cell.margin_right = Pt(4)
        cell.margin_top = cell.margin_bottom = Pt(2)
        cell.fill.solid()
        cell.fill.fore_color.rgb = rgb(NAVY if i == 0 else (WHITE if i % 2 else "F5F8FC"))
        tf = cell.text_frame
        tf.paragraphs[0].text = ""
        r = tf.paragraphs[0].add_run()
        r.text = val
        r.font.size = Pt(9)
        r.font.name = MONO if (j == 0 and i > 0) else FONT
        r.font.bold = i == 0 or val == "PASS"
        r.font.color.rgb = rgb(WHITE if i == 0 else (GREEN if val == "PASS" else INK))
checks = ["[x] f2p_fail_individually_at_base", "[x] oracle_stable  [x] nop_trial_clean",
          "[x] instruction_no_test_leak  [x] tamper_probes_score_0"]
text(s, rx + 12, ry + 196, rw - 24, 60, [[(c, {"font": MONO})] for c in checks], size=8.5,
     color=GREEN, spacing=3, name="Report checklist")
text(s, rx + 12, ry + 250, rw - 24, 14, "Excerpt of the real report for run click-851-v1 (task names shortened).",
     size=8.5, color=GREY, name="Report caption")

# ------------------------------------------------------------------ slide 7  architecture
s = SL[6]
clear_body(s, {100, 102})
heading(s, "Architecture")
# inputs
text(s, 25, 86, 120, 16, [[("INPUTS", {"bold": True})]], size=10, color=GREY, name="Col label")
ins = [("repos/<name>.toml", "repo profile"), ("feature catalogue", "optional seeds"),
       ("GitHub upstream", "main + PRs + issues")]
for i, (a, b) in enumerate(ins):
    y = 106 + i * 62
    box(s, 25, y, 120, 52, fill=OTINT, line=ORANGE, radius=0.12,
        runs=[[(a, {"bold": True})], [(b, {"size": 9.5, "color": GREY})]], size=10.5, color=INK,
        margin=4, name="Input box")
# core
cx, cy, cw2, chh = 162, 86, 396, 238
box(s, cx, cy, cw2, chh, fill="F7F9FC", line=LINE, radius=0.03, name="Core frame")
text(s, cx + 10, cy + 6, 300, 16, [[("hallmark", {"bold": True, "font": MONO}),
                                     ("  (Python package)", {"color": GREY})]], size=11, color=NAVY,
     name="Core label")
box(s, cx + 10, cy + 26, cw2 - 20, 26, fill=NAVY, radius=0.2,
    runs=[[("CLI + run config", {"bold": True}), ("   runs/<id>/  state, log, resume", {"size": 10})]],
    size=11, color=WHITE, margin=3, name="CLI layer")
mods = [("Stages", ["ingest", "ideate \u00b7 novelty", "taxonomy \u00b7 diversity", "implement", "specify \u00b7 harden"], BLUE),
        ("Packaging", ["Dockerfile tmpl", "solve.sh tmpl", "test.sh tmpl", "task.toml"], BLUE),
        ("Validation", ["docker fast path", "harbor runner", "mutation engine", "report"], BLUE)]
mw = (cw2 - 20 - 2 * 8) / 3
for i, (t, items, col) in enumerate(mods):
    x = cx + 10 + i * (mw + 8)
    box(s, x, cy + 60, mw, 120, fill=WHITE, line=LINE, radius=0.06, name="Module box")
    text(s, x + 8, cy + 66, mw - 16, 16, [[(t, {"bold": True})]], size=11.5, color=col, name="Module title")
    text(s, x + 8, cy + 84, mw - 16, 92, [[("\u2022 " + it, {})] for it in items], size=10,
         color=INK, spacing=1.5, name="Module items")
box(s, cx + 10, cy + 188, cw2 - 20, 42, fill=TINT, radius=0.12,
    runs=[[("LLM layer  ", {"bold": True, "color": NAVY}),
           ("claude-code \u00b7 anthropic \u00b7 replay", {"font": MONO, "size": 9.5})],
          [("record/replay cache: every live call stored, replay serves it", {"size": 9.5, "color": GREY})]],
    size=11, color=INK, margin=4, name="LLM layer")
# outputs
text(s, 575, 86, 120, 16, [[("OUTPUTS", {"bold": True})]], size=10, color=GREY, name="Col label")
outs = [("tasks/<id>/", "Harbor 0.25 packages"), ("evidence/", "VALIDATION.md, matrix"),
        ("runs/<id>/", "log, cost, llm_cache")]
for i, (a, b) in enumerate(outs):
    y = 106 + i * 62
    box(s, 575, y, 120, 52, fill=TINT, line=BLUE, radius=0.12,
        runs=[[(a, {"bold": True, "font": MONO, "size": 10})], [(b, {"size": 9.5, "color": GREY})]],
        size=10.5, color=INK, margin=4, name="Output box")
for i in range(3):
    arrow(s, 146, 132 + i * 62, cx - 1, 132 + i * 62, color=ORANGE, name="In arrow")
    arrow(s, cx + cw2 + 1, 132 + i * 62, 574, 132 + i * 62, color=BLUE, name="Out arrow")
# runtime band
box(s, 25, 336, 670, 40, fill=NAVY, radius=0.2,
    runs=[[("Runtimes   ", {"bold": True, "color": ORANGE}),
           ("Docker  \u00b7  Harbor 0.25  \u00b7  Claude Code CLI (headless) / Anthropic API  \u00b7  git + gh CLI", {})]],
    size=12, color=WHITE, margin=8, name="Runtime band")
arrow(s, 360, cy + chh + 1, 360, 335, color=GREY, name="Down arrow")

# ------------------------------------------------------------------ slide 8  technologies
s = SL[7]
clear_body(s, {107, 109})
heading(s, "Technologies used")
techs = [("Py", "Python 3.11+", "the pipeline; packaged with uv", BLUE),
         ("H", "Harbor 0.25", "task format, nop/oracle agents, lint", BLUE),
         ("D", "Docker", "pinned python:3.12-slim images; offline tests", BLUE),
         ("pt", "pytest", "F2P / P2P grading via JUnit XML", BLUE),
         ("O", "Claude Opus 5.5", "implement, specify, harden", ORANGE),
         ("S", "Claude Sonnet 5.5", "ideate + review stages", ORANGE),
         ("cc", "Claude Code (headless)", "claude -p backend; Anthropic API as alternative", ORANGE),
         ("gh", "git + GitHub CLI", "pinned clone; novelty search over PRs and issues", BLUE)]
tw_, th_, g = 158, 128, 12
for i, (ic, t, d, col) in enumerate(techs):
    x = 25 + (i % 4) * (tw_ + g)
    y = 96 + (i // 4) * (th_ + g)
    box(s, x, y, tw_, th_, fill=TINT if col == BLUE else OTINT, radius=0.08, name="Tech tile")
    circle(s, x + 12, y + 12, 34, ic, fill=col, size=12, name="Tech icon")
    text(s, x + 12, y + 54, tw_ - 24, 20, [[(t, {"bold": True})]], size=13, color=NAVY, name="Tech name")
    text(s, x + 12, y + 76, tw_ - 24, 46, d, size=11, color=INK, name="Tech role")
text(s, 25, 372, 670, 16, "Built with Claude Code as the coding assistant; all code reviewed by the team.",
     size=10, color=GREY, name="Tech footnote")

# ------------------------------------------------------------------ slide 9  cost
s = SL[8]
clear_body(s, {114, 116})
heading(s, "Implementation cost", "Measured on the live run click-851-v1 (5 tasks for pallets/click 8.5.1).")
cost = [("$7.00", "total model cost", ORANGE), ("~$1.40", "per generated task", ORANGE),
        ("~22 min", "generation wall time", BLUE), ("$0", "to re-run in replay mode", BLUE)]
for i, (v, l, col) in enumerate(cost):
    x = 25 + i * 170
    box(s, x, 108, 160, 96, fill=OTINT if col == ORANGE else TINT, radius=0.08, name="Cost tile")
    text(s, x + 12, 118, 140, 46, [[(v, {"bold": True})]], size=32, color=col, name="Cost value")
    text(s, x + 12, 166, 140, 30, l, size=12, color=INK, name="Cost label")
# model mix + repair rounds (native chart)
text(s, 25, 222, 320, 18, [[("Where the model budget goes", {"bold": True})]], size=13, color=NAVY,
     name="Mix title")
mix = [("Sonnet 5.5", "ideate, review", "cheaper model for breadth and checks"),
       ("Opus 5.5", "implement, specify", "stronger model where code must be right")]
for i, (m, st, why) in enumerate(mix):
    y = 246 + i * 50
    circle(s, 25, y + 4, 30, m[0], fill=BLUE if i == 0 else ORANGE, size=12, name="Model badge")
    text(s, 64, y, 285, 18, [[(m, {"bold": True}), ("  \u00b7  " + st, {"color": GREY})]], size=12.5,
         color=INK, name="Model line")
    text(s, 64, y + 18, 285, 18, why, size=11, color=GREY, name="Model why")
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
cd = CategoryChartData()
cd.categories = ["dynamic-choice", "atomic-file", "clirunner", "show-envvar", "prog-subst"]
cd.add_series("Repair rounds", (0, 2, 0, 0, 1))
gf = s.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Pt(372), Pt(218), Pt(323), Pt(160), cd)
gf.name = "Repair rounds chart"
ch_ = gf.chart
ch_.has_legend = False
ch_.has_title = True
ch_.chart_title.text_frame.text = "Repair rounds needed per task (max 4)"
tr = ch_.chart_title.text_frame.paragraphs[0].runs[0].font
tr.size, tr.bold, tr.name = Pt(11), True, FONT
tr.color.rgb = rgb(NAVY)
plot = ch_.plots[0]
plot.gap_width = 60
plot.has_data_labels = True
dl = plot.data_labels
dl.font.size, dl.font.name = Pt(10), FONT
dl.font.color.rgb = rgb(INK)
dl.position = XL_LABEL_POSITION.OUTSIDE_END
plot.series[0].format.fill.solid()
plot.series[0].format.fill.fore_color.rgb = rgb(BLUE)
ca = ch_.category_axis
ca.tick_labels.font.size, ca.tick_labels.font.name = Pt(9.5), FONT
ca.tick_labels.font.color.rgb = rgb(GREY)
ca.format.line.color.rgb = rgb(LINE)
ca.reverse_order = True
va = ch_.value_axis
va.visible = False
va.has_major_gridlines = False
va.maximum_scale, va.minimum_scale = 4, 0

# ------------------------------------------------------------------ slide 10  deliverables + results
s = SL[9]
clear_body(s, {121, 123})
heading(s, "Deliverables and results")
dels = ["Source code: hallmark pipeline", "README with setup + replay quickstart",
        "5 Harbor 0.25 task packages", "evidence/VALIDATION.md + matrix", "Technical explanation",
        "Demo video", "This deck"]
box(s, 25, 90, 190, 288, fill=TINT, radius=0.05, name="Deliverables panel")
text(s, 37, 98, 170, 18, [[("Deliverables", {"bold": True})]], size=13, color=NAVY, name="Deliverables title")
for i, d in enumerate(dels):
    y = 124 + i * 36
    circle(s, 37, y + 3, 20, "\u2713", fill=GREEN, size=10, name="Check badge")
    text(s, 64, y, 146, 32, d, size=11, color=INK, anchor="m", name="Deliverable")
# results table
cols = ["Task", "F2P", "nop", "oracle", "mutants killed*", "verdict"]
rows_ = [["click-dynamic-choice-from-context", "12", "0.0", "1.0", "10/13", "PASS"],
         ["click-atomic-file-skip-unchanged", "20", "0.0", "1.0", "32/40", "PASS"],
         ["click-clirunner-complete-helper", "8", "0.0", "1.0", "1/2", "PASS"],
         ["click-context-show-envvar", "16", "0.0", "1.0", "8/13", "PASS"],
         ["click-prog-substitution-in-help", "13", "0.0", "1.0", "10/11", "PASS"]]
gf = s.shapes.add_table(6, 6, Pt(230), Pt(90), Pt(465), Pt(200))
gf.name = "Results table"
t = gf.table
for j, wdt in enumerate([186, 32, 54, 54, 74, 65]):
    t.columns[j].width = Pt(wdt)
for i, row in enumerate([cols] + rows_):
    t.rows[i].height = Pt(30 if i else 26)
    for j, val in enumerate(row):
        cell = t.cell(i, j)
        cell.margin_left = cell.margin_right = Pt(5)
        cell.margin_top = cell.margin_bottom = Pt(2)
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        cell.fill.solid()
        cell.fill.fore_color.rgb = rgb(NAVY if i == 0 else (WHITE if i % 2 else "F5F8FC"))
        p0 = cell.text_frame.paragraphs[0]
        p0.text = ""
        p0.alignment = PP_ALIGN.LEFT if j == 0 else PP_ALIGN.CENTER
        r = p0.add_run()
        r.text = val
        r.font.name = MONO if (j == 0 and i) else FONT
        r.font.size = Pt(8.5 if (j == 0 and i) else 10.5)
        r.font.bold = i == 0 or val in ("0.0", "1.0", "PASS")
        pend = val == "[pending]"
        r.font.color.rgb = rgb(WHITE if i == 0 else (ORANGE if pend else (GREEN if val in ("0.0", "1.0", "PASS") else INK)))
text(s, 230, 280, 465, 44, [
    [("Pass rule: ", {"bold": True}), ("nop 0.0 and oracle 1.0 in all three attempts; click's 2,434 existing tests "
                                         "run as pass-to-pass, so any regression scores 0. ", {}),
     ("*", {"bold": True}), ("Raw kills. All 18 survivors are reviewed in the evidence: 17 only touch "
                             "docstrings, annotations or redundant code; 1 is left open.", {})]],
    size=9.5, color=GREY, name="Results note")
stats2 = [("69", "feature tests"), ("15 / 15", "oracle runs at 1.0"), ("0 / 35", "reward hacks that scored"),
          ("61 / 62", "non-equiv. mutants killed")]
for i, (v, l) in enumerate(stats2):
    x = 230 + i * 118
    text(s, x, 326, 114, 30, [[(v, {"bold": True})]], size=22, color=BLUE, name="Result stat value")
    text(s, x, 356, 114, 18, l, size=9.5, color=GREY, name="Result stat label")

# ------------------------------------------------------------------ slide 11  thank you
s = SL[10]
text(s, 81, 352, 330, 40, [
    [("github.com/manav-Mnv/hallmark-tasks", {"bold": True})],
    [("Hallmark \u00b7 Manav Sinh \u00b7 Track 1: Coding Task Factory", {"size": 10.5, "color": "D6DCE5"})]],
    size=14, color=WHITE, name="Links")

prs.save(OUT)
print("saved", OUT)
