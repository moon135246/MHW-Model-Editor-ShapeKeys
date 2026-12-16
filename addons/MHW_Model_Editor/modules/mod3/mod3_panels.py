import bpy
from .....common.types.framework import reg_order
from bpy.types import (Panel,
                       Menu,
                       Operator,
                       PropertyGroup,
                       )

@reg_order(18)
class OBJECT_PT_Mod3_MeshToolsPanel(Panel):
    bl_label = "MHW Mesh Tools"
    bl_idname = "OBJECT_PT_mod3_mesh_tools_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MHW Mesh"
    # bl_context = "objectmode"

    @classmethod
    def poll(self, context):
        return context is not None and "HIDE_MHW_MRL3_EDITOR_TAB" not in context.scene

    def draw(self, context):
        layout = self.layout
        box1 = layout.box()
        box2 = layout.box()
        col1 = box1.column(align=True)
        col2 = box2.column(align=True)

        row = col1.row(align=True)
        row.scale_y = 1.1
        row.operator("mhw_mod3.create_mod3_collection")

        col1.separator()
        row = col1.row(align=True)
        row.scale_y = 1.1
        row.operator("mhw_mod3.create_nested_collections")

        col1.separator()
        row = col1.row(align=True)
        row.scale_y = 1.1
        row.operator("mhw_mod3.rename_meshes")

        # col1.separator()
        # row = col1.row(align=True)
        # row.scale_y = 1.1
        # row.operator("mhw_mod3.set_mesh_properties")

        col1.separator()
        row = col1.row(align=True)
        row.scale_y = 1.1
        row.operator("mhw_mod3.set_mesh_group_id")



        row = col2.row(align=True)
        row.scale_y = 1.1
        row.operator("mhw_mod3.bake_normal_to_vertex_color")

        col2.separator()
        row = col2.row(align=True)
        row.scale_y = 1.1
        row.operator("mhw_mod3.delete_loose_geometry")

        col2.separator()
        row = col2.row(align=True)
        row.scale_y = 1.1
        row.operator("mhw_mod3.remove_empty_vertex_groups")

        col2.separator()
        row = col2.row(align=True)
        row.scale_y = 1.1
        row.operator("mhw_mod3.limit_total_normalize")

        # col2.separator()
        # row = col2.row(align=True)
        # row.scale_y = 1.1
        # row.operator("mhw_model.batch_exporter")

class MHW_OT_StaticShapeNormals(Operator):
    bl_idname = "mhw_mod3.static_shape_normals"
    bl_label = "Static Morph Normals"
    bl_description = "Hold base shading on the active shape key during dynamic MOD3 export"
    bl_options = {"REGISTER", "UNDO"}

    action: bpy.props.EnumProperty(items=[("TOGGLE", "Toggle", ""), ("ALL", "All", ""), ("NONE", "None", "")])

    @classmethod
    def poll(cls, context):
        ob = context.object
        return ob and ob.type == "MESH" and ob.active_shape_key is not None

    def execute(self, context):
        import json
        from .shape_normals import FLAGS, static_names
        ob = context.object
        data = ob.data.shape_keys
        names = {k.name for k in list(data.key_blocks)[1:]}
        if self.action == "TOGGLE":
            flags = static_names(data) ^ {ob.active_shape_key.name}
        else:
            flags = names if self.action == "ALL" else set()
        data[FLAGS] = json.dumps(sorted(flags & names))
        return {"FINISHED"}


def draw_shape_normals(self, context):
    from .shape_normals import static_names
    ob = context.object
    if not ob or ob.type != "MESH" or not ob.active_shape_key or len(ob.data.shape_keys.key_blocks) < 2:
        return
    active = ob.active_shape_key.name in static_names(ob.data.shape_keys)
    row = self.layout.row(align=True)
    sub = row.row(align=True)
    sub.enabled = ob.active_shape_key_index != 0
    sub.operator("mhw_mod3.static_shape_normals", text="MOD3 v2 Static Normals", depress=active).action = "TOGGLE"
    row.operator("mhw_mod3.static_shape_normals", text="All Static").action = "ALL"
    row.operator("mhw_mod3.static_shape_normals", text="Clear Static").action = "NONE"
