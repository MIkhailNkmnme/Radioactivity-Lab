"""Проверки накопления и повторного выбора форм на синтетическом входе."""
import json
import math
import unittest

import contact_acoustics as ac
import continuation_008 as core
import oscillators_005 as five
import experience_007_core as seven
from experience_007_model import Contingency


class ContinuationTests(unittest.TestCase):
    def setUp(self):
        self.state = core.seed_state(five.initial_state(), Contingency().counts, seven.INITIAL, [])

    def test_reply_changes_state_after_silent_control_and_repetition(self):
        core.assess(self.state,[],{'seconds':.5},[3]*56000,[0]*56000,3)
        ref,plan=core.render(self.state,200)
        mic,out=[3]*56000,[0]*56000
        mic[600:600+len(ref)]=ref
        out[:len(ref)]=ref
        for i in range(3200):
            mic[16000+i]=round(400*math.sin(i*math.tau*300/ac.RATE))
        first=core.assess(self.state,ref,plan,mic,out,3)
        self.assertIsNone(first['reason'])
        self.assertEqual(first['comparisons'],[])
        self.assertEqual(self.state['drive'],0)
        previous=json.loads(json.dumps(self.state['repertoire']))
        second=core.assess(self.state,ref,plan,mic,out,3)
        self.assertTrue(any(e['kind']=='candidate_response' for e in second['events']))
        self.assertEqual(len(second['comparisons']),1)
        self.assertEqual(second['comparisons'][0]['contour'],'flat')
        self.assertNotIn('comparison',json.dumps(self.state['history']))
        self.assertGreater(self.state['drive'],0)
        self.assertTrue(second['repertoire']['replies'])
        for family, variants in previous.items():
            self.assertEqual(self.state['repertoire'][family][:len(variants)], variants)
        family, slot = second['repertoire']['replies'][0]
        self.assertGreaterEqual(slot, len(previous[family]))
        size = len(self.state['repertoire'][family])
        core.assess(self.state,ref,plan,mic,out,3)
        self.assertEqual(len(self.state['repertoire'][family]), size)

    def test_each_variant_can_sound_alone_and_can_repeat(self):
        variants = self.state['repertoire']
        for f in core.FORMS:
            core.remember(variants, f, core.archived_voice([225,240,290,310,280,235]))
        recalled = set()
        repeated = mixed = False
        previous = None
        for _ in range(20000):
            if not core.advance_frames(self.state, 10*core.TICK, ready=True):
                continue
            voice, parents = core.select_voice(self.state)
            if len(parents) == 1:
                family, slot, _ = parents[0]
                key = family, slot
                self.assertEqual(voice, variants[family][slot])
                if key not in recalled:
                    self.assertEqual(core.waveform(voice,260),seven.synth(voice['hz'],260))
                recalled.add(key)
                repeated |= previous == key
                previous = key
            else:
                mixed = True
                previous = None
            if repeated and mixed and len(recalled) == 6:
                break
        self.assertEqual(recalled,{(f,i) for f in core.FORMS for i in range(2)})
        self.assertTrue(repeated and mixed)
