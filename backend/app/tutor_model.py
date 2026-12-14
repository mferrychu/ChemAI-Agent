import json
import re
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from .tutor_tools import requested_question

PRACTICE_HINT_ONLY = "这轮由系统补充鼓励及下一步安排。请只回答学生当前的问题，每次最多给一个提示。"


class FakeTutor(BaseChatModel):
    """离线运行同一个工具循环，用真实业务结果合成可复现的回复。"""

    @property
    def _llm_type(self):
        return "chemai-fake"

    def bind_tools(self, tools, *, tool_choice=None, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs: Any):
        index = max(i for i, message in enumerate(messages) if isinstance(message, HumanMessage))
        question = messages[index].text
        results = [message for message in messages[index + 1:] if isinstance(message, ToolMessage)]
        system = next((message.text for message in messages if isinstance(message, SystemMessage)), "")
        if results:
            response = AIMessage(content=self.reply(results[-1], system))
        else:
            name, args = self.select_tool(question, system)
            response = AIMessage(content="", tool_calls=[{
                "name": name, "args": args, "id": "fake-tool-call",
            }]) if name else AIMessage(content=self.plain_reply(messages[:index], question, system))
        return ChatResult(generations=[ChatGeneration(message=response)])

    @staticmethod
    def select_tool(question, system):
        numbered = re.search(r"\d+", question)
        number = int(numbered[0]) if numbered else None

        reference = re.search(r"上次已确认的题号：([0-9,]+)", system)
        references = tuple(map(int, reference[1].split(","))) if reference else ()
        question_id = requested_question(question, references)
        if question_id is not None and "学生身份" in system:
            return "add_review", {"question_id": question_id}
        if re.search(r"弱|画像|学习情况", question) and "学生身份" in system and "班" not in question:
            return "student_profile", {}
        if number and re.search(r"为什么错|错题", question):
            return "explain_mistake", {"question_id": number}
        targeted = re.fullmatch(
            r"(搜(?:题)?|找(?:题)?|给我|推荐)\s*([一二两三四五六七八九十\d]+)\s*道"
            r"\s*(?:(简单|基础|中等|困难|较难)的?)?\s*(.+?)题\s*(练习|练)?[。！!？?]?",
            question,
        )
        if targeted:
            verb, count, difficulty, topic, exercise = targeted.groups()
            numerals = dict(zip("一二两三四五六七八九十", (1, 2, 2, 3, 4, 5, 6, 7, 8, 9, 10)))
            levels = {"简单": 1, "基础": 1, "中等": 2, "困难": 3, "较难": 3}
            args = {"limit": int(count) if count.isdecimal() else numerals.get(count, 5)}
            if difficulty:
                args["difficulty"] = levels[difficulty]
            if exercise or verb in {"给我", "推荐"}:
                if "学生身份" in system and PRACTICE_HINT_ONLY not in system:
                    return "recommend_practice", args | {"topic": topic}
            else:
                return "search_questions", args | {"keyword": topic}
        if PRACTICE_HINT_ONLY not in system and re.search(r"练几|推荐.*题|同类题|布置练习", question):
            return "recommend_practice", {}
        if re.search(r"到期|待复习", question):
            return "due_review", {}
        if number and re.search(r"考试.*结果|成绩", question):
            key = "paper_id" if "教师身份" in system else "attempt_id"
            return "exam_results", {key: number}
        if re.search(r"我们班|班级|全班", question) and "教师身份" in system:
            return "class_report", {}
        if number and "地图" in question:
            return "knowledge_map", {"point_id": number}
        match = re.search(r"(搜题|找题|知识点)[：:\s]*(.+)", question)
        if match:
            return ("find_knowledge" if match[1] == "知识点" else "search_questions"), {"keyword": match[2]}
        return None, {}

    @staticmethod
    def reply(result, system):
        try:
            data = json.loads(result.text)
        except ValueError:
            return result.text or "当前没有可用的查询结果。"
        if result.name == "student_profile":
            names = "、".join(point["name"] for point in data["weak_points"])
            return (f"你目前的弱项是 **{names}**。" if names else "当前还没有足够的作答记录来判断弱项。") + (
                f"今天有 {data['due_count']} 道待复习。"
            )
        if result.name == "class_report":
            points = "、".join(point["name"] for point in data["knowledge_points"])
            return f"**{data['class_name']}** 已发布 {data['exam_count']} 次考试。" + (
                f"错误率靠前的知识点有 {points}。" if points else "当前没有已判分的知识点统计。"
            )
        if result.name == "recommend_practice":
            ids = "、".join(str(value) for value in data["question_ids"])
            return f"找到 {len(data['question_ids'])} 道题。为你选了题号 **{ids}**，可以点击「去练」。" if ids else "当前没有符合条件的练习题。"
        if result.name == "add_review":
            return data.get("message") or f"第 {data['question_id']} 题已安排复习，到期日为 {data['due_date']}。"
        if result.name == "explain_mistake":
            if "最多给一个" in system:
                return FakeTutor.practice_hint(system)
            return (f"**错因**　对照你的作答 {data['student_answer']} 和正确答案 {data['answer']}。\n\n"
                    f"**正确思路**　{data['explanation'] or '先逐项检查题干条件。'}")
        if result.name == "search_questions":
            levels = {1: "简单", 2: "中等", 3: "困难"}
            items = data["items"]
            if not items:
                return "未找到符合条件的题目。"
            details = "\n".join(f"- {row['id']}　{row['stem']}（{levels[row['difficulty']]}）" for row in items)
            return f"找到 {len(items)} 道题。\n\n{details}"
        if result.name == "find_knowledge":
            return "\n".join(f"- {row['id']}　{row['name']}" for row in data["items"]) or "未找到匹配内容。"
        if result.name == "exam_results":
            if "items" in data:
                return f"已判分 {data['graded_count']} 人，平均分 {data['average_score']}。" if data["graded_count"] else "当前无人已判分。"
            return f"这次考试的成绩为 {data['score']}。" if data["score"] is not None else "这次考试尚无成绩。"
        if result.name == "due_review":
            return f"今日有 {data['total']} 道待复习。"
        if result.name == "knowledge_map":
            return f"知识点是 {data['point']['name']}，直接下级有 {len(data['children'])} 个。"
        return "当前没有可用的查询结果。"

    @staticmethod
    def plain_reply(previous, question, system):
        if "学生身份" in system and re.search(r"我们班|班级|全班", question):
            return "学生账号只能查自己的学习数据。我们可以先看看你的弱项。"
        if "复习" in question and re.search(r"加|放", question):
            return "请明确指定要加入复习的一道题，例如：请把第 1 题加入复习。"
        if "最多给一个" in system:
            return FakeTutor.practice_hint(system)
        if "依次说明错因" in system:
            return "发我一道实际答错的题号，我们可以按错因、正确思路和同类题一起复盘。"
        if previous and "刚才" in question:
            prior = [message.text for message in previous if isinstance(message, HumanMessage)]
            if prior:
                return f"你刚才问的是「{prior[-1]}」，可以接着说。"
        return "你好！我是化学助教。\n\n**你想了解哪个知识点？**"

    @staticmethod
    def practice_hint(system):
        hint = "先找出题目给出的已知条件，判断它们能支持哪一步。"
        return "做错几次很正常，下一题可以试着降一档。\n\n" + hint if "连续答错三次" in system else hint
