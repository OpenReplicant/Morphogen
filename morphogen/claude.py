"""The command line of Claude Code, for all that start it: constrained.py, hopper.py, optimize.py, improve.py and maintain.py.

Every start is one printed run (`-p`) with the model and the tools named, no MCP server of the operator's and no saved session.
What differs is the caller's to say. tests/test_claude.py has each caller's command line in full."""

WORKER_TOOLS = "Read,Edit,Write,Glob,Grep"


def command(model: str, *more: str, tools: str = "", before: tuple[str, ...] = (), program: str = "claude") -> list[str]:
    """`tools` is empty for a model that can only answer. `before` goes ahead of `--tools`, `more` at the end."""
    return [program, "-p", "--model", model, *before, "--tools", tools, "--strict-mcp-config", "--no-session-persistence", *more]


def worker(model: str, *more: str) -> list[str]:
    """An agent that reads and edits the files of the folder it starts in, and runs nothing."""
    return command(model, *more, tools=WORKER_TOOLS, before=("--permission-mode", "acceptEdits"))
