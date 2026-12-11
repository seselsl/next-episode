import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORLD_DIR = ROOT / "stories" / "christmas_winter_wonderland"

EPISODES = [
    {
        "title": "The First Snow",
        "hook": "A snowflake lands on a blank postcard in [YOUR NAME]'s hand.",
        "choice": "Do you follow the postcard to the frozen village?",
        "place": "the lantern bridge",
        "pattern": "numbers carved into the snow",
        "math": "lantern fuel",
        "logic": "three snowy paths",
        "vocab": "glimmering",
        "reveal": "The postcard gains one line: THE WINTER WONDERLAND IS LOSING ITS LIGHT.",
    },
    {
        "title": "The Missing Bell",
        "hook": "The village bell has vanished before the first carol can begin.",
        "choice": "Do you search the clock tower or follow the silver tracks?",
        "place": "the empty bell tower",
        "pattern": "chime marks scratched around the tower",
        "math": "bells packed into delivery crates",
        "logic": "three hidden bell ropes",
        "vocab": "echoing",
        "reveal": "A tiny bell rings from beneath the snow, but its note comes from far away.",
    },
    {
        "title": "The Lantern Trail",
        "hook": "Blue lanterns appear one by one along a path that was not there before.",
        "choice": "Do you trust the lanterns and enter the forest?",
        "place": "the blue-light forest",
        "pattern": "flashes from the lanterns",
        "math": "candles needed for the trail",
        "logic": "three lantern keepers",
        "vocab": "luminous",
        "reveal": "The trail ends at a frozen gate marked SEVEN NIGHTS TO WONDERLAND.",
    },
    {
        "title": "The Gingerbread Station",
        "hook": "A tiny station made from gingerbread appears between two snowdrifts.",
        "choice": "Do you board the peppermint train or inspect the ticket office?",
        "place": "the gingerbread platform",
        "pattern": "icing marks on a timetable",
        "math": "peppermint tickets shared among travellers",
        "logic": "three platform signs",
        "vocab": "fragrant",
        "reveal": "The timetable lists one destination: THE NIGHT BEFORE CHRISTMAS.",
    },
    {
        "title": "The Frozen Lake",
        "hook": "A message is trapped beneath a lake as clear as glass.",
        "choice": "Do you cross the ice or call across the lake?",
        "place": "the mirror lake",
        "pattern": "cracks forming across the ice",
        "math": "distance across the frozen lake",
        "logic": "three safe stepping stones",
        "vocab": "delicate",
        "reveal": "Under the ice, the message says SOMEONE IS STEALING TOMORROW.",
    },
    {
        "title": "The Reindeer Clock",
        "hook": "Every clock in the village stops while one silver reindeer keeps moving.",
        "choice": "Do you follow the reindeer or repair the clock hands?",
        "place": "the clock workshop",
        "pattern": "ticks from the reindeer clock",
        "math": "minutes left before midnight",
        "logic": "three clockmakers",
        "vocab": "relentless",
        "reveal": "The reindeer turns north and reveals a star-shaped key on its collar.",
    },
    {
        "title": "The Star Before Christmas",
        "hook": "The North Star begins to fade on the last clear night of the first week.",
        "choice": "Do you carry the star key to the hilltop observatory?",
        "place": "the winter observatory",
        "pattern": "points of light across the sky",
        "math": "star maps divided among the group",
        "logic": "three telescope notes",
        "vocab": "resilient",
        "reveal": "The key opens a box. Inside is a map of Christmases that have not happened.",
    },
    {
        "title": "The Empty Sleigh",
        "hook": "The sleigh returns at dawn with its bells, reins and gifts, but no driver.",
        "choice": "Do you take the reins or search the snow for tracks?",
        "place": "the abandoned sleigh yard",
        "pattern": "hoof marks in the snow",
        "math": "gifts left in the sleigh",
        "logic": "three sets of tracks",
        "vocab": "deserted",
        "reveal": "A note under the seat reads FOLLOW THE CHRISTMAS THAT NEVER ARRIVED.",
    },
    {
        "title": "The North Wind",
        "hook": "A wind from the north begins carrying voices backward through the village.",
        "choice": "Do you listen to the voices or build a shelter from the storm?",
        "place": "the north ridge",
        "pattern": "rhythms inside the wind",
        "math": "distance covered by the storm",
        "logic": "three wind chimes",
        "vocab": "fierce",
        "reveal": "The wind names a place erased from every map: the Hollow Hearth.",
    },
    {
        "title": "The Carol of Echoes",
        "hook": "A familiar carol starts, but every chorus predicts something that happens next.",
        "choice": "Do you sing the next verse or listen in silence?",
        "place": "the echo chapel",
        "pattern": "notes written beside the carol",
        "math": "pages copied for the choir",
        "logic": "three versions of the last verse",
        "vocab": "haunting",
        "reveal": "The final chorus gives directions to the Hollow Hearth.",
    },
    {
        "title": "The Toymaker's Map",
        "hook": "The old toymaker reveals a map drawn inside a wooden music box.",
        "choice": "Do you turn the key or ask why the map was hidden?",
        "place": "the toymaker workshop",
        "pattern": "wooden cogs on the map",
        "math": "toy trains packed for the journey",
        "logic": "three workshop doors",
        "vocab": "intricate",
        "reveal": "The map is alive. It redraws itself whenever someone chooses a route.",
    },
    {
        "title": "The Midnight Train",
        "hook": "At midnight, a train arrives without tracks beneath its wheels.",
        "choice": "Do you board the midnight train?",
        "place": "the floating platform",
        "pattern": "signals outside the train windows",
        "math": "midnight journey times",
        "logic": "three sleeping carriages",
        "vocab": "suspended",
        "reveal": "Every passenger is holding a gift addressed to [YOUR NAME].",
    },
    {
        "title": "The Last Gift",
        "hook": "One final parcel waits in the centre of the Hollow Hearth.",
        "choice": "Do you open the parcel or protect it from the north wind?",
        "place": "the Hollow Hearth",
        "pattern": "ribbons tied around the parcel",
        "math": "gifts arranged in the old hall",
        "logic": "three messages hidden in the wrapping",
        "vocab": "precious",
        "reveal": "Inside is a small star. It has been keeping one last light alive.",
    },
    {
        "title": "Christmas Eve at Winter Wonderland",
        "hook": "Christmas Eve begins with no moon, no stars and one light left in the village.",
        "choice": "Do you carry the last light to the highest hill?",
        "place": "the snow-crowned hill",
        "pattern": "the final star sequence",
        "math": "the distance to the highest hill",
        "logic": "three possible routes to dawn",
        "vocab": "hopeful",
        "reveal": "The light reaches the sky. The missing star returns. Winter Wonderland is safe, and Christmas morning begins.",
    },
]

VOCAB = [
    ("glimmering", "Shining with a soft, unsteady light"),
    ("echoing", "Repeating a sound"),
    ("luminous", "Giving off light"),
    ("fragrant", "Having a pleasant smell"),
    ("delicate", "Easily damaged"),
    ("relentless", "Continuing without stopping"),
    ("resilient", "Able to recover after difficulty"),
    ("deserted", "Empty and abandoned"),
    ("fierce", "Strong and powerful"),
    ("haunting", "Staying in the mind in a mysterious way"),
    ("intricate", "Made with many small details"),
    ("suspended", "Hanging or held above the ground"),
    ("precious", "Very valuable or important"),
    ("hopeful", "Expecting that something good will happen"),
]


def answer_letter(index):
    return ("A", "B", "C")[index % 3]


def option_map(correct_index, correct_text, wrong_texts):
    values = list(wrong_texts)
    options = {}
    wrong_index = 0
    for index in range(3):
        key = ("A", "B", "C")[index]
        if index == correct_index:
            options[key] = correct_text
        else:
            options[key] = values[wrong_index]
            wrong_index += 1
    return options


def build_questions():
    questions = []
    for number, episode in enumerate(EPISODES, start=1):
        correct_index = number % 3
        questions.append(
            {
                "question_id": f"CWW-E{number}-CHOICE",
                "type": "story_choice",
                "difficulty": 1,
                "question": episode["choice"],
                "options": {
                    "A": "Take the brave route",
                    "B": "Follow the careful clue",
                    "C": "Help someone on the way",
                },
                "hint": "Every route helps the winter mystery continue.",
            }
        )

        start = number + 1
        step = number + 2
        sequence = [start + step * offset for offset in range(4)]
        next_value = start + step * 4
        correct_index = number % 3
        questions.append(
            {
                "question_id": f"CWW-E{number}-MP",
                "type": "mensa_pattern",
                "difficulty": 1 + (number % 3),
                "question": f"{', '.join(map(str, sequence))}, ?",
                "options": option_map(
                    correct_index,
                    str(next_value),
                    [str(next_value - step), str(next_value + step)],
                ),
                "correct": answer_letter(correct_index),
                "hint": "The same amount is added each time.",
            }
        )

        speed = 18 + number
        hours = 2 + number % 3
        distance = speed * hours
        correct_index = (number + 1) % 3
        questions.append(
            {
                "question_id": f"CWW-E{number}-MATH",
                "type": "advanced_math",
                "difficulty": 1 + (number % 4),
                "question": (
                    f"A winter cart travels {distance} miles in {hours} hours. "
                    "What is its average speed?"
                ),
                "options": option_map(
                    correct_index,
                    f"{speed} mph",
                    [f"{speed - 2} mph", f"{speed + 2} mph"],
                ),
                "correct": answer_letter(correct_index),
                "hint": "Speed equals distance divided by time.",
            }
        )

        correct_index = (number + 2) % 3
        directions = (
            ("north", "east", "west"),
            ("left", "right", "straight"),
            ("red", "blue", "silver"),
        )[number % 3]
        questions.append(
            {
                "question_id": f"CWW-E{number}-LOGIC",
                "type": "logic",
                "difficulty": 1 + (number % 4),
                "question": (
                    f"At {episode['place']}, the {directions[0]} clue is safe. "
                    f"The {directions[1]} clue repeats the safe direction, while "
                    f"the {directions[2]} clue points elsewhere. Which clue is safe?"
                ),
                "options": option_map(
                    correct_index,
                    directions[0].title(),
                    [directions[1].title(), directions[2].title()],
                ),
                "correct": answer_letter(correct_index),
                "hint": "Use the clue that identifies the safe direction directly.",
            }
        )

        word, meaning = VOCAB[number - 1]
        correct_index = number % 3
        questions.append(
            {
                "question_id": f"CWW-E{number}-VOCAB",
                "type": "vocabulary",
                "difficulty": 1 + (number % 4),
                "question": f"In the story, '{word}' means:",
                "options": option_map(
                    correct_index,
                    meaning,
                    ["No longer important", "Moving very quickly"],
                ),
                "correct": answer_letter(correct_index),
                "hint": "Use the way the word describes the winter scene.",
            }
        )
    return questions


def build_episode(number, source):
    season = 1 if number <= 7 else 2
    prefix = f"CWW-S{season}-E{number if number <= 7 else number - 7}"
    return {
        "episode_id": f"winter_wonderland_ep{number}",
        "title": source["title"],
        "story_title": "Christmas Winter Wonderland",
        "world": "christmas_winter_wonderland",
        "season": season,
        "scenes": [
            {
                "scene_id": f"{prefix}-S1",
                "message": (
                    f"[CHRISTMAS WINTER WONDERLAND]\n"
                    f"{source['hook']}\n"
                    "A new mystery is waiting before Christmas."
                ),
                "question_id": f"CWW-E{number}-CHOICE",
                "on_success": "The first clue appears in the snow.",
                "on_failure": "The snow waits for your choice.",
            },
            {
                "scene_id": f"{prefix}-S2",
                "message": (
                    f"At {source['place']}, you find {source['pattern']}.\n"
                    "Finish the pattern to open the route."
                ),
                "question_id": f"CWW-E{number}-MP",
                "on_success": "The route lights up beneath your feet.",
                "on_failure": "The pattern fades for a moment.",
            },
            {
                "scene_id": f"{prefix}-S3",
                "message": (
                    f"The next clue depends on {source['math']}.\n"
                    "Work through the winter calculation."
                ),
                "question_id": f"CWW-E{number}-MATH",
                "on_success": "The calculation unlocks a hidden note.",
                "on_failure": "The note stays frozen in place.",
            },
            {
                "scene_id": f"{prefix}-S4",
                "message": (
                    f"You must make sense of {source['logic']}.\n"
                    "Only careful reasoning will reveal the safe clue."
                ),
                "question_id": f"CWW-E{number}-LOGIC",
                "on_success": "The correct clue leads onward.",
                "on_failure": "The other clues disappear under the snow.",
            },
            {
                "scene_id": f"{prefix}-S5",
                "message": (
                    f"One word appears on the wall: {source['vocab']}.\n"
                    "Understanding it reveals the final direction."
                ),
                "question_id": f"CWW-E{number}-VOCAB",
                "on_success": "The final direction appears in silver light.",
                "on_failure": "The word remains hidden in the frost.",
            },
            {
                "scene_id": f"{prefix}-S6",
                "message": (
                    f"{source['reveal']}\n"
                    f"END OF EPISODE {number if number <= 7 else number - 7}"
                ),
                "reveal": True,
            },
        ],
    }


def main():
    WORLD_DIR.mkdir(parents=True, exist_ok=True)
    (WORLD_DIR / "questions.json").write_text(
        json.dumps({"questions": build_questions()}, indent=2) + "\n",
        encoding="utf-8",
    )
    for number, source in enumerate(EPISODES, start=1):
        episode = build_episode(number, source)
        (WORLD_DIR / f"winter_wonderland_ep{number}.json").write_text(
            json.dumps(episode, indent=2) + "\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
