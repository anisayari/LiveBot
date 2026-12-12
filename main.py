"""Animate a short debate with Tk and Pygame."""

import argparse
import os
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

from dotenv import load_dotenv
from PIL import Image, ImageTk

from apicalls import Debate, Speaker

HERE = Path(__file__).resolve().parent


def load_image(number, state):
    with Image.open(HERE / f"robot{number}-{state}.jpg") as image:
        image.thumbnail((360, 360))
        return ImageTk.PhotoImage(image)


class RobotApp:
    def __init__(self, root, debate, music, max_turns):
        self.root = root
        self.debate = debate
        self.music = music
        self.max_turns = max_turns
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.closed = False
        self.audio = None
        self.pending = None
        self.ready = None
        self.playing = False
        self.images = [(load_image(i, "off"), load_image(i, "on")) for i in (1, 2)]
        self.labels = []
        for i, images in enumerate(self.images):
            label = tk.Label(root, image=images[0])
            label.grid(row=0, column=i)
            self.labels.append(label)
        self.caption = tk.Label(root, wraplength=650, padx=16, pady=12)
        self.caption.grid(row=1, column=0, columnspan=2)
        self.retry_button = tk.Button(root, command=self.retry)
        self.retry_button.grid(row=2, column=0, columnspan=2, pady=8)
        self.retry_button.grid_remove()
        root.bind("q", self.quit)
        root.bind("<Escape>", self.quit)
        root.protocol("WM_DELETE_WINDOW", self.quit)

    def _release_audio(self):
        self.playing = False
        if self.audio is None:
            return
        for action in (self.music.stop, self.music.unload):
            try:
                action()
            except (OSError, RuntimeError, ValueError):
                # The audio device may have disconnected during playback.
                continue
        self.audio.close()
        self.audio = None

    def quit(self, event=None):
        if self.closed:
            return
        self.closed = True
        self.debate.stopped.set()
        self.worker.shutdown(wait=False, cancel_futures=True)
        self._release_audio()
        self.ready = None
        self.root.destroy()

    def prepare(self):
        if self.closed or self.pending is not None or self.ready is not None:
            return
        if self.debate.turn >= self.max_turns:
            self.caption.configure(text="Fin du débat. Appuyez sur Échap pour fermer.")
            return
        self.retry_button.grid_remove()
        self.caption.configure(text="Préparation de la réplique…")
        self.pending = self.worker.submit(self.debate.next_turn)
        self.root.after(50, self.play_when_ready)

    def _failed(self):
        self._release_audio()
        for label, images in zip(self.labels, self.images):
            label.configure(image=images[0])
        if self.ready is not None:
            message = "Lecture interrompue. Vérifiez la sortie audio."
            action = "Relire la piste en mémoire sans appel payant"
        elif self.debate.awaiting_speech:
            message = "Synthèse interrompue. Le texte est conservé en mémoire."
            action = "Réessayer la synthèse (appel potentiellement payant)"
        else:
            message = "Génération interrompue. Vérifiez la connexion et les identifiants."
            action = "Réessayer la génération (appels potentiellement payants)"
        self.caption.configure(text=message)
        self.retry_button.configure(text=action)
        self.retry_button.grid()
        self.retry_button.focus_set()

    def retry(self):
        if self.closed or self.playing or self.pending is not None:
            return
        if self.ready is None:
            self.prepare()
        else:
            self._play()

    def play_when_ready(self):
        if self.closed or self.pending is None:
            return
        if not self.pending.done():
            self.root.after(50, self.play_when_ready)
            return
        completed, self.pending = self.pending, None
        # Provider exceptions can contain request details. Keep them out of Tk.
        if completed.cancelled() or completed.exception() is not None:
            self._failed()
            return
        self.ready = completed.result()
        self._play()

    def _play(self):
        self.retry_button.grid_remove()
        index, text, data = self.ready
        self.audio = BytesIO(data)
        try:
            self.music.load(self.audio, "mp3")
            self.music.play()
        except (OSError, RuntimeError, ValueError):
            self._failed()
            return
        self.playing = True
        self.labels[index].configure(image=self.images[index][1])
        self.caption.configure(text=text)
        self.root.after(50, self.wait_for_playback)

    def wait_for_playback(self):
        if self.closed or not self.playing:
            return
        try:
            if self.music.get_busy():
                self.root.after(50, self.wait_for_playback)
                return
        except (OSError, RuntimeError, ValueError):
            self._failed()
            return
        self._release_audio()
        self.ready = None
        for label, images in zip(self.labels, self.images):
            label.configure(image=images[0])
        self.prepare()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--topic", default="Les robots améliorent notre quotidien.")
    parser.add_argument("--turns", type=int, default=6, help="Number of paid turns (default 6)")
    args = parser.parse_args()
    if args.turns < 1:
        parser.error("--turns must be positive")

    load_dotenv(HERE / ".env")
    speakers = [
        Speaker("Robot 1", os.getenv("ELEVENLAB_VOICE_1", "")),
        Speaker("Robot 2", os.getenv("ELEVENLAB_VOICE_2", "")),
    ]
    try:
        debate = Debate(
            speakers, args.topic,
            openai_key=os.getenv("OPENAI_API_KEY"),
            eleven_key=os.getenv("ELEVENLAB_API_KEY"),
            organization=os.getenv("OPENAI_ORGA"),
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        )
    except ValueError as error:
        parser.error(str(error))

    import pygame

    root = tk.Tk()
    root.title("LiveBot")
    pygame.mixer.init()
    try:
        app = RobotApp(root, debate, pygame.mixer.music, args.turns)
        root.after(0, app.prepare)
        root.mainloop()
    finally:
        pygame.mixer.quit()


if __name__ == "__main__":
    main()
