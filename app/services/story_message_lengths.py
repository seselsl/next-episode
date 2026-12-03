from decimal import Decimal, ROUND_HALF_UP

from app.services.sms_service import SmsService


UK_GBP_PER_SEGMENT = Decimal("0.042324")
GSM7_BASIC = frozenset(
    "@\u00a3$\u00a5\u00e8\u00e9\u00f9\u00ec\u00f2\u00c7\n"
    "\u00d8\u00f8\r\u00c5\u00e5\u0394_\u03a6\u0393\u039b\u03a9"
    "\u03a0\u03a8\u03a3\u0398\u039e\u00c6\u00e6\u00df\u00c9"
    " !\"#\u00a4%&'()*+,-./0123456789:;<=>?"
    "\u00a1ABCDEFGHIJKLMNOPQRSTUVWXYZ\u00c4\u00d6\u00d1\u00dc\u00a7"
    "\u00bfabcdefghijklmnopqrstuvwxyz\u00e4\u00f6\u00f1\u00fc\u00e0"
)
GSM7_EXTENDED = frozenset("\f^{}\\[~]|\u20ac")


def estimate_sms_segments(text):
    if not text:
        return {"encoding": "GSM-7", "segments": 0}
    if all(char in GSM7_BASIC or char in GSM7_EXTENDED for char in text):
        encoding = "GSM-7"
        units = [2 if char in GSM7_EXTENDED else 1 for char in text]
        single_limit, multipart_limit = 160, 153
    else:
        encoding = "UCS-2"
        units = [2 if ord(char) > 0xFFFF else 1 for char in text]
        single_limit, multipart_limit = 70, 67

    if sum(units) <= single_limit:
        segments = 1
    else:
        segments, used = 1, 0
        for size in units:
            if used + size > multipart_limit:
                segments += 1
                used = 0
            used += size
    return {"encoding": encoding, "segments": segments}


def _scene_questions(scene, questions):
    if scene.get("reveal"):
        return [None]
    if scene.get("question_id"):
        candidates = [
            question for question in questions
            if question["question_id"] == scene["question_id"]
        ]
    else:
        candidates = [
            question for question in questions
            if question["type"] == scene["question_type"]
        ]
    if not candidates:
        raise LookupError(f"No questions available for scene '{scene['scene_id']}'")
    return candidates


def _message(kind, text, question=None, previous_question=None):
    estimate = estimate_sms_segments(text)
    estimated_cost = (UK_GBP_PER_SEGMENT * estimate["segments"]).quantize(
        Decimal("0.00001"), rounding=ROUND_HALF_UP
    )
    return {
        "kind": kind,
        "message": text,
        "characters": len(text),
        **estimate,
        "estimated_uk_cost_gbp": str(estimated_cost),
        "question_id": question["question_id"] if question else None,
        "previous_question_id": (
            previous_question["question_id"] if previous_question else None
        ),
    }


def episode_message_lengths(episode, question_service):
    questions = question_service.list_questions()
    scenes = episode["scenes"]
    result = []
    for index, scene in enumerate(scenes):
        scene_questions = _scene_questions(scene, questions)
        messages = []
        for question in scene_questions:
            for message in SmsService.format_scene_messages(scene, question):
                messages.append(_message("scene", message, question))
            if question:
                messages.append(_message(
                    "reminder", SmsService.format_question_reminder(question), question
                ))
                if question["type"] != "story_choice":
                    if scene.get("on_wrong_complete"):
                        messages.append(_message(
                            "completion_after_wrong_answer",
                            SmsService.format_wrong_completion(scene, question),
                            question,
                        ))
                    else:
                        messages.append(_message(
                            "retry",
                            SmsService.format_hint_retry(
                                question, question["hint"], scene["on_failure"]
                            ),
                            question,
                        ))
            if index:
                previous = scenes[index - 1]
                if not previous.get("reveal"):
                    for previous_question in _scene_questions(previous, questions):
                        messages.append(_message(
                            "transition",
                            SmsService.format_transition(
                                previous["on_success"], scene, question
                            ),
                            question,
                            previous_question,
                        ))
                        if previous_question["type"] != "story_choice":
                            messages.append(_message(
                                "transition_after_second_wrong_answer",
                                SmsService.format_transition(
                                    SmsService.format_answer_reveal(
                                        previous_question, previous["on_success"]
                                    ),
                                    scene,
                                    question,
                                ),
                                question,
                                previous_question,
                            ))
            if index == len(scenes) - 1 and question:
                messages.append(_message(
                    "completion", scene["on_success"], question
                ))
                if question["type"] != "story_choice" and not scene.get(
                    "on_wrong_complete"
                ):
                    messages.append(_message(
                        "completion_after_second_wrong_answer",
                        SmsService.format_answer_reveal(question, scene["on_success"]),
                        question,
                    ))
        result.append({"scene_id": scene["scene_id"], "messages": messages})
    return {
        "episode_id": episode["episode_id"],
        "title": episode["title"],
        "scenes": result,
    }
