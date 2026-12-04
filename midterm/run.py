"""Entry point.

    .\.venv\Scripts\python.exe run.py            start the harness (dashboard + API + loops) on 127.0.0.1:8900
    .\.venv\Scripts\python.exe run.py console    chat from the terminal (the harness must be running)
    .\.venv\Scripts\python.exe run.py console --say "ping"

Options for the server: --runner scripted|harness|sdk (default scripted, or MID_RUNNER).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def main(argv: list[str]) -> int:
    if argv and argv[0] == "console":
        from channels.console import main as console_main
        return console_main(argv[1:])

    import uvicorn

    from channels.web.app import create_app
    from harness import config

    runner = argv[argv.index("--runner") + 1] if "--runner" in argv else config.RUNNER
    print(f"always-on harness: http://{config.HOST}:{config.PORT}  runner={runner}")
    uvicorn.run(create_app(runner_name=runner), host=config.HOST, port=config.PORT, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
