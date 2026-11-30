import sys
import agent.config as cf
import agent.run_log as rl
import agent.llm as llm
import time


def read_user_input():
    """Reads the question from the command line.

    Returns:
        str: all command line arguments joined by spaces, or "" if there are none
    """
    return ' '.join(sys.argv[1:]).strip()

def main():
    """Entry point of `python -m agent "question"`.

    Loads the config, runs the agent and prints the answer to stdout.
    On an error it logs it, prints it to stderr and exits with code 1.
    """
    question = read_user_input()
    if not question:
        sys.exit('Usage: python -m agent "your question"')
    config = cf.load_config()
    logger = rl.RunLogger(config.MODEL, config.CONDITION)
    start = time.perf_counter()
    try:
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