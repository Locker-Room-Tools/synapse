"""Manual labels from Git hunks and call sites, independent of the impact report."""

from dataclasses import dataclass

# Site locations run from the test towards the changed declaration.
type Chain = tuple[str, tuple[tuple[str, int], ...]]
IDLE = "tests/core/watch/test_idle.py"
BACKEND = "tests/core/watch/test_watch_backend.py"
CRAWLER = "tests/core/indexing/test_crawler.py"
SUPERVISOR = "src/synapse/core/watch/supervisor.py"
LIFECYCLE = "src/synapse/core/lifecycle.py"
TOOLS = "src/synapse/mcp/tools.py"


@dataclass(frozen=True)
class Case:
    changes: dict[str, str]
    chains: tuple[Chain, ...]
    base: str = "HEAD^"


CASES = {
    "a724be6": Case({"body": "build_reference_relations"}, ()),
    "6a561db": Case(
        {
            "added": "_needs_sweep",
            "body": "EventWatchBackend.wait build_reconcile_batch",
        },
        (
            ("_needs_sweep", ((BACKEND, 99),)),
            ("EventWatchBackend.wait", ((BACKEND, 73),)),
            ("_needs_sweep", ((BACKEND, 73), ("src/synapse/core/watch/backend.py", 124))),
            (
                "build_reconcile_batch",
                (
                    ("tests/core/watch/test_watch_core.py", 1281),
                    ("src/synapse/core/watch/reconcile.py", 151),
                ),
            ),
        ),
    ),
    "90e1e5b": Case(
        {
            "added": "_wait_for_resume _last_use",
            "body": "ensure_navigation_ready _idle run_watch_foreground",
            "signature": "record_workspace_use",
        },
        (
            ("record_workspace_use", ((IDLE, 210),)),
            ("run_watch_foreground", ((IDLE, 191),)),
            ("_idle", ((IDLE, 191), (SUPERVISOR, 303))),
            ("_last_use", ((IDLE, 191), (SUPERVISOR, 294))),
            ("ensure_navigation_ready", ((IDLE, 249), (TOOLS, 180), (TOOLS, 75))),
        ),
    ),
    "8150322": Case(
        {
            "signature": "iter_source_entries",
            "added": "_record_navigation _small_workspace_unchanged",
            "body": "ensure_navigation_ready _wait_for_resume",
        },
        (
            ("_small_workspace_unchanged", ((IDLE, 264),)),
            ("_small_workspace_unchanged", ((IDLE, 298),)),
            ("iter_source_entries", ((IDLE, 264), (LIFECYCLE, 333))),
            ("iter_source_entries", ((IDLE, 298), (LIFECYCLE, 333))),
            ("ensure_navigation_ready", ((IDLE, 249), (TOOLS, 180), (TOOLS, 75))),
        ),
    ),
    "1f48e20": Case(
        {
            "added": "watch_events_requested",
            "body": (
                "_record_navigation start_shared_watch run_watch_foreground record_workspace_use"
            ),
        },
        (
            ("record_workspace_use", ((IDLE, 212),)),
            ("watch_events_requested", ((IDLE, 212), ("src/synapse/core/workspace.py", 125))),
        ),
    ),
    "a1e2318": Case(
        {
            "added": (
                "ReadProjections.declaration_pool_filled ReadProjections.relation_names_containing "
                "ReadProjections.has_import ReadProjections.all_content_hashes "
                "refresh_isolated_file_map iter_source_entries _patch_name _sweep_delay"
            ),
            "body": (
                "iter_source_files _index_workspace _extract PythonImportBatch._follow "
                "build_reconcile_batch run_watch_foreground WatchWorker._apply_transaction "
                "_takes_effect"
            ),
            "signature": "PollingSweep.poll",
        },
        (
            ("iter_source_entries", ((CRAWLER, 381),)),
            ("iter_source_files", ((CRAWLER, 80),)),
            ("iter_source_entries", ((CRAWLER, 80), ("src/synapse/core/indexing/crawler.py", 33))),
            ("run_watch_foreground", ((IDLE, 191),)),
            ("_sweep_delay", ((IDLE, 196),)),
            ("_sweep_delay", ((IDLE, 191), (SUPERVISOR, 330))),
        ),
        base="d5abebe",
    ),
}


# Isolated historical file pairs. Coordinates are inclusive, from Git -U0 or
# the whole declaration for an untracked file. Unedited moves have no hunks.
@dataclass(frozen=True, slots=True)
class FileCase:
    commit: str
    before: str | None
    after: str | None
    functions: dict[str, tuple[str, tuple[int, ...], tuple[int, ...]]]
    untracked: bool = False


FILE_CASES = (
    FileCase(
        "a848f5f",
        "src/synapse/core/indexing_pkg/crawler.py",
        "src/synapse/core/indexing/crawler.py",
        {name: ("moved", (), ()) for name in ("iter_source_files", "hash_file", "hash_source")},
    ),
    FileCase(
        "7419b35",
        "src/synapse/core/context/budget.py",
        "src/synapse/core/navigation/budget.py",
        {
            "clamp_token_budget": ("deleted", (19, 20, 21), ()),
            "clamp": ("added", (), (25, 26, 27)),
            "estimate_tokens": ("moved", (), ()),
            "serialize": ("moved", (), ()),
            "enforce_budget": (
                "signature",
                (55, 56, 57, 96, 97, 98),
                (54, 62, 63, 64, 103, 104, 105),
            ),
        },
    ),
    FileCase(
        "7419b35",
        "src/synapse/core/context/keywords.py",
        None,
        {
            "_is_identifier_like": ("deleted", tuple(range(46, 52)), ()),
            "_subtokens": ("deleted", (54, 55), ()),
            "_keep_term": ("deleted", tuple(range(58, 65)), ()),
            "_add_unique": ("deleted", (67, 68, 69), ()),
            "extract_keywords": ("deleted", tuple(range(72, 99)), ()),
        },
    ),
    FileCase(
        "a848f5f",
        None,
        "src/synapse/core/languages/grammar_install.py",
        {
            "missing_grammars": ("added", (), tuple(range(10, 14))),
            "install_grammars": ("added", (), tuple(range(16, 22))),
        },
        untracked=True,
    ),
)
