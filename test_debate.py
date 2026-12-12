import unittest
from concurrent.futures import Future
from unittest.mock import Mock, patch

from apicalls import Debate, Speaker
from main import RobotApp


def make_debate(post):
    return Debate([Speaker("Un", "voice1"), Speaker("Deux", "voice2")], "Sujet",
                  openai_key="example", eleven_key="example", model="test", post=post)


class DebateTests(unittest.TestCase):
    def test_alternation_and_bounded_history(self):
        text = Mock(status_code=200)
        text.json.return_value = {"choices": [{"message": {"content": "Bonjour"}}]}
        audio = Mock(status_code=200, content=b"test", headers={"Content-Type": "audio/mpeg"})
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
        text = Mock(status_code=200)
        text.json.return_value = {"choices": [{"message": {"content": "Bonjour"}}]}
        debate = make_debate(Mock(side_effect=[text, Mock(status_code=200, content=b"", headers={})]))
        with self.assertRaises(ValueError):
            debate.next_turn()
        self.assertEqual(debate.history, [])
        self.assertEqual(debate.turn, 0)

    def test_closing_while_generating_does_not_start_speech(self):
        text = Mock(status_code=200)
        text.json.return_value = {"choices": [{"message": {"content": "Bonjour"}}]}
        post = Mock(return_value=text)
        debate = make_debate(post)
        text.raise_for_status.side_effect = debate.stopped.set
        with self.assertRaises(InterruptedError):
            debate.next_turn()
        post.assert_called_once()

    @patch("main.tk.Button")
    @patch("main.load_image", return_value="image")
    @patch("main.tk.Label")
    @patch("main.ThreadPoolExecutor")
    def test_playback_does_not_request_more_turns_after_limit(self, pool, label, load, button):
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

    def test_speech_retry_reuses_text_and_late_audio_after_quit_is_ignored(self):
        text = Mock(status_code=200)
        text.json.return_value = {"choices": [{"message": {"content": "Bonjour"}}]}
        audio = Mock(status_code=200, content=b"test", headers={"Content-Type": "audio/mpeg"})
        post = Mock(side_effect=[text, OSError("speech unavailable"), audio])
        debate = make_debate(post)
        with self.assertRaises(OSError):
            debate.next_turn()
        self.assertTrue(debate.awaiting_speech)
        self.assertEqual(debate.history, [])
        self.assertEqual(debate.next_turn(), (0, "Bonjour", b"test"))
        self.assertEqual(post.call_count, 3)
        first, retry = post.call_args_list[1:]
        self.assertEqual(first, retry)
        self.assertFalse(debate.awaiting_speech)
        self.assertEqual(debate.history, [(0, "Bonjour")])

        closing = make_debate(Mock(side_effect=[text, audio]))
        audio.raise_for_status.side_effect = closing.stopped.set
        with self.assertRaises(InterruptedError):
            closing.next_turn()
        self.assertEqual(closing.turn, 0)
        self.assertEqual(closing.history, [])

    def test_redirects_and_truncated_replies_never_start_speech(self):
        truncated = Mock(status_code=200)
        truncated.json.return_value = {"choices": [{"finish_reason": "length", "message": {"content": "Part"}}]}
        for reply in (Mock(status_code=307), truncated):
            post = Mock(return_value=reply)
            debate = make_debate(post)
            with self.assertRaises(ValueError):
                debate.next_turn()
            post.assert_called_once()
            self.assertFalse(post.call_args.kwargs["allow_redirects"])
            self.assertFalse(debate.awaiting_speech)
            self.assertEqual(debate.turn, 0)

    def test_a_second_caller_cannot_start_a_parallel_paid_turn(self):
        text = Mock(status_code=200)
        text.json.return_value = {"choices": [{"message": {"content": "Bonjour"}}]}
        audio = Mock(status_code=200, content=b"audio", headers={"Content-Type": "audio/mpeg"})
        post = Mock(side_effect=[text, audio])
        debate = make_debate(post)
        text.raise_for_status.side_effect = lambda: self.assertRaises(RuntimeError, debate.next_turn)
        debate.next_turn()
        self.assertEqual(post.call_count, 2)
        self.assertEqual(debate.turn, 1)
        self.assertFalse(post.call_args.kwargs["allow_redirects"])

    @patch("main.load_image", return_value="image")
    @patch("main.tk.Label")
    @patch("main.tk.Button")
    def test_speech_and_player_failures_never_repeat_a_successful_call(self, button, label, load):
        text = Mock(status_code=200)
        text.json.return_value = {"choices": [{"message": {"content": "Bonjour"}}]}
        audio = Mock(status_code=200, content=b"audio", headers={"Content-Type": "audio/mpeg"})
        post = Mock(side_effect=[text, OSError("private provider details"), audio])
        debate = make_debate(post)
        root, music = Mock(), Mock()
        app = RobotApp(root, debate, music, 1)
        self.addCleanup(app.quit)
        app.prepare()
        app.prepare()
        with self.assertRaises(OSError):
            app.pending.result(timeout=3)
        app.play_when_ready()
        self.assertNotIn("private", str(app.caption.configure.call_args))
        self.assertIn("synthèse", button.return_value.configure.call_args.kwargs["text"])
        self.assertEqual(post.call_count, 2)

        music.load.side_effect = [RuntimeError("audio device failed"), None, None]
        app.retry()
        app.retry()
        app.pending.result(timeout=3)
        app.play_when_ready()
        self.assertEqual(post.call_count, 3)
        self.assertIn("sans appel payant", button.return_value.configure.call_args.kwargs["text"])
        self.assertTrue(music.load.call_args.args[0].closed)
        app.retry()
        app.retry()
        music.play.assert_called_once()
        music.get_busy.side_effect = [OSError("device lost"), False]
        app.wait_for_playback()
        self.assertIsNone(app.audio)
        app.retry()
        app.wait_for_playback()
        self.assertEqual(music.play.call_count, 2)
        self.assertEqual(post.call_count, 3)
        self.assertEqual(debate.turn, 1)
        self.assertIsNone(app.ready)
        self.assertIn("Fin du débat", app.caption.configure.call_args.kwargs["text"])

    @patch("main.load_image", return_value="image")
    @patch("main.tk.Label")
    @patch("main.tk.Button")
    def test_disconnected_audio_device_cannot_prevent_window_close(self, button, label, load):
        root, music = Mock(), Mock()
        app = RobotApp(root, make_debate(Mock()), music, 1)
        self.addCleanup(app.quit)
        app.ready = (0, "Text", b"audio")
        app.retry()
        audio = app.audio
        music.stop.side_effect = RuntimeError("unavailable")
        music.unload.side_effect = OSError("disconnected")
        app.quit()
        app.wait_for_playback()
        app.retry()
        self.assertTrue(audio.closed)
        root.destroy.assert_called_once()
        music.get_busy.assert_not_called()
        music.play.assert_called_once()
