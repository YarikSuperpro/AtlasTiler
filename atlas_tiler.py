bl_info = {
    'name': 'AtlasTiler', 'author': 'AtlasTiler contributors',
    'version': (1, 0, 0), 'blender': (5, 3, 0),
    'location': 'View3D > Sidebar > AtlasTiler',
    'description': 'Offline atlas trim mapping and physical geometry tiling',
    'category': 'UV',
}

import math
import bpy
import bmesh
import bpy.utils.previews
from array import array
from mathutils import Vector
from bpy.props import (PointerProperty, IntProperty, FloatProperty,
                       EnumProperty, StringProperty, BoolProperty)

EPS = 1e-6
MAX_CUTS = 4096
MAX_PIECES = 100000

# A UI-only thumbnail. Nothing is written to the image, material, or UV map.
_previews = None
_preview_source_key = None
_preview_base = None
_preview_overlay_key = None
_built_preview_key = None
_preview_request = None
_failed_preview_key = None
PREVIEW_SIZE = 384
DIGITS = (
    ('111', '101', '101', '101', '111'),
    ('010', '110', '010', '010', '111'),
    ('111', '001', '111', '100', '111'),
    ('111', '001', '111', '001', '111'),
    ('101', '101', '111', '001', '001'),
    ('111', '100', '111', '001', '111'),
    ('111', '100', '111', '101', '111'),
    ('111', '001', '010', '010', '010'),
    ('111', '101', '111', '101', '111'),
    ('111', '101', '111', '001', '111'),
)


def reset_preview():
    global _preview_source_key, _preview_base, _preview_overlay_key, _built_preview_key
    _preview_source_key = _preview_base = _preview_overlay_key = None
    _built_preview_key = None


def preview_pixels(image, settings):
    """Return a cached, letterboxed thumbnail, optionally with tile labels."""
    global _preview_source_key, _preview_base, _preview_overlay_key
    width, height = image.size
    if width <= 0 or height <= 0 or not image.has_data:
        return None
    size = PREVIEW_SIZE
    draw_w = max(1, round(size * min(1, width / height)))
    draw_h = max(1, round(size * min(1, height / width)))
    left, bottom = (size - draw_w) // 2, (size - draw_h) // 2
    source_key = (image.as_pointer(), width, height, image.filepath,
                  image.source, image.is_dirty)
    if source_key != _preview_source_key:
        pixels = array('f', [0.0]) * (size * size * 4)
        channels = image.channels
        source = array('f', [0.0]) * (width * height * channels)
        image.pixels.foreach_get(source)
        for y in range(draw_h):
            sy = min(height - 1, int((y + 0.5) * height / draw_h))
            # One RNA read per sampled row, rather than one per pixel.
            source_row = source[sy * width * channels:(sy + 1) * width * channels]
            for x in range(draw_w):
                sx = min(width - 1, int((x + 0.5) * width / draw_w))
                start = sx * channels
                color = source_row[start:start + channels]
                index = ((bottom + y) * size + left + x) * 4
                if channels >= 3:
                    pixels[index:index + 4] = array('f', (*color[:3], color[3] if channels == 4 else 1))
                else:
                    pixels[index:index + 4] = array('f', (color[0], color[0], color[0], 1))
        _preview_base = pixels
        _preview_source_key = source_key
        _preview_overlay_key = None
    key = (source_key, settings.show_overlay, settings.grid_x, settings.grid_y,
           settings.column, settings.row, settings.columns, settings.rows)
    if key == _preview_overlay_key:
        return None  # Existing custom icon already contains the requested pixels.
    pixels = array('f', _preview_base)

    def blend_rect(x0, y0, x1, y1, color, alpha):
        for y in range(max(bottom, y0), min(bottom + draw_h, y1)):
            for x in range(max(left, x0), min(left + draw_w, x1)):
                index = (y * size + x) * 4
                for c in range(3):
                    pixels[index + c] = pixels[index + c] * (1 - alpha) + color[c] * alpha
                pixels[index + 3] = alpha + pixels[index + 3] * (1 - alpha)

    if settings.show_overlay:
        for row in range(settings.grid_y):
            y0 = bottom + round(draw_h * (1 - (row + 1) / settings.grid_y))
            y1 = bottom + round(draw_h * (1 - row / settings.grid_y))
            for col in range(settings.grid_x):
                x0 = left + round(draw_w * col / settings.grid_x)
                x1 = left + round(draw_w * (col + 1) / settings.grid_x)
                selected = (settings.column <= col < settings.column + settings.columns
                            and settings.row <= row < settings.row + settings.rows)
                if selected:
                    blend_rect(x0, y0, x1, y1, (0.12, 0.5, 1.0), 0.24)
                blend_rect(x0, y0, x1, y0 + 1, (1, 1, 1), 0.6)
                blend_rect(x0, y0, x0 + 1, y1, (1, 1, 1), 0.6)
                text = str(row * settings.grid_x + col + 1)
                scale = min(4, (x1 - x0 - 4) // (4 * len(text) - 1), (y1 - y0 - 4) // 7)
                if scale < 1:
                    continue
                tw, th = (4 * len(text) - 1) * scale, 5 * scale
                tx, ty = (x0 + x1 - tw) // 2, (y0 + y1 - th) // 2
                blend_rect(tx - 2, ty - 2, tx + tw + 2, ty + th + 2, (0.02, 0.02, 0.02), 0.62)
                for i, char in enumerate(text):
                    for gy, line in enumerate(DIGITS[int(char)]):
                        for gx, bit in enumerate(line):
                            if bit == '1':
                                px, py = tx + (i * 4 + gx) * scale, ty + (4 - gy) * scale
                                blend_rect(px, py, px + scale, py + scale, (1, 1, 1), 0.95)
        blend_rect(left, bottom + draw_h - 1, left + draw_w, bottom + draw_h, (1, 1, 1), 0.6)
        blend_rect(left + draw_w - 1, bottom, left + draw_w, bottom + draw_h, (1, 1, 1), 0.6)
    _preview_overlay_key = key
    return pixels


def preview_key(image, settings):
    return (image.as_pointer(), tuple(image.size), image.filepath, image.source,
            image.is_dirty, settings.grid_x, settings.grid_y,
            settings.column, settings.row, settings.columns, settings.rows)


def build_atlas_preview(image, settings):
    """Timer/operator only: never run pixel reads or icon writes in draw()."""
    global _built_preview_key
    from types import SimpleNamespace
    if not image.has_data or min(image.size) <= 0:
        return 0
    values = {key: getattr(settings, key) for key in
              ('grid_x', 'grid_y', 'column', 'row', 'columns', 'rows')}
    for overlay in (False, True):
        proxy = SimpleNamespace(**values, show_overlay=overlay)
        pixels = preview_pixels(image, proxy)
        name = 'atlas_overlay' if overlay else 'atlas'
        preview = _previews.get(name) or _previews.new(name)
        preview.image_size = (PREVIEW_SIZE, PREVIEW_SIZE)
        preview.image_pixels_float = pixels
        preview.icon_size = (PREVIEW_SIZE, PREVIEW_SIZE)
        preview.icon_pixels_float = pixels
    _built_preview_key = preview_key(image, settings)
    return atlas_preview_icon(image, settings)


def request_auto_preview(context, image, settings):
    """Coalesce panel redraws into one deferred request for current settings."""
    global _preview_request
    key = preview_key(image, settings)
    if key in (_built_preview_key, _failed_preview_key):
        return
    _preview_request = (context.scene, context.area, context.region)
    if not bpy.app.timers.is_registered(update_auto_preview):
        bpy.app.timers.register(update_auto_preview, first_interval=0.15)


def update_auto_preview():
    global _preview_request, _failed_preview_key
    request, _preview_request = _preview_request, None
    if request is None or _previews is None:
        return None
    try:
        scene, area, region = request
        if (area.type != 'VIEW_3D' or not area.spaces.active.show_region_ui
                or region.active_panel_category != ATLASTILER_PT_panel.bl_category):
            return None
        settings = scene.atlastiler
        image = atlas_image(settings)
        if image is None:
            return None
        key = preview_key(image, settings)
        if key != _built_preview_key and key != _failed_preview_key:
            try:
                build_atlas_preview(image, settings)
            except (RuntimeError, ValueError, MemoryError) as error:
                _failed_preview_key = key
                print('AtlasTiler preview:', error)
        area.tag_redraw()
    except (ReferenceError, AttributeError):
        pass  # The user closed the area or loaded another file while queued.
    return None


def atlas_preview_icon(image, settings):
    # Keep the last completed thumbnail on screen until its replacement is
    # ready. A pending key must not collapse the preview and move the controls.
    name = 'atlas_overlay' if settings.show_overlay else 'atlas'
    preview = _previews.get(name)
    return preview.icon_id if preview else 0


def atlas_image(settings):
    if settings.source == 'IMAGE':
        return settings.image
    material = settings.material
    if material and material.use_nodes:
        node = material.node_tree.nodes.active
        if node and node.type == 'TEX_IMAGE' and node.image:
            return node.image
        images = {n.image for n in material.node_tree.nodes
                  if n.type == 'TEX_IMAGE' and n.image}
        if len(images) == 1:
            return images.pop()
    return None


def region_bounds(settings, image):
    if settings.column + settings.columns > settings.grid_x:
        raise ValueError('Region extends beyond the atlas columns')
    if settings.row + settings.rows > settings.grid_y:
        raise ValueError('Region extends beyond the atlas rows')
    width, height = image.size
    if width <= 0 or height <= 0:
        raise ValueError('Atlas image must have loaded pixel dimensions')
    x0 = settings.column / settings.grid_x
    y0 = 1 - (settings.row + settings.rows) / settings.grid_y
    x1 = (settings.column + settings.columns) / settings.grid_x
    y1 = 1 - settings.row / settings.grid_y
    px, py = settings.padding / width, settings.padding / height
    if 2 * px >= x1 - x0 or 2 * py >= y1 - y0:
        raise ValueError('Padding consumes the entire atlas region')
    return x0 + px, y0 + py, x1 - px, y1 - py


def basis(normal, angle):
    n = normal.normalized()
    # Identical orientation for opposite windings and disconnected coplanar faces.
    major = max(range(3), key=lambda i: abs(n[i]))
    if n[major] < 0:
        n = -n
    if abs(n.z) > 0.999:
        u = Vector((1, 0, 0))
        u = (u - n * u.dot(n)).normalized()
    else:
        u = Vector((0, 0, 1)).cross(n).normalized()
    v = n.cross(u).normalized()
    c, s = math.cos(angle), math.sin(angle)
    return n, u * c + v * s, -u * s + v * c


def validate_outline(points, u, v):
    """Reject self-intersections; simple concave outlines are supported."""
    points = [(p.dot(u), p.dot(v)) for p in points]

    def cross(a, b, c):
        return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])

    def on_segment(a, b, p):
        return (min(a[0], b[0])-EPS <= p[0] <= max(a[0], b[0])+EPS
                and min(a[1], b[1])-EPS <= p[1] <= max(a[1], b[1])+EPS)

    count = len(points)
    for i in range(count):
        a, b = points[i], points[(i+1) % count]
        for j in range(i+2, count):
            if i == 0 and j == count-1:
                continue
            c, d = points[j], points[(j+1) % count]
            ac, ad, ca, cb = cross(a, b, c), cross(a, b, d), cross(c, d, a), cross(c, d, b)
            if ((ac * ad < 0 and ca * cb < 0)
                    or (abs(ac) < EPS*EPS and on_segment(a, b, c))
                    or (abs(ad) < EPS*EPS and on_segment(a, b, d))
                    or (abs(ca) < EPS*EPS and on_segment(c, d, a))
                    or (abs(cb) < EPS*EPS and on_segment(c, d, b))):
                raise ValueError('Selected face has a self-intersecting outline')


def planar_groups(bm, matrix, angle):
    groups = []
    for face in bm.faces:
        if not face.select:
            continue
        points = [matrix @ v.co for v in face.verts]
        normal = Vector((0, 0, 0))
        origin = points[0]
        for a, b in zip(points, points[1:] + points[:1]):
            normal += (a - origin).cross(b - origin)
        if normal.length < EPS * EPS:
            raise ValueError('Selection contains a degenerate face')
        n, u, v = basis(normal, angle)
        distance = n.dot(points[0])
        # Three non-collinear vertices always define a plane. Testing their
        # floating-point dot products can falsely reject valid triangles.
        extent = max((p - origin).length for p in points)
        plane_tolerance = max(EPS, extent * 2e-6)
        if len(points) > 3 and any(abs(n.dot(p - origin)) > plane_tolerance for p in points):
            raise ValueError('Non-planar polygon: face %d has %d vertices. Triangulate that polygon first.'
                             % (face.index, len(points)))
        validate_outline(points, u, v)
        group = next((g for g in groups if g['n'].dot(n) > 1 - 1e-10
                      and abs(g['d'] - distance) < EPS), None)
        if group is None:
            group = dict(n=n, u=u, v=v, d=distance, faces=[], normals={}, shift=(0, 0))
            groups.append(group)
        group['faces'].append(face)
        group['normals'][face] = normal.normalized()
    return groups


def align_connected_groups(bm, matrix, groups, settings, unit_scale):
    """Unfold neighboring planes about shared edges without changing geometry."""
    owners = {face: i for i, group in enumerate(groups) for face in group['faces']}
    adjacency = [[] for group in groups]
    joints = []
    for edge in {e for face in owners for e in face.edges}:
        selected = [face for face in edge.link_faces if face in owners]
        if len(selected) != 2:
            continue
        a, b = selected
        ga, gb = owners[a], owners[b]
        if ga == gb:
            continue
        joints.append((edge, ga, gb))
        if not edge.seam:
            adjacency[ga].append((edge, a, gb, b))
            adjacency[gb].append((edge, b, ga, a))
    active = owners.get(bm.faces.active)
    roots = sorted(range(len(groups)),
                   key=lambda i: (i != active, -sum(f.calc_area() for f in groups[i]['faces']), i))
    visited = set()

    def inward(group, face, edge):
        loop = next(l for l in face.loops if l.edge == edge)
        tangent = (matrix @ loop.link_loop_next.vert.co - matrix @ loop.vert.co).normalized()
        return group['normals'][face].cross(tangent).normalized()

    for root in roots:
        if root in visited:
            continue
        visited.add(root)
        queue = [root]
        for parent_id in queue:
            parent = groups[parent_id]
            # Prefer the longest hinge if several paths are available.
            for edge, face, child_id, child_face in sorted(adjacency[parent_id],
                                                          key=lambda item: -item[0].calc_length()):
                if child_id in visited:
                    continue
                child = groups[child_id]
                anchor = matrix @ edge.verts[0].co
                tangent = (matrix @ edge.verts[1].co - anchor).normalized()
                pa, cb = inward(parent, face, edge), inward(child, child_face, edge)
                for key in ('u', 'v'):
                    axis = parent[key]
                    child[key] = (tangent * axis.dot(tangent) - cb * axis.dot(pa)).normalized()
                child['shift'] = tuple(anchor.dot(parent[key]) + parent['shift'][i]
                                       - anchor.dot(child[key]) for i, key in enumerate(('u', 'v')))
                visited.add(child_id)
                queue.append(child_id)
    # Closed/non-developable selections cannot always form one seamless chart.
    # Mark/report conflicting hinges, rather than implying they were aligned.
    seams = 0
    for edge, ga, gb in joints:
        a, b = groups[ga], groups[gb]
        delta = []
        for vertex in edge.verts:
            point = matrix @ vertex.co
            delta.append([(point.dot(a[key]) + a['shift'][i]
                           - point.dot(b[key]) - b['shift'][i]) * unit_scale / size
                          for i, (key, size) in enumerate((('u', settings.tile_width),
                                                          ('v', settings.tile_height)))])
        mismatch = any(abs(delta[0][i]-delta[1][i]) > 1e-5
                       or abs(delta[0][i]-round(delta[0][i])) > 1e-5 for i in range(2))
        if mismatch:
            edge.seam = True
            seams += 1
    return seams


def prepare_tile(bm, matrix, settings, unit_scale):
    groups = planar_groups(bm, matrix, settings.rotation)
    seams = (align_connected_groups(bm, matrix, groups, settings, unit_scale)
             if settings.alignment == 'CONNECTED' else 0)
    estimate = 0
    for group in groups:
        points = [matrix @ vertex.co for face in group['faces']
                  for vertex in face.verts]
        group['cuts'] = []
        ranges = []
        for axis, size, offset, shift in ((group['u'], settings.tile_width,
                                           settings.offset_x, group['shift'][0]),
                                          (group['v'], settings.tile_height,
                                           settings.offset_y, group['shift'][1])):
            interval = size / unit_scale
            origin = offset / unit_scale
            coords = [p.dot(axis) + shift for p in points]
            first = math.floor((min(coords) - origin) / interval + EPS) + 1
            last = math.ceil((max(coords) - origin) / interval - EPS) - 1
            if last - first + 1 > MAX_CUTS:
                raise ValueError('Too many cuts; increase tile dimensions')
            cuts = [origin + k * interval - shift for k in range(first, last + 1)]
            group['cuts'].append((axis, cuts))
            ranges.append(last - first + 2)
        estimate += max(1, ranges[0]) * max(1, ranges[1]) * len(group['faces'])
    if estimate > MAX_PIECES:
        raise ValueError('Conservative tile budget exceeded; reduce selection or increase tile size')
    for group in groups:
        group['chart_seams'] = seams
    return groups


def tile_mesh(bm, matrix, settings, unit_scale, bounds, groups):
    inverse = matrix.inverted()
    uv = bm.loops.layers.uv.verify()
    for group in groups:
        faces = group['faces']
        magnitude = max(abs(c) for face in faces for vertex in face.verts
                        for c in (matrix @ vertex.co))
        world_tolerance = max(1e-7 / unit_scale, magnitude * 4e-7)
        for axis, cuts in group['cuts']:
            local_normal = matrix.to_3x3().transposed() @ axis
            for distance in cuts:
                edges = {e for f in faces for e in f.edges}
                vertices = {v for e in edges for v in e.verts}
                result = bmesh.ops.bisect_plane(
                    bm, geom=list(vertices) + list(edges) + faces,
                    plane_co=inverse @ (axis * distance),
                    plane_no=local_normal.normalized(),
                    dist=world_tolerance / local_normal.length,
                    clear_inner=False, clear_outer=False)
                faces = [element for element in result['geom']
                         if isinstance(element, bmesh.types.BMFace) and element.is_valid]
        group['faces'] = faces
        for face in faces:
            face.select_set(True)
            values = [(((matrix @ loop.vert.co).dot(group['u']) + group['shift'][0]) * unit_scale
                       - settings.offset_x) / settings.tile_width
                      for loop in face.loops]
            heights = [(((matrix @ loop.vert.co).dot(group['v']) + group['shift'][1]) * unit_scale
                        - settings.offset_y) / settings.tile_height
                       for loop in face.loops]
            cell_x = math.floor(sum(values) / len(values) + 1e-8)
            cell_y = math.floor(sum(heights) / len(heights) + 1e-8)
            if (any(x < cell_x - 1e-4 or x > cell_x + 1 + 1e-4 for x in values)
                    or any(y < cell_y - 1e-4 or y > cell_y + 1 + 1e-4 for y in heights)):
                raise ValueError('A polygon crossed a repeat boundary after cutting; live mesh was not changed')
            for loop, x, y in zip(face.loops, values, heights):
                x, y = max(0, min(1, x - cell_x)), max(0, min(1, y - cell_y))
                loop[uv].uv = (bounds[0] + x * (bounds[2] - bounds[0]),
                               bounds[1] + y * (bounds[3] - bounds[1]))
    bm.normal_update()


def uv_islands(faces, uv):
    remaining = set(faces)
    islands = []
    while remaining:
        seed = remaining.pop()
        island, stack = [seed], [seed]
        while stack:
            face = stack.pop()
            for edge in face.edges:
                for neighbor in edge.link_faces:
                    if neighbor not in remaining:
                        continue
                    continuous = True
                    for vertex in edge.verts:
                        a = next(l for l in face.loops if l.vert == vertex)
                        b = next(l for l in neighbor.loops if l.vert == vertex)
                        if (a[uv].uv - b[uv].uv).length > EPS:
                            continuous = False
                    if continuous:
                        remaining.remove(neighbor)
                        stack.append(neighbor)
                        island.append(neighbor)
        islands.append(island)
    return islands


def trim_mesh(bm, settings, bounds):
    uv = bm.loops.layers.uv.active
    if uv is None:
        raise ValueError('Trim Mode requires an existing UV map; unwrap the selection first')
    faces = [f for f in bm.faces if f.select]
    islands = uv_islands(faces, uv) if settings.trim_scope == 'ISLAND' else [faces]
    plans = []
    c, s = math.cos(settings.rotation), math.sin(settings.rotation)
    for island in islands:
        loops = [l for f in island for l in f.loops]
        coords = [(l[uv].uv.x * c - l[uv].uv.y * s,
                   l[uv].uv.x * s + l[uv].uv.y * c) for l in loops]
        x0, x1 = min(p[0] for p in coords), max(p[0] for p in coords)
        y0, y1 = min(p[1] for p in coords), max(p[1] for p in coords)
        if x1 - x0 < EPS or y1 - y0 < EPS:
            raise ValueError('Trim Mode requires UV islands with nonzero width and height')
        plans.append((loops, coords, x0, x1, y0, y1))
    for loops, coords, x0, x1, y0, y1 in plans:
        for loop, (x, y) in zip(loops, coords):
            loop[uv].uv = (bounds[0] + (x - x0) / (x1 - x0) * (bounds[2] - bounds[0]),
                           bounds[1] + (y - y0) / (y1 - y0) * (bounds[3] - bounds[1]))


def target_material(obj, settings, image):
    if settings.source == 'MATERIAL':
        return settings.material
    matches = [material for material in obj.data.materials if material
               and material.use_nodes and any(n.type == 'TEX_IMAGE' and n.image == image
                                             for n in material.node_tree.nodes)]
    if obj.active_material in matches:
        return obj.active_material
    if len(matches) == 1:
        return matches[0]
    raise ValueError('Image mode requires one existing object material using this image (or make it active)')


class AtlasTilerSettings(bpy.types.PropertyGroup):
    show_overlay: BoolProperty(name='Tile overlay', default=True,
                              description='Show tile numbers, grid and selected region in the atlas preview')
    source: EnumProperty(items=[('IMAGE', 'Image', ''), ('MATERIAL', 'Material', '')])
    image: PointerProperty(type=bpy.types.Image)
    material: PointerProperty(type=bpy.types.Material)
    grid_x: IntProperty(name='Columns', default=6, min=1, max=32)
    grid_y: IntProperty(name='Rows', default=6, min=1, max=32)
    column: IntProperty(name='Column', default=0, min=0, max=31)
    row: IntProperty(name='Row (from top)', default=0, min=0, max=31)
    columns: IntProperty(name='Region width', default=1, min=1, max=32)
    rows: IntProperty(name='Region height', default=1, min=1, max=32)
    padding: FloatProperty(name='Padding (pixels)', default=1, min=0)
    mode: EnumProperty(name='Mode', items=[('TILE', 'Tile', ''), ('TRIM', 'Trim', '')])
    alignment: EnumProperty(name='Alignment', default='CONNECTED', items=[
        ('CONNECTED', 'Connected surfaces', 'Carry texture alignment over shared edges; active face anchors orientation'),
        ('WORLD', 'World planes', 'Project each plane independently, as in version 0.2')])
    tile_width: FloatProperty(name='Width (m)', default=1, min=0.0001)
    tile_height: FloatProperty(name='Height (m)', default=1, min=0.0001)
    offset_x: FloatProperty(name='Horizontal offset (m)', default=0)
    offset_y: FloatProperty(name='Vertical offset (m)', default=0)
    rotation: FloatProperty(name='Rotation', default=0, subtype='ANGLE')
    trim_scope: EnumProperty(name='Fit', items=[('ISLAND', 'Each UV island', ''),
                                               ('SELECTION', 'Whole selection', '')])
    result: StringProperty(name='Last result')


class ATLASTILER_OT_pick(bpy.types.Operator):
    bl_idname = 'atlastiler.pick'
    bl_label = 'Select atlas cell'
    bl_options = {'INTERNAL', 'UNDO'}
    column: IntProperty()
    row: IntProperty()

    def execute(self, context):
        settings = context.scene.atlastiler
        settings.column, settings.row = self.column, self.row
        settings.columns = min(settings.columns, settings.grid_x - self.column)
        settings.rows = min(settings.rows, settings.grid_y - self.row)
        return {'FINISHED'}


class ATLASTILER_OT_refresh_preview(bpy.types.Operator):
    bl_idname = 'atlastiler.refresh_preview'
    bl_label = 'Refresh Atlas Preview'
    bl_description = 'Resample the current atlas after painting or reloading its pixels'
    bl_options = {'INTERNAL'}

    def execute(self, context):
        global _failed_preview_key
        _failed_preview_key = None
        reset_preview()
        image = atlas_image(context.scene.atlastiler)
        if image:
            build_atlas_preview(image, context.scene.atlastiler)
        context.area.tag_redraw()
        return {'FINISHED'}


class ATLASTILER_OT_apply(bpy.types.Operator):
    bl_idname = 'atlastiler.apply'
    bl_label = 'Apply Atlas Mapping'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'EDIT_MESH' and context.edit_object is not None

    def execute(self, context):
        obj = context.edit_object
        settings = context.scene.atlastiler
        working = None
        temporary = None
        try:
            if len(context.objects_in_mode_unique_data) != 1:
                raise ValueError('Edit one mesh at a time')
            if obj.data.users > 1:
                raise ValueError('Make linked mesh data single-user before mapping')
            if obj.data.shape_keys:
                raise ValueError('Meshes with shape keys are unsupported')
            if obj.data.has_custom_normals:
                raise ValueError('Custom split normals are unsupported; clear them first')
            if abs(obj.matrix_world.determinant()) < 1e-12:
                raise ValueError('Object transform is singular')
            image = atlas_image(settings)
            if image is None:
                raise ValueError('Choose an image or a material with one unambiguous image texture')
            bounds = region_bounds(settings, image)
            material = target_material(obj, settings, image)
            if material is None:
                raise ValueError('Choose an existing material')
            # Existing materials must use ordinary active UVs for the exported result.
            nodes = [n for n in material.node_tree.nodes
                     if n.type == 'TEX_IMAGE' and n.image == image] if material.use_nodes else []
            if not nodes:
                raise ValueError('Material must contain an Image Texture using the atlas image')
            if all(n.inputs['Vector'].is_linked for n in nodes):
                raise ValueError('Use an atlas Image Texture with its Vector input unconnected (active UV map)')
            live = bmesh.from_edit_mesh(obj.data)
            selection_mode = set(live.select_mode)
            tool_selection_mode = tuple(context.tool_settings.mesh_select_mode)
            if not any(f.select for f in live.faces):
                raise ValueError('Select faces in Edit Mode')
            working = live.copy()
            if settings.mode == 'TILE':
                unit_scale = context.scene.unit_settings.scale_length
                groups = prepare_tile(working, obj.matrix_world, settings, unit_scale)
                tile_mesh(working, obj.matrix_world, settings, unit_scale, bounds, groups)
            else:
                trim_mesh(working, settings, bounds)
            slots = list(obj.data.materials)
            slot = slots.index(material) if material in slots else len(slots)
            for face in working.faces:
                if face.select:
                    face.material_index = slot
            counts = (len(working.verts), len(working.edges), len(working.faces),
                      sum(len(f.verts) - 2 for f in working.faces))
            temporary = bpy.data.meshes.new('_AtlasTiler_commit')
            working.to_mesh(temporary)
            if slot == len(slots):
                obj.data.materials.append(material)
            live.clear()
            live.from_mesh(temporary)
            # clear() resets the BMesh selection mode to vertices. Restore both
            # sides of Blender's Edit Mode selection state before updating it.
            live.select_mode = selection_mode
            live.select_flush_mode()
            context.tool_settings.mesh_select_mode = tool_selection_mode
            bmesh.update_edit_mesh(obj.data, loop_triangles=True, destructive=settings.mode == 'TILE')
            # Blender exports the render-active UV layer; keep it consistent with editing.
            if obj.data.uv_layers.active:
                obj.data.uv_layers.active.active_render = True
            settings.result = 'V: %d  E: %d  F: %d  Tris: %d' % counts
            if settings.mode == 'TILE' and groups and groups[0]['chart_seams']:
                settings.result += ' | Chart seams: %d' % groups[0]['chart_seams']
            self.report({'INFO'}, settings.result)
            return {'FINISHED'}
        except (ValueError, RuntimeError) as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        finally:
            if working is not None:
                working.free()
            if temporary is not None:
                bpy.data.meshes.remove(temporary)


class ATLASTILER_PT_panel(bpy.types.Panel):
    bl_label = 'AtlasTiler'
    bl_idname = 'ATLASTILER_PT_panel'
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'AtlasTiler'

    def draw(self, context):
        layout, s = self.layout, context.scene.atlastiler
        row = layout.row(align=True)
        row.prop(s, 'show_overlay')
        row.operator('atlastiler.refresh_preview', text='', icon='FILE_REFRESH')
        layout.prop(s, 'source', expand=True)
        if s.source == 'IMAGE':
            layout.template_ID(s, 'image', open='image.open')
        else:
            layout.template_ID(s, 'material')
        image = atlas_image(s)
        if image:
            request_auto_preview(context, image, s)
            icon = atlas_preview_icon(image, s)
            if icon:
                layout.template_icon(icon_value=icon, scale=10)
            else:
                # Reserve the same height before the very first preview exists.
                layout.template_icon(icon_value=0, scale=10)
        row = layout.row(align=True)
        row.prop(s, 'grid_x')
        row.prop(s, 'grid_y')
        # Top-left is tile 1; rectangular regions extend right and down.
        box = layout.box()
        for y in range(s.grid_y):
            row = box.row(align=True)
            for x in range(s.grid_x):
                selected = s.column <= x < s.column + s.columns and s.row <= y < s.row + s.rows
                op = row.operator('atlastiler.pick', text=str(y * s.grid_x + x + 1), depress=selected)
                op.column, op.row = x, y
        row = layout.row(align=True)
        row.prop(s, 'column')
        row.prop(s, 'row')
        row = layout.row(align=True)
        row.prop(s, 'columns')
        row.prop(s, 'rows')
        layout.prop(s, 'mode', expand=True)
        if s.mode == 'TILE':
            layout.prop(s, 'alignment')
            row = layout.row(align=True)
            row.prop(s, 'tile_width')
            row.prop(s, 'tile_height')
            layout.prop(s, 'offset_x')
            layout.prop(s, 'offset_y')
        else:
            layout.prop(s, 'trim_scope')
        layout.prop(s, 'rotation')
        layout.prop(s, 'padding')
        layout.operator('atlastiler.apply')
        if s.result:
            layout.label(text=s.result)


CLASSES = (AtlasTilerSettings, ATLASTILER_OT_pick, ATLASTILER_OT_refresh_preview,
           ATLASTILER_OT_apply, ATLASTILER_PT_panel)


def register():
    global _previews
    _previews = bpy.utils.previews.new()
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.atlastiler = PointerProperty(type=AtlasTilerSettings)


def unregister():
    global _previews, _preview_request, _failed_preview_key
    if bpy.app.timers.is_registered(update_auto_preview):
        bpy.app.timers.unregister(update_auto_preview)
    _preview_request = _failed_preview_key = None
    del bpy.types.Scene.atlastiler
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
    if _previews is not None:
        bpy.utils.previews.remove(_previews)
        _previews = None
    reset_preview()


if __name__ == '__main__':
    register()
