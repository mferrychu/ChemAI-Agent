import pytest
from sqlalchemy import func, select

from backend.app.practice_tables import practice_responses
from backend.app.review_tables import review_tasks
from backend.tests.conftest import auth
from backend.tests.test_exams import data, prepare, school

PATH = "/api/student/practice"


def issue(client, student, question_ids=None):
    return data(client.post(PATH + "/next", headers=student, json={"question_ids": question_ids}))


def answer(client, student, prompt, value):
    return client.post(f"{PATH}/{prompt['id']}/submit", headers=student, json={"answer": value})


def add_question(client, teacher, name, difficulty, point=1):
    item = data(client.post("/api/questions", headers=teacher, json={
        "stem": name, "type": "fill", "answer": "NaCl", "difficulty": difficulty, "explanation": "氯化钠",
    }), 201)
    url = f"/api/questions/{item['id']}"
    if point is not None:
        data(client.put(url + "/classification", headers=teacher, json={"links": [{"knowledge_point_id": point}]}))
    data(client.patch(url + "/status", headers=teacher, json={"status": "approved"}))
    return item


def baseline_weakness(client, teacher, student):
    for _ in range(2):
        _, attempt = prepare(client, teacher, student)
        data(client.post(attempt + "/start", headers=student))
        data(client.post(attempt + "/submit", headers=student, json={"answers": {"1": "B"}}))


def test_practice_ownership_stale_progress_and_idempotency(school):
    client, engine, teacher, student = school
    first = issue(client, student)
    assert first["cold_start"] and first["target_level"] == 2
    assert set(first["question"]) == {"stem", "type", "options"}
    second = issue(client, student)
    other = auth(client, "student02")
    assert answer(client, other, first, "A").status_code == 403
    assert client.get(f"{PATH}/{first['id']}/result", headers=other).status_code == 403
    initial = data(answer(client, student, first, "A"))
    stale = answer(client, student, second, "B")
    assert stale.status_code == 409 and "下一题" in stale.json()["error"]["message"]
    assert data(answer(client, student, first, "B")) == initial
    new_prompt = issue(client, student)
    assert new_prompt["id"] not in {first["id"], second["id"]}
    assert data(answer(client, student, new_prompt, "A"))["next_level"] == 3
    assert issue(client, student)["target_level"] == 3
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(practice_responses)) == 2


def test_practice_is_protected_on_issue_submit_and_result(school):
    client, _, teacher, student = school
    extra = add_question(client, teacher, "练习备用", 2)
    completed = issue(client, student, [1])
    data(answer(client, student, completed, "B"))
    pending = issue(client, student, [1])
    _, attempt = prepare(client, teacher, student)
    data(client.post(attempt + "/start", headers=student))
    assert answer(client, student, completed, "A").status_code == 403
    assert answer(client, student, pending, "A").status_code == 403
    assert client.get(f"{PATH}/{completed['id']}/result", headers=student).status_code == 403
    assert issue(client, student)["question"]["stem"] == extra["stem"]
    assert issue(client, student, [1, extra["id"]])["index"] == 1
    assert issue(client, student, [1])["question"] is None
    unavailable = data(client.post(PATH + "/next", headers=student,
                                   json={"question_ids": [1], "recommended": True}))
    assert unavailable["question"] is None and "正在作答的试卷" in unavailable["unavailable_reason"]
    data(client.post(attempt + "/submit", headers=student, json={"answers": {"1": "A"}}))
    assert data(answer(client, student, pending, "A"))["correct"] is True


def test_practice_wrong_answers_affect_personal_statistics_and_protect_questions(school):
    client, engine, teacher, student = school
    extra = add_question(client, teacher, "只练不用考", 1)
    url = f"/api/questions/{extra['id']}"
    unissued = add_question(client, teacher, "尚无作答", 1)
    issue(client, student, [unissued["id"]])
    data(client.delete(f"/api/questions/{unissued['id']}", headers=teacher))
    for value in ("错误原答案", "NaCl"):
        prompt = issue(client, student, [extra["id"]])
        result = data(answer(client, student, prompt, value))
        assert result["explanation"] == "氯化钠"
    weak = data(client.get("/api/student/weak-points", headers=student))
    assert weak == [{"id": 1, "name": "氧化还原", "attempt_count": 2, "wrong_count": 1, "error_rate": 0.5}]
    mistakes = data(client.get("/api/student/mistakes?source=practice", headers=student))
    assert [(row["question_id"], row["student_answer"]) for row in mistakes] == [(extra["id"], "错误原答案")]
    assert data(client.get("/api/student/mistakes?source=exam", headers=student)) == []
    assert "练习记录" in client.delete(url, headers=teacher).json()["error"]["message"]
    feedback = data(client.post(f"/api/student/review/{extra['id']}", headers=student, json={"answer": "NaCl"}))
    assert feedback["level"] is None and feedback["previous_answer"] == "错误原答案"
    with engine.connect() as connection:
        assert connection.execute(select(review_tasks)).all() == []


def test_practice_keeps_target_when_actual_difficulty_is_relaxed(school):
    client, _, teacher, student = school
    baseline_weakness(client, teacher, student)
    low = add_question(client, teacher, "一档弱项题", 1)
    for _ in range(2):
        data(answer(client, student, issue(client, student, [1]), "A"))
    prompt = issue(client, student)
    assert prompt["target_level"] == 3 and prompt["question"]["stem"] == low["stem"]
    result = data(answer(client, student, prompt, "错"))
    assert (result["target_level"], result["difficulty"], result["next_level"]) == (3, 1, 2)
    assert issue(client, student)["target_level"] == 2


@pytest.mark.parametrize(("candidate_count", "attempt_count"), [(10, 10), (3, 22)])
def test_practice_avoidance_windows_allow_small_banks(school, candidate_count, attempt_count):
    client, _, teacher, student = school
    baseline_weakness(client, teacher, student)
    for number in range(candidate_count - 1):
        add_question(client, teacher, f"候选题 {number + 1}", number % 3 + 1)
    stems = []
    for _ in range(attempt_count):
        prompt = issue(client, student)
        stems.append(prompt["question"]["stem"])
        result = data(answer(client, student, prompt, "错误"))
        assert result["correct"] is False
    assert len(set(stems[:candidate_count])) == candidate_count


def test_practice_prefers_difficulty_in_first_nonempty_window(school):
    client, _, teacher, student = school
    baseline_weakness(client, teacher, student)
    low = add_question(client, teacher, "可用一档", 1)
    target = add_question(client, teacher, "可用三档", 3)
    data(answer(client, student, issue(client, student, [1]), "A"))
    for _ in range(2):
        data(answer(client, student, issue(client, student, [target["id"]]), "NaCl"))
    assert issue(client, student)["question"]["stem"] == low["stem"]
    data(answer(client, student, issue(client, student, [low["id"]]), "NaCl"))
    for _ in range(10):
        data(answer(client, student, issue(client, student, [1]), "A"))
    weakened_window = issue(client, student)
    assert weakened_window["target_level"] == 3
    assert weakened_window["question"]["stem"] == target["stem"]


def test_cold_start_avoids_repeats_without_leaving_middle_difficulty(school):
    client, _, teacher, student = school
    for index in range(2):
        add_question(client, teacher, f"中档候选 {index}", 2, point=None)
    for level in (1, 3):
        add_question(client, teacher, f"其他档位 {level}", level, point=None)
    stems = []
    for _ in range(22):
        prompt = issue(client, student)
        assert prompt["cold_start"]
        stems.append(prompt["question"]["stem"])
        result = data(answer(client, student, prompt, "A" if prompt["question"]["type"] == "single" else "NaCl"))
        assert result["difficulty"] == 2
    assert len(set(stems[:3])) == 3
    assert set(stems) == set(stems[:3])
