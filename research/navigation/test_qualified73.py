"""Ranking by complete dotted suffix must not relabel structural evidence."""

from research.navigation.qualified73 import original_rank, suffix_rank
from synapse.core.navigation import orient
from synapse.core.navigation.matching import TermMatch
from tests.core.navigation.builders import make_symbol


def test_only_complete_suffix_gets_the_exact_rank() -> None:
    symbol = make_symbol("id", "Run", "app.cs", qualified_name="App.Task.Run")
    for term in ("Task.Run", "ask.Run", "Run", "Task.Ru", "task.Run"):
        candidate = orient._Candidate(symbol, TermMatch.SUBSTRING, name_terms={term})
        target = TermMatch.EXACT if term == "Task.Run" else TermMatch.SUBSTRING
        expected = orient._Candidate(symbol, target, name_terms={term})
        assert suffix_rank(candidate, {term: 2}) == original_rank(expected, {term: 2})
        assert candidate.match == TermMatch.SUBSTRING
