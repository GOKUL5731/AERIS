import io

import pytest
from PIL import Image, ImageDraw
from nexora_os.backend.computer.native_drawing import (
    caption_matches_goal,
    apply_requested_palette,
    fallback_reference_query,
    image_is_blank,
    parse_json_object,
    reference_query_matches_goal,
    _safe_fill_point,
    flower_canvas_evidence_sufficient,
    scene_matches_goal_colors,
    validate_strokes,
    local_reference_plan,
)


def test_parse_json_object_accepts_fenced_model_output():
    assert parse_json_object('Here is the plan:\n```json\n{"strokes": []}\n```')['strokes'] == []


def test_parse_json_object_rejects_non_json_output():
    with pytest.raises(ValueError, match='did not contain'):
        parse_json_object('I cannot provide that')


def test_fallback_reference_query_extracts_subject_from_command():
    goal = 'Use Google, then draw a detailed recognizable sunflower in Paint using native tools.'
    assert fallback_reference_query(goal) == 'sunflower reference image'


def test_reference_query_uses_requested_subject_not_model_prompt_text():
    fallback = fallback_reference_query('In Paint, draw a recognizable flower based on a public Google Images reference.')
    assert fallback == 'flower reference image'
    assert not reference_query_matches_goal('short concrete visual subject reference image', fallback)
    assert reference_query_matches_goal('close-up flower photograph', fallback)


def test_canvas_caption_requires_flower_and_requested_color():
    goal = 'Draw a flower with red petals, a yellow center, and a green stem in Paint.'
    assert not caption_matches_goal('A computer screen with several circles and a colorful icon.', goal)
    assert caption_matches_goal('A red flower with yellow petals and a green stem on a white canvas.', goal)


def test_local_reference_plan_preserves_non_elliptical_color_regions():
    image = Image.new('RGB', (180, 180), 'white')
    draw = ImageDraw.Draw(image)
    draw.polygon([(90, 20), (112, 75), (168, 88), (112, 102), (90, 160), (68, 102), (12, 88), (68, 75)], fill=(237, 28, 36))
    draw.rectangle((84, 83, 96, 170), fill=(34, 177, 76))
    draw.ellipse((76, 76, 104, 104), fill=(255, 242, 0))
    data = io.BytesIO()
    image.save(data, 'PNG')
    _, scene = local_reference_plan(data.getvalue(), ['Red', 'Yellow', 'Green', 'Black'])
    assert any(stroke['type'] == 'path' and len(stroke['points']) >= 3 for stroke in scene['strokes'])
    assert len(scene['strokes']) <= 12


def test_flower_reference_plan_uses_filled_rotated_petals_and_required_colours():
    image = Image.new('RGB', (180, 220), 'white')
    draw = ImageDraw.Draw(image)
    draw.ellipse((65, 40, 115, 90), fill=(255, 174, 201))
    draw.ellipse((78, 53, 102, 77), fill=(255, 201, 14))
    draw.rectangle((87, 75, 93, 190), fill=(34, 177, 76))
    data = io.BytesIO()
    image.save(data, 'PNG')
    _, scene = local_reference_plan(data.getvalue(), ['Rose', 'Orange', 'Green'], 'draw a daisy flower')
    assert scene['composition_kind'] == 'flower_reference'
    petals = scene['strokes'][:-2]
    assert len(petals) == 18
    assert all(stroke['type'] == 'ellipse' and stroke['fill'] and 'rotation' in stroke for stroke in petals)
    assert flower_canvas_evidence_sufficient({'rose': 24, 'orange': 24}, scene)


def test_daisy_photo_uses_observed_white_petals_and_rotated_filled_strokes(tmp_path):
    image = Image.new('RGB', (220, 300), (4, 32, 28))
    draw = ImageDraw.Draw(image)
    center = (110, 145)
    for angle in range(0, 360, 20):
        # A deliberately simple photo-like daisy fixture: light petals around
        # a warm disc on a dark green field.
        radians = __import__('math').radians(angle)
        px, py = center[0] + int(__import__('math').cos(radians) * 52), center[1] + int(__import__('math').sin(radians) * 52)
        draw.ellipse((px - 10, py - 30, px + 10, py + 30), fill=(242, 245, 244))
    draw.ellipse((82, 117, 138, 173), fill=(228, 185, 26))
    data = io.BytesIO()
    image.save(data, 'PNG')
    _, scene = local_reference_plan(data.getvalue(), ['White', 'Light gray', 'Gold', 'Yellow', 'Orange', 'Brown'], 'draw this daisy flower')
    assert scene['composition_kind'] == 'flower_reference'
    petals = scene['strokes'][:-2]
    assert len(petals) == 18
    assert all(stroke['type'] == 'ellipse' and stroke['fill'] and 'rotation' in stroke for stroke in petals)
    assert all(stroke['color'] == 'White' for stroke in petals)
    assert all(stroke['outline_color'] == 'Light gray' for stroke in petals)
    assert flower_canvas_evidence_sufficient({'white': 24, 'gold': 24}, scene)


def test_warm_hyphenated_flower_centre_requires_one_warm_colour():
    scene = {'strokes': [
        {'type': 'path', 'points': [[.2, .2], [.4, .2], [.3, .4]], 'color': 'Rose', 'fill': False},
        {'type': 'ellipse', 'points': [[.4, .4], [.6, .6]], 'color': 'Orange', 'fill': True},
        {'type': 'line', 'points': [[.5, .6], [.5, .9]], 'color': 'Green', 'fill': False},
    ]}
    assert scene_matches_goal_colors(scene, 'Draw pink petals, an orange-yellow center, and green leaves.')


def test_requested_flower_palette_recolors_reference_paths_spatially():
    scene = {'strokes': [
        {'type': 'path', 'points': [[.2, .2], [.6, .2], [.4, .6]], 'color': 'Brown', 'fill': True},
        {'type': 'path', 'points': [[.44, .39], [.56, .39], [.5, .51]], 'color': 'Brown', 'fill': True},
        {'type': 'path', 'points': [[.45, .7], [.55, .7], [.5, .94]], 'color': 'Brown', 'fill': True},
    ]}
    result = apply_requested_palette(scene, 'Draw a flower with pink petals, yellow center, and green stem.', ['Rose', 'Orange', 'Green'])
    assert {stroke['color'] for stroke in result['strokes']} == {'Rose', 'Orange', 'Green'}


def test_blank_canvas_detection_rejects_existing_marks():
    blank = Image.new('RGB', (300, 200), 'white')
    marked = blank.copy()
    for x in range(50, 250):
        for y in range(40, 160):
            marked.putpixel((x, y), (255, 200, 0))
    assert image_is_blank(blank)
    assert not image_is_blank(marked)


def test_safe_fill_point_is_inside_concave_reference_contour():
    contour = [[.10, .10], [.90, .10], [.90, .35], [.45, .35], [.45, .90], [.10, .90]]
    point = _safe_fill_point(contour)
    assert point is not None
    assert .10 < point[0] < .90 and .10 < point[1] < .90


def test_native_plan_has_no_subject_template():
    scene = {'strokes': [{'type': 'ellipse', 'points': [[.1,.1],[.6,.7]], 'color': 'Rose', 'fill': True}]}
    assert validate_strokes(scene, ['Rose']) is scene


@pytest.mark.parametrize('stroke', [
    {'type': 'shell', 'points': [[.1,.1],[.8,.8]], 'color': 'Red'},
    {'type': 'line', 'points': [[0,0],[1,1]], 'color': 'Red'},
    {'type': 'ellipse', 'points': [[.8,.8],[.1,.1]], 'color': 'Red'},
    {'type': 'line', 'points': [[.1,.1],[.8,.8]], 'color': 'unobserved'},
    {'type': 'line', 'points': [[.1,.1],[.8,.8]], 'color': 'Red', 'fill': 'yes'},
])
def test_invalid_native_proposal_is_blocked(stroke):
    with pytest.raises(ValueError):
        validate_strokes({'strokes': [stroke]}, ['Red'])
