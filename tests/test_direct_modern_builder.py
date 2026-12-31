from io import StringIO

import pytest

import gmshparser
from gmshparser.api import Mesh as ModernMesh
from gmshparser.main_parser import MainParser
from gmshparser.mesh import Mesh as LegacyMesh

MSH_1 = """$NOD
5
1 0.0 0.0 0.0
2 1.0 0.0 0.0
3 0.0 1.0 0.0
4 1.0 1.0 0.0
5 2.0 1.0 0.0
$ENDNOD
$ELM
2
1 2 99 1 3 1 2 3
2 3 99 1 4 1 2 4 5
$ENDELM
"""

MSH_2 = """$MeshFormat
2.2 0 8
$EndMeshFormat
$PhysicalNames
1
2 99 "Surface"
$EndPhysicalNames
$Nodes
5
1 0.0 0.0 0.0
2 1.0 0.0 0.0
3 0.0 1.0 0.0
4 1.0 1.0 0.0
5 2.0 1.0 0.0
$EndNodes
$Elements
2
1 2 2 99 1 1 2 3
2 3 2 99 1 1 2 4 5
$EndElements
"""

MSH_4 = """$MeshFormat
4.1 0 8
$EndMeshFormat
$PhysicalNames
1
2 99 "Surface"
$EndPhysicalNames
$Entities
0 0 1 0
1 0 0 0 2 1 0 1 99 0
$EndEntities
$Nodes
1 5 1 5
2 1 0 5
1
2
3
4
5
0.0 0.0 0.0
1.0 0.0 0.0
0.0 1.0 0.0
1.0 1.0 0.0
2.0 1.0 0.0
$EndNodes
$Elements
2 2 1 2
2 1 2 1
1 1 2 3
2 1 3 1
2 1 2 4 5
$EndElements
"""


def _legacy_modern(content: str, name: str) -> ModernMesh:
    legacy = LegacyMesh()
    legacy.set_name(name)
    MainParser().parse(legacy, StringIO(content))
    return ModernMesh.from_legacy(legacy)


def _snapshot(mesh: ModernMesh):
    return {
        "name": mesh.name,
        "version": mesh.version,
        "is_ascii": mesh.is_ascii,
        "data_size": mesh.data_size,
        "nodes": [
            (
                node.tag,
                node.coordinates,
                node.dimension,
                node.entity_tag,
                node.parametric_coordinates,
                node.physical_tags,
            )
            for node in mesh.nodes
        ],
        "elements": [
            (
                element.tag,
                int(element.element_type),
                element.node_tags,
                element.dimension,
                element.entity_tag,
                element.physical_tags,
            )
            for element in mesh.elements
        ],
        "entities": [
            (
                entity.dimension,
                entity.tag,
                entity.nodes.tags,
                entity.elements.tags,
                entity.physical_tags,
            )
            for entity in mesh.entities
        ],
        "physical_groups": [
            (
                group.dimension,
                group.tag,
                group.name,
                group.entities.keys,
                group.elements.tags,
                group.nodes.tags,
            )
            for group in mesh.physical_groups
        ],
    }


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("legacy.msh", MSH_1),
        ("flat.msh", MSH_2),
        ("blocks.msh", MSH_4),
    ],
)
def test_direct_builder_matches_legacy_conversion(name, content):
    expected = _legacy_modern(content, name)
    actual = gmshparser.read(StringIO(content), name=name)

    assert _snapshot(actual) == _snapshot(expected)


def test_read_does_not_call_mesh_from_legacy(monkeypatch):
    def fail_from_legacy(cls, legacy):
        raise AssertionError("read() must not build through the compatibility mesh")

    monkeypatch.setattr(ModernMesh, "from_legacy", classmethod(fail_from_legacy))
    mesh = gmshparser.read(StringIO(MSH_2), name="direct.msh")

    assert mesh.name == "direct.msh"
    assert mesh.elements.tags == (1, 2)


TET_NODES = """1 0.0 0.0 0.0
2 1.0 0.0 0.0
3 0.0 1.0 0.0
4 0.0 0.0 1.0
"""

MSH_1_TET = f"""$NOD
4
{TET_NODES}$ENDNOD
$ELM
1
1 4 1 1 4 1 2 3 4
$ENDELM
"""

MSH_2_TET = f"""$MeshFormat
2.2 0 8
$EndMeshFormat
$Nodes
4
{TET_NODES}$EndNodes
$Elements
1
1 4 2 1 1 1 2 3 4
$EndElements
"""


def test_pre_entity_formats_store_nodes_on_the_same_volume_entity():
    version_1 = gmshparser.read(StringIO(MSH_1_TET))
    version_2 = gmshparser.read(StringIO(MSH_2_TET))

    assert version_1.entity(3, 1).nodes.tags == (1, 2, 3, 4)
    assert version_2.entity(3, 1).nodes.tags == (1, 2, 3, 4)
    assert version_1.nodes[1].dimension == version_2.nodes[1].dimension == 3
    assert version_1.elements[1].node_tags == version_2.elements[1].node_tags


@pytest.mark.parametrize(
    "content",
    [
        f"""$NOD
5
{TET_NODES}5 0 0 -1
$ENDNOD
$ELM
2
1 4 10 1 4 1 2 3 4
2 4 20 2 4 1 3 2 5
$ENDELM
""",
        f"""$MeshFormat
2.2 0 8
$EndMeshFormat
$Nodes
5
{TET_NODES}5 0 0 -1
$EndNodes
$Elements
2
1 4 2 10 1 1 2 3 4
2 4 2 20 2 1 3 2 5
$EndElements
""",
    ],
    ids=["msh1", "msh2"],
)
def test_flat_mesh_physical_nodes_follow_element_connectivity(content):
    direct = gmshparser.read(StringIO(content))
    converted = _legacy_modern(content, "volumes.msh")
    for mesh in (direct, converted):
        assert mesh.entity(3, 1).nodes.tags == (1, 2, 3, 4, 5)
        assert mesh.physical_groups[(3, 10)].nodes.tags == (1, 2, 3, 4)
        assert mesh.physical_groups[(3, 20)].nodes.tags == (1, 2, 3, 5)
        assert mesh.nodes.where(physical_tag=10).tags == (1, 2, 3, 4)
        assert mesh.nodes.where(physical_tag=20).tags == (1, 2, 3, 5)
        assert mesh.nodes[1].physical_tags == (10, 20)


def test_msh2_untagged_element_does_not_inherit_a_neighbors_physical_tag():
    content = MSH_2.replace("2 3 2 99 1", "2 3 2 0 1")
    direct = gmshparser.read(StringIO(content))
    converted = _legacy_modern(content, "surface.msh")
    for mesh in (direct, converted):
        assert mesh.elements[2].physical_tags == ()
        assert mesh.physical_groups["Surface"].nodes.tags == (1, 2, 3)
        assert mesh.nodes.where(physical_tag=99).tags == (1, 2, 3)


def test_msh4_physical_nodes_still_include_nodes_without_elements():
    content = MSH_4.split("$Elements")[0]
    direct = gmshparser.read(StringIO(content))
    converted = _legacy_modern(content, "surface.msh")
    for mesh in (direct, converted):
        assert mesh.physical_groups["Surface"].nodes.tags == (1, 2, 3, 4, 5)
        assert mesh.nodes.where(physical_tag=99).tags == (1, 2, 3, 4, 5)
