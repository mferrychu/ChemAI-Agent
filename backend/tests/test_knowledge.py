from pwdlib import PasswordHash
from sqlalchemy import insert, select, text

from backend.app.storage import database_engine, migrate, questions, seed_accounts, seed_questions, users, utcnow

from backend.tests.conftest import auth
from backend.tests.test_exams import data, prepare, school


def test_edit_and_delete_knowledge_preserve_parent_and_question_links(school):
    client, engine, teacher, _ = school
    root = "/api/teacher/knowledge"
    parent = data(client.post(root, headers=teacher, json={"name": "上级"}), 201)["id"]
    point = data(client.post(root, headers=teacher, json={"name": "子级", "parent_id": parent}), 201)["id"]
    endpoint = f"{root}/{point}"
    with engine.begin() as connection:
        connection.execute(insert(users).values(
            username="knowledge_other", name="其他教师", role="teacher",
            password_hash=PasswordHash.recommended().hash("chemai123"),
        ))
    other = auth(client, "knowledge_other")
    assert client.put(endpoint, headers=other, json={"name": "越权改名"}).status_code == 403
    assert client.delete(endpoint, headers=other).status_code == 403
    assert client.delete(f"{root}/{parent}", headers=teacher).status_code == 409
    assert client.put(endpoint, headers=teacher, json={"name": "自己", "parent_id": point}).status_code == 400
    assert client.put(f"{root}/{parent}", headers=teacher, json={"name": "第三层", "parent_id": 1}).status_code == 400
    classification = "/api/questions/1/classification"
    data(client.put(classification, headers=teacher, json={"links": [{"knowledge_point_id": point}]}))
    updated = data(client.put(endpoint, headers=teacher, json={"name": "改名后", "aliases": ["别名"], "parent_id": 1}))
    assert (updated["name"], updated["aliases"], updated["parent_id"], updated["question_count"]) == ("改名后", ["别名"], 1, 1)
    assert client.delete(endpoint, headers=teacher).status_code == 409
    assert data(client.get(classification, headers=teacher))[0]["knowledge_point_id"] == point
    data(client.put(classification, headers=teacher, json={"links": []}))
    assert data(client.delete(endpoint, headers=teacher)) == {"id": point}
    assert client.get(endpoint, headers=teacher).status_code == 404


def test_knowledge_migration_preserves_shared_and_near_synonym_tags(database):
    engine = database_engine(database)
    with engine.begin() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        migrate(connection, "07_spaced_review")
        teacher = seed_accounts(connection)
        ids = seed_questions(connection, teacher)
        connection.execute(text("UPDATE questions SET knowledge_tag = :tag WHERE id = :id"), [
            {"id": question_id, "tag": tag}
            for question_id, tag in zip(ids, ("氧化还原", "氧化还原", "氧化还原反应"), strict=True)
        ])
        other = connection.scalar(insert(users).values(
            username="other", name="另一位教师", role="teacher", password_hash="unused",
        ).returning(users.c.id))
        connection.execute(insert(questions).values(
            stem="另一道题", type="fill", options=[], answer="A", created_by=other, created_at=utcnow(),
            status="approved", difficulty=2,
        ))
        connection.execute(text("UPDATE questions SET knowledge_tag = '氧化还原' WHERE created_by = :teacher"),
                           {"teacher": other})
        before = connection.execute(select(questions).order_by(questions.c.id)).all()
        migrate(connection, "08_knowledge")
        assert connection.execute(select(questions).order_by(questions.c.id)).all() == before
        assert "knowledge_tag" not in {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(questions)")}
        assert connection.execute(text("""
            SELECT knowledge_points.name, knowledge_points.created_by, question_knowledge_points.question_id
            FROM knowledge_points JOIN question_knowledge_points
                ON knowledge_points.id = question_knowledge_points.knowledge_point_id
            ORDER BY question_knowledge_points.question_id
        """)).all() == [("氧化还原", teacher, 1), ("氧化还原", teacher, 2),
                       ("氧化还原反应", teacher, 3), ("氧化还原", teacher, 4)]
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []



def test_merge_updates_tree_aliases_and_live_statistics(school):
    client, _, teacher, student = school
    root = "/api/teacher/knowledge"
    source = data(client.post(root, headers=teacher, json={"name": "价态变化", "aliases": ["化合价变化"]}), 201)
    source_id = source["id"]
    child = data(client.post(root, headers=teacher, json={"name": "电子转移", "parent_id": source_id}), 201)
    leaf = data(client.post(root, headers=teacher, json={"name": "反应类型", "parent_id": 1}), 201)

    def merge(target):
        return client.post(f"{root}/{source_id}/merge", headers=teacher, json={"target_id": target})

    assert merge(source_id).status_code == 400
    assert merge(child["id"]).status_code == 400
    assert merge(leaf["id"]).status_code == 400
    assert client.post(root, headers=teacher, json={"name": "第三层", "parent_id": child["id"]}).status_code == 400
    classification = "/api/questions/1/classification"
    links = [{"knowledge_point_id": 1, "weight": 1}, {"knowledge_point_id": source_id, "weight": 2}]
    assert data(client.put(classification, headers=teacher, json={"links": links})) == links
    assert client.put("/api/questions/1", headers=teacher, json={
        "stem": "改题干", "type": "fill", "answer": "A", "difficulty": 1,
    }).status_code == 400
    for _ in range(2):
        _, attempt = prepare(client, teacher, student)
        data(client.post(attempt + "/start", headers=student))
        data(client.post(attempt + "/submit", headers=student, json={"answers": {"1": "B"}}))
    weak = "/api/student/weak-points"
    assert [(p["name"], p["attempt_count"]) for p in data(client.get(weak, headers=student))] == [
        ("氧化还原", 2), ("价态变化", 2),
    ]
    target = data(merge(1))
    assert target["aliases"] == ["价态变化", "化合价变化"]
    assert data(client.get(f"{root}/{child['id']}", headers=teacher))["parent_id"] == 1
    assert data(client.get(classification, headers=teacher)) == [{"knowledge_point_id": 1, "weight": 2}]
    assert [(p["name"], p["attempt_count"]) for p in data(client.get(weak, headers=student))] == [("氧化还原", 2)]
    assert merge(1).status_code == 404


def test_merge_permissions_and_transaction_rollback(school):
    client, engine, teacher, _ = school
    with engine.begin() as connection:
        connection.execute(insert(users).values(
            username="teacher02", name="老师二", role="teacher",
            password_hash=PasswordHash.recommended().hash("chemai123"),
        ))
    other = auth(client, "teacher02")
    own_question = data(client.post("/api/questions", headers=other, json={
        "stem": "他人题目", "type": "fill", "answer": "A", "difficulty": 1,
    }), 201)
    other_url = f"/api/questions/{own_question['id']}/classification"
    assert client.put(other_url, headers=teacher, json={"links": []}).status_code == 403
    assert client.put("/api/questions/1/classification", headers=other, json={"links": []}).status_code == 403
    data(client.put(other_url, headers=other, json={"links": [{"knowledge_point_id": 2}]}))
    merge_url = "/api/teacher/knowledge/2/merge"
    rejected = client.post(merge_url, headers=teacher, json={"target_id": 1})
    assert rejected.status_code == 403
    assert "题库" in rejected.json()["error"]["message"]
    assert "他人题目" not in rejected.text
    data(client.put(other_url, headers=other, json={"links": []}))
    before = data(client.get("/api/teacher/knowledge", headers=teacher))
    with engine.begin() as connection:
        connection.exec_driver_sql("""
            CREATE TRIGGER fail_merge BEFORE DELETE ON knowledge_points
            BEGIN SELECT RAISE(ABORT, 'merge interrupted'); END
        """)
    assert client.post(merge_url, headers=teacher, json={"target_id": 1}).status_code == 500
    assert data(client.get("/api/teacher/knowledge", headers=teacher)) == before
    assert data(client.get("/api/questions/3/classification", headers=teacher)) == [{"knowledge_point_id": 2, "weight": 1}]
