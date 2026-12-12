from __future__ import annotations

import pytest

from ocw_mcp.classify import contains_solutions, is_solution_file, kind_of

PS_SOL = ["Problem Set Solutions", "Problem Sets"]
EX_SOL = ["Exam Solutions", "Exams"]


@pytest.mark.parametrize(
    "title,key,tags",
    [
        (
            "MIT18_06SCF11_Ses2.8sol.pdf",
            "courses/18-06sc-linear-algebra-fall-2011/resources/mit18_06scf11_ses2-8sol/",
            PS_SOL,
        ),
        (
            "MIT18_06SCF11_ex3s.pdf",
            "courses/18-06sc-linear-algebra-fall-2011/resources/mit18_06scf11_ex3s/",
            EX_SOL,
        ),
        (
            "Exam 3 solutions",
            "courses/18-06-linear-algebra-spring-2010/resources/mit18_06s10_exam3_s10_soln/",
            EX_SOL,
        ),
        (
            "ES.1803 S24: Pset 6: Solutions",
            "courses/es-1803-differential-equations-spring-2024/resources/es1803-s24-pset6-soln/",
            PS_SOL,
        ),
        (
            "MIT18_03SCF11_ps9_s34s.pdf",
            "courses/18-03sc-differential-equations-fall-2011/resources/mit18_03scf11_ps9_s34s/",
            PS_SOL,
        ),
    ],
)
def test_solution_files(title, key, tags) -> None:
    assert is_solution_file(title, tags)


@pytest.mark.parametrize(
    "title,key,tags",
    [
        (
            "ps_6.pdf",
            "courses/18-307-integral-equations-spring-2006/resources/ps_6/",
            ["Problem Sets"],
        ),
        (
            "18.03SCF11 text: Part I Problems and Solutions",
            "courses/18-03sc-differential-equations-fall-2011/resources/mit18_03scf11_ps8_s33s/",
            PS_SOL,
        ),
        (
            "Exam 3",
            "courses/18-06-linear-algebra-spring-2010/resources/mit18_06s10_exam3s/",
            ["Exams"],
        ),
    ],
)
def test_not_solution_files(title, key, tags) -> None:
    assert not is_solution_file(title, tags)


def test_unsure_excludes() -> None:
    assert is_solution_file("Recitation 4", PS_SOL)


def test_contains_solutions() -> None:
    assert contains_solutions("18.03SCF11 text: Part I Problems and Solutions", PS_SOL)
    assert contains_solutions("Problems & Solution set 2", EX_SOL)
    assert contains_solutions("Final exam with solutions", EX_SOL)
    assert not contains_solutions("ps_6.pdf", ["Problem Sets"])
    assert not contains_solutions("Problems and Solutions", ["Problem Sets"])


def test_kind_of() -> None:
    assert kind_of(EX_SOL) == "exam"
    assert kind_of(["Problem Sets"]) == "problem_set"
    assert kind_of(["Lecture Notes"]) is None
