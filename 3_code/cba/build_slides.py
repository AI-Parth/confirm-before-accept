"""Fill the course slide template (Project_Presentation_Template.pptx) — six slides, titles and
layout kept exactly — with the project content. Results slide reads results/slide_results.json.

python build_slides.py   ->  ../slides/CBA_slides.pptx
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

import config

ROOT = config.ROOT.parent
TEMPLATE = ROOT / "Project_Presentation_Template.pptx"
OUT = ROOT / "slides" / "CBA_slides.pptx"
GROUP = json.loads((ROOT / "group.json").read_text()) if (ROOT / "group.json").exists() else {}

INK = RGBColor(0x1F, 0x29, 0x37)
MUTED = RGBColor(0x4B, 0x55, 0x63)
ACCENT = RGBColor(0x6B, 0x21, 0xA8)
CODE_BG = RGBColor(0xF3, 0xF4, 0xF6)


def body(slide):
    """The template's large text box under the title (not the title, not the slide number)."""
    cands = [s for s in slide.shapes if s.has_text_frame and s.top is not None and s.top > Inches(1)
             and s.height > Inches(2)]
    return cands[0]


def set_paras(shape, paras, size=16, space=6):
    """paras: list of str or (str, dict(bold, color, size, level, italic, font))."""
    tf = shape.text_frame
    tf.word_wrap = True
    first = True
    # remove all but the first paragraph
    for p in list(tf.paragraphs)[1:]:
        p._p.getparent().remove(p._p)
    for item in paras:
        text, opt = (item, {}) if isinstance(item, str) else item
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        if first:
            for r in list(p.runs):
                r._r.getparent().remove(r._r)
            # the template's first paragraph carries its own bullet override (a small "o");
            # drop it so every bullet inherits the layout's style like the added paragraphs
            pPr = p._p.find(qn("a:pPr"))
            if pPr is not None:
                p._p.remove(pPr)
        first = False
        p.level = opt.get("level", 0)
        p.space_after = Pt(opt.get("space", space))
        p.line_spacing = opt.get("ls", 1.0)   # template default ~1.5 overflows the body boxes
        # **bold** inline segments
        for k, seg in enumerate(re.split(r"(\*\*[^*]+\*\*)", text)):
            if not seg:
                continue
            r = p.add_run()
            r.text = seg.strip("*") if seg.startswith("**") else seg
            r.font.size = Pt(opt.get("size", size))
            r.font.bold = opt.get("bold", False) or seg.startswith("**")
            r.font.italic = opt.get("italic", False)
            r.font.color.rgb = opt.get("color", INK)
            if opt.get("font"):
                r.font.name = opt["font"]


def resize(shape, x, y, w, h):
    shape.left, shape.top, shape.width, shape.height = Inches(x), Inches(y), Inches(w), Inches(h)


def add_text(slide, x, y, w, h, paras, size=14):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    set_paras(tb, paras, size=size)
    return tb


def add_table(slide, x, y, w, rows, col_w, size=12, header_size=12):
    shp = slide.shapes.add_table(len(rows), len(rows[0]), Inches(x), Inches(y), Inches(w), Inches(0.3 * len(rows)))
    t = shp.table
    for j, cw in enumerate(col_w):
        t.columns[j].width = Inches(cw)
    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            c = t.cell(i, j)
            c.text = ""
            p = c.text_frame.paragraphs[0]
            r = p.add_run()
            r.text = str(val)
            r.font.size = Pt(header_size if i == 0 else size)
            r.font.bold = i == 0
            r.font.color.rgb = INK if i else RGBColor(0xFF, 0xFF, 0xFF)
            c.margin_top = c.margin_bottom = Inches(0.03)
    return shp


def code_from_simulate():
    src = (config.ROOT / "simulate.py").read_text(encoding="utf-8")
    m = re.search(r"(def cba\(.*?\n)(?=\n\n# =)", src, re.S)
    code = m.group(1).rstrip()
    code = re.sub(r'    """.*?"""\n', "", code, flags=re.S)   # docstring is on the slide as prose
    code = "\n".join(re.sub(r"\s+#.*$", "", ln) for ln in code.splitlines())   # inline comments wrap on the slide
    return code


def main():
    prs = Presentation(str(TEMPLATE))
    s1, s2, s3, s4, s5, s6 = prs.slides

    # ---------------------------------------------------------------- 1 title
    title = [s for s in s1.shapes if s.has_text_frame and s.top is not None and s.top < Inches(3.5)][0]
    set_paras(title, [("Confirm-Before-Accept: Fixing Draft-Agreement Routing for Small Reasoning Models",
                       dict(size=30, bold=True))])
    # the template centres a 1.25"-tall box, so a 2-3 line title grows upward into the "AI60213" line
    from pptx.enum.text import MSO_ANCHOR
    resize(title, 1.0, 2.35, 11.3, 1.6)
    title.text_frame.vertical_anchor = MSO_ANCHOR.TOP
    sub = [s for s in s1.shapes if s.has_text_frame and s.top is not None and Inches(3.5) < s.top < Inches(6.5)][0]
    set_paras(sub, [f"Group Number: {GROUP.get('group', '')}",
                    f"Names: {GROUP.get('names', '')}",
                    f"Roll Numbers: {GROUP.get('rolls', '')}"], size=18)

    # ---------------------------------------------------------------- 2 problem statement
    b = body(s2)
    resize(b, 0.93, 1.25, 7.0, 5.6)
    set_paras(b, [
        ("**Setting.** Hybrid reasoning models (Qwen3) answer with or without a thinking phase. "
         "Thinking is accurate but costly; DART routes to thinking only when two cheap NoThink drafts disagree.", {}),
        ("**Input:** a math question q (MATH-500).", dict(level=0)),
        ("**Process:** 2 NoThink drafts → answers a₁, a₂ → if they agree, confirm the agreed answer with a short "
         "thinking prefix of b tokens → else think.", {}),
        ("**Output:** an answer and its cost (all generated tokens: drafts, thinking, answer, probes).", {}),
        ("**Objective:** accuracy vs. expected generated tokens (Pareto frontier).", {}),
        ("**Problem.** On MATH-500 DART is 7.5 points below always-think at Qwen3-1.7B (2.0 at 0.6B). "
         "The loss is exactly the false accepts:", {}),
        ("Acc(DART) − Acc(AT) = P(A, D, ¬T) − P(A, ¬D, T)", dict(bold=True, color=ACCENT, size=17)),
        ("A = drafts agree, D = draft correct, T = thinking correct. Same-mode drafts fail together "
         "(N-version programming), so agreement is weak evidence.", dict(size=14, color=MUTED)),
    ], size=16)
    add_text(s2, 8.3, 1.35, 4.6, 5.4, [
        ("Data pipeline", dict(bold=True, size=16)),
        ("MATH-500 = test set (never used for tuning).", dict(size=13)),
        ("Calibration: 300 MATH-test problems not in MATH-500, stratified by level; 150 = pilot.", dict(size=13)),
        ("Generate once → JSONL caches:", dict(size=13)),
        ("6 NoThink drafts / question (T=0.6, top-p 0.95)", dict(size=13, level=1)),
        ("1 greedy thinking trace (cap 8,192)", dict(size=13, level=1)),
        ("trial-answer probes at b ∈ {128 … 6144}", dict(size=13, level=1)),
        ("Every method = pure function over the caches → identical samples for all methods.", dict(size=13)),
        ("One answer-equivalence function for agreement, confirmation and grading.", dict(size=13)),
    ])

    # ---------------------------------------------------------------- 3 architecture
    b = body(s3)
    resize(b, 0.93, 6.3, 11.9, 0.9)
    set_paras(b, [("CBA turns an agreed draft into a hypothesis that thinking must independently reproduce before it is "
                   "accepted. One parameter b: b = 0 is exactly DART, b = L is exactly always-think, so the worst case "
                   "interpolates two known methods.", dict(size=14))])
    s3.shapes.add_picture(str(config.RESULTS_DIR / "fig_architecture.png"), Inches(1.0), Inches(1.05),
                          height=Inches(5.15))

    # ---------------------------------------------------------------- 4 contribution code
    b = body(s4)
    resize(b, 8.15, 1.25, 4.8, 5.6)
    set_paras(b, [
        ("**simulate.py: cba()**, the policy evaluated offline over cached generations.", dict(size=14)),
        ("Blind: the probed trace never saw the drafts. Informed: the trace was prefilled with "
         "“A quick attempt gave the answer X. Let me verify…”.", dict(size=13)),
        ("**gen_probes.py** builds each probe from the stored thinking token ids:", dict(size=13)),
        ("prompt + think_ids[:b′] + “</think> The final answer is \\boxed{”", dict(size=12, font="Courier New")),
        ("b′ = b cut back to a newline / sentence end (≤ 64 tokens); greedy, 32 tokens.", dict(size=13)),
        ("**Verified:** unit test checks both identities of the method exactly on 2,000 synthetic questions.",
         dict(size=13)),
    ], size=14)
    code = code_from_simulate()
    tb = s4.shapes.add_textbox(Inches(0.6), Inches(1.2), Inches(7.35), Inches(5.75))
    tb.fill.solid()
    tb.fill.fore_color.rgb = CODE_BG
    set_paras(tb, [(line if line else " ", dict(size=10.5, font="Courier New", space=0)) for line in code.splitlines()])

    # ---------------------------------------------------------------- 5 benchmarks
    b = body(s5)
    resize(b, 8.35, 1.25, 4.6, 5.6)
    set_paras(b, [
        ("**Metrics**", dict(size=14)),
        ("Accuracy; mean generated tokens per question (all calls); think-token reduction", dict(size=12)),
        ("Accept rate, π₀ = P(D | A); four-cell (D, T) counts on accepts", dict(size=12)),
        ("u(b) = P(confirm | right draft), v(b) = P(confirm | wrong draft)", dict(size=12)),
        ("**Statistics**", dict(size=14)),
        ("Exact McNemar (CBA vs DART, vs AT); bootstrap 95% CI", dict(size=12)),
        ("Mean ± sd over 3 draft-seed pairs", dict(size=12)),
        ("b, τ and fixed-budget b chosen on calibration only", dict(size=12)),
    ], size=12)
    rows = [["Baseline", "Rule"],
            ["Always-think (AT)", "Return the full thinking answer"],
            ["NoThink / majority K=3, 5", "One draft / most common draft answer"],
            ["DART (K=2), K=3 unanimity", "Accept if drafts agree, else think"],
            ["Confidence gate (PAC-style)", "Agree and min answer-token prob ≥ τ"],
            ["Fixed budget (s1-style)", "Trial answer at b for every question"],
            ["DEER-style", "Exit when trial answer prob > 0.95"],
            ["Dynasor-style", "Exit when 3 consecutive probes agree"],
            ["CBA blind / sequential", "Ours"],
            ["CBA informed", "Ablation: prefix sees the draft"]]
    tbl = add_table(s5, 0.6, 1.3, 7.5, rows, [3.0, 4.5], size=12)
    for j in range(2):
        tbl.table.cell(0, j).fill.solid()
        tbl.table.cell(0, j).fill.fore_color.rgb = RGBColor(0x37, 0x41, 0x51)

    # ---------------------------------------------------------------- 6 results
    b = body(s6)
    res_p = config.RESULTS_DIR / "slide_results.json"
    if res_p.exists():
        R = json.loads(res_p.read_text(encoding="utf-8"))
        resize(b, 7.2, 1.2, 5.75, 5.75)
        set_paras(b, [(t, dict(size=R.get("size", 13))) for t in R["bullets"]], size=13)
        y = 1.2
        for img in R["images"]:
            pic = s6.shapes.add_picture(str(config.RESULTS_DIR / img["file"]), Inches(0.5), Inches(y),
                                        width=Inches(img.get("w", 6.5)))
            y += pic.height / 914400 + 0.1
    else:
        set_paras(b, ["Results pending."])

    OUT.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(OUT))
    print(OUT)


if __name__ == "__main__":
    main()
