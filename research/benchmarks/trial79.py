"""Fixed free-start tasks for the cycle 78 projection."""

from research.benchmarks import trial78
from research.benchmarks.trial71 import Questions

FORMAT = "src/FluentValidation/Internal/MessageFormatter.cs"
BADI = "src/NodaTime/Calendars/BadiYearMonthDayCalculator.cs"
NULL = "null.go"
TASKS: Questions = (
    (
        trial78.FV,
        (),
        "Trace MessageFormatter.AppendPropertyValue into the placeholder map. "
        "Cite the delegation, the placeholder key declaration and the map write in order. "
        "What literal key is used, does a second write replace the value and what is returned?",
        ((FORMAT, 67), (FORMAT, 39), (FORMAT, 48)),
    ),
    (
        "uuid@v1.6.0",
        (),
        "Trace a NullUUID text parse error followed by MarshalJSON. Cite the "
        "invalidation, the invalid JSON return and the shared bytes declaration. What happens "
        "to the old UUID on failure, what bytes are initialized and "
        "what error does marshaling return?",
        ((NULL, 92), (NULL, 106), (NULL, 14)),
    ),
    (
        trial78.NODA,
        (),
        "Trace GetDaysInAyyamiHa in the Badi calendar. Cite the pre-standardization "
        "leap-year test and the later table lookup. What calendar supplies that leap test, "
        "what year expression is passed, and what table value condition selects leap days?",
        ((BADI, 80), (BADI, 83)),
    ),
    (
        "serilog-4.2.0",
        (),
        "Trace Logger.ForContext<TSource>() through its Type overload. Cite "
        "both delegation lines in order. Which type expression, property key expression and value "
        "expression are forwarded, and what would the Type overload return on null?",
        ((trial78.LOGGER, 181), (trial78.LOGGER, 172)),
    ),
    (
        trial78.FV,
        (),
        "Compare MessageFormatter.AppendPropertyName and AppendPropertyValue. Cite "
        "the two delegations in that order. Which helper and argument expressions does each use, "
        "and do they return the helper result?",
        ((FORMAT, 58), (FORMAT, 67)),
    ),
    trial78.TASKS[9],
)

if __name__ == "__main__":
    trial78.main(TASKS)
