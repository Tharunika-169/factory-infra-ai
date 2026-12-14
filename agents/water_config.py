"""Water network layout the water agent needs.

EXAMPLE values matching the simulator. In a real plant this comes from the asset
register. A test checks it stays in sync with simulator/factory.py.
"""
LINES = {
    "Line 3": {
        # pressure sensors in FLOW ORDER (pump side first) and a short label for each
        "pressure": [("WTR-L3-P1", "P1"), ("WTR-L3-P2", "P2"),
                     ("WTR-L3-P3", "P3"), ("WTR-L3-P4", "P4")],
        "flow": "WTR-L3-FLOW",
    }
}

# EXAMPLE limits, "to tune" with plant engineers
RISE_BAR = 0.2        # upstream pressure counts as "built up" if it rose this much
COLLAPSE_BAR = -1.0   # pressure counts as "collapsed" if it fell this much
BASELINE_S = 600      # look this far back before the problem started
NOW_S = 60            # "current" = the last minute before the alert
