"""Canvas colour and coordinate conventions."""

from boardlab.model.entities import APEX, BASE, DECK, SECTION, SIDE, TOP

LOCKED_GREY = "#929292"
MARKER_RADIUS = 2.15
SELECTED_RADIUS = 2.0
RING_RADIUS = 3.75
MINT = "#5ee5cf"
COLORS = {
    DECK: "#70baff",
    BASE: "#f6b569",
    APEX: MINT,
    "Rail": "#e599be",
    "Deck 1": "#afa2ff",
}
PARTS = ("incoming", "anchor", "outgoing")
INK = ("#74e59a", "#ff7279", "#60aaff")
AXES = {TOP: "XY", SIDE: "XZ", SECTION: "YZ"}
