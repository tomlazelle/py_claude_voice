import random
from datetime import date

from anthropic import Anthropic
from twilio.rest import Client as TwilioClient

from config import (
    ANTHROPIC_API_KEY,
    CLAUDE_MODEL,
    PAYMENT_URL,
    SYSTEM_PROMPT,
    TOOLS,
    TWILIO_ACCOUNT_SID,
    TWILIO_AUTH_TOKEN,
    TWILIO_PHONE_NUMBER,
)
from reservations import save_reservation

_client = Anthropic(api_key=ANTHROPIC_API_KEY)
_twilio = TwilioClient(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)


def _system() -> str:
    """Return the system prompt with today's date prepended."""
    today = date.today().strftime("%A, %B %d, %Y")
    return f"Today's date is {today}.\n\n{SYSTEM_PROMPT}"


class VoiceChat:
    """Manages a multi-turn conversation with Claude."""

    def __init__(self, caller_phone: str = ""):
        self.messages = []
        self.should_end_call = False  # Set True when Claude calls end_call
        self.caller_phone = caller_phone

    def _handle_tool_use(self, name: str, params: dict) -> str:
        if name == "save_reservation":
            return save_reservation(params)

        if name == "send_payment_sms":
            return self._send_payment_sms()

        if name == "get_gate_code":
            code = str(random.randint(1000, 9999))
            return f"Gate code: {code}"

        return f"Unknown tool: {name}"

    def _send_payment_sms(self) -> str:
        if not self.caller_phone:
            return (
                "Unable to send SMS: caller phone number is not available."
            )
        try:
            _twilio.messages.create(
                to=self.caller_phone,
                from_=TWILIO_PHONE_NUMBER,
                body=(
                    f"Columbia Self Storage — your payment link: "
                    f"{PAYMENT_URL}"
                ),
            )
            return "Payment SMS sent successfully."
        except Exception as exc:
            return f"Failed to send SMS: {exc}"

    def chat(self, user_text: str) -> str:
        """
        Sends user_text to Claude with full conversation history.
        Handles tool use in a loop until Claude returns a plain text reply.
        Sets self.should_end_call = True if Claude invokes the end_call tool.
        Returns Claude's response as a string.
        """
        self.should_end_call = False
        self.messages.append({"role": "user", "content": user_text})

        while True:
            response = _client.messages.create(
                model=CLAUDE_MODEL,
                system=_system(),
                max_tokens=1024,
                messages=self.messages,
                tools=TOOLS,
            )

            tool_block = next(
                (b for b in response.content if b.type == "tool_use"),
                None,
            )

            if tool_block is None:
                text = next(
                    b.text for b in response.content if b.type == "text"
                )
                self.messages.append(
                    {"role": "assistant", "content": text}
                )
                return text

            # end_call: speak farewell and hang up — no follow-up needed
            if tool_block.name == "end_call":
                farewell = tool_block.input.get(
                    "farewell_message",
                    "Thank you for calling. Have a great day!",
                )
                self.messages.append(
                    {"role": "assistant", "content": farewell}
                )
                self.should_end_call = True
                return farewell

            # All other tools: execute and loop back for Claude's follow-up
            self.messages.append(
                {"role": "assistant", "content": response.content}
            )
            tool_result = self._handle_tool_use(
                tool_block.name, tool_block.input
            )
            self.messages.append({
                "role": "user",
                "content": [{
                    "type": "tool_result",
                    "tool_use_id": tool_block.id,
                    "content": tool_result,
                }],
            })

    def chat_stream(self, user_text: str):
        """
        Streams Claude's response token by token.
        Handles tool use transparently: if Claude calls a tool, executes it
        and streams the follow-up response seamlessly.
        Yields text chunks throughout both passes.
        """
        self.messages.append({"role": "user", "content": user_text})
        first_pass_text = []

        with _client.messages.stream(
            model=CLAUDE_MODEL,
            system=_system(),
            max_tokens=1024,
            messages=self.messages,
            tools=TOOLS,
        ) as stream:
            for text in stream.text_stream:
                first_pass_text.append(text)
                yield text
            final_msg = stream.get_final_message()

        # Check if Claude wants to call a tool
        tool_block = next(
            (b for b in final_msg.content if b.type == "tool_use"),
            None,
        )

        if tool_block is None:
            # Plain text response — store and done
            self.messages.append({
                "role": "assistant",
                "content": "".join(first_pass_text),
            })
            return

        # Store the full assistant turn (may include leading text + tool_use)
        self.messages.append({
            "role": "assistant",
            "content": final_msg.content,
        })

        # Execute the tool
        tool_result = self._handle_tool_use(
            tool_block.name, tool_block.input
        )

        # Return result to Claude
        self.messages.append({
            "role": "user",
            "content": [{
                "type": "tool_result",
                "tool_use_id": tool_block.id,
                "content": tool_result,
            }],
        })

        # Stream Claude's follow-up response
        follow_up_text = []
        with _client.messages.stream(
            model=CLAUDE_MODEL,
            system=_system(),
            max_tokens=1024,
            messages=self.messages,
            tools=TOOLS,
        ) as stream:
            for text in stream.text_stream:
                follow_up_text.append(text)
                yield text

        self.messages.append({
            "role": "assistant",
            "content": "".join(follow_up_text),
        })

    def reset(self):
        """Clears conversation history to start a fresh session."""
        self.messages = []
