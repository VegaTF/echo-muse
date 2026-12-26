"""Decides when an Alexa-like turn is over: after Muse's last reply has played, unless it asked something."""
from enum import Enum


class Next(Enum):
    WAIT = "wait"            # Muse is still working or speaking
    END = "end"              # a one-off request or question: close the call
    FOLLOW_UP = "follow_up"  # Muse asked something back: listen briefly for the answer


class TurnState:
    def __init__(self) -> None:
        self.working = False
        self.speaking = False
        self.last_reply = ""
        self.conversation = False  # "vamos a hablar": stay open between turns
        self.closing = False       # "gracias", "para": end once Muse is quiet
        self.awaiting_user = False  # the user cut Muse off to say something new

    def reply_started(self) -> None:
        self.speaking = True
        self.awaiting_user = False

    def reply_text(self, text: str) -> None:
        self.last_reply = text

    def reply_played(self) -> None:
        self.speaking = False

    def working_changed(self, working: bool) -> None:
        self.working = working

    def start_conversation(self) -> None:
        self.conversation, self.closing = True, False

    def interrupted(self) -> None:
        self.speaking, self.awaiting_user = False, True

    def close(self) -> None:
        self.closing, self.conversation = True, False

    def next(self) -> Next:
        if self.closing:
            return Next.WAIT if self.speaking else Next.END
        if self.working or self.speaking:
            return Next.WAIT
        if self.awaiting_user or self.conversation or self.last_reply.rstrip().endswith("?"):
            return Next.FOLLOW_UP
        return Next.END
