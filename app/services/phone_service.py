import re


def normalize_phone_number(value):
    phone_number = str(value or "").strip()
    if ":" in phone_number:
        phone_number = phone_number.split(":", 1)[1]
    phone_number = re.sub(r"[\s()-]", "", phone_number)
    if phone_number.startswith("00"):
        phone_number = f"+{phone_number[2:]}"
    elif phone_number.startswith("0") and len(phone_number) == 11:
        phone_number = f"+44{phone_number[1:]}"
    elif phone_number.isdigit() and 10 <= len(phone_number) <= 15:
        phone_number = f"+{phone_number}"
    if not re.fullmatch(r"\+[1-9]\d{7,14}", phone_number):
        return None
    return phone_number


def incoming_phone_number(values):
    for field in ("From", "WaId", "Caller", "Author", "Participant"):
        phone_number = normalize_phone_number(values.get(field))
        if phone_number:
            return phone_number
    return None
