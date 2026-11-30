from dotenv import load_dotenv
import os
import sys
from dataclasses import dataclass, field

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
    """
    OPENAI_BASE_URL: str
    MODEL: str
    DATA_BASE_URL: str
    OPENAI_API_KEY: str = field(repr=False)
    CONDITION: str
    AUTO_APPROVE: bool

def read_condition():
    """Reads the study condition from the environment variable CONDITION.

    Stops the program with an error message if it is missing or not "preview"/"direct".
    The condition is only used in the code; it never reaches the system prompt.

    Returns:
        str: "preview" or "direct"
    """
    condition = os.getenv("CONDITION")
    if condition not in("preview", "direct"):
                sys.exit(f"CONDITION must be 'preview' or 'direct', got: {condition}")

    return condition

def load_config():
    """Loads all settings from the environment and .env; environment variables win.

    Stops the program with an error message if a required variable is missing
    or CONDITION is invalid.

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

    values["AUTO_APPROVE"] = os.getenv("AUTO_APPROVE") == "1"

    return Config(**values)
    

