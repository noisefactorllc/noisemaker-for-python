"""Shared enum registries referenced by `type:"member"` params via `enum:"<name>"`.

The per-effect CDN bundle carries only the enum NAME for a shared member enum
(e.g. filter/palette's `index` is `enum:"palette"`); the name->index choices are
resolved from a shared registry at the reference engine's build time and are not
served per effect. We vendor the stable mapping here (same provenance as the
adapters' vendored data tables) so build.py can inline `choices` and the renderer
can resolve a non-zero member default (e.g. "palette.brushedMetal" -> 7).
"""

from __future__ import annotations

# The 56 palettes backing the cosine-palette adapter, in paletteData order.
PALETTE = {
    "none": 0,
    "seventiesShirt": 1,
    "fiveG": 2,
    "afterimage": 3,
    "barstow": 4,
    "bloob": 5,
    "blueSkies": 6,
    "brushedMetal": 7,
    "burningSky": 8,
    "california": 9,
    "columbia": 10,
    "cottonCandy": 11,
    "darkSatin": 12,
    "dealerHat": 13,
    "dreamy": 14,
    "eventHorizon": 15,
    "ghostly": 16,
    "grayscale": 17,
    "hazySunset": 18,
    "heatmap": 19,
    "hypercolor": 20,
    "jester": 21,
    "justBlue": 22,
    "justCyan": 23,
    "justGreen": 24,
    "justPurple": 25,
    "justRed": 26,
    "justYellow": 27,
    "mars": 28,
    "modesto": 29,
    "moss": 30,
    "neptune": 31,
    "netOfGems": 32,
    "organic": 33,
    "papaya": 34,
    "radioactive": 35,
    "royal": 36,
    "santaCruz": 37,
    "sherbet": 38,
    "sherbetDouble": 39,
    "silvermane": 40,
    "skykissed": 41,
    "solaris": 42,
    "spooky": 43,
    "springtime": 44,
    "sproingtime": 45,
    "sulphur": 46,
    "summoning": 47,
    "superhero": 48,
    "toxic": 49,
    "tropicalia": 50,
    "tungsten": 51,
    "vaporwave": 52,
    "vibrant": 53,
    "vintage": 54,
    "vintagePhoto": 55,
}

CHANNEL = {
    "r": 0,
    "g": 1,
    "b": 2,
    "a": 3,
}

COLOR = {
    "mono": 0,
    "rgb": 1,
    "hsv": 2,
}

OSC_TYPE = {
    "sine": 0,
    "linear": 1,
    "sawtooth": 2,
    "sawtoothInv": 3,
    "square": 4,
    "noise1d": 5,
    "noise2d": 6,
}

OSC_KIND = {
    "sine": 0,
    "tri": 1,
    "saw": 2,
    "sawInv": 3,
    "square": 4,
    "noise": 5,
    "noise1d": 5,
    "noise2d": 6,
}

MIDI_MODE = {
    "noteChange": 0,
    "gateNote": 1,
    "gateVelocity": 2,
    "triggerNote": 3,
    "velocity": 4,
    "cc": 5,
    "cc14": 6,
    "nrpn": 7,
    "pitchBend": 8,
    "pressure": 9,
    "polyPressure": 10,
}

MIDI_ZONE = {
    "lower": 0,
    "upper": 1,
}

AUDIO_BAND = {
    "low": 0,
    "mid": 1,
    "high": 2,
    "vol": 3,
    "raw": 4,
}

SHARED_ENUMS = {
    "palette": PALETTE,
    "channel": CHANNEL,
    "color": COLOR,
    "oscType": OSC_TYPE,
    "oscKind": OSC_KIND,
    "midiMode": MIDI_MODE,
    "midiZone": MIDI_ZONE,
    "audioBand": AUDIO_BAND,
}
