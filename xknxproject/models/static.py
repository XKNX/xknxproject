"""Contains static data from the project files that is not really important and doesn't change often."""

from enum import Enum


class SpaceType(Enum):
    """Supported space types according to Specs from XSD."""

    BUILDING = "Building"
    BUILDING_PART = "BuildingPart"
    FLOOR = "Floor"
    ROOM = "Room"
    DISTRIBUTION_BOARD = "DistributionBoard"
    STAIRWAY = "Stairway"
    CORRIDOR = "Corridor"
    AREA = "Area"
    GROUND = "Ground"
    SEGMENT = "Segment"


MEDIUM_TYPES: dict[str, str] = {
    "MT-0": "Twisted Pair (TP)",
    "MT-1": "Powerline (PL)",
    "MT-2": "KNX RF (RF)",
    "MT-5": "KNXnet/IP (IP)",
}

# ETS 6.4 writes the usage of a room as a tag of the KNX ontology instead of the id
# in knx_master.xml. It uses the tags of `mac:Room` in
# https://update.knx.org/data/Semantics/ontology/v2/ontology.ttl
# The ontology at schema.knx.org has slightly different ones.
SPACE_USAGE_TAGS: dict[str, str] = {
    "tag:kitchen": "SU-1",
    "tag:bedroom": "SU-2",
    "tag:staircase": "SU-3",
    "tag:livingRoom": "SU-4",
    "tag:diningRoom": "SU-5",
    "tag:nursery": "SU-6",
    "tag:bathroom": "SU-7",
    # "Hallway" (German "Diele") in knx_master.xml, "Corridor" is `tag:hallway`
    "tag:hall": "SU-8",
    "tag:hallway": "SU-9",
    "tag:utilityRoom": "SU-10",
    "tag:office": "SU-11",
    "tag:meetingRoom": "SU-12",
    "tag:garage": "SU-13",
    "tag:terrace": "SU-14",
    "tag:garden": "SU-15",
    "tag:parking": "SU-16",
    "tag:storeRoom": "SU-17",
    "tag:pool": "SU-18",
    "tag:wellness": "SU-19",
    "tag:restroom": "SU-20",
    "tag:technicalRoom": "SU-21",
    "tag:dressingRoom": "SU-22",
    "tag:gym": "SU-23",
    "tag:multimediaRoom": "SU-24",
    "tag:homeCinema": "SU-25",
    "tag:entrance": "SU-26",
    "tag:balcony": "SU-27",
}


class GroupAddressStyle(Enum):
    """Supported GroupAddress style identifiers."""

    TWOLEVEL = "TwoLevel"
    THREELEVEL = "ThreeLevel"
    FREE = "Free"
