"""Tests run without USB hardware: python3 -m unittest test_join"""
import unittest
from unittest.mock import patch
import app


class JoinTests(unittest.TestCase):
    def setUp(self):
        self.client = app.app.test_client()
        self.headers = {'X-Keyboard-Token': app.TOKEN}
        self.command = '/join CheckpointBot#0422'

    def test_join_always_opens_and_submits(self):
        with patch.object(app, 'send_reports', return_value=26) as sender:
            response = self.client.post('/api/join', headers=self.headers,
                json={'text': self.command, 'delay': 5, 'enter': False})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(sender.call_args.args,
                (app.encode_text(self.command) + [(0, 40)], 5))
            self.assertEqual(sender.call_args.kwargs, {'open_chat': True})

    def test_invalid_commands_send_nothing(self):
        with patch.object(app, 'send_reports') as sender:
            for text in ['/join Bot#1234\nhello', 'hello', '/join Bot#12', '/join 😀#1234']:
                response = self.client.post('/api/join', headers=self.headers, json={'text': text})
                self.assertEqual(response.status_code, 400)
            sender.assert_not_called()
        self.assertEqual(self.client.post('/api/join', json={'text': self.command}).status_code, 403)

    def test_normal_text_keeps_original_behavior(self):
        with patch.object(app, 'send_reports', return_value=2) as sender:
            response = self.client.post('/api/send', headers=self.headers, json={'text': 'hi', 'enter': False})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(sender.call_args.args, (app.encode_text('hi'), 0))
            self.assertEqual(sender.call_args.kwargs, {})
            self.client.post('/api/send', headers=self.headers, json={'text': 'hi', 'enter': True})
            self.assertEqual(sender.call_args.args[0], app.encode_text('hi') + [(0, 40)])

    def test_exact_usb_sequence_and_pause(self):
        reports = app.encode_text(self.command) + [(0, 40)]
        events = []
        def write(fd, report):
            events.append(('write', report))
            return 8
        def sleep(seconds):
            events.append(('sleep', seconds))
            self.assertTrue(app.LOCK.locked())
        with patch.object(app, 'usb_state', return_value='configured'), \
             patch.object(app.os, 'open', return_value=99), \
             patch.object(app.os, 'close'), \
             patch.object(app.os, 'write', side_effect=write), \
             patch.object(app.time, 'sleep', side_effect=sleep):
            self.assertEqual(app.send_reports(reports, open_chat=True), len(self.command) + 2)
        packets = [value for kind, value in events if kind == 'write']
        expected = []
        for modifier, key in [(0, 40)] + reports:
            expected.extend([bytes([modifier, 0, key, 0, 0, 0, 0, 0]), bytes(8)])
        expected.append(bytes(8))
        self.assertEqual(packets, expected)
        pause = events.index(('sleep', 0.7))
        self.assertEqual(events[pause-2], ('write', bytes(8)))
        self.assertEqual(events[pause+1], ('write', bytes([0, 0, 56, 0, 0, 0, 0, 0])))
        self.assertFalse(app.LOCK.locked())

    def test_disconnected_host_releases_lock(self):
        with patch.object(app, 'usb_state', return_value='unavailable'):
            with self.assertRaises(OSError):
                app.send_reports([(0, 40)], open_chat=True)
        self.assertFalse(app.LOCK.locked())

    def test_chat_opens_and_sends_one_message(self):
        with patch.object(app, 'send_reports', return_value=12) as sender:
            response = self.client.post('/api/chat', headers=self.headers,
                                        json={'text': '  hello\nGuardian\t!  '})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(sender.call_args.args, (app.encode_text('hello Guardian !') + [(0, 40)],))
            self.assertEqual(sender.call_args.kwargs, {'open_chat': True})

    def test_invalid_chat_does_not_open_chat(self):
        with patch.object(app, 'send_reports') as sender:
            for text in ['', ' \n\t', 'hi😀', 'x' * 501]:
                response = self.client.post('/api/chat', headers=self.headers, json={'text': text})
                self.assertEqual(response.status_code, 400)
            sender.assert_not_called()
        self.assertEqual(self.client.post('/api/chat', json={'text': 'hi'}).status_code, 403)


if __name__ == '__main__':
    unittest.main()
