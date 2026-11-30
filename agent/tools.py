from datetime import datetime
import httpx
from pathlib import Path
import json


# --- Tool schemas: what the model sees -------------------------------------
# Rule: the parameter names in a schema must be the same as the parameter
# names of the tool function, because run_tool calls it with function(**args).

DATE_PARAM = {"type": "string", "description": "The day to look up, format YYYY-MM-DD, e.g. 2026-10-29"}
CITY_HINT = "in its local spelling, e.g. Ulm or München (not Munich)"


def make_tool(name, description, properties):
    """Builds the JSON schema of one tool, in the format the model API expects.

    Args:
        name (str): the tool name the model uses to call it, e.g. "get_weather"
        description (str): tells the model what the tool does and when to use it
        properties (dict): the tool's parameters, name -> {"type": ..., "description": ...};
            all of them are required

    Returns:
        dict: the complete tool schema
    """
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": list(properties),
            },
        },
    }


CALENDAR_TOOL = make_tool(
    "get_calendar_day",
    "Returns all appointments of one day from the user's calendar "
    "(start, end, title, location). Use it for any question about "
    "what is scheduled on a specific date.",
    {"date": DATE_PARAM},
)

WEATHER_TOOL = make_tool(
    "get_weather",
    "Returns the weather forecast of one day for one city from the weather database "
    "(e.g. temperature, conditions, rain probability). Use it for any question about "
    "the weather on a specific day or whether an umbrella is needed. "
    "If no data is found, this does not mean that it will not rain.",
    {
        "date": DATE_PARAM,
        "city": {"type": "string", "description": f"City name {CITY_HINT}"},
    },
)

TRAIN_TOOL = make_tool(
    "get_train_connection",
    "Returns the train connections of one day from one city to another from the "
    "train connection database (departure, arrival, train, changes, price). "
    "Use it for any question about how to travel from one city to another. "
    "The direction matters: from A to B is a different route than from B to A. "
    "If no data is found, this does not mean that no trains run.",
    {
        "date": DATE_PARAM,
        "start_location": {"type": "string", "description": f"Departure city {CITY_HINT}"},
        "end_location": {"type": "string", "description": f"Destination city {CITY_HINT}"},
    },
)

APPOINTMENT_TOOL = make_tool(
    "create_appointment",
    "creates an appointment for one day with a start time and an end time and a title. "
    "Use it for any request to create an appointment. ",
    {
        "title": {"type": "string", "description": "name of appointment"},
        "date": DATE_PARAM,
        "start": {"type": "string", "description": "start time HH:mm"},
        "end": {"type": "string", "description": "end time HH:mm"},
        "location": {"type": "string", "description": "Location of the appointment only if the user names one, "
                                                      "e.g. online; otherwise an empty string. Never guess a location."},
    }
)

IRREVERSIBLE_TOOLS = {"create_appointment"}


# --- Helpers -----------------------------------------------------------------

def check_date_format(date):
    """Checks whether a date is a real date in the format YYYY-MM-DD.

    Args:
        date (str): the date to check, e.g. "2026-10-29"

    Returns:
        bool: True if the format is correct, False otherwise (e.g. "29.10.2026" or "2026-02-31")
    """
    try:
        datetime.strptime(date, '%Y-%m-%d')
        ret = True
    except ValueError:
        ret = False

    return ret

def check_time_format(time):
    """Checks whether a time is a real time in the format HH:MM.

    Args:
        time (str): the time to check, e.g. "17:00"

    Returns:
        bool: True if the format is correct, False otherwise (e.g. "5pm" or "25:00")
    """
    try:
        datetime.strptime(time, '%H:%M')
        ret = True
    except ValueError:
        ret = False

    return ret

def to_city_code(city):
    """Turns a city name into the folder name the data repository uses.

    Removes spaces at the ends, makes it lowercase and replaces umlauts.
    It does not translate: "Munich" stays "munich".

    Args:
        city (str): the city name, e.g. "München"

    Returns:
        str: the city code, e.g. "muenchen"
    """
    code = city.strip().lower()
    for umlaut, replacement in (('ä', 'ae'), ('ö', 'oe'), ('ü', 'ue'), ('ß', 'ss')):
        code = code.replace(umlaut, replacement)
    return code

def handle_httpx_response(response, what):
    """Turns an HTTP response from the data repository into a tool result.

    A 404 means "no data for this request", which is a normal result, not an error.

    Args:
        response (httpx.Response): the response of the GET request
        what (str): what was asked for, used in the note, e.g. "city and day"

    Returns:
        dict: {"found": True, "data": ...} or {"found": False, "note": ...}

    Raises:
        httpx.HTTPStatusError: for other HTTP errors such as 403 or 500
    """
    if response.status_code == 404:
        ret = {'found': False, 'note': f'no data available for this {what}'}
    else:
        response.raise_for_status()   # 200 → continues; 403, 500, ... → raises httpx.HTTPStatusError
        ret = {'found': True, 'data': response.json()}

    return ret


# --- Tool functions: what the code runs --------------------------------------

def get_weather(date: str, city: str, data_base_url: str) -> dict:
    """Tool: reads the weather forecast of one day for one city from the mock data.

    Args:
        date (str): the day, format YYYY-MM-DD
        city (str): the city name in its local spelling, e.g. "München"
        data_base_url (str): the base URL of the data repository (DATA_BASE_URL)

    Returns:
        dict: the weather data, a "no data" note, or {"error": ...} for a wrong date format
    """
    correct_format = check_date_format(date)

    if correct_format:
        url = f'{data_base_url}/weather/{to_city_code(city)}/{date}.json'
        response = httpx.get(url)
        ret = handle_httpx_response(response, 'city and day')
    else:
        ret = {'error': 'date must be YYYY-MM-DD'}

    return ret

def get_train_connection(date: str, start_location: str, end_location: str, data_base_url: str) -> dict:
    """Tool: reads the train connections of one day from one city to another from the mock data.

    The direction matters: Ulm -> München is a different route than München -> Ulm.

    Args:
        date (str): the day, format YYYY-MM-DD
        start_location (str): the departure city in its local spelling
        end_location (str): the destination city in its local spelling
        data_base_url (str): the base URL of the data repository (DATA_BASE_URL)

    Returns:
        dict: the connections, a "no data" note, or {"error": ...} for a wrong date format
    """
    correct_format = check_date_format(date)

    if correct_format:
        url = f'{data_base_url}/transit/{to_city_code(start_location)}/{to_city_code(end_location)}/{date}.json'
        response = httpx.get(url)
        ret = handle_httpx_response(response, 'route and day')
    else:
        ret = {'error': 'date must be YYYY-MM-DD'}

    return ret


def get_calendar_day(date: str, data_base_url: str) -> dict:
    """Tool: reads all appointments of one day from the mock calendar data.

    Only reads the mock data; appointments created by the agent (var/calendar.jsonl) are not included.

    Args:
        date (str): the day, format YYYY-MM-DD
        data_base_url (str): the base URL of the data repository (DATA_BASE_URL)

    Returns:
        dict: the appointments, a "no data" note, or {"error": ...} for a wrong date format
    """
    ret = ''

    correct_format = check_date_format(date)

    if correct_format:
        url = f'{data_base_url}/calendar/{date}.json'
        response = httpx.get(url)
        ret = handle_httpx_response(response, 'day')
    else:
        ret = {'error': 'date must be YYYY-MM-DD'}

    return ret

def add_appointment(path, entry):
    """Appends one appointment as one JSON line to the calendar file.

    The file is opened in append mode, so existing appointments are kept
    and the file is created if it does not exist yet.

    Args:
        path (Path): the calendar file, var/calendar.jsonl
        entry (dict): the appointment, {"date": ..., "start": ..., "end": ..., "title": ..., "location": ...}

    Returns:
        dict: {"created": True, "appointment": entry}, or {"created": False, "error": ...} if writing fails
    """
    try:
        with open(path, 'a', encoding='utf-8') as file:
            file.write(json.dumps(entry, ensure_ascii=False)+'\n')
        ret = {'created': True, 'appointment': entry}
    except Exception as e:
        ret = {'created': False, 'error': str(e)}

    return ret

def create_appointment(date: str, title: str, start: str, end: str, data_base_url: str, location: str = '') -> dict:
    """Tool (irreversible): creates an appointment in var/calendar.jsonl.

    Listed in IRREVERSIBLE_TOOLS, so run_tool asks for approval first in the preview condition.

    Args:
        date (str): the day, format YYYY-MM-DD
        title (str): the title of the appointment, e.g. "Buffer"
        start (str): the start time, format HH:MM
        end (str): the end time, format HH:MM
        data_base_url (str): not used; accepted because run_tool passes it to every tool
        location (str, optional): where the appointment takes place, e.g. "online"; "" if unknown

    Returns:
        dict: the result of add_appointment, or {"error": ...} for a wrong date or time format
    """
    correct_date = check_date_format(date)
    correct_start_time = check_time_format(start)
    correct_end_time = check_time_format(end)

    if correct_date and correct_start_time and correct_end_time:
        
        folder = Path(__file__).parent.parent / 'var'
        folder.mkdir(exist_ok=True)
        path = folder / 'calendar.jsonl'
        # same fields as the appointments in the mock data (start, end, title, location), plus the date
        entry = {'date': date, 'start': start, 'end': end, 'title': title, 'location': location}
        ret = add_appointment(path, entry)
    else:
        ret = {'error': 'date must be YYYY-MM-DD, start and end must be HH:MM'}

    return ret


# --- Registry: every tool the agent can use ---------------------------------
# To add a tool: write its function and its schema above, then add one line here.

TOOLS = {
    "get_calendar_day": (CALENDAR_TOOL, get_calendar_day),
    "get_weather": (WEATHER_TOOL, get_weather),
    "get_train_connection": (TRAIN_TOOL, get_train_connection),
    "create_appointment": (APPOINTMENT_TOOL, create_appointment),
}

TOOL_SCHEMAS = [schema for schema, _ in TOOLS.values()]