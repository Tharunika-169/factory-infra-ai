"""Which sensors are 'neighbours': they measure related things, so if one is
really changing, the others should wobble too.

EXAMPLE groups matching the simulator. In a real plant this comes from the asset register.
"""
GROUPS = {
    "Paint oven zones": ["TMP-OVEN-Z1", "TMP-OVEN-Z2"],
    "Water line 3 pressure": ["WTR-L3-P1", "WTR-L3-P2", "WTR-L3-P3", "WTR-L3-P4"],
}

LOOKBACK_S = 300        # check the neighbours over the time the sensor was frozen (5 min)
MOVING_MIN_DISTINCT = 5   # a live sensor shows many different values; a frozen one shows 1
MIN_READINGS = 5          # fewer readings than this = not enough data to judge


def neighbours_of(sensor_id: str) -> list[str]:
    for members in GROUPS.values():
        if sensor_id in members:
            return [m for m in members if m != sensor_id]
    return []
