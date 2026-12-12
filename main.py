"""Animate a short debate with Tk and Pygame."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import os
from pathlib import Path
import tkinter as tk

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
        self.images = [(load_image(i, "off"), load_image(i, "on")) for i in (1, 2)]
        self.labels = []
        for i, images in enumerate(self.images):
            label = tk.Label(root, image=images[0])
            label.grid(row=0, column=i)
            self.labels.append(label)
        self.caption = tk.Label(root, wraplength=650, padx=16, pady=12)
        self.caption.grid(row=1, column=0, columnspan=2)
        root.bind("q", self.quit)
        root.bind("<Escape>", self.quit)
        root.protocol("WM_DELETE_WINDOW", self.quit)

    def quit(self, event=None):
        if self.closed:
            return
        self.closed = True
        self.debate.stopped.set()
        self.worker.shutdown(wait=False, cancel_futures=True)
        self.music.stop()
        self.music.unload()
        self.root.destroy()

    def prepare(self):
        if self.closed:
            return
        if self.debate.turn >= self.max_turns:
            self.caption.configure(text="Fin du débat. Appuyez sur Échap pour fermer.")
            return
        self.caption.configure(text="Préparation de la réplique…")
        self.pending = self.worker.submit(self.debate.next_turn)
        self.root.after(50, self.play_when_ready)

    def play_when_ready(self):
        if self.closed:
            return
        if not self.pending.done():
            self.root.after(50, self.play_when_ready)
            return
        try:
            index, text, data = self.pending.result()
            self.audio = BytesIO(data)
            self.music.load(self.audio, "mp3")
            self.music.play()
        except Exception as error:
            # Never display raw provider errors, which can include request details.
            self.caption.configure(text=f"Lecture interrompue ({type(error).__name__}).")
            return
        self.labels[index].configure(image=self.images[index][1])
        self.caption.configure(text=text)
        self.root.after(50, self.wait_for_playback)

    def wait_for_playback(self):
        if self.closed:
            return
        if self.music.get_busy():
            self.root.after(50, self.wait_for_playback)
            return
        self.music.unload()
        self.audio = None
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
