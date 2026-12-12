from concurrent.futures import Future
import unittest
from unittest.mock import Mock, patch

from apicalls import Debate, Speaker
from main import RobotApp


def make_debate(post):
    return Debate([Speaker("Un", "voice1"), Speaker("Deux", "voice2")], "Sujet",
                  openai_key="example", eleven_key="example", model="test", post=post)


class DebateTests(unittest.TestCase):
    def test_alternation_and_bounded_history(self):
        text = Mock()
        text.json.return_value = {"choices": [{"message": {"content": "Bonjour"}}]}
        audio = Mock(content=b"test", headers={"Content-Type": "audio/mpeg"})
        post = Mock(side_effect=[text, audio] * 12)
        debate = make_debate(post)
        for turn in range(12):
            self.assertEqual(debate.next_turn(), (turn % 2, "Bonjour", b"test"))
            chat, speech = post.call_args_list[-2:]
            messages = chat.kwargs["json"]["messages"]
            self.assertEqual(messages[0]["role"], "system")
            self.assertEqual(messages[-1]["role"], "user")
            if turn >= 2:
                self.assertEqual(messages[-2]["role"], "assistant")
            self.assertLessEqual(len(messages), 10)
            self.assertTrue(speech.args[0].endswith(f"voice{1 + turn % 2}"))
            self.assertNotIn("Authorization", speech.kwargs["headers"])
            self.assertNotIn("xi-api-key", chat.kwargs["headers"])

    def test_bad_audio_does_not_advance_the_conversation(self):
        text = Mock()
        text.json.return_value = {"choices": [{"message": {"content": "Bonjour"}}]}
        debate = make_debate(Mock(side_effect=[text, Mock(content=b"", headers={})]))
        with self.assertRaises(ValueError):
            debate.next_turn()
        self.assertEqual(debate.history, [])
        self.assertEqual(debate.turn, 0)

    def test_closing_while_generating_does_not_start_speech(self):
        text = Mock()
        text.json.return_value = {"choices": [{"message": {"content": "Bonjour"}}]}
        post = Mock(return_value=text)
        debate = make_debate(post)
        text.raise_for_status.side_effect = debate.stopped.set
        with self.assertRaises(InterruptedError):
            debate.next_turn()
        post.assert_called_once()

    @patch("main.load_image", return_value="image")
    @patch("main.tk.Label")
    @patch("main.ThreadPoolExecutor")
    def test_playback_does_not_request_more_turns_after_limit(self, pool, label, load):
        debate = make_debate(Mock())
        root, music = Mock(), Mock()
        future = Future()
        worker = pool.return_value
        worker.submit.return_value = future
        app = RobotApp(root, debate, music, 1)
        app.prepare()
        app.play_when_ready()
        music.play.assert_not_called()
        future.set_result((0, "Test", b"audio"))
        debate.turn = 1
        app.play_when_ready()
        music.play.assert_called_once()
        music.get_busy.side_effect = [True, False]
        app.wait_for_playback()
        music.unload.assert_not_called()
        app.wait_for_playback()
        music.unload.assert_called_once()
        app.quit()
        app.prepare()
        app.quit()
        worker.submit.assert_called_once()
        root.destroy.assert_called_once()
