"""
Y-STR Panel Definitions (FTDNA Order)
Used for panel-based data augmentation.
"""

# FTDNA Order (102 unique loci)
FTDNA_MARKERS = [
    # Y12 Panel (1-12) - Indices 0-10
    "DYS393", "DYS390", "DYS19", "DYS391", "DYS385",
    "DYS426", "DYS388", "DYS439", "DYS389i", "DYS392",
    "DYS389ii",
    
    # Y25 Panel additions (13-25) - NOT STANDARDIZED HERE, skipping
    # Usually standard Y37 includes Y25.

    # Y37 Panel additions (13-37) - Indices 11-29
    "DYS458", "DYS459", "DYS455", "DYS454",
    "DYS447", "DYS437", "DYS448", "DYS449", "DYS464",
    "DYS460", "Y-GATA-H4", "YCAII", "DYS456", "DYS607",
    "DYS576", "DYS570", "CDY", "DYS442", "DYS438",

    # Y67 Panel additions (38-67) - Indices 30-57
    "DYS531", "DYS578", "DYF395S1", "DYS590", "DYS537",
    "DYS641", "DYS472", "DYF406S1", "DYS511", "DYS425",
    "DYS413", "DYS557", "DYS594", "DYS436", "DYS490",
    "DYS534", "DYS450", "DYS444", "DYS481", "DYS520",
    "DYS446", "DYS617", "DYS568", "DYS487", "DYS572",
    "DYS640", "DYS492", "DYS565",

    # Y111 Panel additions (68-111) - Indices 58-101
    "DYS710", "DYS485",
    "DYS632", "DYS495", "DYS540", "DYS714", "DYS716",
    "DYS717", "DYS505", "DYS556", "DYS549", "DYS589",
    "DYS522", "DYS494", "DYS533", "DYS636", "DYS575",
    "DYS638", "DYS462", "DYS452", "DYS445", "Y-GATA-A10",
    "DYS463", "DYS441", "Y-GGAAT-1B07", "DYS525", "DYS712",
    "DYS593", "DYS650", "DYS532", "DYS715", "DYS504",
    "DYS513", "DYS561", "DYS552", "DYS726", "DYS635",
    "DYS587", "DYS643", "DYS497", "DYS510", "DYS434",
    "DYS461", "DYS435"
]

PANELS = {
    "Y12": set(FTDNA_MARKERS[:11]),
    "Y37": set(FTDNA_MARKERS[:30]),
    "Y67": set(FTDNA_MARKERS[:58]),
    "Y111": set(FTDNA_MARKERS[:102]),
}

def get_markers_in_panel(panel_name: str) -> set[str]:
    return PANELS.get(panel_name, set())
