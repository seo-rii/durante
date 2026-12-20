"""Recheck signed loop back edges against both tree layouts and the registered workloads."""
from dataclasses import replace
from functools import partial

from . import trial_entry as entry, trial_feedback, trial_tree_rows as previous

CLIENTS = dict(base=previous.CLIENTS["plus"],
               plus="28f54edc7eadbf589f755bee984491ac214ccefc0be38434c902747aea44962a")
PANELS = {k: replace(v, clients=CLIENTS) for k, v in previous.PANELS.items()}
PINS = {
    "paired": {
        0: "c00d3ae93ca9340f9b03d8edd87376b04adc625ddb021e2ca325ff77a3be383d",
        3: "fc142270623058d34006c226fc4cfe52eb0acbbe4014a4946ad78da0b4d958d4",
    },
    "codebook": {
        1: "0e913cf7868ec54b606fb9b5f4e316a6ed1e30bdc6bd3ed6cc074c1a13f2265b",
        2: "370fdbf82e88cd30574776cb9f5e4b3ff08f444ce8bc3d325ee8697e721c9083",
    },
    "walk": {
        1: "d7646c117ca2403ee4fd4720599e0eceeaca5c4af22490548d47eb4060701f8a",
        2: "39d23c306e3b086ddb683ff60494a362b7ba865e1776b3cbb59b2fdb47a6a138",
    },
    "transfer": {
        1: "a3529d89d1ccdbd40ad18b2690bc902af47e0dc9645d00b48d293faf142d444a",
        2: "f731f0264c675751682434b1d5f6ee28d6dcb0c9af37c697962591fc17288a95",
    },
    "roads": {
        1: "55cfc8801bece0c3dc9b6e1ecf93b7b569400126e3aa4d40ec4f1d4d4aa8d698",
        2: "45cab2e64cc3e443c8c0c1b721b3a0588e774d430fc6f84bd96729dda9cfc742",
    },
    "transducer": {
        1: "0b4c1885bed1a7df4567ea566df982c9525b3f55249736bbf2482b4a72033391",
        2: "77de5c765d55bb3c81b4df9a25764391cc9ae2d166f9b7bf8d862ffee37083eb",
    },
    "scales": {
        1: "7612265a984e18b585e70ebe47f20865d26f5a9a8351eeca8a7eb658c1886d8d",
        2: "a4a7fb013c524881203a342ac6c9bb31212c85c8e9ceeae4bd9c5e550e45f56c",
    },
    "controls": {
        1: "193d4fb468b282e1674f4e2100a305f7f306ef25397f37cb34e3d6da97e31b9b",
        2: "dd8f9cf8e777bef0731a9c585f51b40f8e53629587c413a88893a51d13444a2d",
    },
    "branches": {
        1: "3f4a25c2761ad1164c2ec690d3f970613367aa65c97ebe9c5c9e93f97411f7c7",
        2: "1149d43d4ee65ef3f8ce6e3cdec7cd24a1c566aa4f6bd16b5497d131d8056437",
    },
}
read = partial(trial_feedback.read, archive="loop-rows", pins=PINS, panels=PANELS)
cases = previous.cases
score = partial(previous.score, panels=PANELS, reader=read)


if __name__ == "__main__":
    entry.command_line(__doc__, PANELS["paired"], score, cohorts=PANELS)
