"""printf-box: an on-premise print agent for college xerox shops.

Runs on a Raspberry Pi (or any Linux box with CUPS) next to the shop's
printers. Orders come in (from the printf cloud or the local API), get
routed to the right printer automatically, and the operator only has to
pick up the stack, do the finishing (binding, stapling) and hand it over.
"""

__version__ = "0.1.0"
