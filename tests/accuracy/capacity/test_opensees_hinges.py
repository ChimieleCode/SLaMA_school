"""
Orientation of the flexural hinges of the OpenSees export.

For a push in +X the springs rotate: beams end i < 0, end j > 0; columns end i > 0, end j < 0 (springs from joint to
member at i, from member to joint at j). The SLaMA reads end I with the Positive moment and end J with the Negative
one, so a beam spring must read the Positive (sagging) backbone for negative rotations and a column spring the
Positive backbone for positive rotations, at both ends. Checked on the commands of the model, no OpenSees run.
"""
import unittest

from src.elements.protocols import End
from src.enums import Direction
from src.export.opensees import build_model
from tests.support import fixtures as fx


def neg_rot(mat):
    vals = [x for x in mat[3:] if isinstance(x, float)]
    k = next(i for i, x in enumerate(vals) if x < 0)
    return vals[k + 1]


class HingeOrientationTests(unittest.TestCase):
    """Option 'secant' (bilinear hinge: the first point is My); the 'trilinear' option is checked below"""

    @classmethod
    def setUpClass(cls):
        cls.frame, cls.factory = fx.build_small_model()
        cls.model = build_model(cls.frame, cls.factory, Direction.Positive, stiffness='secant')
        cls.cmds = cls.model.cmds

    def material_of(self, ele_tag):
        el = next(c for c in self.cmds if c[0] == 'element' and c[1] == 'zeroLengthSection' and c[2] == ele_tag)
        sec = el[5]
        agg = next(c for c in self.cmds if c[0] == 'section' and c[1] == 'Aggregator' and c[2] == sec)
        mat = agg[agg.index('My') - 1]
        return next(c for c in self.cmds if c[0] == 'uniaxialMaterial' and c[2] == mat)

    def test_beam_springs_read_the_hogging_moment_for_positive_rotations_at_both_ends(self):
        beams = [s for s in self.model.info['springs'] if s['type'] == 'flexure' and s['member'].startswith('B')]
        self.assertTrue(beams)
        for s in beams:
            sub = self.factory.get_subassembly(self.frame.get_node_id(floor=int(s['member'][1]), vertical=0))
            beam = sub.right_beam
            hog = beam.moment_rotation(End.I, Direction.Negative, 0.0, False).mom_y
            sag = beam.moment_rotation(End.I, Direction.Positive, 0.0, False).mom_y
            mat = self.material_of(s['ele'])
            with self.subTest(spring=f"{s['member']}-{s['end']}"):
                self.assertAlmostEqual(mat[3], hog, places=4)          # first positive point: hogging My
                neg = [x for x in mat[3:] if isinstance(x, float) and x < 0]
                self.assertAlmostEqual(neg[0], -sag, places=4)        # first negative point: sagging My
                self.assertAlmostEqual(s['yield_pos'], mat[4], places=6)   # yield rotation of the branch read
                self.assertAlmostEqual(s['yield_neg'], -neg_rot(mat), places=6)

    def test_column_springs_read_the_positive_moment_for_positive_rotations_at_both_ends(self):
        cols = [s for s in self.model.info['springs'] if s['type'] == 'flexure' and s['member'].startswith('C')]
        self.assertTrue(cols)
        for s in cols:
            mat = self.material_of(s['ele'])
            with self.subTest(spring=f"{s['member']}-{s['end']}"):
                self.assertGreater(mat[3], 0.0)
        i_ends = {s['member']: self.material_of(s['ele'])[3:7] for s in cols if s['end'] == 'i'}
        j_ends = {s['member']: self.material_of(s['ele'])[3:7] for s in cols if s['end'] == 'j'}
        for m in i_ends:
            self.assertEqual(i_ends[m], j_ends[m])


class SecantStiffnessTests(unittest.TestCase):
    """Default 'secant': elastic element with the secant-to-yield EI of the stiffer sign; the hinge of each
    sign yields so that the member rotation at My is the SLaMA theta_y of that sign (theta_y of the yield-rotation
    strategy selected in the options), also for asymmetric beams."""

    @classmethod
    def setUpClass(cls):
        cls.frame, cls.factory = fx.build_small_model()
        cls.model = build_model(cls.frame, cls.factory, Direction.Positive)
        cls.cmds = cls.model.cmds
        cls.nodes = {c[1]: c[2:5] for c in cls.cmds if c[0] == 'node'}

    material_of = HingeOrientationTests.material_of

    def test_default_is_secant(self):
        self.assertEqual(build_model.__defaults__[-1], 'secant')

    def test_beam_member_rotation_at_yield_is_the_slama_theta_y_of_each_sign(self):
        sub = self.factory.get_subassembly(self.frame.get_node_id(floor=1, vertical=0))
        beam = sub.right_beam
        hog = beam.moment_rotation(End.I, Direction.Negative, 0.0, False)
        sag = beam.moment_rotation(End.I, Direction.Positive, 0.0, False)
        s = next(x for x in self.model.info['springs'] if x['type'] == 'flexure' and x['member'].startswith('B1')
                 and x['end'] == 'i')
        el_tag = next(x['ele'] for x in self.model.info['shear'] if x['member'] == s['member'])
        el = next(c for c in self.cmds if c[0] == 'element' and c[2] == el_tag)
        a, b = self.nodes[el[3]], self.nodes[el[4]]
        clear = sum((u - v) ** 2 for u, v in zip(a, b)) ** 0.5
        ei_el = el[6] * el[9]
        mat = self.material_of(s['ele'])
        rot_hog = mat[4] + hog.mom_y * clear / (6.0 * ei_el)
        rot_sag = -neg_rot(mat) + sag.mom_y * clear / (6.0 * ei_el)
        self.assertNotAlmostEqual(hog.rot_y, sag.rot_y, places=4)        # the beam of the fixture is asymmetric
        self.assertAlmostEqual(rot_hog, hog.rot_y, places=6)
        self.assertAlmostEqual(rot_sag, sag.rot_y, places=6)

    def test_shear_curves_read_the_rotation_of_the_end_spring(self):
        """One curve per member end (beams and columns): ndJ = joint-side node of the flexural spring, ndI = auxiliary
        node 1 m away along Y tied to the ry of the member-side node; x shifted from chord rotation to spring rotation
        (x - theta_y + t1), so the first point of the degradation is at t1 + (theta_1 - theta_y)."""
        curves = {c[2]: c for c in self.cmds if c[0] == 'limitCurve'}
        eq = {c[2]: c[1] for c in self.cmds if c[0] == 'equalDOF'}          # aux -> member-side node
        springs = [x for x in self.model.info['springs'] if x['type'] == 'flexure']
        self.assertEqual(len(curves), len(springs))
        pairs = set()
        for sp in springs:
            ele = next(c for c in self.cmds if c[0] == 'element' and c[2] == sp['ele'])
            joint, member = (ele[3], ele[4]) if sp['end'] == 'i' else (ele[4], ele[3])
            pairs.add((member, joint))
        got = set()
        for c in curves.values():
            n_a, n_b, dof, perp = c[-4:]
            self.assertEqual((dof, perp), (5, 2))
            fixed = next(f for f in self.cmds if f[0] == 'fix' and f[1] == n_a)
            self.assertEqual(fixed[2:], (1, 1, 1, 1, 0, 1))
            self.assertAlmostEqual(self.nodes[n_a][1] - self.nodes[n_b][1], 1.0)
            got.add((eq[n_a], n_b))
        self.assertEqual(got, pairs)
        for sh in self.model.info['shear']:
            self.assertGreater(sh['t1'], 0.0)
            self.assertLess(sh['t1'], sh['theta_y'])


class TrilinearHingeTests(unittest.TestCase):
    """Option 'trilinear': both branches of every beam spring yield at the SLaMA theta_y of their own sign
    (member rotation at My = hinge rotation at My + My Lc / (6 EI_el)), not only the softer one."""

    def test_trilinear_beam_springs_hold_both_yield_moments(self):
        frame, factory = fx.build_small_model()
        model = build_model(frame, factory, Direction.Positive, stiffness='trilinear')
        sub = factory.get_subassembly(frame.get_node_id(floor=1, vertical=0))
        hog = sub.right_beam.moment_rotation(End.I, Direction.Negative, 0.0, False).mom_y
        sag = sub.right_beam.moment_rotation(End.I, Direction.Positive, 0.0, False).mom_y
        mats = [c for c in model.cmds if c[0] == 'uniaxialMaterial' and c[1].startswith('Hysteretic')]
        vals = [round(x, 4) for c in mats for x in c[3:] if isinstance(x, float)]
        self.assertIn(round(hog, 4), vals)
        self.assertIn(round(-sag, 4), vals)
