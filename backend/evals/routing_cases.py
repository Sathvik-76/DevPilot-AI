# Tasks a user could type, with the agents each one needs.
R, T = "review", "test_gen"

CASES = [
    # Plain requests.
    ("review this code", {R}),
    ("write tests for this class", {T}),
    ("review this code and write tests", {R, T}),
    ("find the bugs in this code", {R}),
    # A keyword in the wrong place.
    ("check the latest changes", {R}),
    ("is this the fastest way to do it?", {R}),
    ("does this follow the contest rules in its Javadoc?", {R}),
    ("review my unit test, does it check the right thing?", {R}),
    # The right meaning without a keyword.
    ("is anything wrong with this?", {R}),
    ("can I ship this safely?", {R}),
    ("prove that this works with JUnit", {T}),
    ("I need better coverage here", {T}),
    ("look for problems, then cover the edge cases with JUnit", {R, T}),
    ("schau dir den Code an und such nach Fehlern", {R}),  # German: look at the code and search for mistakes
    # The user rules an agent out.
    ("review only, don't write any tests", {R}),
    ("just the tests please, I already had it reviewed", {T}),
    # Nothing these agents do.
    ("say hello", set()),
    ("translate the comments to French", set()),
    ("rename the class to OrderService", set()),
    ("what's the weather like today?", set()),
]
