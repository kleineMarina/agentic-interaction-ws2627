import sys
import agent.config as cf
import agent.run_log as rl
import agent.llm as llm
import time
from datetime import datetime
import httpx
from agent.tools import handle_httpx_response

def read_user_input():
    """Reads the question from the command line.

    Returns:
        str: all command line arguments joined by spaces, or "" if there are none
    """
    return ' '.join(sys.argv[1:]).strip()


def fetch_context_json(config):
    """Loads context.json from the data repository; NOW, if set, replaces the time from the context.

    Args:
        config (Config): settings, used for DATA_BASE_URL and NOW

    Returns:
        dict: the context (now, quiet_hours, home, signals)

    Raises:
        RuntimeError: if context.json does not exist (404)
    """
    url = f'{config.DATA_BASE_URL}/context.json'
    response = httpx.get(url)
    result = handle_httpx_response(response, 'context')

    if not result['found']:
        raise RuntimeError('context.json could not be found')
    context = result['data']

    if config.NOW is not None:
        context['now'] = config.NOW 

    return context

def check_quiet_hours(context):
    """Checks whether the current time of the context lies within the quiet hours.

    Quiet hours can span midnight (e.g. 22:00-07:00). The start counts as quiet,
    the end does not: 22:00 is quiet, 07:00 is not.

    Args:
        context (dict): the context with "now" (YYYY-MM-DDTHH:MM) and "quiet_hours" ([start, end] as HH:MM)

    Returns:
        bool: True if it is quiet time, False otherwise
    """
    now =datetime.strptime(context['now'], '%Y-%m-%dT%H:%M').time()
    start_quiet_hours = datetime.strptime(context['quiet_hours'][0], '%H:%M').time()
    end_quiet_hours = datetime.strptime(context['quiet_hours'][1], '%H:%M').time()

    if start_quiet_hours > end_quiet_hours:
        # quiet hours span midnight, e.g. 22:00-07:00
        quiet = now >= start_quiet_hours or now < end_quiet_hours
    else:
        # quiet hours within one day, e.g. 13:00-15:00
        quiet = start_quiet_hours <= now < end_quiet_hours

    return quiet

def create_task(now_text, date_text, notes):
    """Turns the signals of the context into one task for the agent.

    The instruction part is general and works for any signal; the specifics come from the notes.

    Args:
        now_text (str): the current time, e.g. "07:20"
        date_text (str): the current date, e.g. "2026-10-29"
        notes (str): the notes of all signals, joined into one text

    Returns:
        str: the task text that is given to run_agent
    """
    task = (
        f'It is {now_text} on {date_text}. '
        f'The following was noticed in the context: {notes} '
        'First use your tools to look up everything relevant for that day, such as the calendar '
        'and the connections, and decide only after that whether there is a feasible solution. '
        'Only create an appointment if it does not overlap any existing appointment. '
        'If there is a feasible solution, carry it out. '
        'If there is no feasible solution, do not create anything and explain why.'
    )
    return task

def handle_business_hours(context, logger, start, config):
    """Outside quiet hours: does nothing without a signal, otherwise lets the agent work on the signals.

    Without a signal the reason is printed to stdout, logged as "no signal" and the run ends
    (exit code 0) without calling the model. With signals, all of them become one task for
    run_agent, and its answer is printed to stdout.

    Args:
        context (dict): the context with "now" and "signals"
        logger (RunLogger): the logger of this run
        start (float): the start time of the run (time.perf_counter()), for the duration
        config (Config): settings for the model, the data and the condition
    """
    signals = context['signals']

    date_text, now_text = context['now'].split('T')   # '2026-10-29T23:10' -> '2026-10-29', '23:10'
    

    if signals == []:
        reason = f'Nothing to do: there is no signal at {now_text} on {date_text}'
        print(reason)
        duration_ms = round((time.perf_counter()-start)*1000)
        logger.log('no signal', ok=True, duration_ms=duration_ms, args={'reason': reason})
        sys.exit(0)
    else:
        notes = ' '.join(signal['note'] for signal in context['signals'])
        task = create_task(now_text, date_text, notes)
        answer = llm.run_agent(task, config, logger)
        print(answer)



def handle_quiet_hours(context, logger, start):
    """Within quiet hours: does nothing, says why and ends the run.

    The reason is printed to stdout, logged as "quiet time", and the run ends with exit code 0;
    the model is not called.

    Args:
        context (dict): the context with "now" and "quiet_hours"
        logger (RunLogger): the logger of this run
        start (float): the start time of the run (time.perf_counter()), for the duration
    """
    date_text, now_text = context['now'].split('T')   # '2026-10-29T23:10' -> '2026-10-29', '23:10'
    quiet_start, quiet_end = context['quiet_hours']   # ['22:00', '07:00'] -> '22:00', '07:00'
    reason = (f'Nothing to do: it is {now_text} on {date_text}, within the quiet hours '
              f'{quiet_start}–{quiet_end}. The agent stays silent and does not act on any signal.')
    print(reason)
    duration_ms = round((time.perf_counter()-start)*1000)
    logger.log('quiet time', ok=True, duration_ms=duration_ms, args={'reason': reason})
    sys.exit(0)


def main():
    """Entry point of `python -m agent "question"` and `python -m agent --trigger`.

    Loads the config and creates the logger (origin "request" or "trigger").
    With a question it runs the agent and prints the answer to stdout.
    With --trigger it reads the context and decides in the code: quiet hours or no
    signal mean nothing is done; otherwise the signals become one task for the agent.
    On an error it logs it, prints it to stderr and exits with code 1.
    """
    question = read_user_input()
    if not question:
        sys.exit('Usage: python -m agent "your question"')
    
    config = cf.load_config()
    # a triggered run is marked in every log line, so it can be told apart from a requested one
    origin = 'trigger' if question == '--trigger' else 'request'
    logger = rl.RunLogger(config.MODEL, config.CONDITION, origin)
    start = time.perf_counter()
    try:
        if question == '--trigger':
            context = fetch_context_json(config)
            # which time and which signals the triggered run is based on
            logger.log('trigger', args={'now': context['now'],
                                        'now_from': 'NOW' if config.NOW is not None else 'context.json',
                                        'quiet_hours': context['quiet_hours'],
                                        'signals': context['signals']})
            quiet = check_quiet_hours(context)
            if quiet:
                handle_quiet_hours(context, logger, start)
            else:
                handle_business_hours(context, logger, start, config)
        else:
            answer = llm.run_agent(question, config, logger)
            print(answer)

    except Exception as e:
        duration_ms = round((time.perf_counter() - start) * 1000)
        logger.log('error', ok=False, duration_ms=duration_ms,
                   error=f'{type(e).__name__}: {e}')
        print('error: ', e, file=sys.stderr)
        sys.exit(1)

if __name__ == '__main__':
    main()