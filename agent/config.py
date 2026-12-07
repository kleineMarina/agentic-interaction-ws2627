from dotenv import load_dotenv
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime

@dataclass
class Config:
    """All settings of one run, read from the environment and .env.

    Attributes:
        OPENAI_BASE_URL (str): the URL of the model provider's API
        MODEL (str): the name of the language model
        DATA_BASE_URL (str): the base URL of the mock data repository
        OPENAI_API_KEY (str): the API key; hidden when the config is printed
        CONDITION (str): the study condition, "preview" or "direct"
        AUTO_APPROVE (bool): True if AUTO_APPROVE=1, approves irreversible actions without asking
        NOW (str or None): the time from the environment variable NOW (YYYY-MM-DDTHH:MM),
            which replaces "now" from context.json; None if it is not set
    """
    OPENAI_BASE_URL: str
    MODEL: str
    DATA_BASE_URL: str
    OPENAI_API_KEY: str = field(repr=False)
    CONDITION: str
    AUTO_APPROVE: bool
    NOW: str | None

def read_condition():
    """Reads the study condition from the environment variable CONDITION.

    Stops the program with an error message if it is missing or not "preview"/"direct".
    The condition is only used in the code; it never reaches the system prompt.

    Returns:
        str: "preview" or "direct"
    """
    condition = os.getenv("CONDITION")
    if condition not in ("preview", "direct"):
        sys.exit(f"CONDITION must be 'preview' or 'direct', got: {condition}")

    return condition

def read_now():
    """Reads the settable time from the environment variable NOW.

    NOW is optional. If it is set, it must have the format YYYY-MM-DDTHH:MM
    (e.g. 2026-10-29T23:10); otherwise the program stops with an error message.

    Returns:
        str or None: the time from NOW, or None if NOW is not set
    """
    now = os.getenv("NOW")
    if now is not None and not check_now_format(now):
        sys.exit(f"NOW must have the format YYYY-MM-DDTHH:MM, got: {now}")

    return now

def load_config():
    """Loads all settings from the environment and .env; environment variables win.

    Stops the program with an error message if a required variable is missing,
    CONDITION is invalid or NOW has the wrong format.

    Returns:
        Config: the settings of this run
    """
    load_dotenv()

    names = ["OPENAI_BASE_URL", "MODEL", "OPENAI_API_KEY", "DATA_BASE_URL"]
    values = {name: os.getenv(name) for name in names}
    missing = [name for name, value in values.items() if not value]
    if missing:
        sys.exit(f"Missing environment variable(s): {', '.join(missing)}")

    # Strip trailing slashes: the URLs are joined with "/" later, and a "//" can cause a 404
    values["OPENAI_BASE_URL"] = values["OPENAI_BASE_URL"].rstrip("/")
    values["DATA_BASE_URL"] = values["DATA_BASE_URL"].rstrip("/")
    values["CONDITION"] = read_condition()
    values["NOW"] = read_now()

    values["AUTO_APPROVE"] = os.getenv("AUTO_APPROVE") == "1"

    return Config(**values)
    

def check_now_format(now):
    """Checks whether NOW is a real date and time in the format YYYY-MM-DDTHH:MM.

    Args:
        now (str): the value to check, e.g. "2026-10-29T23:10"

    Returns:
        bool: True if the format is correct, False otherwise (e.g. "2026-10-29T25:00")
    """
    try:
        datetime.strptime(now, '%Y-%m-%dT%H:%M')
        ret = True
    except ValueError:
        ret = False

    return ret