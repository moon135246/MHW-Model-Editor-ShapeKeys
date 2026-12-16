# MHW Model Editor - ShapeKeys

[中文说明](#中文说明) · [English](#english) · [Download / 下载](https://github.com/moon135246/MHW-Model-Editor-ShapeKeys/releases/latest) · [Game plugin / 游戏插件](https://github.com/moon135246/ShapeKeySystem-World)

## 中文说明

在 Blender 里编辑《怪物猎人：世界 / 冰原》的表情和体型，把形态键直接存入一个 MOD3 文件。重新导入后仍可编辑相对键、绝对帧、顶点组遮罩和滑块范围。

**配合游戏插件正式版 1.0.3 时，请选「全部静态（v1）」。** 新建网格默认使用 v1。导入的 v2 模型会保留原模式，动态法线需要明确支持 MHWKEYS v2 的游戏插件。Blender 插件和游戏插件单独安装、分别编号。

### 安装或更新

1. 备份现有 MHW Model Editor 插件目录、自定义预设和工程。在 [Releases](https://github.com/moon135246/MHW-Model-Editor-ShapeKeys/releases/latest) 下载附件 `MHW-Model-Editor-ShapeKeys-v1.0.0.zip`。使用附件安装，保留压缩状态。GitHub 的 Source code 下载项使用不同的目录名。
2. Blender 3.0–4.1 进入「编辑 → 偏好设置 → 插件 → 安装」。4.2 及以上在插件页右上角菜单选择「从磁盘安装」。选择 ZIP，允许覆盖旧版，重启并启用 **MHW Model Editor - ShapeKeys**。
3. 安装包沿用 `MHW_Model_Editor-main` 目录以兼容原偏好设置。原版及其他同类分支会注册相同操作器，请只启用一套。不同 Blender 版本需要分别安装。

### 制作和验证

1. 用原有 Mod3 导入入口打开模型，保持「导入形态键」开启。选中网格，进入「对象数据属性 → 形态键」，在基础形态上添加目标键。
2. 在原有导出窗口选择集合并开启「导出形态键」。建议保留重复 UV 处理和锐边分离。带修改器的网格需要各键求值后的顶点对应关系和拓扑保持一致。
3. 先导出副本，重新导入，拖动滑块或更改绝对键的求值时间检查结果。跨版本传递请用 MOD3，并保留原始 .blend。详见[中文制作说明](WorldShapeKeys.md)。

## English

Edit facial expressions and body shapes for Monster Hunter World: Iceborne in Blender. Morph targets live inside the MOD3 file. Relative parents, absolute frames, vertex group masks, mute states and slider ranges survive a round trip.

**Use Static (v1) for the public WorldShapeKeys game plugin v1.0.3.** The Blender add-on and the game runtime have separate downloads and version numbers. Dynamic normals need a runtime that explicitly supports MHWKEYS v2.

### Install or update

1. Back up your add-on folder, custom presets and projects. Download the attached `MHW-Model-Editor-ShapeKeys-v1.0.0.zip` from [Releases](https://github.com/moon135246/MHW-Model-Editor-ShapeKeys/releases/latest). Keep it zipped. GitHub's automatic source archives have different folder names.
2. In Blender 3.0–4.1 choose **Edit → Preferences → Add-ons → Install**. From 4.2 use **Install from Disk** in the Add-ons menu. Select the ZIP, allow replacement, restart Blender and enable **MHW Model Editor - ShapeKeys**.
3. The package keeps the original `MHW_Model_Editor-main` module name for upgrades. Enable only one version of MHW Model Editor at a time. Install separately in each Blender version.

### Workflow

Import a MOD3 with **Import Shape Keys** enabled. Select a mesh and add keys in **Object Data Properties → Shape Keys**. Choose the collection in the MOD3 export dialog and enable **Export Shape Keys**. Keep **Auto Solve Repeated UVs** and **Split Sharp Edges** enabled. Modifiers must preserve vertex correspondence and topology between evaluated keys. Reimport a copy to check the sliders or evaluation time.

| Morph Normals | Output |
| --- | --- |
| As Imported / Static | Preserve the imported mode. New meshes use v1. |
| Static (v1) | Keep the base normals for every shape. |
| Surface Turn (v2) | Rotate authored normals with the surface. |
| Blender Normals (v2) | Sample evaluated corner normals for each target. |

For v2, select a non-basis key and use **MOD3 v2 Static Normals** to keep its base shading. Check the flag after renaming a key. Exporting with shape keys disabled bakes the current evaluated mesh. Keep a source .blend for animation, drivers and further editing.

## Compatibility / 兼容性

Windows x64 · Blender 3.0–5.3 · MOD3 shape key I/O. Testing focuses on the mesh and morph workflow. Other platforms and all material, texture and physics workflows have not been verified to the same extent.

Independently recalculated normals can differ across Blender versions, particularly on nearly collapsed faces. To preserve existing v2 data, keep the imported mode and leave the basis, topology, transform and keys unchanged.

## Credits and license / 来源与许可

- [MHW Model Editor](https://github.com/chikichikibangbang/MHW_Model_Editor/tree/b0c45ac7ebe6a51f4db4c95c7aa2926381e77740) by 诸葛不太亮 (chikichikibangbang), direct upstream v0.12. [Original guide, history and credits](https://github.com/chikichikibangbang/MHW_Model_Editor/blob/b0c45ac7ebe6a51f4db4c95c7aa2926381e77740/README.md).
- [RE Mesh Editor](https://github.com/NSACloud/RE-Mesh-Editor) by NSA Cloud, the original upstream. [Ridog8](https://github.com/Ridog8/RE-Mesh-Editor-MeshFixes) and [Dimcirui](https://github.com/Dimcirui/RE-Mesh-Editor-BlendShape) provided references for mesh splitting and morph normals.
- 明月别枝(moon) / [moon135246](https://github.com/moon135246) maintains this fork. Changes dated 2026-12-16 include MOD3 shape key I/O, sparse targets, corner splitting, morph normals, Blender compatibility and a separate release channel. Development and regression testing were assisted by Codex.
- [GPL v3](LICENSE.GPL) · [Third-party notices](THIRD_PARTY_NOTICES.md) · [Issues / 反馈](https://github.com/moon135246/MHW-Model-Editor-ShapeKeys/issues)
