"""Regression cases for the offline syntax-aware snippet comparison."""

from dataclasses import replace

from research.navigation.snippets import Site, Span, compare
from synapse.core.index import hash_source


def test_separated_guard_and_full_arguments_fit_same_line_limit() -> None:
    source = (
        "def caller():\n"
        "    if (\n"
        "        ready\n"
        "    ):\n"
        + "        pass\n" * 7
        + "        receiver.invoke(\n"
        + "            arg1,\n" * 4
        + "        )\n"
        + "    return None\n"
    ).encode()
    digest = hash_source(source)
    result = compare(source, Site("caller", "fixture.py", 1, 18, 12, 18, "invoke", digest), digest)
    assert result.status == "compared"
    assert result.fixed is not None
    assert result.ast is not None
    assert not result.fixed.full_call
    assert result.fixed.full_guard is False
    assert result.ast.full_call
    assert result.ast.full_guard
    assert result.ast.spans == (Span(2, 4), Span(12, 17))
    assert result.ast.omitted == (Span(1, 1), Span(5, 11), Span(18, 18))


def test_changed_source_is_stale_before_and_after_reindex() -> None:
    original = b"def caller():\n    invoke('before')\n"
    updated = original.replace(b"before", b"after")
    original_hash = hash_source(original)
    new_hash = hash_source(updated)
    site = Site("caller", "fixture.py", 1, 2, 2, 5, "invoke", original_hash)
    assert compare(original, site, original_hash).status == "compared"
    assert compare(updated, site, original_hash).status == "stale"
    assert compare(updated, site, new_hash).status == "stale"
    refreshed = replace(site, original_hash=new_hash)
    assert compare(updated, refreshed, new_hash).status == "compared"


def test_repeated_same_line_calls_require_exact_byte_column() -> None:
    source = "def caller():\n    'é'; invoke(); invoke()\n".encode()
    digest = hash_source(source)
    site = Site("caller", "fixture.py", 1, 2, 2, 11, "invoke", digest)
    assert compare(source, site, digest).status == "compared"
    assert compare(source, replace(site, column=21), digest).status == "compared"
    assert compare(source, replace(site, column=10), digest).status == "unmatched_site"


def test_oversized_call_keeps_bounded_fixed_window() -> None:
    source = ("def caller():\n    invoke(\n" + "        arg,\n" * 8 + "    )\n").encode()
    digest = hash_source(source)
    site = Site("caller", "fixture.py", 1, 11, 2, 5, "invoke", digest)
    result = compare(source, site, digest)
    assert result.status == "oversized_call"
    assert result.ast == result.fixed
    assert result.ast is not None
    assert result.ast.spans == (Span(1, 6),)
    assert not result.ast.full_call
