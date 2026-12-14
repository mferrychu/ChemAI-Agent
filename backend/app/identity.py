import os
from datetime import timedelta
from typing import Literal
from uuid import uuid4

import jwt
from fastapi import HTTPException
from pwdlib import PasswordHash
from pydantic import BaseModel
from sqlalchemy import select

from .storage import DEMO_USERNAMES, classes, users, utcnow

passwords = PasswordHash.recommended()
ACCESS_DURATION = timedelta(minutes=30)
SESSION_DURATION = timedelta(days=7)


class Credentials(BaseModel):
    username: str
    password: str


class RefreshInput(BaseModel):
    refresh_token: str


def public_user(user):
    return {key: user[key] for key in ("id", "name", "role")}


def unauthorized(code="UNAUTHORIZED", message="请重新登录"):
    return HTTPException(401, {"code": code, "message": message}, {"WWW-Authenticate": "Bearer"})


def require_role(user, *roles):
    if user["role"] not in roles:
        raise HTTPException(403, "无权执行此操作")


class Identity:
    def __init__(self, engine, clock=utcnow, *, pilot=False):
        self.engine = engine
        self.clock = clock
        self.pilot = pilot

    def active_accounts(self):
        query = select(users)
        return query.where(users.c.username.not_in(DEMO_USERNAMES)) if self.pilot else query

    def load_signing_settings(self):
        self.secret = os.environ.get("CHEMAI_JWT_SECRET", "")
        if len(self.secret.encode()) < 32:
            raise RuntimeError("CHEMAI_JWT_SECRET 至少需要 32 字节")
        self.dummy_hash = passwords.hash("unused credential")

    def user(self, token):
        user_id, _ = self.decode(token, "access")
        with self.engine.connect() as connection:
            user = connection.execute(self.active_accounts().where(users.c.id == user_id)).mappings().one_or_none()
        if user is None:
            raise unauthorized()
        return user

    def sign(self, user_id, kind, expires):
        return jwt.encode(
            {"sub": str(user_id), "type": kind, "exp": expires, "jti": uuid4().hex},
            self.secret, algorithm="HS256",
        )

    def decode(self, token, kind: Literal["access", "refresh"]):
        try:
            claims = jwt.decode(token, self.secret, algorithms=["HS256"],
                                options={"verify_exp": False, "require": ["sub", "type", "exp"]})
            if claims["type"] != kind or type(claims["exp"]) is not int:
                raise ValueError
            user_id = int(claims["sub"])
        except (jwt.InvalidTokenError, ValueError):
            raise unauthorized() from None
        if self.clock().timestamp() >= claims["exp"]:
            if kind == "access":
                raise unauthorized("ACCESS_TOKEN_EXPIRED", "访问凭证已过期")
            raise unauthorized()
        return user_id, claims["exp"]

    def login(self, credentials):
        with self.engine.connect() as connection:
            user = connection.execute(self.active_accounts().where(
                users.c.username == credentials.username,
            )).mappings().one_or_none()
        encoded = user["password_hash"] if user is not None else self.dummy_hash
        if not passwords.verify(credentials.password, encoded) or user is None:
            raise unauthorized(message="账号或密码错误")
        now = self.clock()
        return {
            "user": public_user(user),
            "access_token": self.sign(user["id"], "access", int((now + ACCESS_DURATION).timestamp())),
            "refresh_token": self.sign(user["id"], "refresh", int((now + SESSION_DURATION).timestamp())),
        }

    def refresh(self, token):
        user_id, deadline = self.decode(token, "refresh")
        with self.engine.connect() as connection:
            if connection.scalar(self.active_accounts().where(users.c.id == user_id)) is None:
                raise unauthorized()
        expires = min(int((self.clock() + ACCESS_DURATION).timestamp()), deadline)
        return {"access_token": self.sign(user_id, "access", expires)}


def list_classes(connection, user):
    statement = select(classes.c.id, classes.c.name, classes.c.teacher_id).order_by(classes.c.id)
    if user["role"] == "teacher":
        statement = statement.where(classes.c.teacher_id == user["id"])
    return [dict(row) for row in connection.execute(statement).mappings()]
