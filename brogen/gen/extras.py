"""Pieces from outside the built-in set, offered to the trap and furnishing passes.

Empty unless something fills it (the director's library does, through ``director.stage.use``), so
plain generation is unaffected.
"""
TRAPS = []    # (function(b, lat, cell, d, prev, nxt) -> bool, weight, cell kinds it suits)
LAYOUTS = []  # (function(b, cell) -> bool, weight)
PLACED = []   # names of the extra pieces built into the level being made
