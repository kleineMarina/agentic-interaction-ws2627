import json
import uuid
from datetime import datetime, timezone
from pathlib import Path


class RunLogger:
    """Writes the log of one run as JSONL: one file per run in logs/, one JSON line per event."""

    def __init__(self, model, condition, origin='request'):
        """Creates the log file for a new run.

        Args:
            model (str): the model name, written into every log line
            condition (str): the study condition, written into every log line
            origin (str, optional): how the run was started, written into every log line:
                "request" (a question from the user) or "trigger" (python -m agent --trigger)
        """
        self.model = model
        self.condition = condition
        self.origin = origin
        self.run_id = uuid.uuid4().hex
        self.folder = Path(__file__).parent.parent / 'logs'
        self.folder.mkdir(exist_ok=True) # exist_ok=True --> no error if folder already exists
        timestamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H-%M-%S')
        self.file_name = f'{timestamp}_{self.run_id}.jsonl'
        self.path = self.folder / self.file_name

    def log(self, event, tool=None, args=None, ok=None, duration_ms=None, error=None):
        """Appends one event as one JSON line to the log file of this run.

        Args:
            event (str): what happened, e.g. "user_task", "tool_call", "tool_result",
                "approval_request", "approval_granted", "approval_denied", "error", "final",
                "trigger", "quiet time", "no signal"
            tool (str, optional): the tool involved
            args (dict, optional): the arguments of the tool call or the user task
            ok (bool, optional): whether the step succeeded
            duration_ms (int, optional): how long the step took in milliseconds
            error (str, optional): the error message, if any
        """
        entry = {
            'ts': datetime.now(timezone.utc).isoformat(),
            'run_id': self.run_id,
            'event': event,
            'tool': tool,
            'args': args,
            'ok': ok,
            'model': self.model,
            'condition': self.condition,
            'origin': self.origin,
            'duration_ms': duration_ms,
            'error': error,
        }

        with open(self.path, 'a', encoding='utf-8') as f:
            f.write(json.dumps(entry, ensure_ascii=False) + '\n')