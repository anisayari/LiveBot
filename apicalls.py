"""Remote calls for a two-speaker debate. No network activity at import time."""

from dataclasses import dataclass
from threading import Event

import requests


@dataclass(frozen=True)
class Speaker:
    name: str
    voice_id: str


class Debate:
    def __init__(self, speakers, topic, *, openai_key, eleven_key, model,
                 organization=None, post=requests.post):
        if not openai_key or not eleven_key:
            raise ValueError("OPENAI_API_KEY and ELEVENLAB_API_KEY are required")
        if len(speakers) != 2 or not all(s.voice_id for s in speakers):
            raise ValueError("Configure two ElevenLabs voice IDs")
        if not topic.strip():
            raise ValueError("Choose a topic")
        self.speakers = speakers
        self.topic = topic
        self.model = model
        self.post = post
        self.openai_headers = {"Authorization": f"Bearer {openai_key}"}
        if organization:
            self.openai_headers["OpenAI-Organization"] = organization
        self.eleven_key = eleven_key
        self.history = []
        self.turn = 0
        self.stopped = Event()

    def next_turn(self):
        if self.stopped.is_set():
            raise InterruptedError("Debate closed")
        index = self.turn % 2
        speaker = self.speakers[index]
        stance = "défends" if index == 0 else "remets en question"
        system = (
            f"Tu es {speaker.name}. Tu {stance} cette thèse : {self.topic}. "
            "Débats en français, en deux phrases maximum. Réponds directement "
            "au dernier argument, sans ajouter ton nom."
        )
        messages = [{"role": "system", "content": system}]
        if not self.history:
            messages.append({"role": "user", "content": "Ouvre le débat."})
        for author, text in self.history:
            role = "assistant" if author == index else "user"
            messages.append({"role": role, "content": text})

        response = self.post(
            "https://api.openai.com/v1/chat/completions",
            headers=self.openai_headers,
            json={"model": self.model, "messages": messages, "max_completion_tokens": 120},
            timeout=(5, 30),
        )
        response.raise_for_status()
        text = response.json()["choices"][0]["message"]["content"]
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Empty debate response")

        if self.stopped.is_set():
            raise InterruptedError("Debate closed")
        audio = self.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{speaker.voice_id}",
            headers={"xi-api-key": self.eleven_key, "Accept": "audio/mpeg"},
            json={"text": text, "model_id": "eleven_multilingual_v2"},
            timeout=(5, 30),
        )
        audio.raise_for_status()
        if not audio.content or not audio.headers.get("Content-Type", "").startswith("audio/"):
            raise ValueError("Invalid synthesized audio")

        # Only completed turns are visible to the next speaker.
        self.history = (self.history + [(index, text)])[-9:]
        self.turn += 1
        return index, text, audio.content
