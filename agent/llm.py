"""Agent loop: model -> tools -> model, until a final answer or the step limit."""

import json
import time
from datetime import date
import sys

from openai import OpenAI, BadRequestError

from agent.tools import TOOLS, TOOL_SCHEMAS, IRREVERSIBLE_TOOLS
from agent.config import Config
from agent.run_log import RunLogger

SYSTEM_PROMPT = (
    'You are a day and travel planning assistant. '
    'Use get_calendar_day for appointments, get_weather for the weather forecast '
    'and get_train_connection for train connections '
    'and create_appointment to add an appointment to the calendar. '
    'The user lives in Ulm. If the user does not say where a trip starts, '
    'assume Ulm and mention this assumption in the answer. '
    'Give cities by their local name, e.g. München instead of Munich. '
    'Only use information returned by the tools; never make up appointments, '
    'weather or train connections. '
    'If a tool finds no data for a day or place, tell the user that no data is '
    'available; no data does not mean no appointments, no rain or no trains. '
    'If a tool returns an error, tell the user that the information could not be read. '
    'Answer in the language of the question. '
    'Answer in plain text without Markdown tables. '
    'Today is {today}. '
)

MAX_STEPS = 10


def ask_approval(name:str, args: dict, config: Config, logger: RunLogger) -> bool:
    """Preview condition: shows the planned action on stderr and asks the user for approval.

    Logs approval_request, then approval_granted or approval_denied.
    No input at all (stdin closed) counts as not approved.

    Args:
        name (str): the name of the tool the model wants to call, e.g. "create_appointment"
        args (dict): the values the model wants to call the tool with,
            e.g. {"date": "2026-10-29", "title": "Buffer", "start": "17:00", "end": "18:00"}
        config (Config): settings from .env and the command line (the Config dataclass from config.py)
        logger (RunLogger): the logger of this run

    Returns:
        bool: True if the action was approved (a "y" answer or AUTO_APPROVE=1), False otherwise
    """
    print(f'Plan: {name} with {json.dumps(args, ensure_ascii=False)}', file=sys.stderr)
    logger.log('approval_request', tool=name, args=args)

    if config.AUTO_APPROVE:
        approved = True
    else:
        print('Carry out this action [y/N]? ', end='', file=sys.stderr, flush=True)
        answer = sys.stdin.readline().strip().lower()
        approved = answer in ('y', 'yes', 'j', 'ja')

    if approved:
        logger.log('approval_granted', tool=name, args=args)
    else:
        logger.log('approval_denied', tool=name, args=args)

    return approved

def report_action(name: str, args: dict, result: dict) -> None:
    """Direct condition: reports on stderr what happened, after the tool has run.

    The report starts with "Done" only if something was actually created; otherwise it says
    "Not carried out" with the tool's reason (e.g. an overlap) or "Failed" with the error.

    Args:
        name (str): the name of the tool that was run, e.g. "create_appointment"
        args (dict): the values the tool was called with
        result (dict): what the tool returned, e.g. {"created": True, "appointment": {...}}
    """
    if result.get('created'):
        status = 'Done'
    elif 'error' in result:
        status = f"Failed ({result['error']})"
    else:
        status = f"Not carried out ({result.get('reason', 'no reason given')})"

    print(f'{status}: {name} with {json.dumps(args, ensure_ascii=False)}', file=sys.stderr)

def run_tool(tool_call, config, logger):
    """Runs one tool call requested by the model and returns the result as a JSON string.

    Irreversible tools (IRREVERSIBLE_TOOLS) are only run after approval in the preview
    condition; in the direct condition they are run and reported afterwards.
    Every call is logged as tool_call and then tool_result or error.

    Args:
        tool_call: one tool call from the model's reply (name and JSON arguments)
        config (Config): settings, used for DATA_BASE_URL, CONDITION and AUTO_APPROVE
        logger (RunLogger): the logger of this run

    Returns:
        str: the tool result as JSON text, which goes back to the model as the tool message
    """
    name = tool_call.function.name

    # The model may send invalid JSON as arguments: keep the raw text instead of crashing
    try: 
        args = json.loads(tool_call.function.arguments)
    except json.JSONDecodeError:
        args = {'raw_arguments': tool_call.function.arguments}
    logger.log('tool_call', tool=name, args=args)

    event = 'tool_result'
    start = time.perf_counter()
    try:
        if name not in TOOLS:
            result = {'error': f'unknown tool: {name}'}
        elif (name in IRREVERSIBLE_TOOLS and config.CONDITION == 'preview'
            and not ask_approval(name, args, config, logger)):
            result = {'approved': False, 'note': 'The user did not approve this action. It was not carried out.'}
        else:
            function = TOOLS[name][1]
            result = function(**args, data_base_url=config.DATA_BASE_URL)

            if name in IRREVERSIBLE_TOOLS and config.CONDITION == 'direct':
                report_action(name, args, result)
    except Exception as e:
        event = 'error'
        result = {'error': str(e)}
    duration_ms = round((time.perf_counter() - start) * 1000)

    logger.log(event, tool=name, args=args, ok='error' not in result,
               duration_ms=duration_ms, error=result.get('error'))

    return json.dumps(result, ensure_ascii=False)
    

def run_agent(question, config, logger):
    """Agent loop: model -> tools -> model, until a final answer or the step limit.

    Args:
        question (str): the user's question from the command line
        config (Config): settings for the model, the data and the condition
        logger (RunLogger): the logger of this run

    Returns:
        str: the model's final answer

    Raises:
        RuntimeError: if there is no answer after MAX_STEPS steps
        BadRequestError: if the provider rejects a request for another reason than unparsable output
    """
    start = time.perf_counter()
    logger.log('user_task', args={'task': question})

    client = OpenAI(base_url=config.OPENAI_BASE_URL, api_key=config.OPENAI_API_KEY)
    messages = [
        {'role': 'system', 'content': SYSTEM_PROMPT.format(today=date.today().isoformat())},
        {'role': 'user', 'content': question},
    ]
  
    step_count = 0
    final_answer = None
    while step_count < MAX_STEPS and final_answer is None:
        # Each step: ask the model with everything so far
        model_ok = True
        try:
            response = client.chat.completions.create(
                model=config.MODEL, messages=messages, tools=TOOL_SCHEMAS
            )
            message = response.choices[0].message
        except BadRequestError as e:
            # the model sometimes writes unusable output or broken tool-call JSON: retry this step;
            # any other bad request (e.g. a mistake in our own request) still stops the run
            retryable = (e.code in ('output_parse_failed', 'tool_use_failed')
                         or 'Failed to parse tool call arguments' in str(e))
            if not retryable:
                raise
            model_ok = False
            logger.log('error', ok=False,
                       error=f'step {step_count + 1}: model output could not be used ({e.code}), retrying')

        if model_ok: 
            if message.tool_calls:
                # the model's request has to be in the history so the results can be matched to it
                messages.append({
                    'role': 'assistant',
                    'content': message.content,
                    'tool_calls': [
                        {
                            'id': tool_call.id,
                            'type': 'function',
                            'function': {
                                'name': tool_call.function.name,
                                'arguments': tool_call.function.arguments,
                            },
                        }
                        for tool_call in message.tool_calls
                    ],
                })

                for tool_call in message.tool_calls:
                    messages.append({
                        'role': 'tool',
                        'tool_call_id': tool_call.id,
                        'content': run_tool(tool_call, config, logger),
                    })

            else:
                if message.content:
                    final_answer = message.content
                else:
                    # gpt-oss sometimes returns neither a tool call nor text: log it and retry this step
                    logger.log('error', ok=False,
                               error=f'step {step_count + 1}: model returned an empty reply, retrying')
        step_count += 1

    if final_answer is None:
        raise RuntimeError(f'step limit reached: no answer after {MAX_STEPS} steps')

    # Only reached with a real answer: empty replies are retried inside the loop
    duration_ms = round((time.perf_counter() - start) * 1000)
    logger.log('final', ok=True, duration_ms=duration_ms)

    return final_answer
