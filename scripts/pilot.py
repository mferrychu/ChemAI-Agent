"""Operations for a single-class school pilot."""
import argparse
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

import uvicorn
from fastapi import HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, ValidationError
from sqlalchemy import insert, select

from backend.app.identity import passwords
from backend.app.main import create_app
from backend.app.storage import DEMO_USERNAMES, ROOT, classes, database_engine, initialize, locked_write, users

PILOT_CLASS_KEY = "school-pilot"
DIST = ROOT / "frontend" / "dist"
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class Account(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")]
    name: Text
    password: Annotated[SecretStr, Field(min_length=12, max_length=128)]


class Roster(BaseModel):
    model_config = ConfigDict(extra="forbid")

    class_name: Text
    teacher: Account
    students: Annotated[list[Account], Field(min_length=1, max_length=60)]


def paths(directory):
    directory = directory.resolve()
    files = directory / "school.db", directory / "school.chat.db"
    if any(file.is_symlink() or (file.exists() and file.stat().st_nlink > 1) for file in files):
        raise ValueError("试用数据库须使用独立文件")
    return files


def load_roster(source):
    try:
        roster = Roster.model_validate_json(source.read_text(encoding="utf-8-sig"))
    except (ValidationError, UnicodeDecodeError):
        raise ValueError("名单格式无效，请检查班级、教师、学生及凭证字段") from None
    accounts = [roster.teacher, *roster.students]
    usernames = {account.username.casefold() for account in accounts}
    credentials = {account.password.get_secret_value() for account in accounts}
    if len(usernames) != len(accounts) or usernames & DEMO_USERNAMES or len(credentials) != len(accounts):
        raise ValueError("账号或凭证重复，或使用了保留的演示账号")
    return roster


def prepare(directory, source):
    roster = load_roster(source)
    database, _ = paths(directory)
    database.parent.mkdir(parents=True, exist_ok=True)
    engine = database_engine(database)
    try:
        initialize(engine)
        with locked_write(engine) as connection:
            existing_accounts = {
                row.username.casefold(): row for row in connection.execute(select(users))
            }
            classroom = connection.execute(
                select(classes).where(classes.c.seed_key == PILOT_CLASS_KEY),
            ).mappings().one_or_none()
            teacher = existing_accounts.get(roster.teacher.username.casefold())
            if classroom:
                if (classroom["name"] != roster.class_name or teacher is None
                        or teacher.id != classroom["teacher_id"] or teacher.role != "teacher"
                        or teacher.username != roster.teacher.username or teacher.name != roster.teacher.name):
                    raise ValueError("名单与现有试用班级或教师不一致")
                class_id = classroom["id"]
            else:
                if teacher is not None:
                    raise ValueError("教师账号已被其他记录使用")
                teacher_id = connection.scalar(insert(users).values(
                    username=roster.teacher.username, name=roster.teacher.name, role="teacher",
                    password_hash=passwords.hash(roster.teacher.password.get_secret_value()),
                ).returning(users.c.id))
                class_id = connection.scalar(insert(classes).values(
                    name=roster.class_name, teacher_id=teacher_id, seed_key=PILOT_CLASS_KEY,
                ).returning(classes.c.id))
            previous_students = {
                row.username for row in existing_accounts.values() if row.role == "student" and row.class_id == class_id
            }
            if classroom and previous_students != {account.username for account in roster.students}:
                raise ValueError("重复导入须使用原试用班学生名单")
            new_students = []
            for account in roster.students:
                existing = existing_accounts.get(account.username.casefold())
                if existing is None:
                    new_students.append(dict(
                        username=account.username, name=account.name, role="student", class_id=class_id,
                        password_hash=passwords.hash(account.password.get_secret_value()),
                    ))
                elif (existing.role, existing.class_id, existing.username, existing.name) != (
                    "student", class_id, account.username, account.name,
                ):
                    raise ValueError("学生账号与现有记录或班级归属不一致")
            if new_students:
                connection.execute(insert(users), new_students)
    finally:
        engine.dispose()


def create_pilot_app(directory, frontend=DIST):
    database, archive = paths(directory)
    if not database.is_file():
        raise ValueError("请先准备试用数据库")
    index = frontend / "index.html"
    if not index.is_file():
        raise ValueError("请先构建前端")
    app = create_app(database, chat_archive=archive, pilot=True)
    app.mount("/assets", StaticFiles(directory=frontend / "assets"), name="assets")

    @app.get("/{page:path}", include_in_schema=False)
    def page_index(page: str):
        if page == "api" or page.startswith("api/"):
            raise HTTPException(404)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app


def snapshot(source, destination):
    database, archive = paths(source)
    destination = destination.resolve()
    if not database.is_file() or destination.exists():
        raise ValueError("来源必须包含试用数据库，目标必须是尚不存在的目录")
    with TemporaryDirectory(prefix=".school-pilot-", dir=destination.parent) as temporary:
        staging = Path(temporary) / "data"
        staging.mkdir()
        for file in (database, archive):
            if file.exists():
                with (closing(sqlite3.connect(file.as_uri() + "?mode=ro", uri=True)) as origin,
                      closing(sqlite3.connect(staging / file.name)) as copy):
                    if file == database:
                        has_classes = origin.execute(
                            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'classes'",
                        ).fetchone()
                        if not has_classes or not origin.execute(
                            "SELECT 1 FROM classes WHERE seed_key = ?", (PILOT_CLASS_KEY,),
                        ).fetchone():
                            raise ValueError("来源必须包含已准备的试用数据库")
                    origin.backup(copy)
                    if copy.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                        raise ValueError("数据库完整性检查失败")
        staging.rename(destination)


def main():
    parser = argparse.ArgumentParser(description="校内单班试用运维工具")
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("prepare")
    setup.add_argument("directory", type=Path)
    setup.add_argument("roster", type=Path)
    serve = commands.add_parser("serve")
    serve.add_argument("directory", type=Path)
    serve.add_argument("--port", type=int, default=8000)
    for name in ("backup", "restore"):
        command = commands.add_parser(name)
        command.add_argument("source", type=Path)
        command.add_argument("destination", type=Path)
    options = parser.parse_args()
    try:
        if options.command == "prepare":
            prepare(options.directory, options.roster)
            print("试用名单准备完成")
        elif options.command == "serve":
            uvicorn.run(create_pilot_app(options.directory), host="127.0.0.1", port=options.port,
                        proxy_headers=False)
        else:
            snapshot(options.source, options.destination)
            print("试用数据复制完成")
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
