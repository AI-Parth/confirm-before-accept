"""Answer extraction and equivalence. ONE function (is_equiv) is used for draft agreement,
confirmation and grading.

Normaliser follows the Hendrycks MATH `strip_string` with additions (\\text{} unwrapping,
thousands separators, trailing zeros, choice letters), plus a sympy numeric fallback.
DART's answer_extraction.py was reviewed and not reused: it falls back to the last number
in the text when no \\boxed{} exists (so two unboxed drafts can 'agree'), and has no
interval/tuple/\\text handling. See DEVIATIONS.md.
"""
from __future__ import annotations

import random
import re
from functools import lru_cache
from typing import Optional

# ----------------------------------------------------------------------------- extraction

_BOX_RE = re.compile(r"\\(?:boxed|fbox)\s*\{")


def _match_brace(text: str, start: int) -> Optional[int]:
    """Given text[start] is just after an opening '{', return index of matching '}' or None."""
    depth = 1
    i = start
    while i < len(text):
        c = text[i]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return None


def last_boxed(text: Optional[str]) -> Optional[str]:
    """Content of the last complete \\boxed{...} (or \\fbox{...}) in text, else None."""
    if not text:
        return None
    result = None
    for m in _BOX_RE.finditer(text):
        end = _match_brace(text, m.end())
        if end is not None:
            result = text[m.end():end]
    if result is None:
        # '\boxed 5' form (no braces)
        m = list(re.finditer(r"\\boxed\s+([^\s$]+)", text))
        if m:
            result = m[-1].group(1)
    return result.strip() if result is not None else None


def extract_answer(text: Optional[str]) -> Optional[str]:
    """Final answer of a draft / thinking response: last \\boxed{...} in the answer text."""
    return last_boxed(text)


def extract_probe_answer(continuation: Optional[str]) -> Optional[str]:
    """Probe prompt ends with '\\boxed{'; the continuation is read up to the matching '}'.
    If the brace never closes within the token cap, the whole continuation is returned
    (it will usually fail to match anything, which is the conservative outcome)."""
    if continuation is None:
        return None
    end = _match_brace(continuation, 0)
    ans = continuation[:end] if end is not None else continuation
    ans = ans.strip()
    return ans or None


# ----------------------------------------------------------------------------- normalisation

def _fix_fracs(s: str) -> str:
    subs = s.split("\\frac")
    out = subs[0]
    for sub in subs[1:]:
        out += "\\frac"
        if sub and sub[0] == "{":
            out += sub
        else:
            if len(sub) < 2:
                return s
            a, b = sub[0], sub[1]
            if b != "{":
                out += "{" + a + "}{" + b + "}" + sub[2:]
            else:
                out += "{" + a + "}" + b + sub[2:]
    return out


def _fix_a_slash_b(s: str) -> str:
    m = re.fullmatch(r"(-?\d+)/(\d+)", s)
    if m:
        a, b = m.groups()
        neg = a.startswith("-")
        return ("-" if neg else "") + "\\frac{" + a.lstrip("-") + "}{" + b + "}"
    return s


def _fix_sqrt(s: str) -> str:
    return re.sub(r"\\sqrt(\w)", r"\\sqrt{\1}", s)


def _unwrap_command(s: str, cmd: str) -> str:
    """Replace \\cmd{X} with X, handling nested braces."""
    pat = "\\" + cmd + "{"
    while True:
        i = s.find(pat)
        if i < 0:
            return s
        j = _match_brace(s, i + len(pat))
        if j is None:
            return s
        s = s[:i] + s[i + len(pat):j] + s[j + 1:]


_UNIT_WORDS = (
    r"(?:units?|cm|centimeters?|m|meters?|km|kilometers?|inch(?:es)?|in|feet|foot|ft|yards?|miles?|"
    r"mph|seconds?|sec|minutes?|min|hours?|hrs?|days?|weeks?|months?|years?|degrees?|"
    r"dollars?|cents?|square|sq|cubic|pounds?|lbs?|ounces?|oz|grams?|g|kg|liters?|ml|people|"
    r"students?|ways|points?|percent)"
)


def normalize(ans: Optional[str]) -> Optional[str]:
    if ans is None:
        return None
    s = str(ans).strip()
    s = s.replace("\n", "").replace("\\!", "")
    s = s.replace("\\\\", "\\")
    s = s.replace("tfrac", "frac").replace("dfrac", "frac")
    s = s.replace("\\left", "").replace("\\right", "")
    s = s.replace("\\displaystyle", "")
    for sp in ("\\,", "\\;", "\\:", "\\ ", "~"):
        s = s.replace(sp, " ")
    # degrees, percent, dollars
    s = s.replace("^{\\circ}", "").replace("^\\circ", "").replace("°", "")
    s = s.replace("\\%", "").replace("%", "")
    s = s.replace("\\$", "").replace("$", "")
    # units given as \text{ cm} / \mbox{ cm} after a value
    units = r"(?:\s*" + _UNIT_WORDS + r")+"
    s = re.sub(r"\\(?:text|mbox|textbf|mathrm)\{" + units + r"(?:\^?\{?[23]\}?)?\s*\}(?:\^?\{?[23]\}?)?", "", s)
    s = re.sub(r"(?<=\d)\s+" + _UNIT_WORDS + r"(?:\s+" + _UNIT_WORDS + r")*(\^?\{?[23]\}?)?\s*$", "", s)
    for cmd in ("text", "textbf", "mbox", "mathrm", "mathbf", "operatorname"):
        s = _unwrap_command(s, cmd)
    s = s.strip()
    s = s.rstrip(".").strip()
    # 'x = 5' -> '5' when lhs is a short variable name, or a name / tuple of names with no digits
    # ('\mathbf{v} = ...', '(a, b) = ...', '\sin T = ...')
    if s.count("=") == 1:
        lhs, rhs = s.split("=")
        if rhs.strip() and (len(lhs.strip()) <= 2 or not re.search(r"\d", lhs)):
            s = rhs.strip()
    # chained working 'a + b = 9 + 8 = 17' -> last value, when that value is a plain number
    elif s.count("=") > 1:
        last = s.rsplit("=", 1)[1].strip()
        if re.fullmatch(r"-?[\d,.]+", last):
            s = last
    # 'x \in [-2,7]' -> '[-2,7]'
    m = re.fullmatch(r"\s*[a-zA-Z]\s*\\in\s*(.+)", s)
    if m:
        s = m.group(1).strip()
    # base subscripts: 4210_{5}, 4210_5 -> 4210 (the base is fixed by the question)
    s = re.sub(r"^([0-9A-Za-z]+)_\{?(\d+)\}?$", r"\1", s)
    # choice letter followed by its label: '(C) Plane' -> '(C)'
    m = re.fullmatch(r"\(([A-Ea-e])\)\s*[A-Za-z ]+", s)
    if m:
        s = m.group(1)
    # plain word answers are case-insensitive: 'Ellipse' == 'ellipse'
    if re.fullmatch(r"[A-Za-z]{2,}", s):
        s = s.lower()
    s = _fix_sqrt(s)
    s = s.replace(" ", "")
    s = re.sub(r"\\frac\{([^{}]+)\}(\d)", r"\\frac{\1}{\2}", s)   # \frac{270}7 -> \frac{270}{7}
    s = _fix_fracs(s)
    # thousands separators: 10,000 -> 10000 (whole answer only)
    if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", s):
        s = s.replace(",", "")
    # leading-dot decimals
    s = re.sub(r"(^|[^\d])\.(\d)", r"\g<1>0.\2", s)
    # trailing zeros in decimals: 2.50 -> 2.5, 5.0 -> 5
    s = re.sub(r"(\d+\.\d*?)0+(?=$|[^\d])", r"\1", s)
    s = re.sub(r"(\d+)\.(?=$|[^\d])", r"\1", s)
    if s == "0.5":
        s = "\\frac{1}{2}"
    s = _fix_a_slash_b(s)
    # choice letters: (C) / \text{(C)} -> C
    m = re.fullmatch(r"\(?([A-Ea-e])\)?", s)
    if m:
        s = m.group(1).upper()
    # inside matrices compare entries in one form: \frac{a}{b} -> a/b
    if "matrix" in s:
        s = re.sub(r"\\frac\{(-?\d+)\}\{(\d+)\}", r"\1/\2", s)
        s = re.sub(r"-\\frac\{(\d+)\}\{(\d+)\}", r"-\1/\2", s)
    # surrounding braces {5} -> 5
    while len(s) >= 2 and s[0] == "{" and s[-1] == "}" and _match_brace(s, 1) == len(s) - 1:
        s = s[1:-1]
    return s


# ----------------------------------------------------------------------------- sympy fallback

def _latex_to_expr_str(s: str) -> str:
    """Very small LaTeX -> python-expression converter for numeric comparison."""
    # \frac{a}{b}
    while "\\frac{" in s:
        i = s.find("\\frac{")
        j = _match_brace(s, i + 6)
        if j is None or j + 1 >= len(s) or s[j + 1] != "{":
            break
        k = _match_brace(s, j + 2)
        if k is None:
            break
        s = s[:i] + "((" + s[i + 6:j] + ")/(" + s[j + 2:k] + "))" + s[k + 1:]
    # \sqrt[n]{a}
    while "\\sqrt[" in s:
        i = s.find("\\sqrt[")
        j = s.find("]", i)
        if j < 0 or j + 1 >= len(s) or s[j + 1] != "{":
            break
        k = _match_brace(s, j + 2)
        if k is None:
            break
        s = s[:i] + "((" + s[j + 2:k] + ")**(1/(" + s[i + 6:j] + ")))" + s[k + 1:]
    while "\\sqrt{" in s:
        i = s.find("\\sqrt{")
        j = _match_brace(s, i + 6)
        if j is None:
            break
        s = s[:i] + "sqrt(" + s[i + 6:j] + ")" + s[j + 1:]
    reps = {
        "\\pi": "pi", "\\infty": "oo", "\\cdot": "*", "\\times": "*", "\\div": "/",
        "^": "**", "{": "(", "}": ")", "\\ln": "log", "\\log": "log",
        "\\sin": "sin", "\\cos": "cos", "\\tan": "tan", "\\exp": "exp",
    }
    for a, b in reps.items():
        s = s.replace(a, b)
    if "\\" in s:
        raise ValueError("unsupported latex")
    return s


@lru_cache(maxsize=100_000)
def _to_sympy(s: str):
    import sympy
    from sympy.parsing.sympy_parser import (
        parse_expr, standard_transformations, implicit_multiplication_application,
        convert_xor,
    )
    expr_s = _latex_to_expr_str(s)
    if not expr_s or len(expr_s) > 200:
        raise ValueError("empty/too long")
    tr = standard_transformations + (implicit_multiplication_application, convert_xor)
    return parse_expr(expr_s, transformations=tr, evaluate=True)


def _sympy_equal(a: str, b: str) -> bool:
    try:
        ea, eb = _to_sympy(a), _to_sympy(b)
    except Exception:
        return False
    try:
        free = ea.free_symbols | eb.free_symbols
        if not free:
            va, vb = complex(ea.evalf()), complex(eb.evalf())
            return abs(va - vb) <= 1e-6 * max(1.0, abs(va), abs(vb))
        # symbolic: compare at random points
        rng = random.Random(0)
        syms = sorted(free, key=str)
        for _ in range(4):
            sub = {x: rng.uniform(0.5, 2.5) for x in syms}
            va, vb = complex(ea.evalf(subs=sub)), complex(eb.evalf(subs=sub))
            if abs(va - vb) > 1e-6 * max(1.0, abs(va), abs(vb)):
                return False
        return True
    except Exception:
        return False


def _split_top_level(s: str) -> list[str]:
    parts, depth, cur = [], 0, ""
    for c in s:
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        if c == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += c
    parts.append(cur)
    return parts


def _atom_equiv(a: str, b: str) -> bool:
    if a == b:
        return True
    return _sympy_equal(a, b)


@lru_cache(maxsize=200_000)
def _equiv_norm(a: str, b: str) -> bool:
    if a == b:
        return True
    # intervals / tuples / lists with same bracket types
    if a[:1] in "([" and b[:1] in "([" and a[-1:] in ")]" and b[-1:] in ")]":
        if a[0] != b[0] or a[-1] != b[-1]:
            return False
        pa, pb = _split_top_level(a[1:-1]), _split_top_level(b[1:-1])
        if len(pa) > 1 or len(pb) > 1:
            return len(pa) == len(pb) and all(_atom_equiv(x, y) for x, y in zip(pa, pb))
    # bare comma lists (e.g. multiple solutions "1,2"): compare as unordered multisets
    pa, pb = _split_top_level(a), _split_top_level(b)
    if len(pa) > 1 or len(pb) > 1:
        if len(pa) != len(pb):
            return False
        remaining = list(pb)
        for x in pa:
            hit = next((i for i, y in enumerate(remaining) if _atom_equiv(x, y)), None)
            if hit is None:
                return False
            remaining.pop(hit)
        return True
    return _atom_equiv(a, b)


def is_equiv(a: Optional[str], b: Optional[str]) -> bool:
    """The single equivalence function. None (no answer) is never equivalent to anything."""
    if a is None or b is None:
        return False
    na, nb = normalize(a), normalize(b)
    if not na or not nb:
        return False
    return _equiv_norm(na, nb)
