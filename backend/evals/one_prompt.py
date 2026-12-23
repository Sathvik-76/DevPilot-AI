# The rival of DevPilot's agents: one well-written prompt that reviews the code and writes the tests in a single answer.
# It gets every rule the agents get, the same model and the same help from plain code. The review comes first,
# so the model has already looked for bugs when it starts on the tests.
import re

from app import llm
from app.agents.pr_review import numbered
from app.chunker import same_package
from app.untrusted import RULE, wrap

SYSTEM_PROMPT = (
    "You are a senior Java developer. You review code and write JUnit 5 tests for it, in one answer.\n\n"
    "First the review, under the headings '## Real bugs', '## Risky code' and '## Style'. "
    "Each line of the code starts with its number and a |, which are not part of the code. "
    "Start each issue with 'Line' and the number of the one line to change, not of a comment about it. "
    "Then give the problem and a fix. When you quote code, leave the numbers out. "
    "A real bug is code that breaks what its own names or comments promise. "
    "Compare every promise with what the code does before you answer, and write 'None' when all are kept. "
    "Missing null checks or input validation that nothing promises are risky code, not real bugs.\n\n"
    "Then the tests, under the heading '## Tests'. "
    "Use only JUnit Jupiter, Mockito and the JDK. "
    "When the code needs another class that stores data or calls something outside, such as a repository or a payment "
    "gateway, make a stand-in with mock() and verify() the calls that matter. Don't use @Mock or MockitoExtension. "
    "Never mock the class you test, plain data classes or JDK classes. "
    "Test what the code is meant to do, judging by its names and comments, even if the current code gets it wrong. "
    "For each real bug in your review, write a test that expects the correct behaviour, "
    "so it fails until the bug is fixed. Don't test anything you list as risky code or style. "
    "Put the tests in one class in the same package as the code, in one ```java block at the very end.\n\n"
    + RULE
)


def ask(task: str, code: str) -> tuple[str, str]:
    """Returns the review and the tests."""
    reply = llm.ask("test_gen", SYSTEM_PROMPT, f"Task: {task}\n\n{wrap('code', numbered(code))}", max_tokens=20000)
    return split(reply, code)


def repair(code: str, test_code: str, errors: str) -> str:
    """The same second chance the agents get when their tests don't compile."""
    prompt = (
        f"{wrap('code', numbered(code))}\n\nYou wrote these tests:\n{wrap('last-tests', test_code)}\n"
        f"They did not compile:\n{wrap('errors', errors)}\n"
        "Fix them. Reply with the whole test class in one ```java block and nothing else, without a review."
    )
    return split(llm.ask("test_gen", SYSTEM_PROMPT, prompt, max_tokens=20000), code)[1]


def split(reply: str, code: str) -> tuple[str, str]:
    # The review can quote code too, so the tests are the last block that has a test in it.
    # An answer that was cut off has no closing ```.
    found = re.finditer(r"```(?:java)?[ \t]*\n(.*?)(?:```|\Z)", reply, re.DOTALL)
    blocks = [block for block in found if re.search(r"@\w*Test\b", block[1])]
    if not blocks:
        return reply, ""
    review = re.sub(r"\n#+ *Tests\s*$", "", reply[:blocks[-1].start()])
    return review, same_package(blocks[-1][1], code)
