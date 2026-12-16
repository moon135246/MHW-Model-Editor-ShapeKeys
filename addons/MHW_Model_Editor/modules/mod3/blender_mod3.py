import zlib

import bpy
import os
import glob
import time
import datetime
import numpy as np
from .....common.i18n.i18n import i18n
from ..common.general_function import splitNativesPath
from ..common.message_functions import raiseWarning, addErrorToDict
from ..common.blender_functions import clearScene, createCollection, getCollection
from .file_mod3 import Mod3File, readMod3File, writeMod3File, Skeleton, Mesh, BoneBoundingBox, Sphere
from .mod3_parser import ParsedMod3File, buildMod3File
from .blender_shape_keys import sample_shapes, bind_export_vertices
from .export_corners import layout, checkObjForUVDoubling
from .mod3_functions import importSkeleton, createMaterialDict, importLODGroup, importOrientedBoundingBox, \
    importBoundingSphere, importAxisAlignedBoundingBox, importBoundingBoxes, exportMatrix, pad, sortLODCollections, \
    parseArmatureData, parseMeshGroupID, getUsedVertexGroup, parseMaterialName, initUVColorDict, \
    parseVertexDict, calulateBoundingBoxes, transVertexToBoneLocal, hideLODCollections
from .mod3_export_errors import printMod3ErrorDict, showMHWMod3ErrorWindow
from ..ctc.blender_ctc import importMHWCTCFile

from ..mrl3.file_mrl3 import readMrl3File
from ..mrl3.blender_mrl3 import importMHWMrl3File
from ..mrl3.blender_mod3_mrl3 import importMHWMrl3

timeFormat = "%d"

def loadMrl3(filePath, materialDict, parentCollection, options, warningList):
    lang = bpy.context.preferences.view.language

    # 确定mrl3文件路径
    mrl3Path = options["mrl3Path"] if options["mrl3Path"] else f"{glob.escape(filePath.split('.mod3')[0])}.mrl3"
    print("")

    if not os.path.isfile(mrl3Path):
        if lang in {"zh_CN", "zh_HANS", "zh_TW", "zh_HANT"}:
            warning = f"读取 {mrl3Path} 时发生错误 - 找不到文件."
        else:
            warning = f"An error occurred while reading {mrl3Path} - File is not found."
        raiseWarning(warning)
        warningList.append(warning)
        return

    try:
        # 提取根路径
        split = splitNativesPath(mrl3Path)
        chunkPath = split[0] if split else None

        # 读取mrl3文件
        try:
            # mrl3ReadStartTime = time.time()
            mrl3File = readMrl3File(mrl3Path)
            # mrl3ReadEndTime = time.time()
            # mrl3ReadTime = mrl3ReadEndTime - mrl3ReadStartTime
            # print(f"Mrl3 reading took {timeFormat % (mrl3ReadTime * 1000)} ms.")
        except Exception as err:
            if lang in {"zh_CN", "zh_HANS", "zh_TW", "zh_HANT"}:
                warning = f"读取 {mrl3Path} 时发生错误 - {i18n(str(err))}"
            else:
                warning = f"An error occurred while reading {mrl3Path} - {str(err)}"
            raiseWarning(warning)
            warningList.append(warning)
            return

        mod3MatHashDict = {zlib.crc32(key.encode()) ^ 0xffffffff: key for key in materialDict}
        print(i18n("Parsed mrl3."))

        # 导入mrl3数据
        if options["loadMrl3Data"]:
            print(i18n("Loading mrl3 data..."))
            # importMHWMrl3File(mrl3File, mrl3Path, materialDict, parentCollection=parentCollection)
            dataOptions = {"mrl3File": mrl3File, "mod3MatHashDict": mod3MatHashDict, "parentCollection": parentCollection}
            importMHWMrl3File(mrl3Path, dataOptions, warningList, isNested=True)

        # 导入材质
        if options["loadMaterials"]:
            print(i18n("Loading mod3 materials from mrl3..."))
            mrl3ImportStartTime = time.time()
            if chunkPath:
                importMHWMrl3(mrl3File, materialDict, options["loadUnusedTextures"], options["loadUnusedProps"],
                              options["useBackfaceCulling"], options["reloadCachedTextures"],
                              chunkPath, mrl3Path=mrl3Path, arrangeNodes=True)
                mrl3ImportEndTime = time.time()
                mrl3ImportTime = mrl3ImportEndTime - mrl3ImportStartTime
                print(f"{i18n('Materials loading took')} {timeFormat % (mrl3ImportTime * 1000)} ms.")
            else:
                if lang in {"zh_CN", "zh_HANS", "zh_TW", "zh_HANT"}:
                    warning = f"从 {mrl3Path} 中加载材质时发生错误 - 文件不在chunk或nativePC路径下."
                else:
                    warning = f"An error occurred while loading materials from {mrl3Path} - File is not under the chunk or nativePC path."
                raiseWarning(warning)
                warningList.append(warning)

    except Exception as err:
        if lang in {"zh_CN", "zh_HANS", "zh_TW", "zh_HANT"}:
            warning = f"导入 {mrl3Path} 时发生错误 - {i18n(str(err))}"
        else:
            warning = f"An error occurred while importing {mrl3Path} - {str(err)}"
        raiseWarning(warning)
        warningList.append(warning)


def loadPhysics(filePath, armatureObj, warningList):
    lang = bpy.context.preferences.view.language

    # 确定ctc文件路径
    ctcPath = f"{glob.escape(filePath.split('.mod3')[0])}.ctc"
    print("")

    if not os.path.isfile(ctcPath):
        if lang in {"zh_CN", "zh_HANS", "zh_TW", "zh_HANT"}:
            warning = f"读取 {ctcPath} 时发生错误 - 找不到文件."
        else:
            warning = f"An error occurred while reading {ctcPath} - File is not found."
        raiseWarning(warning)
        warningList.append(warning)
        return

    options = {"targetArmature": armatureObj, "mergeCollection": None, "loadCCL": True}
    importMHWCTCFile(ctcPath, options, warningList=warningList, isNested=True)


def importMHWMod3File(filePath, options):
    lang = bpy.context.preferences.view.language

    warningList = []
    errorList = []

    print(f"\033[96m__________________________________\n{i18n('MHW Mod3 import started.')}\033[0m")
    mod3ImportStartTime = time.time()
    mod3FileName = os.path.split(filePath)[1]

    # 读取mod3文件
    try:
        mod3File = readMod3File(filePath, options)
    except Exception as err:
        if lang in {"zh_CN", "zh_HANS", "zh_TW", "zh_HANT"}:
            warning = f"读取 {filePath} 时发生错误 - {i18n(str(err))}"
        else:
            warning = f"An error occurred while reading {filePath} - {str(err)}"
        raiseWarning(warning)
        warningList.append(warning)
        return False

    # 解析mod3文件
    mod3ParseStartTime = time.time()
    parsedMod3 = ParsedMod3File()
    parsedMod3.parse(mod3File, options)
    print(i18n("Parsed mod3."))
    if options["clearScene"]:
        clearScene()
    mod3ParseEndTime = time.time()
    mod3ParseTime = mod3ParseEndTime - mod3ParseStartTime
    print(f"{i18n('Mod3 parsing took')} {timeFormat % (mod3ParseTime * 1000)} ms.")

    armatureObj = None
    parentCollection = None
    countInfo = None

    # 创建集合
    if options["createCollections"]:
        # if options["loadMrl3Data"]:
        if options["addNestedCollections"]:
            parentCollection = getCollection(mod3FileName.split(".mod3")[0], makeNew=True)
        mod3Collection = createCollection(mod3FileName, "COLOR_01", "MHW_MOD3_COLLECTION", parentCollection)
        bpy.context.scene.mhw_mrl3_toolpanel.mod3Collection = mod3Collection
        bpy.context.scene.mhw_mod3_toolpanel.lastImportCollection = mod3Collection.name

        # 赋予自定义属性
        # Blender 4.3 integer ID properties are signed; preserve all 32 file bits.
        unkn1 = parsedMod3.header.unkn1
        mod3Collection["Mod3_Header_Unkn1"] = unkn1 if unkn1 < 0x80000000 else unkn1 - 0x100000000
        mod3Collection["Mod3_Header_Unkn2"] = parsedMod3.header.unkn2
        mod3Collection["Mod3_Header_Unkn3"] = parsedMod3.header.unkn3
        mod3Collection["Mod3_Header_Unkn4"] = parsedMod3.header.unkn4
        mod3Collection["Mod3_Header_Unkn5"] = parsedMod3.header.unkn5

        # 将meshGroup导入为自定义属性
        if parsedMod3.meshGroupList != []:
            for group in parsedMod3.meshGroupList:
                mod3Collection["Mod3_Group_" + str(group.groupID).zfill(3)] = group.sphere

                # # 用于测试meshGroup的包围球
                # groupSphere = Sphere()
                # groupSphere.x = group.sphere[0]
                # groupSphere.y = group.sphere[1]
                # groupSphere.z = group.sphere[2]
                # groupSphere.r = group.sphere[3]
                # importBoundingSphere(groupSphere, "Mod3_Group_" + str(group.groupID).zfill(3), mod3Collection)

    else:
        mod3Collection = bpy.context.scene.collection

    # 导入mod3骨架
    boneNameIndexDict = {}
    if parsedMod3.skeleton != None:
        armatureObj, boneNameIndexDict = importSkeleton(parsedMod3.skeleton.boneInfoList,
                                                        mod3FileName.split(".mod3")[0] + " Armature", mod3Collection,
                                                        options["ArmatureDisplayType"], options["BonesDisplaySize"])

    # 创建材质名映射材质的字典，防止在材质名重复时分配错误的材质
    materialDict = createMaterialDict(parsedMod3.materialNameList)

    # 导入mod3网格
    hiddenColSet = set()
    if not options["importArmatureOnly"]:
        countInfo = importLODGroup(parsedMod3, mod3Collection, materialDict, armatureObj,
                                   hiddenColSet, options["importAllLODs"])

        # 隐藏非lod all和lod 0层级的其他lod集合的可见性
        hideLODCollections(parentCollection, mod3Collection, hiddenColSet)

    '''因为旧mod3插件将boneBoundingBox作为自定义属性导入导出，所以其数量与序号不一定匹配，最终决定关闭导入导出原始boneBoundingBox的选项，仅作为debug用'''
    # options["importBoundingBoxes"] = True
    if options["importBoundingBoxes"]:
        if options["createCollections"]:
            bboxCollection = createCollection(f"{mod3FileName} Bounding Boxes", "NONE",
                                              "MHW_MOD3_BBOX_COLLECTION", mod3Collection)
        else:
            bboxCollection = mod3Collection

        # 导入总的BoundingBox
        importBoundingBoxes(parsedMod3.header.sphere, parsedMod3.header.aabb, bboxCollection)

        # 导入每个网格单独的BoneBoundingBox
        for index, bboxEntry in enumerate(parsedMod3.BoneBoundingBoxList):
            if armatureObj != None:
                # boneName = "MhBone_" + str(parsedMod3.skeleton.boneRemapDict[bboxEntry.boneIndex]).zfill(3)
                boneName = boneNameIndexDict[bboxEntry.boneIndex]
                sphereObj = importBoundingSphere(bboxEntry.sphere,
                                                 str(index) + "_Sphere" + "_" + boneName,
                                                 bboxCollection, armatureObj, boneName)
                aabbObj = importAxisAlignedBoundingBox(bboxEntry.aabb,
                                                       str(index) + "_AABB" + "_" + boneName,
                                                       bboxCollection, armatureObj, boneName)
                obbObj = importOrientedBoundingBox(bboxEntry.obb_matrix, bboxEntry.obb_halfsize,
                                                   str(index) + "_OBB" + "_" + boneName,
                                                   bboxCollection, armatureObj, boneName)
            else:
                sphereObj = importBoundingSphere(bboxEntry.sphere, str(index) + "_Sphere", bboxCollection)
                aabbObj = importAxisAlignedBoundingBox(bboxEntry.aabb, str(index) + "_AABB", bboxCollection)
                obbObj = importOrientedBoundingBox(bboxEntry.obb_matrix, bboxEntry.obb_halfsize,
                                                   str(index) + "_OBB", bboxCollection)

    mod3ImportEndTime = time.time()
    mod3ImportTime = mod3ImportEndTime - mod3ImportStartTime
    print(f"{i18n('Mod3 imported in')} {timeFormat % (mod3ImportTime * 1000)} ms.")

    # 格式化时间戳
    dt_object = datetime.datetime.fromtimestamp(parsedMod3.header.timestamp)
    formatted_date_time = dt_object.strftime('%Y-%m-%d %H:%M:%S')

    print(f"\n{i18n('Mod3 Info:')}")
    print(f"{i18n('Mod3 TimeStamp:')} {formatted_date_time}")
    print(f"{i18n('Mesh Count:')} {parsedMod3.header.meshCount}")
    print(f"{i18n('Valid Mesh Count:')} {parsedMod3.validMeshCount} / {parsedMod3.header.meshCount}")
    print(f"{i18n('Imported Mesh Count:')} {countInfo}")

    # 导入材质
    if options["loadMaterials"] or options["loadMrl3Data"]:
        loadMrl3(filePath, materialDict, parentCollection, options, warningList)

    # 导入物理链和碰撞
    if options["loadPhysics"] and armatureObj != None:
        loadPhysics(filePath, armatureObj, warningList)

    print(f"\033[92m__________________________________\n{i18n('MHW Mod3 import finished.')}\033[0m")
    # return warningList, errorList
    return True



def exportMHWMod3File(filePath, options):
    temporary_meshes = []
    armatures = []
    selection = list(bpy.context.selected_objects)
    active = bpy.context.view_layer.objects.active
    try:
        return _exportMHWMod3File(filePath, options, temporary_meshes, armatures)
    finally:
        for data in temporary_meshes:
            if data.users == 0:
                bpy.data.meshes.remove(data)
        for data in armatures:
            bpy.data.armatures.remove(data)
        for obj in selection:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = active


def _exportMHWMod3File(filePath, options, temporary_meshes, armatures):
    # 可能需要警告的情况
    # 某个网格对象不符合网格命名格式 #TODO
    # 某个顶点组有权重但没有对应的绑定骨骼 #TODO
    # 如果同时存在对应的mrl3空物体对象，检查网格对象的材质名是否和mrl3材质名匹配 #TODO

    # 需要报错的情况
    # 导出时未选择目标集合
    # 目标集合内没有网格对象，或没有选中的网格对象，或没有可见的网格对象
    # 目标集合内存在多个相同层级的lod集合
    # 目标集合内有1个以上的骨架
    # 骨架中的骨骼数量超过最大限制255
    # 骨骼名称不符合MhBone_xxx格式，或骨骼后缀数字超过了最大限制511
    # 目标集合内有骨架，但某个网格对象没有任何有效绑定顶点组
    # 某个网格对象没有点
    # 某个网格对象没有面片
    # 某个网格对象无法成功解析材质名
    # 某个网格对象的顶点数超过了最大限制65535
    # 某个网格对象的三角面数乘3超过了最大限制4294967295
    # 某个网格没有UV通道
    # 某个网格对象有重叠UV
    # 某个顶点的有效绑定顶点组数量超过了最大限制8
    # 某个网格对象中有松散元素
    # 所有网格对象的顶点数超过了最大限制4294967295
    # 所有网格对象的三角面数乘3超过了最大限制4294967295
    # 所有网格对象的数量超过了最大限制65535
    # 所有网格对象的材质数量超过了最大限制65535

    # 部分限制值
    MAX_WEIGHTS_PER_VERT = 8
    MAX_BONE_FUNCTION = 511
    MAX_BONES_TOTAL = 255
    MAX_MESHS_TOTAL = 65535
    MAX_MATERIALS_TOTAL = 65535
    MAX_VERTICES_PER = 65535
    MAX_FACES_PER = 4294967295  # 乘3算
    MAX_VERTICES_TOTAL = 4294967295
    MAX_FACES_TOTAL = 4294967295  # 乘3算

    lang = bpy.context.preferences.view.language
    errorDict = dict()
    # 用于累积数量
    vertexCount = 0
    faceCount = 0
    subMeshCount = 0

    print(f"\033[96m__________________________________\n{i18n('MHW Mod3 export started.')}\033[0m")
    mod3ExportStartTime = time.time()

    # 切换物体模式
    if bpy.context and bpy.context.active_object != None:
        bpy.ops.object.mode_set(mode='OBJECT')

    # 获取要导出的mod3集合
    targetCollection = options["targetCollection"]
    if targetCollection != None:
        print(f"{i18n('Target Collection:')} {targetCollection.name}")
        bpy.context.scene.mhw_mod3_toolpanel.lastExportCollection = targetCollection.name
    else:
        # 若导出时未选择mod3集合，则添加报错，并直接返回False
        addErrorToDict(errorDict, "NoTargetMod3Collection")
        printMod3ErrorDict(errorDict)
        showMHWMod3ErrorWindow(errorDict, "None", "None")
        return False

    dg = bpy.context.evaluated_depsgraph_get()  # 获取依赖图
    addedMaterialsSet = set()  # 用于存放所有网格对象的材质

    # 存储当前选中的对象，以便后续恢复选中状态
    prevSelection = bpy.context.selected_objects
    bpy.ops.object.select_all(action='DESELECT')

    mod3File = Mod3File()

    # 添加一个不被使用的材质作为第一个材质，以避免隐藏衣装mod关闭第一个材质的发光
    if options["invisibleMantlesModFix"]:
        addedMaterialsSet.add("InvisibleMantlesModEmiFix")
        mod3File.materialNameList.append("InvisibleMantlesModEmiFix")

    # 将lod集合分类，并获取lod集合字典和最大lod值
    lodColDict, maxLOD = sortLODCollections(targetCollection, errorDict)
    mod3File.fileHeader.lodCount = maxLOD

    # 获取骨架
    armatureObj = None
    # for obj in targetCollection.objects:
    for obj in targetCollection.all_objects:
        if obj.type == "ARMATURE":
            if armatureObj == None:
                armatureObj = obj
            else:  # 如果找到一个以上的骨架，则添加报错
                addErrorToDict(errorDict, "MoreThanOneArmature")

    # 解析骨架数据
    exportArmatureData = None
    boneIndexDict = dict()  # 骨骼名称映射骨骼索引的字典
    if armatureObj != None:
        armatureName = armatureObj.name
        print(f"{i18n('Target Armature:')} {armatureName}")
        mod3File.skeleton = Skeleton()
        exportArmatureData, boneIndexDict = parseArmatureData(mod3File.skeleton, armatureObj, errorDict)
        armatures.append(exportArmatureData)
    else:
        armatureName = "None"
        print(f"{i18n('Target Armature: None')}")

    # 开始解析网格数据
    mod3DataStartTime = time.time()

    groupIDList = set()  # 用于存放所有网格对象的groupID
    vertArrayList = []  # 用于存放所有顶点的坐标向量，后续用于计算总的包围盒和包围球

    # 遍历每个lod集合
    for lodIndex, lodTuple in lodColDict.items():
        lodVal, lodCol = lodTuple
        mod3File.meshDict[lodIndex] = []

        # 根据导出选项筛选网格对象
        # exportObjs = [
        #     obj for obj in lodCol.objects
        #     if (not options["selectedOnly"] or obj in prevSelection)
        #        and (not options["visibleOnly"] or obj.visible_get())
        #        and obj.type == "MESH"]

        # 支持在mod3集合内创建新集合用于分组管理网格
        exportObjs = [
            obj for obj in lodCol.all_objects
            if (not options["selectedOnly"] or obj in prevSelection)
               and (not options["visibleOnly"] or obj.visible_get())
               and obj.type == "MESH"]

        if exportObjs != []:
            print(f"LOD {lodIndex} {i18n('Collection:')} {lodCol.name}")

        for obj in exportObjs:
            subMeshCount += 1
            # 使用独立的求值数据，不将副本链接到场景
            transform = exportMatrix @ obj.matrix_world
            basisMesh = None
            shapes = None
            if options.get("exportShapeKeys", True) and obj.data.shape_keys:
                basisMesh, shapes = sample_shapes(obj, dg, options.get("shapeNormalMode", "AUTO"), transform)
            evaluatedData = (basisMesh if basisMesh is not None else
                             bpy.data.meshes.new_from_object(obj.evaluated_get(dg)))
            temporary_meshes.append(evaluatedData)

            # 获取groupID
            groupID = parseMeshGroupID(obj, groupIDList, lang)

            # 获取有效绑定顶点组（即顶点组有对应的绑定骨骼，且顶点组有权重）
            boneVertDict, vgIndexToNameDict = getUsedVertexGroup(obj, evaluatedData, boneIndexDict)
            vertexGroupCount = len(obj.vertex_groups)  # 防止后续解析权重数据时，遍历顶点组索引越界

            # 若mod3集合中有骨架，且boneVertDict仍然为空（说明当前网格对象没有有效绑定顶点组），则添加报错
            if armatureObj != None and boneVertDict == {}:
                addErrorToDict(errorDict, "NoWeightsOnMesh", objectName=obj.name)

            meshEntry = Mesh()
            meshInfo = meshEntry.meshInfo
            meshInfo.lod = lodVal
            meshInfo.groupID = groupID
            if hasattr(evaluatedData, "use_auto_smooth") and evaluatedData.has_custom_normals:
                evaluatedData.use_auto_smooth = True
            evaluatedData.transform(transform)
            if not evaluatedData.vertices or not evaluatedData.polygons:
                err = "NoVerticesOnSubMesh" if not evaluatedData.vertices else "NoFacesOnSubMesh"
                addErrorToDict(errorDict, err, objectName=obj.name)
                continue
            ext, uv_flags, has_color = initUVColorDict(obj, evaluatedData, armatureObj, errorDict)
            meshInfo.blockName = "PosNorTan" + ext
            groups = shapes.pop("corner_groups", None) if shapes else None
            ids, corners, triangles, uvs, normals, tangents, colors = layout(
                evaluatedData, uv_flags, has_color, options, groups, errorDict, obj.name)
            verticeCount, polygonCount = len(ids), len(triangles)
            if polygonCount * 3 > MAX_FACES_PER:
                addErrorToDict(errorDict, "MaxFacesExceeded", objectName=obj.name)
            if verticeCount > MAX_VERTICES_PER:
                addErrorToDict(errorDict, "MaxVerticesExceeded", objectName=obj.name)
            if np.any(corners < 0) or verticeCount > MAX_VERTICES_PER:
                continue
            meshEntry.faceList = triangles.tolist()
            meshEntry.vertexDict.update(uvs)
            if shapes:
                meshEntry.shapeKeys = bind_export_vertices(
                    shapes, evaluatedData, transform, ids, corners)

            meshInfo.vertexCount = verticeCount
            meshInfo.faceCount = polygonCount * 3
            vertexCount += verticeCount
            faceCount += polygonCount

            # 解析材质名
            materialName = parseMaterialName(obj, evaluatedData, errorDict, options["useBlenderMaterialName"], lang)
            if materialName not in addedMaterialsSet:
                addedMaterialsSet.add(materialName)
                mod3File.materialNameList.append(materialName)
                meshInfo.materialID = len(mod3File.materialNameList) - 1
            else:
                meshInfo.materialID = mod3File.materialNameList.index(materialName)

            vertexPosList = [evaluatedData.vertices[int(i)].co[:] for i in ids]
            vertexWeightList, vertexIndicesList = [], []
            for index in ids:
                vertex = evaluatedData.vertices[int(index)]
                # 解析顶点权重和绑定骨骼数据
                # MIN_WEIGHT = 0.002
                MIN_WEIGHT = 0.001  # 最小权重是1/1023，约等于0.001
                boneWeightList = []
                boneIndicesList = []

                if armatureObj != None:
                    sortedGroups = sorted(vertex.groups, key=lambda g: g.weight, reverse=True)
                    for g in sortedGroups:
                        # 若当前遍历的顶点组的权重值大于等于最小权重，且顶点组索引没有超界，同时顶点组索引在vgIndexToNameDict中
                        if g.weight >= MIN_WEIGHT and g.group < vertexGroupCount and g.group in vgIndexToNameDict:
                            boneWeightList.append(g.weight)
                            boneIndicesList.append(boneIndexDict[vgIndexToNameDict[g.group]])
                            # 将顶点坐标添加到boneVertDict的对应列表中
                            boneVertDict[vgIndexToNameDict[g.group]].append(vertex.co)

                    # 若某个顶点的有效绑定顶点组数量大于最大限制值8，则添加报错
                    if len(boneWeightList) > MAX_WEIGHTS_PER_VERT:
                        addErrorToDict(errorDict, "MaxWeightsPerVertexExceeded", objectName=obj.name)
                    # 按照8的长度来填充权重列表和绑定骨骼列表，不足部分用0补全
                    vertexWeightList.append(list(pad(boneWeightList, size=8, padding=0.0)))
                    vertexIndicesList.append(list(pad(boneIndicesList, size=8, padding=0)))

            # 将解析的各个顶点元素列表赋予vertexDict
            parseVertexDict(meshEntry.vertexDict, meshInfo, vertArrayList, vertexPosList, normals,
                            tangents, list(colors), vertexWeightList, vertexIndicesList)

            # 获取网格对象的自定义属性
            meshInfo.shadowFlag = obj.data.get("Mod3_Mesh_ShadowFlag", 19)
            meshInfo.renderMode = obj.data.get("Mod3_Mesh_RenderMode", 195)
            meshInfo.unkn3 = obj.data.get("Mod3_Mesh_Unkn", [0, 0, 0, 48])
            meshInfo.meshIndex = obj.data.get("Mod3_Mesh_Index", 1)

            mod3File.meshDict[lodIndex].append(meshEntry)

            # 计算每个网格对象的包围球，AABB包围盒和OBB包围盒
            if armatureObj != None:
                bboxCount = len(boneVertDict)
                for boneName, vecList in boneVertDict.items():
                    if vecList == []:  # 保险起见，这里加一步判定
                        bboxCount -= 1
                        continue

                    bboxEntry = BoneBoundingBox()
                    bboxEntry.boneIndex = boneIndexDict[boneName]

                    # 将顶点坐标变换到骨骼局部空间
                    vecArray_local = transVertexToBoneLocal(exportArmatureData, boneName, vecList)

                    calulateBoundingBoxes(vecArray_local, bboxEntry, hasOBB=True)
                    mod3File.BoneBoundingBoxList.append(bboxEntry)

                meshInfo.boundingBoxCount = bboxCount
            else:
                vertArray = np.vstack(meshEntry.vertexDict["Position"])
                meshInfo.boundingBoxCount = 1
                bboxEntry = BoneBoundingBox()
                bboxEntry.boneIndex = 255
                calulateBoundingBoxes(vertArray, bboxEntry, hasOBB=True)
                mod3File.BoneBoundingBoxList.append(bboxEntry)

            if evaluatedData.users == 0:
                bpy.data.meshes.remove(evaluatedData)
                temporary_meshes.pop()

    # 计算总的包围球和AABB包围盒
    if vertArrayList != []:
        fullVertArray = np.vstack(vertArrayList)
        calulateBoundingBoxes(fullVertArray, mod3File.fileHeader)

    # 判定总数量是否合法
    if vertexCount > MAX_VERTICES_TOTAL:
        addErrorToDict(errorDict, "TotalVerticesExceeded")
    if faceCount * 3 > MAX_FACES_TOTAL:
        addErrorToDict(errorDict, "TotalFacesExceeded")
    if subMeshCount > MAX_MESHS_TOTAL:
        addErrorToDict(errorDict, "TotalMeshesExceeded")
    if len(mod3File.materialNameList) > MAX_MATERIALS_TOTAL:
        addErrorToDict(errorDict, "TotalMaterialsExceeded")
    mod3File.fileHeader.vertexCount = vertexCount
    mod3File.fileHeader.faceCount = faceCount * 3
    mod3File.fileHeader.meshCount = subMeshCount

    mod3DataEndTime = time.time()
    mod3DataExportTime = mod3DataEndTime - mod3DataStartTime
    print(f"{i18n('Gathering mesh data took')} {timeFormat % (mod3DataExportTime * 1000)} ms.")

    # 若目标集合中子网格数量为0，则添加报错
    if subMeshCount == 0:
        addErrorToDict(errorDict, "NoMeshesInCollection")

    if errorDict != {}:  # 若errorDict不为空，则打印报错信息到控制台，同时弹出报错信息窗口，然后直接退出函数，返回False
        printMod3ErrorDict(errorDict)
        showMHWMod3ErrorWindow(errorDict, targetCollection.name, armatureName)
        return False

    mod3WriteStartTime = time.time()

    mod3File = buildMod3File(mod3File, targetCollection, groupIDList)
    writeMod3File(mod3File, filePath)

    mod3WriteEndTime = time.time()
    mod3WriteExportTime = mod3WriteEndTime - mod3WriteStartTime
    print(f"{i18n('Converting to mod3 file took')} {timeFormat % (mod3WriteExportTime * 1000)} ms.")

    mod3ExportEndTime = time.time()
    mod3ExportTime = mod3ExportEndTime - mod3ExportStartTime
    print(f"{i18n('Mod3 exported in')} {timeFormat % (mod3ExportTime * 1000)} ms.")

    print(f"\n{i18n('Mod3 Info:')}")
    print(f"{i18n('Mesh Count:')} {subMeshCount}")
    print(f"{i18n('Vertex Count:')} {vertexCount}")
    print(f"{i18n('Face Count:')} {faceCount}")
    if mod3File.skeleton != None:
        print(f"{i18n('Armature Bone Count:')} {mod3File.skeleton.boneCount}")

    if lang in {"zh_CN", "zh_HANS", "zh_TW", "zh_HANT"}:
        print(f"材质({len(mod3File.materialNameList)}):")
    else:
        print(f"Materials ({len(mod3File.materialNameList)}):")
    for materialName in mod3File.materialNameList:
        print(materialName)

    print(f"\033[92m__________________________________\n{i18n('MHW Mod3 export finished.')}\033[0m")
    return True
