#!/usr/bin/env python3
"""Export the conveyor Home assembly and its interaction points for Plant Overview."""

import argparse
from collections import Counter
import json
from pathlib import Path
import struct

from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.IFSelect import IFSelect_RetDone
from OCP.Message import Message_ProgressRange
from OCP.Quantity import Quantity_Color, Quantity_ColorRGBA, Quantity_TOC_sRGB
from OCP.RWGltf import RWGltf_CafWriter
from OCP.RWMesh import RWMesh_CoordinateSystem, RWMesh_NameFormat
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.TCollection import TCollection_AsciiString, TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_Label
from OCP.TDocStd import TDocStd_Document
from OCP.XCAFDoc import (
    XCAFDoc_ColorGen,
    XCAFDoc_ColorSurf,
    XCAFDoc_DocumentTool,
    XCAFDoc_ShapeTool,
    XCAFDoc_VisMaterial,
    XCAFDoc_VisMaterialPBR,
)
from OCP.collections import (
    IndexedDataMap_TCollection_AsciiString_TCollection_AsciiString,
    Sequence_TDF_Label,
)
from OCP.gp import gp_Pnt, gp_Vec


SENSORS = ("SICK_GTE6_Left", "SICK_GTE6_Right")
ROLLERS = ("Roller_Near_Upper", "Roller_Near_Lower", "Roller_Far_Upper", "Roller_Far_Lower")
NOZZLES = tuple(f"Lechler_Nozzle_{number}" for number in range(2, 8))
VALVE_BANK = "Valve_Bank_61x32"
CHARUCO_BOARDS = {"Charuco_Near": "a", "Charuco_Far": "b"}
ALUMINIUM_PROFILES = ("Slide_Frame", "Upright_", "Metal_Bridge_Item250_",
                      "Holder_Upright_", "Holder_LowerBar_")
ROLLER_MOUNTS = ("Kit_Upper_Fixed_", "Kit_Lower_Front_", "Kit_Motor_Mount_",
                 "Kit_Jack_Base_", "Kit_Carrier_")


def label_name(label):
    name = TDataStd_Name()
    if not label.FindAttribute(TDataStd_Name.GetID_s(), name):
        return ""
    return name.Get().ToExtString()


def y_up(value, factor):
    return [round(component * factor, 8) for component in (value.X(), value.Z(), -value.Y())]


def apply_display_materials(document, parts, names):
    tool = XCAFDoc_DocumentTool.VisMaterialTool_s(document.Main())
    colors = XCAFDoc_DocumentTool.ColorTool_s(document.Main())
    palette = (
        ("Aluminium profiles", (188, 194, 200), .40, .37, ALUMINIUM_PROFILES),
        ("Dark grey rollers", (47, 50, 53), .02, .62, ("Roller_", "Rubber_")),
        ("Light grey roller mounts", (143, 147, 151), .03, .65, ROLLER_MOUNTS),
        ("White PTFE", (247, 248, 246), 0, .66, ("Front_PTFE", "Rear_PTFE")),
    )
    for label, rgb, metallic, roughness, prefixes in palette:
        color = Quantity_Color(*(channel / 255 for channel in rgb), Quantity_TOC_sRGB)
        pbr = XCAFDoc_VisMaterialPBR()
        pbr.BaseColor = Quantity_ColorRGBA(color)
        pbr.Metallic = metallic
        pbr.Roughness = roughness
        material = XCAFDoc_VisMaterial()
        material.SetPbrMaterial(pbr)
        material_label = tool.AddMaterial(material, TCollection_AsciiString(label))
        for index, name in enumerate(names, start=1):
            if name.startswith(prefixes):
                part = parts.Value(index)
                tool.SetShapeMaterial(part, material_label)
                definition = TDF_Label()
                if not XCAFDoc_ShapeTool.GetReferredShape_s(part, definition):
                    definition = part
                colors.SetColor(definition, color, XCAFDoc_ColorGen)
                colors.SetColor(definition, color, XCAFDoc_ColorSurf)
                # STEP face colors take precedence over the display material.
                subshapes = Sequence_TDF_Label()
                XCAFDoc_ShapeTool.GetSubShapes_s(definition, subshapes)
                for item in range(1, subshapes.Length() + 1):
                    colors.SetColor(subshapes.Value(item), color, XCAFDoc_ColorSurf)


def export_model(source, output):
    document = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
    reader = STEPCAFControl_Reader()
    reader.SetNameMode(True)
    reader.SetColorMode(True)
    if reader.ReadFile(str(source)) != IFSelect_RetDone or not reader.Transfer(document):
        raise RuntimeError(f"Could not import {source}")

    shapes = XCAFDoc_DocumentTool.ShapeTool_s(document.Main())
    roots = Sequence_TDF_Label()
    shapes.GetFreeShapes(roots)
    if roots.Length() != 1:
        raise ValueError("Expected one conveyor assembly")
    root = roots.Value(1)
    parts = Sequence_TDF_Label()
    shapes.GetComponents_s(root, parts)
    names = [label_name(parts.Value(index)) for index in range(1, parts.Length() + 1)]
    occurrences = Counter(names)
    if any(occurrences[name] != 1 for name in (*SENSORS, *ROLLERS)):
        raise ValueError("Each of the two sensors and four rollers must occur once")
    pneumatic_names = (*NOZZLES, VALVE_BANK)
    has_pneumatics = source.stem.startswith(("V29_", "V30_")) or any(occurrences[name] for name in pneumatic_names)
    if has_pneumatics and any(occurrences[name] != 1 for name in pneumatic_names):
        raise ValueError("Each of the six nozzles and the valve bank must occur once")
    has_charuco = source.stem.startswith("V30_")
    if has_charuco and any(occurrences[name] != 1 for name in CHARUCO_BOARDS):
        raise ValueError("Each of the two ChArUco holders must occur once")

    sensors, rollers, valve_centers, charuco = [], [], [], []
    for index, name in enumerate(names, start=1):
        pose = shapes.GetLocation_s(parts.Value(index)).Transformation()
        if name in SENSORS:
            # The sensor reference defines its optical face at X=0, looking along -X.
            # The schematic ray starts at the midpoint of the face and crosses the slide.
            beam = [y_up(gp_Pnt(x, 15.7, 6).Transformed(pose), .001) for x in (0, -125)]
            sensors.append({"node": name, "beam": beam})
        if name in ROLLERS:
            # The bore runs along native +Z. The origin lies on the near end of the bore.
            axis = y_up(gp_Vec(0, 0, 1).Transformed(pose), 1)
            pivot = y_up(gp_Pnt(0, 0, 0).Transformed(pose), .001)
            mark_radius = 40.4 if "Upper" in name else 39
            mark = [y_up(gp_Pnt(mark_radius, 0, z).Transformed(pose), .001)
                    for z in (12, 158)]
            rollers.append({"node": name, "axis": axis, "pivot": pivot, "mark": mark})
        if name == VALVE_BANK:
            # The six circular outlets are spaced 10 mm apart along native X.
            centers = [y_up(gp_Pnt(x, 0, 7).Transformed(pose), .001) for x in range(-25, 26, 10)]
            valve_centers = sorted(centers, key=lambda center: center[1])
        if has_charuco and name in CHARUCO_BOARDS:
            # The 84 x 60 mm pattern has a 3 mm white border on the V30 holder.
            # Place the paper just above the nominal 30 mm front face.
            corners = [y_up(gp_Pnt(x, y, 30.05).Transformed(pose), .001)
                       for x, y in ((-45, 0), (45, 0), (45, 66), (-45, 66))]
            charuco.append({"node": name, "pattern": CHARUCO_BOARDS[name], "corners": corners})

    apply_display_materials(document, parts, names)
    mesh = BRepMesh_IncrementalMesh(shapes.GetShape_s(root), .35, False, .28, True)
    if not mesh.IsDone():
        raise RuntimeError("CAD tessellation failed")
    output.mkdir(parents=True, exist_ok=True)
    target = output / "conveyor.glb"
    writer = RWGltf_CafWriter(TCollection_AsciiString(str(target)), True)
    writer.SetNodeNameFormat(RWMesh_NameFormat.RWMesh_NameFormat_InstanceOrProduct)
    writer.SetMergeFaces(True)
    coordinates = writer.ChangeCoordinateSystemConverter()
    coordinates.SetInputCoordinateSystem(RWMesh_CoordinateSystem.RWMesh_CoordinateSystem_Zup)
    coordinates.SetOutputCoordinateSystem(RWMesh_CoordinateSystem.RWMesh_CoordinateSystem_glTF)
    coordinates.SetInputLengthUnit(.001)
    coordinates.SetOutputLengthUnit(1)
    metadata = IndexedDataMap_TCollection_AsciiString_TCollection_AsciiString()
    if not writer.Perform(document, metadata, Message_ProgressRange()):
        raise RuntimeError("GLB export failed")

    with target.open("rb") as stream:
        header = stream.read(20)
        json_length, = struct.unpack_from("<I", header, 12)
        scene = json.loads(stream.read(json_length))
    exported = Counter(node.get("name") for node in scene["nodes"])
    interaction_nodes = (*SENSORS, *ROLLERS, *(pneumatic_names if has_pneumatics else ()),
                         *(CHARUCO_BOARDS if has_charuco else ()))
    if any(exported[name] != 1 for name in interaction_nodes):
        raise RuntimeError("GLB did not preserve unique interaction nodes")
    geometry = {"sensors": sensors, "rollers": rollers}
    if has_pneumatics:
        geometry["pneumatics"] = {
            "nozzles": NOZZLES, "valveBank": VALVE_BANK, "valveCenters": valve_centers,
        }
    if has_charuco:
        geometry["charuco"] = charuco
    (output / "geometry.json").write_text(
        json.dumps(geometry, indent=2) + "\n", encoding="utf-8")
    print(f"Exported {len(names)} occurrences, {len(scene['meshes'])} meshes, {target.stat().st_size:,} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    export_model(args.step, args.output)
