import json
import unittest

import demo_001
import demo_003
import demo_004
import demo_006
from demo_audio import pcm, tone
from memory_004 import default_state, synthesize


class AcousticChecks(unittest.TestCase):
    def test_generator_repeats_with_fixed_seed(self):
        signal = list(demo_001.generate(.5))
        self.assertEqual(len(signal), 8000)
        self.assertEqual(signal, list(demo_001.generate(.5)))
        self.assertGreater(max(signal), 0)
        self.assertLessEqual(max(map(abs, signal)), 32767 * .105)

    def test_click_and_short_pause_do_not_trigger(self):
        silence = bytes(3200)
        note = pcm(tone(16000, 440, .1, 2000))
        baseline = [silence] * 30
        self.assertIsNone(demo_003.reply_at(baseline + [note] + [silence] * 10))
        before = baseline + [note] * 4 + [silence] * 8
        self.assertIsNone(demo_003.reply_at(before))
        self.assertEqual(demo_003.reply_at(before + [silence])[0], 43)

    def test_memory_round_trip(self):
        start = demo_004.repeat(default_state())
        state = start
        for _ in range(18):
            state = demo_004.repeat(state)
        restored = demo_004.repeat(json.loads(json.dumps(state)))
        self.assertEqual(restored, demo_004.repeat(state))
        self.assertEqual(restored['responses'], 20)
        self.assertNotEqual(synthesize(start), synthesize(restored))

    def test_silent_control_changes_interpretation(self):
        clear = list(demo_006.trials())
        noisy = list(demo_006.trials(background_tone=True))
        self.assertEqual(clear[-1][0], noisy[-1][0])
        self.assertEqual([e.kind for e in clear[-1][1]],
                         ['own_sound', 'possible_echo', 'candidate_response'])
        self.assertEqual(noisy[-1][1][-1].kind, 'uncertain')
