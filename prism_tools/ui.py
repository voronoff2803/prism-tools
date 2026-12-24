"""Operators and panels. The sidebar of the viewport (N, tab Prism) has what is used all day."""
import os

import bpy
from mathutils import Matrix, Vector

from . import built, catalog, exporter, importer, live, project, validate

_problems = []


def _refresh(scene):
    importer.sync_viewport_colors()
    _problems[:] = validate.check(scene)
    return _problems


class PRISM_OT_validate(bpy.types.Operator):
    bl_idname = "prism.validate"
    bl_label = "Check"
    bl_description = "Look for what would go wrong in the game"

    def execute(self, context):
        problems = _refresh(context.scene)
        errors = sum(1 for p in problems if p[0] == 'ERROR')
        self.report({'ERROR' if errors else 'INFO'}, f"{errors} errors, {len(problems) - errors} warnings")
        return {'FINISHED'}


class PRISM_OT_export(bpy.types.Operator):
    bl_idname = "prism.export"
    bl_label = "Export"
    bl_description = "Write the level into Content/: the repository's, or a Content folder beside the .blend"

    def execute(self, context):
        _refresh(context.scene)
        refused = validate.refusal(context.scene)
        if refused:
            self.report({'ERROR'}, "Nothing written. " + refused)
            return {'CANCELLED'}
        target = project.content()
        if not target:
            self.report({'ERROR'}, "Save the .blend first: what is exported goes into a Content folder beside it")
            return {'CANCELLED'}
        os.makedirs(target, exist_ok=True)
        written = exporter.write(target, exporter.files(context.scene))
        self.report({'INFO'}, f"{len(written)} files changed" if written else "Nothing changed")
        return {'FINISHED'}


class PRISM_OT_live(bpy.types.Operator):
    bl_idname = "prism.live"
    bl_label = "Live window"
    bl_description = "Open the game beside Blender: the camera follows the viewport, edits arrive as they happen"

    def execute(self, context):
        if live.is_on():
            live.stop()
            return {'FINISHED'}
        message = live.start(context.scene)
        _refresh(context.scene)
        if message:
            self.report({'ERROR'}, message)
            return {'CANCELLED'}
        return {'FINISHED'}


class PRISM_OT_browser(bpy.types.Operator):
    bl_idname = "prism.browser"
    bl_label = "Browser"
    bl_description = ("Open the game in a browser beside Blender, on any system: the camera follows the viewport, edits arrive as "
                      "they happen. The first time the game is fetched, which takes a while")

    def execute(self, context):
        if live.is_on():
            live.stop()
            return {'FINISHED'}
        message = live.start_browser(context.scene)
        _refresh(context.scene)
        if message:
            self.report({'ERROR'}, message)
            return {'CANCELLED'}
        return {'FINISHED'}


class PRISM_OT_play(bpy.types.Operator):
    bl_idname = "prism.play"
    bl_label = "Play from here"
    bl_description = "Play the level in the live window from where the viewport is along the corridor"

    @classmethod
    def poll(cls, context):
        return live.is_on()

    def execute(self, context):
        live.play_from_here(context.scene)
        return {'FINISHED'}


class PRISM_OT_back_to_edit(bpy.types.Operator):
    bl_idname = "prism.edit"
    bl_label = "Back to the viewport"

    @classmethod
    def poll(cls, context):
        return live.is_on()

    def execute(self, context):
        live.back_to_edit(context.scene)
        return {'FINISHED'}


class PRISM_OT_layout(bpy.types.Operator):
    bl_idname = "prism.layout"
    bl_label = "Lay out segments"
    bl_description = "Place the segments of the room end to end, as the game does"

    def execute(self, context):
        y = 0.0
        for c in exporter.room_segments(context.scene):
            delta = y - c.prism.origin_y
            if delta:
                for o in c.objects:
                    if o.parent is None:
                        o.location.y += delta
            c.prism.origin_y = y
            y += c.prism.length * c.prism.repeat
        _refresh(context.scene)
        return {'FINISHED'}


class PRISM_OT_new_segment(bpy.types.Operator):
    bl_idname = "prism.new_segment"
    bl_label = "New segment"
    bl_description = "A collection for a new piece of corridor, after the last one"

    name: bpy.props.StringProperty(name="Name", default="new/segment")
    length: bpy.props.FloatProperty(name="Length", default=16, min=0.01, unit='LENGTH')

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        importer.prepare_scene(context.scene)
        c = bpy.data.collections.new(self.name)
        importer.root_collection(context.scene).children.link(c)
        c.prism.is_segment = True
        c.prism.length = self.length
        room = [s for s in exporter.room_segments(context.scene) if s != c]
        c.prism.origin_y = sum(s.prism.length * s.prism.repeat for s in room)
        _make_active(context, c)
        return {'FINISHED'}


class PRISM_OT_import_segment(bpy.types.Operator):
    bl_idname = "prism.import_segment"
    bl_label = "Import segment"
    bl_description = "A segment of the game as a collection: its name as under segments/, without .xml"

    name: bpy.props.StringProperty(name="Name", default="basic/basic/start", search=lambda self, context, text: catalog.segments())

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        data = project.read_base(f"segments/{self.name}.xml")
        if not data:
            self.report({'ERROR'}, f"No segment {self.name}" + ("" if project.root() else
                        ": the game's own are known once the scene has been opened in a browser"))
            return {'CANCELLED'}
        importer.prepare_scene(context.scene)
        importer.import_segment(context.scene, self.name, data, project.read_base("templates.xml") or {})
        return {'FINISHED'}


class PRISM_OT_import_look(bpy.types.Operator):
    bl_idname = "prism.import_look"
    bl_label = "Import look"
    bl_description = "A look of the game into this scene: its light, fog and palette"

    name: bpy.props.StringProperty(name="Room", default="default", search=lambda self, context, text: catalog.looks())

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        data = project.read_base(f"looks/{self.name}.json")
        if not data:
            self.report({'ERROR'}, f"No look {self.name}")
            return {'CANCELLED'}
        importer.prepare_scene(context.scene)
        importer.import_look(context.scene, data)
        return {'FINISHED'}


def _make_active(context, collection):
    """What Blender adds next (Shift A) goes into this collection: a mesh added beside the segments is not in the game."""
    def find(layer):
        if layer.collection == collection:
            return layer
        for child in layer.children:
            found = find(child)
            if found:
                return found
    layer = find(context.view_layer.layer_collection)
    if layer:
        context.view_layer.active_layer_collection = layer


def _segment_for_new(context):
    """The segment new things go into: the active collection's, or the room's first."""
    found = exporter.segments(context.scene)
    active = context.collection
    return active if active in found else (found[0] if found else None)


def _place(context, obj, collection):
    collection.objects.link(obj)
    obj.location = context.scene.cursor.location
    for o in context.selected_objects:
        o.select_set(False)
    obj.select_set(True)
    context.view_layer.objects.active = obj


# Blender's new file: name, type, where it stands.
STARTUP = (("Cube", 'MESH', (0, 0, 0)), ("Light", 'LIGHT', (4.0762, 1.0055, 5.9039)), ("Camera", 'CAMERA', (7.3589, -6.9258, 4.9583)))


def _startup_objects(scene):
    """The objects of Blender's new file that nobody has moved."""
    found = []
    for name, kind, at in STARTUP:
        o = scene.objects.get(name)
        if o and o.type == kind and o.parent is None and all(abs(a - b) < 1e-3 for a, b in zip(o.location, at)):
            found.append(o)
    return found


class PRISM_OT_start_room(bpy.types.Operator):
    bl_idname = "prism.start_room"
    bl_label = "Start a room"
    bl_description = "A first segment with a floor and walls, a sun and the game's camera: something to open in the browser and build on"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        if exporter.segments(scene):
            importer.prepare_scene(scene)
            self.report({'INFO'}, "The scene has segments already")
            return {'CANCELLED'}
        # What Blender puts in a new file is not the game's: its camera looks from outside the corridor.
        startup = _startup_objects(scene)
        for o in startup:
            bpy.data.objects.remove(o)
        if startup:
            self.report({'INFO'}, "Blender's own cube, lamp and camera of a new file were removed")
        importer.prepare_scene(scene)
        c = bpy.data.collections.new(scene.prism.room + "/01")
        importer.root_collection(scene).children.link(c)
        c.prism.is_segment = True
        c.prism.length = 16
        # Blender's axes: the corridor along +Y, Z up. Scale is half the size.
        for name, surface, at, half in (("floor", "floor", (0, 8, -0.5), (3, 8, 0.5)), ("wall.left", "wall", (-3.5, 8, 2), (0.5, 8, 3)),
                                        ("wall.right", "wall", (3.5, 8, 2), (0.5, 8, 3)), ("step", "step", (0, 10, 0.5), (0.5, 0.5, 0.5))):
            o = bpy.data.objects.new(name, importer.unit_box_mesh())
            c.objects.link(o)
            o.location, o.scale = at, half
            o.prism.kind = 'BOX'
            importer._assign(o, importer.material(surface))
        if not any(o.type == 'LIGHT' and o.data.type == 'SUN' for o in scene.objects):
            sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", 'SUN'))
            scene.collection.objects.link(sun)
            sun.location = (0, 0, 20)
            sun.data.energy = 3
            sun.rotation_euler = (0.7, 0.2, 0.5)
        importer.sync_viewport_colors()
        _make_active(context, c)
        _refresh(scene)
        return {'FINISHED'}


class PRISM_OT_add_box(bpy.types.Operator):
    bl_idname = "prism.add_box"
    bl_label = "Box"
    bl_description = "A box at the 3D cursor, drawn and collided with: floors, walls, steps. Scale it; its material is its surface"
    bl_options = {'REGISTER', 'UNDO'}

    collider: bpy.props.BoolProperty(name="Collider only", default=False, description="Collides and is not drawn")

    def execute(self, context):
        c = _segment_for_new(context)
        if c is None:
            self.report({'ERROR'}, "No segment yet: 'Start a room' or 'New segment'")
            return {'CANCELLED'}
        o = bpy.data.objects.new("collider" if self.collider else "box", importer.unit_box_mesh())
        _place(context, o, c)
        o.scale = (0.5, 0.5, 0.5)
        o.prism.kind = 'COLLIDER' if self.collider else 'BOX'
        if self.collider:
            o.display_type = 'WIRE'
        else:
            importer._assign(o, importer.material("step"))
            importer.sync_viewport_colors()
        return {'FINISHED'}


def _fill_parameters(obj):
    """The parameters the obstacle's script reads, each with what it is without one, beside those already given."""
    given = {p.value.split("=", 1)[0] for p in obj.prism.params}
    added = 0
    for name, _, default in catalog.obstacle_parameters(obj.prism.type):
        if name not in given:
            obj.prism.params.add().value = f"{name}={default}"
            added += 1
    return added


class PRISM_OT_add_obstacle(bpy.types.Operator):
    bl_idname = "prism.add_obstacle"
    bl_label = "Obstacle"
    bl_description = "An obstacle of the game at the 3D cursor: an Empty that names its script, with the parameters the script reads"
    bl_options = {'REGISTER', 'UNDO'}

    type: bpy.props.StringProperty(name="Type", default="scoretop", description="obstacles/<type>.lua",
                                   search=lambda self, context, text: catalog.obstacles())

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        c = _segment_for_new(context)
        if c is None:
            self.report({'ERROR'}, "No segment yet: 'Start a room' or 'New segment'")
            return {'CANCELLED'}
        o = bpy.data.objects.new(f"obstacle.{self.type}", None)
        _place(context, o, c)
        o.empty_display_type, o.empty_display_size = 'ARROWS', 0.4
        o.rotation_mode = 'QUATERNION'
        o.prism.kind, o.prism.type = 'OBSTACLE', self.type
        _fill_parameters(o)
        return {'FINISHED'}


class PRISM_OT_add_powerup(bpy.types.Operator):
    bl_idname = "prism.add_powerup"
    bl_label = "Powerup"
    bl_description = "A powerup at the 3D cursor"
    bl_options = {'REGISTER', 'UNDO'}

    type: bpy.props.EnumProperty(name="Type", items=[(k, k, "") for k in sorted(validate.POWERUPS)], default="ballfrenzy")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        c = _segment_for_new(context)
        if c is None:
            self.report({'ERROR'}, "No segment yet: 'Start a room' or 'New segment'")
            return {'CANCELLED'}
        o = bpy.data.objects.new(f"powerup.{self.type}", None)
        _place(context, o, c)
        o.empty_display_type, o.empty_display_size = 'SPHERE', 0.4
        o.prism.kind, o.prism.type = 'POWERUP', self.type
        return {'FINISHED'}


class PRISM_OT_fill_params(bpy.types.Operator):
    bl_idname = "prism.fill_params"
    bl_label = "Parameters of the script"
    bl_description = "Add the parameters this obstacle's script reads, each with the value it has when not given"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.object is not None and context.object.prism.kind == 'OBSTACLE' and bool(context.object.prism.type)

    def execute(self, context):
        added = _fill_parameters(context.object)
        self.report({'INFO'}, f"{added} added" if added else "Nothing to add: the script reads no others, or is not known here yet")
        return {'FINISHED'}


class PRISM_OT_build_obstacle(bpy.types.Operator):
    bl_idname = "prism.build_obstacle"
    bl_label = "Obstacle from selection"
    bl_description = ("The selected meshes become the parts of an obstacle of their own: glass that breaks, things that hang, "
                      "turn, move by keyframes or are pushed. Each part's Motion and the obstacle's joints are in Object > Prism")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        meshes = [o for o in context.selected_objects if o.type == 'MESH' and built.owner(o) is None]
        if not meshes:
            self.report({'ERROR'}, "Select the meshes the obstacle is made of")
            return {'CANCELLED'}
        found = exporter.segments(context.scene)
        segment = next((c for o in meshes for c in o.users_collection if c in found), None) or _segment_for_new(context)
        if segment is None:
            self.report({'ERROR'}, "No segment yet: 'Start a room' or 'New segment'")
            return {'CANCELLED'}
        # Its origin on the floor under the middle of its parts: the game places and measures it from there.
        corners = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
        lo = Vector(min(c[i] for c in corners) for i in range(3))
        hi = Vector(max(c[i] for c in corners) for i in range(3))
        empty = bpy.data.objects.new("obstacle", None)
        empty.empty_display_type = 'PLAIN_AXES'
        empty.empty_display_size = 0.5
        empty.prism.kind = 'OBSTACLE'
        segment.objects.link(empty)
        empty.location = ((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, min(lo.z, 0))
        context.view_layer.update()
        for o in meshes:
            if o.parent in meshes:
                continue
            world = o.matrix_world.copy()
            o.parent = empty
            o.matrix_parent_inverse = empty.matrix_world.inverted()
            o.matrix_basis = world
            if segment not in o.users_collection:
                for c in list(o.users_collection):
                    c.objects.unlink(o)
                segment.objects.link(o)
        for o in context.selected_objects:
            o.select_set(False)
        empty.select_set(True)
        context.view_layer.objects.active = empty
        return {'FINISHED'}


class PRISM_OT_add_joint(bpy.types.Operator):
    bl_idname = "prism.add_joint"
    bl_label = "Joint"
    bl_description = ("At the 3D cursor, on the active part of a built obstacle: a pin, a hinge, a slider or a rope. It holds the part "
                      "to the room, or to the other selected part")
    bl_options = {'REGISTER', 'UNDO'}

    type: bpy.props.EnumProperty(name="Joint", default='PIN', items=[
        ('PIN', "Pin", "Holds a point of the part"), ('HINGE', "Hinge", "The part turns about the arrow"),
        ('SLIDER', "Slider", "The part slides along the arrow"), ('ROPE', "Rope", "Along the arrow to the room")])

    def execute(self, context):
        part = context.object
        if part is None or part.type != 'MESH' or built.owner(part) is None:
            self.report({'ERROR'}, "Make a part of a built obstacle active: the joint holds it ('Obstacle from selection' first)")
            return {'CANCELLED'}
        other = next((o for o in context.selected_objects if o is not part and o.type == 'MESH'
                      and built.owner(o) is built.owner(part) and built.root(o) is not built.root(part)), None)
        j = bpy.data.objects.new(self.type.lower(), None)
        j.empty_display_type = 'SPHERE' if self.type == 'PIN' else 'SINGLE_ARROW'
        j.empty_display_size = 0.08 if self.type == 'PIN' else 0.6
        j.prism.kind = 'JOINT'
        j.prism.joint_type = self.type
        j.prism.joint_to = other
        (part.users_collection[0] if part.users_collection else context.scene.collection).objects.link(j)
        j.parent = part
        j.matrix_parent_inverse = part.matrix_world.inverted()
        j.matrix_basis = Matrix.Translation(context.scene.cursor.location)
        for o in context.selected_objects:
            o.select_set(False)
        j.select_set(True)
        context.view_layer.objects.active = j
        return {'FINISHED'}


class PRISM_MT_main(bpy.types.Menu):
    bl_idname = "PRISM_MT_main"
    bl_label = "Prism"

    def draw(self, context):
        layout = self.layout
        layout.operator("prism.add_box", icon='MESH_CUBE')
        layout.operator("prism.add_box", text="Collider", icon='SHADING_BBOX').collider = True
        layout.operator("prism.add_obstacle", icon='EMPTY_ARROWS')
        layout.operator("prism.add_powerup", icon='SPHERE')
        layout.separator()
        layout.operator("prism.build_obstacle", icon='MOD_PHYSICS')
        for kind, text, icon in (('PIN', "Pin", 'PINNED'), ('HINGE', "Hinge", 'CON_ROTLIKE'), ('SLIDER', "Slider", 'CON_LOCLIKE'), ('ROPE', "Rope", 'CON_SPLINEIK')):
            layout.operator("prism.add_joint", text=text, icon=icon).type = kind
        layout.separator()
        layout.operator("prism.new_segment", icon='ADD')
        layout.operator("prism.start_room", icon='HOME')
        layout.separator()
        layout.operator("prism.browser", text="Close browser view" if live.mode() == 'BROWSER' else "Open in browser", icon='URL')
        layout.operator("prism.play", icon='PLAY')
        layout.operator("prism.edit", icon='VIEW3D')
        layout.separator()
        layout.operator("prism.validate", icon='CHECKMARK')
        layout.operator("prism.export", icon='EXPORT')


def _menu(self, context):
    self.layout.menu(PRISM_MT_main.bl_idname)


# As the tools modellers of this game know have them: Shift Alt and a letter.
SHORTCUTS = (("prism.add_box", 'D'), ("prism.add_obstacle", 'F'), ("prism.add_powerup", 'C'), ("prism.browser", 'E'), ("prism.export", 'R'))
_keys = []


class PRISM_OT_add_softbox(bpy.types.Operator):
    bl_idname = "prism.add_softbox"
    bl_label = "Add softbox"

    def execute(self, context):
        context.scene.prism.softboxes.add()
        return {'FINISHED'}


class PRISM_OT_remove_softbox(bpy.types.Operator):
    bl_idname = "prism.remove_softbox"
    bl_label = "Remove softbox"
    index: bpy.props.IntProperty()

    def execute(self, context):
        context.scene.prism.softboxes.remove(self.index)
        return {'FINISHED'}


class PRISM_OT_leave_out(bpy.types.Operator):
    bl_idname = "prism.leave_out"
    bl_label = "Leave out"
    bl_description = "What was imported and has no place in the scene is then not exported"
    bl_options = {'REGISTER', 'UNDO'}

    what: bpy.props.EnumProperty(items=[('LOOK', "Look", ""), ('SEGMENT', "Segment", "")])

    def execute(self, context):
        if self.what == 'LOOK':
            context.scene.prism.look_rest = ""
        else:
            context.collection.prism.segment_rest = ""
        return {'FINISHED'}


class PRISM_OT_add_camera_lamp(bpy.types.Operator):
    bl_idname = "prism.add_camera_lamp"
    bl_label = "Add lamp"

    def execute(self, context):
        context.scene.prism.camera_lamps.add()
        return {'FINISHED'}


class PRISM_OT_remove_camera_lamp(bpy.types.Operator):
    bl_idname = "prism.remove_camera_lamp"
    bl_label = "Remove lamp"
    index: bpy.props.IntProperty()

    def execute(self, context):
        context.scene.prism.camera_lamps.remove(self.index)
        return {'FINISHED'}


class PRISM_OT_add_param(bpy.types.Operator):
    bl_idname = "prism.add_param"
    bl_label = "Add parameter"

    def execute(self, context):
        context.object.prism.params.add().value = "key=value"
        return {'FINISHED'}


class PRISM_OT_remove_param(bpy.types.Operator):
    bl_idname = "prism.remove_param"
    bl_label = "Remove parameter"
    index: bpy.props.IntProperty()

    def execute(self, context):
        context.object.prism.params.remove(self.index)
        return {'FINISHED'}


class PrismPanel:
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Prism"


class PRISM_PT_level(PrismPanel, bpy.types.Panel):
    bl_label = "Level"

    def draw(self, context):
        layout = self.layout
        p = context.scene.prism
        layout.prop(p, "room")
        layout.prop(p, "generate_room")
        if p.generate_room:
            layout.prop(p, "level")
            layout.prop(p, "music")
            layout.prop(p, "showcase")
        row = layout.row(align=True)
        row.operator("prism.validate", icon='CHECKMARK')
        row.operator("prism.export", icon='EXPORT')
        row = layout.row(align=True)
        on = live.mode()
        if on != 'APP':
            row.operator("prism.browser", text="Close browser view" if on else "Browser", icon='URL', depress=bool(on))
        # The Mac app's own window, where the repository has it built.
        r = project.root()
        if on != 'BROWSER' and r and os.path.exists(project.app(r)):
            row.operator("prism.live", text="Close live window" if on else "Live window", icon='WINDOW', depress=bool(on))
        said = live.problem()
        if said:
            layout.label(text=said, icon='ERROR')
        # What the scene's scripts print in the page, their errors too.
        said = [line for line in live.script_lines() if not line.startswith(("\t", "stack traceback"))]
        for line in said[-3:]:
            layout.label(text=line[:120], icon='SCRIPT')
        row = layout.row(align=True)
        if live.is_playing():
            row.operator("prism.edit", icon='VIEW3D')
        else:
            row.operator("prism.play", icon='PLAY')
        if not exporter.segments(context.scene):
            layout.operator("prism.start_room", icon='HOME')
        row = layout.row(align=True)
        row.operator("prism.add_box", icon='MESH_CUBE')
        row.operator("prism.add_obstacle", icon='EMPTY_ARROWS')
        row.operator("prism.add_powerup", icon='SPHERE')
        col = layout.column(align=True)
        col.operator("prism.new_segment", icon='ADD')
        col.operator("prism.layout", icon='ALIGN_JUSTIFY')
        row = col.row(align=True)
        row.operator("prism.import_segment", text="Import segment", icon='IMPORT')
        row.operator("prism.import_look", text="Import look", icon='IMPORT')


class PRISM_PT_rules(PrismPanel, bpy.types.Panel):
    bl_label = "Rules"
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return context.scene.prism.generate_room

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        p = context.scene.prism
        for prop, _ in exporter.RULES:
            layout.prop(p, prop)
        layout.label(text="Only what differs from the game's goes into the level", icon='INFO')


class PRISM_PT_problems(PrismPanel, bpy.types.Panel):
    bl_label = "Problems"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        if not _problems:
            self.layout.label(text="None found (press Check)", icon='CHECKMARK')
        for level, where, what in _problems:
            self.layout.label(text=f"{where}: {what}", icon='ERROR' if level == 'ERROR' else 'INFO')


class PRISM_PT_scene(bpy.types.Panel):
    bl_label = "Prism"
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = "scene"

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        p = context.scene.prism
        layout.label(text="The sun is the Sun lamp of the scene: its direction, colour and strength", icon='LIGHT_SUN')
        for title, names in (("Fog", ("fog_start", "fog_distance", "fog_lower", "fog_upper", "fog_glow", "fog_glow_tightness", "height_density", "height_falloff", "height_color")),
                             ("Shadow", ("shadow_radius", "shadow_softness")),
                             ("Ambient", ("ambient_sky", "ambient_ground", "ground_shade", "ao_strength", "ao_radius")),
                             ("Image", ("exposure", "grade", "vignette", "specular_filter", "bloom_intensity", "bloom_threshold", "near_blur_on")),
                             ("Air", ("shafts", "shaft_density", "shaft_falloff", "shaft_noise", "shaft_local", "shaft_center", "shaft_radii", "shaft_outside", "lamp_halo")),
                             ("Sun", ("tinted_sun", "tint_in", "gobo", "gobo_strength", "gobo_scale", "gobo_drift", "gobo_layer")),
                             ("Matte light", ("matte_reflection", "colour_bounce")),
                             ("View", ("far", "draw_distance", "glow")),
                             ("Reflections", ("trace_scale", "rough_steps", "max_distance")),
                             ("Glass", ("glass_dispersion", "glass_noise")),
                             ("Tools", ("live_port", "live_settle"))):
            box = layout.box()
            box.label(text=title)
            for n in names:
                # A switch hides what it switches off.
                if (n.startswith("shaft_") and not p.shafts) or (n == "tint_in" and not p.tinted_sun):
                    continue
                if n in ("shaft_center", "shaft_radii", "shaft_outside") and not p.shaft_local:
                    continue
                box.prop(p, n)
        more = exporter.look_rest_names(context.scene)
        if more:
            box = layout.box()
            box.label(text="Also from the imported look: " + ", ".join(more))
            box.operator("prism.leave_out", icon='X').what = 'LOOK'
        box = layout.box()
        box.label(text="Lamps that keep their distance from the camera: light fading towards it")
        for i, l in enumerate(p.camera_lamps):
            sub = box.box()
            for n in ("offset", "color", "intensity", "radius", "source"):
                sub.prop(l, n)
            sub.operator("prism.remove_camera_lamp", text="Remove", icon='X').index = i
        box.operator("prism.add_camera_lamp", icon='ADD')
        box = layout.box()
        box.label(text="Softboxes (what glossy surfaces reflect, at most 4)")
        for i, s in enumerate(p.softboxes):
            sub = box.box()
            for n in ("direction", "up", "size", "color", "softness"):
                sub.prop(s, n)
            sub.operator("prism.remove_softbox", text="Remove", icon='X').index = i
        box.operator("prism.add_softbox", icon='ADD')


class PRISM_PT_material(bpy.types.Panel):
    bl_label = "Prism"
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = "material"

    @classmethod
    def poll(cls, context):
        return context.material is not None

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        m = context.material
        bsdf = exporter._principled(m)
        if bsdf:
            for name in ("Base Color", "Roughness", "Metallic", "Emission Strength"):
                layout.prop(bsdf.inputs[name], "default_value", text=name)
        else:
            layout.label(text="No Principled BSDF: viewport colour is used", icon='INFO')
        layout.separator()
        for n in ("casts", "detail", "large_receiver", "friction", "restitution", "map", "data_map", "shading", "shading_params", "is_glass", "frost", "relief", "relief_strength", "relief_density", "frost_pattern", "scatter", "absorption", "opal", "film"):
            layout.prop(m.prism, n)


class PRISM_PT_object(bpy.types.Panel):
    bl_label = "Prism"
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = "object"

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        p = context.object.prism
        if context.object.type == 'LIGHT':
            layout.prop(p, "light_radius")
            if context.object.data.type == 'POINT':
                layout.prop(p, "light_tube")
            return
        o = context.object
        obstacle = built.owner(o)
        if obstacle is not None and o.type == 'MESH':
            # A part of an obstacle built here.
            body = built.root(o)
            layout.label(text=f"Part of the obstacle '{obstacle.name}'", icon='MOD_PHYSICS')
            if body is not o:
                layout.label(text=f"One body with '{body.name}': it moves as that does", icon='LINKED')
            else:
                layout.prop(p, "part_motion")
                if p.part_motion == 'ANIMATED':
                    layout.prop(p, "anim_loop")
                    layout.prop(p, "trigger")
                    if not built.is_animated(o):
                        layout.label(text="No keyframes of location or rotation yet", icon='ERROR')
                elif p.part_motion == 'SPIN':
                    layout.prop(p, "spin_axis")
                    layout.prop(p, "spin_speed")
                elif p.part_motion == 'LAUNCH':
                    layout.prop(p, "trigger")
                    layout.prop(p, "push")
                    layout.prop(p, "push_spin")
            layout.prop(body.prism, "part_strength")
            layout.prop(p, "part_shape")
            layout.prop(body.prism, "part_bevel")
            row = layout.row(align=True)
            for kind, text in (('PIN', "Pin"), ('HINGE', "Hinge"), ('SLIDER', "Slider"), ('ROPE', "Rope")):
                row.operator("prism.add_joint", text=text).type = kind
            return
        if obstacle is not None and o.type == 'EMPTY':
            layout.label(text=f"In the obstacle '{obstacle.name}'", icon='MOD_PHYSICS')
            if p.kind != 'JOINT':
                layout.label(text="Kind: Joint makes it a pin, a hinge, a slider or a rope", icon='INFO')
                layout.prop(p, "kind")
            if p.kind == 'JOINT':
                layout.prop(p, "joint_type")
                layout.prop(p, "joint_to")
                if p.joint_type == 'ROPE':
                    layout.prop(p, "joint_length")
                    layout.prop(p, "joint_slack")
                if p.joint_type != 'PIN':
                    layout.label(text="Along the Empty's arrow (its Z axis)", icon='EMPTY_SINGLE_ARROW')
            return
        layout.prop(p, "kind")
        if built.is_built(o):
            layout.label(text=f"Built of its {len(built.parts(o))} parts: select one for its motion", icon='MOD_PHYSICS')
            layout.prop(p, "balls")
            layout.prop(p, "difficulty")
            layout.prop(p, "mode")
            return
        if p.kind == 'VISUAL':
            layout.prop(p, "two_sided")
            layout.prop(p, "physics")
            if p.physics in ('BODY', 'HELD'):
                layout.prop(p, "body_group")
        if p.kind in ('OBSTACLE', 'POWERUP'):
            layout.prop(p, "type")
            layout.prop(p, "difficulty")
        if p.kind == 'OBSTACLE':
            layout.prop(p, "mode")
            for i, param in enumerate(p.params):
                row = layout.row(align=True)
                row.prop(param, "value", text=f"Parameter {i}")
                row.operator("prism.remove_param", text="", icon='X').index = i
            row = layout.row(align=True)
            row.operator("prism.add_param", icon='ADD')
            row.operator("prism.fill_params", icon='PRESET')


class PRISM_PT_object_side(PrismPanel, bpy.types.Panel):
    """The same in the viewport's sidebar: an obstacle is built there, part by part."""
    bl_label = "Object"
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return context.object is not None

    def draw(self, context):
        row = self.layout.row(align=True)
        row.operator("prism.build_obstacle", icon='MOD_PHYSICS')
        self.layout.label(text=context.object.name, icon='OBJECT_DATA')
        PRISM_PT_object.draw(self, context)


class PRISM_PT_collection(bpy.types.Panel):
    bl_label = "Prism"
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = "collection"

    @classmethod
    def poll(cls, context):
        return context.collection is not None and context.collection != context.scene.collection

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        p = context.collection.prism
        layout.prop(p, "is_segment")
        if p.is_segment:
            layout.prop(p, "length")
            layout.prop(p, "origin_y")
            layout.prop(p, "in_room")
            layout.prop(p, "repeat")
            layout.prop(p, "warn_beyond")
            if p.segment_rest:
                box = layout.box()
                box.label(text=f"Also from the imported file: {len(p.segment_rest.splitlines())} decals and the like")
                box.operator("prism.leave_out", icon='X').what = 'SEGMENT'


CLASSES = (PRISM_OT_validate, PRISM_OT_export, PRISM_OT_live, PRISM_OT_browser, PRISM_OT_play, PRISM_OT_back_to_edit, PRISM_OT_layout,
           PRISM_OT_new_segment, PRISM_OT_import_segment, PRISM_OT_import_look, PRISM_OT_add_softbox, PRISM_OT_remove_softbox, PRISM_OT_leave_out, PRISM_OT_add_camera_lamp, PRISM_OT_remove_camera_lamp,
           PRISM_OT_add_param, PRISM_OT_remove_param, PRISM_OT_build_obstacle, PRISM_OT_add_joint, PRISM_OT_start_room, PRISM_OT_add_box, PRISM_OT_add_obstacle, PRISM_OT_add_powerup,
           PRISM_OT_fill_params, PRISM_MT_main, PRISM_PT_level, PRISM_PT_rules, PRISM_PT_problems, PRISM_PT_object_side, PRISM_PT_scene, PRISM_PT_material,
           PRISM_PT_object, PRISM_PT_collection)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.VIEW3D_MT_editor_menus.append(_menu)
    # No key configuration without a window (tests, renders).
    config = bpy.context.window_manager.keyconfigs.addon
    if config:
        keymap = config.keymaps.new(name="3D View", space_type='VIEW_3D')
        for operator, key in SHORTCUTS:
            _keys.append((keymap, keymap.keymap_items.new(operator, key, 'PRESS', shift=True, alt=True)))


def unregister():
    live.stop()
    for keymap, item in _keys:
        keymap.keymap_items.remove(item)
    _keys.clear()
    bpy.types.VIEW3D_MT_editor_menus.remove(_menu)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
