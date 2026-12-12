"""Remote calls for a two-speaker debate. No network activity at import time."""

import re
from dataclasses import dataclass
from threading import Event, Lock

import requests


@dataclass(frozen=True)
class Speaker:
    name: str
    voice_id: str


class Debate:
    def __init__(self, speakers, topic, *, openai_key, eleven_key, model,
                 organization=None, post=requests.post):
        if not all(isinstance(value, str) and value.strip() for value in (openai_key, eleven_key)):
            raise ValueError("OPENAI_API_KEY and ELEVENLAB_API_KEY are required")
        if len(speakers) != 2 or not all(re.fullmatch(r"[a-zA-Z0-9_-]+", s.voice_id or "") for s in speakers):
            raise ValueError("Configure two ElevenLabs voice IDs")
        if not topic.strip():
            raise ValueError("Choose a topic")
        if not model or not model.strip():
            raise ValueError("Choose an OpenAI model")
        self.speakers = tuple(speakers)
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
        self._active = Lock()
        self._pending_text = None

    @property
    def awaiting_speech(self):
        return self._pending_text is not None

    def _ensure_open(self):
        if self.stopped.is_set():
            raise InterruptedError("Debate closed")

    def _request(self, url, **kwargs):
        self._ensure_open()
        # A redirect must not forward a provider credential or repeat a paid POST.
        response = self.post(url, allow_redirects=False, timeout=(5, 30), **kwargs)
        self._ensure_open()
        response.raise_for_status()
        self._ensure_open()
        if 300 <= response.status_code < 400:
            raise ValueError("Unexpected provider redirect")
        return response

    def _generate(self, index, speaker):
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

        response = self._request(
            "https://api.openai.com/v1/chat/completions",
            headers=self.openai_headers,
            json={"model": self.model, "messages": messages, "max_completion_tokens": 120},
        )
        choice = response.json()["choices"][0]
        if choice.get("finish_reason", "stop") != "stop":
            raise ValueError("Incomplete debate response")
        text = choice["message"]["content"]
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Empty debate response")

        return text.strip()

    def next_turn(self):
        if not self._active.acquire(blocking=False):
            raise RuntimeError("A turn is already being prepared")
        try:
            self._ensure_open()
            index = self.turn % 2
            speaker = self.speakers[index]
            # Retain this reply after a speech failure. Only an explicit caller
            # retry may ask for audio again, without paying for a second text.
            if self._pending_text is None:
                self._pending_text = self._generate(index, speaker)
            text = self._pending_text
            audio = self._request(
                f"https://api.elevenlabs.io/v1/text-to-speech/{speaker.voice_id}",
                headers={"xi-api-key": self.eleven_key, "Accept": "audio/mpeg"},
                json={"text": text, "model_id": "eleven_multilingual_v2"},
            )
            if not audio.content or not audio.headers.get("Content-Type", "").lower().startswith("audio/"):
                raise ValueError("Invalid synthesized audio")

            self._ensure_open()
            self.history = (self.history + [(index, text)])[-9:]
            self.turn += 1
            self._pending_text = None
            return index, text, audio.content
        finally:
            self._active.release()
