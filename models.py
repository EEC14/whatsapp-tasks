from dataclasses import dataclass


@dataclass(frozen=True)
class Message:
    id: str
    chat_id: str
    sender: str
    text: str
    timestamp: str
    network: str
    from_me: bool = False
    context: tuple = ()  # earlier messages in the chat, oldest first, as (sender, text)
    chat_type: str = ""  # "single" or "group" when Beeper reports it
