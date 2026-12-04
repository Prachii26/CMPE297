"""NEW in the midterm: a silent stand-in for ui.py.  # [MID]

Stage 15's ui.py draws with rich and prompt_toolkit. Inside the always-on
harness nothing prints to a terminal (the run's output goes to the outbox),
and those two packages are not midterm dependencies, so main.py falls back
to this module when they are missing. Same function names, no output.
"""


def banner(*a, **k):            # [MID]
    pass


def print_usage(*a, **k):       # [MID]
    pass


def print_tool_call(*a, **k):   # [MID]
    pass


def print_tool_result(*a, **k):  # [MID]
    pass


def print_reply(*a, **k):       # [MID]
    pass


def print_system(*a, **k):      # [MID]
    pass


def get_input():                # [MID]
    raise EOFError
