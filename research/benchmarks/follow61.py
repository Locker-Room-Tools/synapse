"""Follow-ups on eight projects outside the cycle 60 agent trial."""

from research.benchmarks.follow60 import main

TASKS = (
    (
        "MediatR-HEAD",
        "s_O6oA7RJ20OR00EOeSd0d8w",
        "s_vbDGtHz6q2Bb5zQ9sw-8xg",
        "Which two checks can stop the destination before it considers templateType?",
    ),
    (
        "fast-member-HEAD",
        "s_YIfsVZW3MunUgJhgGscr6Q",
        "s_ZLOztSDEQjJkfTWh43gK0Q",
        "How does the destination produce a thread-safe value and what is it "
        "used for at the call site?",
    ),
    (
        "base64-0.22.1",
        "s_2gCa9sO1QfmRRVbccY4fiQ",
        "s_NzcyvkNAVAjiCi809BsNkg",
        "How is the required output size determined, and what error is returned "
        "for a short buffer?",
    ),
    (
        "httparse-1.10.1",
        "s_4ev-h_YsTjdNuBsTZFO8-w",
        "s_EWGfxdvdDnzMrYk2zH4aGg",
        "Which bytes does the destination return and what changes in the iterator as a result?",
    ),
    (
        "itoa-1.0.19",
        "s_e-q2_l7SNV8bECDf2r4KSg",
        "s_BeQ_mslNfBBeoSWY-pFetw",
        "Which part of the product is returned, and what happens to that value to form quot?",
    ),
    (
        "matchit-0.8.4",
        "s_TBMfGglZMetzuVOoEHev2w",
        "s_EiIuYA-3UJIdsIrDmT-0Yg",
        "What happens to escaped indices inside the replaced range and exactly at range.end?",
    ),
    (
        "memchr-2.8.3",
        "s_2ifJPS3u-t9Wc9Vsrv6HEA",
        "s_8OlxAzil0T7zRKuO1OjnPA",
        "What is built before testing for a short needle, and which dispatch "
        "function is used for an empty needle?",
    ),
    (
        "ryu-1.0.23",
        "s_p8uACWfL-ErYnBgLLpyUmw",
        "s_ChwoWIkKYBypA7cIN3gl7g",
        "What input bounds does the destination assert and what arithmetic expression does it use?",
    ),
)

LOOKUPS = (
    (
        "Handle",
        "In NotificationHandlerWrapperImpl, how are duplicate handlers treated before publish?",
    ),
    (
        "Create",
        "Which generic factory builds an ObjectReader and what three arguments "
        "go to the constructor?",
    ),
    (
        "new",
        "What does Alphabet return for a string of the wrong length, and for a "
        "padding byte in a valid-length string?",
    ),
    ("parse", "Which helper and configuration does the Response method use?"),
    (
        "div_mod100",
        "Which internal function computes quotient and remainder by 100 for u32? "
        "Give its debug bound and shift count.",
    ),
    (
        "normalize_param",
        "Which routine normalizes route parameters? What happens on a catch-all wildcard?",
    ),
    (
        "Find",
        "Locate the forward memmem Finder method on a haystack. What state does "
        "it initialize and what arguments reach its searcher?",
    ),
    (
        "formatfinite",
        "Locate the Buffer method for finite floats. What is guaranteed if given "
        "infinity, and who should check?",
    ),
)

if __name__ == "__main__":
    main(TASKS, LOOKUPS, "abpq")
