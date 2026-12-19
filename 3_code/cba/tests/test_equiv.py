import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from equiv import extract_answer, extract_probe_answer, is_equiv, normalize  # noqa: E402

EQUIV = [
    # fractions
    ("\\frac{1}{2}", "0.5"),
    ("\\dfrac{3}{4}", "\\frac34"),
    ("4210_{5}", "4210_5"),
    ("x \\in [-2,7]", "[-2, 7]"),
    ("4343_6", "4343"),
    ("\\frac{270}7\\text{ degrees}", "\\frac{270}{7}"),
    ("\\begin{pmatrix} 1/5 \\\\ -18/5 \\end{pmatrix}", "\\begin{pmatrix} \\frac{1}{5} \\\\ -\\frac{18}{5} \\end{pmatrix}"),
    ("\\begin{pmatrix} -1/3 \\\\ 2/3 \\end{pmatrix}", "\\mathbf{v} = \\begin{pmatrix} -\\frac{1}{3} \\\\ \\frac{2}{3} \\end{pmatrix}"),
    ("23", "a + b + c = 9 + 8 + 6 = 23"),
    ("(1,-16,-4,43)", "(a, b, c, d) = (1, -16, -4, 43)"),
    ("\\frac{\\sqrt{21}}{5}", "\\sin T = \\frac{\\sqrt{21}}{5}"),
    ("\\text{(C)}", "\\text{(C) Plane}"),
    ("\\text{ellipse}", "\\text{Ellipse}"),
    ("\\tfrac{3}{4}", "3/4"),
    ("-\\frac{2}{3}", "-2/3"),
    ("\\frac{-2}{3}", "-\\frac{2}{3}"),
    ("\\frac{14}{3}", "\\frac{28}{6}"),
    # radicals
    ("\\sqrt{2}/2", "\\frac{\\sqrt{2}}{2}"),
    ("2\\sqrt{3}", "\\sqrt{12}"),
    ("\\sqrt3", "\\sqrt{3}"),
    ("\\frac{\\sqrt{3}}{3}", "\\frac{1}{\\sqrt{3}}"),
    # integers / decimals / formatting
    ("10,000", "10000"),
    ("5.0", "5"),
    ("2.50", "2.5"),
    (".5", "0.5"),
    ("x = 3", "3"),
    ("{5}", "5"),
    # pi
    ("2\\pi", "2 \\pi"),
    ("\\frac{\\pi}{2}", "\\pi/2"),
    # units, degrees, percent, dollars
    ("30^\\circ", "30"),
    ("30^{\\circ}", "30"),
    ("12\\text{ cm}", "12"),
    ("50\\%", "50"),
    ("\\$18.90", "18.9"),
    ("5\\text{ square units}", "5"),
    # text answers
    ("\\text{Evelyn}", "Evelyn"),
    ("\\text{(C)}", "C"),
    ("(B)", "\\textbf{(B)}"),
    # intervals / tuples
    ("(-\\infty, 3]", "(-\\infty,3]"),
    ("(1, 2)", "(1,2)"),
    ("\\left( 3, \\frac{\\pi}{2} \\right)", "(3,\\frac{\\pi}{2})"),
    ("[0.5, 2)", "[\\frac12, 2)"),
    # unordered solution lists
    ("1, -2", "-2, 1"),
    ("3, 5, 7", "7,5,3"),
    # algebraic
    ("x^2+2x+1", "(x+1)^2"),
    ("2a+b", "b+2a"),
    ("y = 2x + 3", "y=2x+3"),
    ("\\frac{x}{2}", "0.5x"),
]

NOT_EQUIV = [
    ("\\frac{1}{2}", "\\frac{1}{3}"),
    ("5x - 7y + 11z + 4 = 0", "5x - 7y + 11z - 4 = 0"),
    ("4343_6", "4344"),
    ("\\text{(C)}", "\\text{(B) Plane}"),
    ("23", "a + b = 9 + 8 = 17"),
    ("\\begin{pmatrix} 1/5 \\\\ -18/5 \\end{pmatrix}", "\\begin{pmatrix} \\frac{1}{5} \\\\ \\frac{18}{5} \\end{pmatrix}"),
    ("2", "-2"),
    ("(1, 2)", "[1, 2]"),
    ("(-\\infty, 3]", "(-\\infty, 3)"),
    ("1, 2", "1, 2, 3"),
    ("\\sqrt{2}", "2"),
    ("x^2", "2x"),
    ("A", "B"),
    ("10", "100"),
    ("1.5", "15"),
    ("\\text{Evelyn}", "Alice"),
    ("3\\pi", "3"),
    (None, "5"),
    (None, None),
    ("", ""),
]


@pytest.mark.parametrize("a,b", EQUIV)
def test_equiv(a, b):
    assert is_equiv(a, b), (a, b, normalize(a), normalize(b))
    assert is_equiv(b, a), (b, a)


@pytest.mark.parametrize("a,b", NOT_EQUIV)
def test_not_equiv(a, b):
    assert not is_equiv(a, b), (a, b, normalize(a) if a else a, normalize(b) if b else b)


def test_extract_last_boxed():
    t = "First \\boxed{1}. Actually, the answer is \\boxed{\\frac{3}{4}}."
    assert extract_answer(t) == "\\frac{3}{4}"


def test_extract_nested():
    t = "So \\boxed{\\left(3, \\frac{\\pi}{2}\\right)}"
    assert extract_answer(t) == "\\left(3, \\frac{\\pi}{2}\\right)"


def test_extract_none():
    assert extract_answer("The answer is 5.") is None
    assert extract_answer("\\boxed{unterminated") is None


def test_probe_extraction():
    assert extract_probe_answer("\\frac{1}{2}}.\n\nSo the answer") == "\\frac{1}{2}"
    assert extract_probe_answer("42} \\]") == "42"
    assert extract_probe_answer(" 7 }") == "7"
    assert extract_probe_answer("no close brace here") == "no close brace here"


def test_unboxed_drafts_never_agree():
    a = extract_answer("so 5")
    b = extract_answer("thus 5")
    assert not is_equiv(a, b)
