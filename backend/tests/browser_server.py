import asyncio
import os
import socket
import sys
from datetime import timedelta
from pathlib import Path
from secrets import token_hex

import uvicorn

from backend.app import chat, exams
from backend.app.main import create_app
from backend.app.storage import classes, database_engine, initialize_demo, utcnow


class BrowserTestServer(uvicorn.Server):
    async def startup(self, sockets=None):
        await super().startup(sockets=sockets)
        if self.started:
            print(sockets[0].getsockname()[1], flush=True)


if __name__ == "__main__":
    directory = Path(sys.argv[1])
    offset = directory / "clock-offset"
    grading_failure = directory / "grading-failure"
    original_check = exams.is_correct

    def check_answer(kind, expected, answer):
        if grading_failure.exists():
            grading_failure.unlink()
            raise RuntimeError("浏览器测试注入判分故障")
        return original_check(kind, expected, answer)

    exams.is_correct = check_answer
    os.environ["CHEMAI_JWT_SECRET"] = token_hex(32)
    app = create_app(directory / "browser.db", clock=lambda: utcnow() + timedelta(
        seconds=int(offset.read_text(encoding="ascii")),
    ))
    engine = database_engine(directory / "browser.db")
    initialize_demo(engine)
    if os.getenv("CHEMAI_BROWSER_CHAT") == "1":
        with engine.begin() as connection:
            teacher_id = connection.scalar(classes.select().with_only_columns(classes.c.teacher_id).where(classes.c.id == 1))
            connection.execute(classes.insert().values(name="聊天测试二班", teacher_id=teacher_id))
        release = directory / "chat-release"

        original_stream = chat.stream

        async def controlled_stream(queue):
            async for frame in original_stream(queue):
                yield frame
                if frame.startswith("event: text"):
                    while not release.exists():
                        await asyncio.sleep(0.02)
                    if release.read_text(encoding="ascii") == "disconnect":
                        return

        chat.stream = controlled_stream
    engine.dispose()
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        BrowserTestServer(uvicorn.Config(app, log_level="error")).run(sockets=[listener])
