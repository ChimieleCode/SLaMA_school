"""
Builds the numeric snapshots stored in tests/support/golden/*.json.

The same functions feed the generator and the tests, so a test can never drift from the
data it checks. Golden values are *characterization* data: they freeze what the current
code computes (verified against outputs/*.json, see tests/functional/pipeline).

Added before the refactor as a regression net (commit 23d2015); changes since: the snapshots call the
new APIs (`End`, `moment_capacity`, injected strategies); the 'low' hierarchy golden rows were
regenerated after the `single_hierarchy` fix, all other golden data is unchanged.
"""
import warnings

from src.capacity import beam_sidesway, column_sidesway, mixed_sidesway
from src.elements.protocols import End
from src.enums import Direction, SectionType
from src.hazard import NTC2018SeismicHazard
from src.io.schemas.hazard_input import NTC2018HazardInput
from src.performance import compute_ISD, compute_ISV, compute_PAM
from src.performance.capacity_demand import get_damping
from tests.support import fixtures as fx

ALL_TAGS = fx.sample_tags()
# Tags used where a full sweep would make the golden files too large.
SUBSET_TAGS = ['2', '7', '8', '9', '11', '13', '15', '17']
DIRECTIONS = (Direction.Positive, Direction.Negative)


def _f(value) -> float:
    return float(value)


def _frames(tag, hierarchy=None):
    validated = fx.validated_sample(tag)
    for key, frame_input, count in fx.iter_sample_frames(validated):
        frame, factory = fx.build_model(validated, frame_input, hierarchy=hierarchy)
        yield key, count, frame, factory


# -------------------------------------------------------------------------------------------------
# Sections
# -------------------------------------------------------------------------------------------------
SECTION_CASES = {
    'beam': {'section_type': SectionType.Beam},
    'column': {'section_type': SectionType.Column},
    'symmetric': {'section_type': SectionType.Beam, 'As': 0.0005, 'As1': 0.0005},
    'heavy_top': {'section_type': SectionType.Beam, 'As': 0.0004, 'As1': 0.0008},
}
MC_AXIALS = (-100., 0., 200., 600.)
SHEAR_LENGTHS = (0.6, 1.0, 1.5, 2.0, 3.0)
SHEAR_AXIALS = (-100., 0., 300.)
HINGE_LENGTHS = (0.5, 1.0, 2.5)
MN_AXIALS = (-1000., -100., 0., 250., 800., 1500., 5000.)


def section_snapshot() -> dict:
    out = {}
    for name, kwargs in SECTION_CASES.items():
        section = fx.make_section(**kwargs)
        entry = {'mc': {}, 'mn': {}, 'mn_interp': {}, 'shear': {}, 'hinge': {}}
        for direction in DIRECTIONS:
            for axial in MC_AXIALS:
                mc = section.moment_curvature(direction, axial)
                entry['mc'][f'{direction.value}|{axial}'] = [_f(mc.mom_y), _f(mc.mom_c), _f(mc.phi_y), _f(mc.phi_c)]
            for axial in MN_AXIALS:
                entry['mn_interp'][f'{direction.value}|{axial}'] = _f(section.moment_capacity(axial, direction))
        for direction in DIRECTIONS:
            domain = section.mn_domain(direction)
            entry['mn'][str(direction.value)] = {
                'moment': [_f(v) for v in domain.moment], 'axial': [_f(v) for v in domain.axial]
            }
        for length in SHEAR_LENGTHS:
            for axial in SHEAR_AXIALS:
                sc = section.shear_capacity(length, axial)
                entry['shear'][f'{length}|{axial}'] = [
                    _f(sc.cap_undamaged), _f(sc.cap_residual), _f(sc.duc_undamaged), _f(sc.duc_residual)
                ]
        for length in HINGE_LENGTHS:
            entry['hinge'][str(length)] = _f(section.plastic_hinge_length(length))
        out[name] = entry
    return out


# -------------------------------------------------------------------------------------------------
# Elements: grid chosen so that every branch of shear_interaction_moment_rotation is reached
# -------------------------------------------------------------------------------------------------
ELEMENT_LENGTHS = (0.6, 1.0, 2.0, 4.0)
ELEMENT_AST = (2e-6, 2e-5, 5.65e-5, 2e-4, 1e-3)
ELEMENT_SPACING = (0.1, 0.25)
ELEMENT_AXIALS = (0., 200., -100., 600.)


def element_grid_keys():
    for length in ELEMENT_LENGTHS:
        for ast in ELEMENT_AST:
            for spacing in ELEMENT_SPACING:
                for axial in ELEMENT_AXIALS:
                    for direction in DIRECTIONS:
                        for shear in (True, False):
                            yield length, ast, spacing, axial, direction, shear


def element_key(length, ast, spacing, axial, direction, shear) -> str:
    return f'{length}|{ast}|{spacing}|{axial}|{direction.value}|{int(shear)}'


def element_grid_snapshot() -> dict:
    out = {}
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        for length, ast, spacing, axial, direction, shear in element_grid_keys():
            element = fx.make_element(length, Ast=ast, s=spacing)
            mr = element.moment_rotation(End.I, direction, axial, shear)
            out[element_key(length, ast, spacing, axial, direction, shear)] = [
                _f(mr.mom_y), _f(mr.mom_c), _f(mr.rot_y), _f(mr.rot_c), int(mr.failure.value)
            ]
    return out


# -------------------------------------------------------------------------------------------------
# Frames
# -------------------------------------------------------------------------------------------------
def frame_snapshot(tags=ALL_TAGS) -> dict:
    out = {}
    for tag in tags:
        for key, count, frame, factory in _frames(tag):
            nodes = []
            for node in range(frame.get_node_count()):
                nodes.append([
                    _f(frame.get_axial(node)),
                    _f(fx.SETTINGS.delta_axial(frame, node)) if node >= frame.verticals else 0.,
                ])
            out[f'{tag}|{key}'] = {
                'count': count,
                'floors': frame.floors,
                'verticals': frame.verticals,
                'nodes': frame.get_node_count(),
                'forces_effective_height': _f(frame.forces_effective_height),
                'effective_mass': _f(frame.get_effective_mass()),
                'floor_forces_distribution': [_f(v) for v in frame.floor_forces_distribution],
                'axial_and_delta_axial': nodes,
            }
    return out


# -------------------------------------------------------------------------------------------------
# Subassemblies
# -------------------------------------------------------------------------------------------------
def subassembly_snapshot(hierarchy_algs=('avg', 'tot', 'low'), tags=SUBSET_TAGS) -> dict:
    """alg -> 'tag|frame' -> per non-base node record (all tags are guarded end-to-end by outputs/)."""
    out = {}
    for alg in hierarchy_algs:
        out[alg] = {}
        for tag in tags:
            for key, _, frame, factory in _frames(tag, hierarchy=fx.HIERARCHIES[alg]):
                rows = []
                for node in range(frame.verticals, frame.get_node_count()):
                    sub = factory.get_subassembly(node)
                    hierarchy = sub.get_hierarchy()
                    rows.append([
                        sub.node_type.value,
                        _f(sub.joint.tension_kj(sub.node_type)),
                        _f(sub.beam_length),
                        _f(sub.column_length),
                        _f(sub.joint_moment_capacity(sub.axial)),
                        _f(hierarchy.beam_eq),
                        _f(hierarchy.rot_y),
                        _f(hierarchy.rot_c),
                        hierarchy.weakest.value,
                    ])
                    if alg == 'avg':
                        rows[-1].append(_f(sub.get_stiffness()))
                out[alg][f'{tag}|{key}'] = rows
    return out


# -------------------------------------------------------------------------------------------------
# Capacities
# -------------------------------------------------------------------------------------------------
MECHANISMS = {
    'mixed': lambda **kw: mixed_sidesway(consider_shear_interaction=True, **kw),
    'mixed_no_shear': lambda **kw: mixed_sidesway(consider_shear_interaction=False, **kw),
    'column': column_sidesway,
    'beam': beam_sidesway,
}


def capacity_dict(capacity) -> dict:
    return {
        'name': capacity.name,
        'mass': _f(capacity.mass),
        'disp': [_f(v) for v in capacity.disp],
        'base_shear': [_f(v) for v in capacity.base_shear],
    }


# mixed_sidesway raises ValueError (brentq bracket) for Direction.Negative on every sample frame.
NEGATIVE_MECHANISMS = ('column', 'beam')


def capacity_snapshot(tags=ALL_TAGS, directions=(Direction.Positive,)) -> dict:
    out = {}
    for tag in tags:
        for key, _, frame, factory in _frames(tag):
            for direction in directions:
                for name, mechanism in MECHANISMS.items():
                    if direction is Direction.Negative and name not in NEGATIVE_MECHANISMS:
                        continue
                    capacity = mechanism(sub_factory=factory, frame=frame, direction=direction)
                    out[f'{tag}|{key}|{direction.value}|{name}'] = capacity_dict(capacity)
    return out


# -------------------------------------------------------------------------------------------------
# Hazard
# -------------------------------------------------------------------------------------------------
HAZARD_CASES = {
    f'{soil}-{topo}-{ag}': {'ag': ag, 'F0': 2.5, 'Tc_star': 0.3, 'Cu': 1., 'Vn': 50, 'soil_category': soil, 'topographic_category': topo}
    for soil in ('A', 'B', 'C', 'D', 'E')
    for topo in ('T1',)
    for ag in (0.05, 0.2, 0.45)
}
HAZARD_CASES.update({
    f'B-{topo}-0.2': {'ag': 0.2, 'F0': 2.5, 'Tc_star': 0.3, 'Cu': 1., 'Vn': 50, 'soil_category': 'B', 'topographic_category': topo}
    for topo in ('T2', 'T3', 'T4')
})
HAZARD_DAMPINGS = (0.05, 0.1, 0.2, 0.35)
HAZARD_SCALES = (1., 0.7)


def make_hazard(params: dict) -> NTC2018SeismicHazard:
    return NTC2018SeismicHazard(NTC2018HazardInput(**params))


def hazard_snapshot() -> dict:
    out = {}
    for name, params in HAZARD_CASES.items():
        hazard = make_hazard(params)
        periods = hazard.periods_array(max_period=4., npoints=8)
        entry = {
            'Cc': _f(hazard.Cc), 'Tc': _f(hazard.Tc), 'Tb': _f(hazard.Tb), 'Td': _f(hazard.Td),
            'Ss': _f(hazard.Ss), 'St': _f(hazard.St),
            'periods': [_f(p) for p in periods],
            'Sa': {}, 'Sd': {},
        }
        for damping in HAZARD_DAMPINGS:
            for scale in HAZARD_SCALES:
                entry['Sa'][f'{damping}|{scale}'] = [_f(hazard.get_spectral_acceleration(p, damping, scale)) for p in periods]
                entry['Sd'][f'{damping}|{scale}'] = [_f(hazard.get_spectral_displacement(p, damping, scale)) for p in periods]
        out[name] = entry
    return out


# -------------------------------------------------------------------------------------------------
# Performance
# -------------------------------------------------------------------------------------------------
DUCTILITIES = (0.5, 1., 1.1, 1.25, 1.6, 2., 2.5, 3., 4.5, 6., 9.)
# Two-point curves (yield point first), the layout ISD/PAM were written for.
SYNTHETIC_CAPACITIES = {
    'stiff': {'mass': 300., 'disp': [0.02, 0.10], 'base_shear': [400., 520.]},
    'flexible': {'mass': 150., 'disp': [0.06, 0.25], 'base_shear': [120., 150.]},
    'weak': {'mass': 500., 'disp': [0.01, 0.04], 'base_shear': [60., 70.]},
}
PERFORMANCE_HAZARDS = {'SLD': 'A-0.05', 'SLV': 'B-0.2'}


def performance_snapshot() -> dict:
    from src.capacity.results import FrameCapacity
    out = {'damping': {str(d): _f(get_damping(d)) for d in DUCTILITIES}, 'synthetic': {}}
    sld = make_hazard(HAZARD_CASES['A-T1-0.05'])
    slv = make_hazard(HAZARD_CASES['B-T1-0.2'])
    for name, data in SYNTHETIC_CAPACITIES.items():
        capacity = FrameCapacity(name=name, **data)
        pam = compute_PAM(capacity, [sld, slv])
        out['synthetic'][name] = {
            'ISV': _f(compute_ISV(capacity, slv)),
            'ISD': _f(compute_ISD(capacity, sld)),
            'frequencies': [_f(v) for v in pam['frequencies']],
            'loss_ratios': [_f(v) for v in pam['loss_ratios']],
            'PAM': _f(pam['PAM']),
        }
    return out


SNAPSHOTS = {
    'sections': section_snapshot,
    'elements': element_grid_snapshot,
    'frames': frame_snapshot,
    'subassemblies': subassembly_snapshot,
    'capacities': lambda: capacity_snapshot(ALL_TAGS),
    'capacities_negative': lambda: capacity_snapshot(SUBSET_TAGS, directions=(Direction.Negative,)),
    'hazard': hazard_snapshot,
    'performance': performance_snapshot,
}
