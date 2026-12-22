"""Synthetic signals only. No microphone recordings or live memory are used."""
import math
import unittest

import continuation_008 as core
import contour_008 as contour
from contact_acoustics import RATE, CLIP


class ContourReturn(unittest.TestCase):
    def setUp(self):
        self.hz = [155., 205., 215., 277., 411., 489.]
        voice = dict(hz=self.hz, envelope='008', brightness=.48, seconds=.96, attack=.34)
        self.ref = core.waveform(voice, 28000)
        self.n = len(self.ref)
        self.lag = RATE // 4
        self.slip = 120
        self.mic = [0] * (self.n + 50400)
        phase = 0.
        for i in range(self.n):
            t = i / (self.n - 1)
            j = min(4, int(5*t))
            hz = self.hz[j] + (5*t-j)*(self.hz[j+1]-self.hz[j])
            phase += math.tau * hz / RATE
            pos = self.lag + i + (self.slip if i >= self.n//2 else 0)
            tone = .55*math.cos(2*phase) + math.sin(3*phase)
            self.mic[pos] = round(1400*math.sin(math.pi*t)**2 * tone)

    def test_dominant_third_harmonic_and_time_slip(self):
        check = core.measure(self.ref, self.hz, self.mic, None)
        self.assertTrue(check['heard'])
        match = check['contour_match']
        self.assertGreater(match['bands'][2], .65)
        self.assertAlmostEqual(check['arrival'], self.lag, delta=contour.STEP)
        self.assertAlmostEqual(match['end_lag'], self.lag+self.slip, delta=contour.STEP)
        self.assertLessEqual(abs(match['end_lag']-match['start']), contour.DRIFT)
        edge = (self.n+match['end_lag'])/RATE+.08
        events = [dict(kind='external', delay_s=edge+dt, duration_s=.25, pitch_hz=155, correlation=0.)
                  for dt in (-.005, .005)]
        self.assertEqual(core.eligible_events(events, (0.,5.), self.n, check), events[1:])

    def test_rejects_unrelated_half_and_broken_output(self):
        half = self.lag+self.n//2
        missing = self.mic[:half] + [0]*(len(self.mic)-half)
        self.assertIsNone(contour.match(self.ref,self.hz,missing,0))
        self.assertIsNone(contour.match(self.ref,self.hz,self.mic[::-1],0))
        self.assertIsNone(contour.match(self.ref[::-1],self.hz,self.mic,0))
        self.assertIsNone(contour.match(self.ref,self.hz,[0]*len(self.mic),0))
        other = [round(3000*math.sin(math.tau*i*440/RATE)) for i in range(len(self.mic))]
        self.assertIsNone(contour.match(self.ref,self.hz,other,0))

    def test_late_copy_and_input_overload_still_block_recognition(self):
        repeated = self.mic.copy()
        length = self.n + RATE//2
        repeated[-length:] = self.mic[:length]
        self.assertIsNone(contour.match(self.ref,self.hz,repeated,0))
        self.mic[self.lag+self.n//3] = CLIP
        self.assertFalse(core.measure(self.ref,self.hz,self.mic,None)['heard'])

    def test_route_failure_excludes_trial_and_own_harmonics_are_not_an_answer(self):
        plan = dict(hz=self.hz, seconds=self.n/RATE)
        check, reason, _, eligible = core.analyze([], self.ref, plan, self.mic, None, 4.)
        self.assertTrue(check['heard'])
        self.assertIsNone(reason)
        self.assertEqual(eligible, [])
        self.assertEqual(core.analyze([],self.ref,plan,self.mic,None,4.,'Тракт изменился')[1],
                         'Тракт изменился')
