# Tasks a user could type, with the agents each one needs.
R, T, B, D = "review", "test_gen", "debug", "docs"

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
    # A problem the user already has.
    ("I get a NullPointerException in total(), why?", {B}),
    ("percent(1, 4) gives 0.0 but should give 25.0", {B}),
    ("this throws an error when the list is empty, find the cause and fix it", {B}),
    ("it hangs when I search for a value that isn't there", {B}),
    ("why does this crash? add tests so it can't come back", {B, T}),
    ("could this ever throw an exception?", {R}),  # no problem yet, so somebody has to look for one
    ("check the error handling", {R}),
    # Documentation.
    ("add Javadoc to this class", {D}),
    ("explain to my team how to use this class, in writing", {D}),
    ("document this and write tests", {D, T}),
    ("is the Javadoc still correct?", {R}),
    ("do everything: review, tests and documentation", {R, T, D}),
    # Nothing these agents do.
    ("say hello", set()),
    ("translate the comments to French", set()),
    ("rename the class to OrderService", set()),
    ("what's the weather like today?", set()),
]
