"""WhatsApp reminder sender (fictional). Numbers must be in E.164 form, for example +919876543210."""


def normalize_phone(raw):
    digits = "".join(char for char in raw if char.isdigit())
    return "+" + digits
