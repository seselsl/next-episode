from app.services.sms_service import SmsService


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
    return {
        "kind": kind,
        "message": text,
        "characters": len(text),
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
            messages.append(_message(
                "scene", SmsService.format_scene(scene, question), question
            ))
            if question:
                messages.append(_message(
                    "reminder", SmsService.format_question_reminder(question), question
                ))
                if question["type"] != "story_choice":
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
                if question["type"] != "story_choice":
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
