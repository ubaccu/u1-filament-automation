from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


PLA_BASIC_U1 = "Snapmaker PLA Basic @U1"
PLA_BASIC_U1_04 = f"{PLA_BASIC_U1} 0.4 nozzle"
PLA_SILK_U1_04 = "Snapmaker PLA Silk @U1 0.4 nozzle"
PLA_SILK_BASE_NAMES = (
    PLA_SILK_U1_04,
    "Snapmaker PLA Silk @U1",
    "Snapmaker PLA Silk",
)
U1_PRESET_ALIASES = {
    PLA_BASIC_U1: PLA_BASIC_U1_04,
    "Snapmaker PLA SnapSpeed @U1": "Snapmaker PLA SnapSpeed @U1 0.4 nozzle",
}

_SPECIAL_FAST = ("snapspeed", "high speed", "rapid", "hyper")
_SPECIAL_TRANSLUCENT = ("translucent", "transparent", "clear")


@dataclass(frozen=True)
class ProfileRecommendation:
    """Read-only recommendation based on Snapmaker profiles already installed.

    ``suggested_profile`` is informational in b22: callers must not silently
    replace the validated base profile with this value.
    """

    expected_profile: str
    suggested_profile: str | None
    confidence: str
    candidates: tuple[str, ...] = ()

    @property
    def is_exact(self) -> bool:
        return self.confidence == "exact"


def _normalized(value: str) -> str:
    text = value.casefold().replace("_", " ").replace("-", " ")
    return " ".join(re.findall(r"[a-z0-9.]+", text))


def _tokens(value: str) -> set[str]:
    return set(_normalized(value).split())


def _material_family(value: str) -> str:
    tokens = _tokens(value)
    if "petg" in tokens:
        return "petg"
    if "pla" in tokens:
        return "pla"
    if "asa" in tokens:
        return "asa"
    if "abs" in tokens:
        return "abs"
    return ""


def _subtype(value: str) -> str:
    normalized = _normalized(value)
    tokens = set(normalized.split())
    if "cf" in tokens or "carbon fiber" in normalized or "carbon fibre" in normalized:
        return "cf"
    if "silk" in tokens:
        return "silk"
    if "wood" in tokens:
        return "wood"
    if any(marker in normalized for marker in _SPECIAL_TRANSLUCENT):
        return "translucent"
    if (
        any(marker in normalized for marker in _SPECIAL_FAST)
        or "hf" in tokens
        or "hs" in tokens
    ):
        return "fast"
    return "basic"


def installed_snapmaker_profiles(system_dir: Path) -> tuple[str, ...]:
    """Return JSON profile stems without modifying or parsing Orca files."""
    try:
        profiles = {
            path.stem
            for path in system_dir.expanduser().resolve().glob("*.json")
            if path.is_file()
        }
    except OSError:
        return ()
    return tuple(sorted(profiles, key=str.casefold))


def _exact_alias(profile: str, expected: str) -> bool:
    if profile.casefold() == expected.casefold():
        return True

    # U1FA targets Snapmaker U1 with a 0.4 mm nozzle. Some Snapmaker Orca
    # resource bundles expose ASA/ABS as nozzle-specific child presets while
    # the validated logical base remains "... @U1". Treat the 0.4-mm child as
    # the exact local alias; do not accept 0.2/0.6/0.8 as equivalent.
    u1_04_aliases = {
        **{base.casefold(): alias.casefold() for base, alias in U1_PRESET_ALIASES.items()},
        "snapmaker asa @u1": "snapmaker asa @u1 0.4 nozzle",
        "snapmaker abs @u1": "snapmaker abs @u1 0.4 nozzle",
    }
    wanted = expected.casefold()
    actual = profile.casefold()
    return u1_04_aliases.get(wanted) == actual


def _score_candidate(profile: str, expected: str) -> int:
    wanted_family = _material_family(expected)
    wanted_subtype = _subtype(expected)
    family = _material_family(profile)
    subtype = _subtype(profile)
    if not wanted_family or family != wanted_family:
        return -1000

    normalized = _normalized(profile)
    tokens = set(normalized.split())
    score = 35
    if subtype == wanted_subtype:
        score += 45
    else:
        score -= 55

    if wanted_subtype == "basic" and "basic" in tokens:
        score += 12
    if wanted_subtype == "fast" and "snapspeed" in normalized:
        score += 12
    if "snapmaker" in tokens:
        score += 8
    if "u1" in tokens:
        score += 6
    if "0.4" in tokens or "nozzle" in tokens:
        score += 2
    return score


def recommend_installed_profile(
    system_dir: Path,
    expected_profile: str,
) -> ProfileRecommendation:
    """Suggest the closest installed Snapmaker base profile, read-only.

    Confidence levels:
    - ``exact``: the expected profile (or a known naming alias) is installed;
    - ``smart``: one strong, unambiguous profile matches family and subtype;
    - ``ambiguous``: multiple plausible profiles are too close to choose safely;
    - ``unavailable``: no sufficiently compatible installed profile was found.
    """
    expected = expected_profile.strip()
    if not expected:
        return ProfileRecommendation("", None, "unavailable")

    if expected.casefold() in {name.casefold() for name in PLA_SILK_BASE_NAMES}:
        # Import here because profile flattening already uses our alias table.
        from .orca_profile import ProfileMaterializationError, resolve_u1_silk_profile

        try:
            profile = resolve_u1_silk_profile(system_dir).stem
        except ProfileMaterializationError:
            return ProfileRecommendation(expected, None, "unavailable")
        return ProfileRecommendation(expected, profile, "exact", (profile,))

    profiles = installed_snapmaker_profiles(system_dir)
    for profile in profiles:
        if _exact_alias(profile, expected):
            return ProfileRecommendation(expected, profile, "exact", (profile,))

    ranked = sorted(
        (
            (_score_candidate(profile, expected), profile)
            for profile in profiles
        ),
        key=lambda item: (-item[0], item[1].casefold()),
    )
    plausible = [(score, profile) for score, profile in ranked if score >= 70]
    if not plausible:
        return ProfileRecommendation(expected, None, "unavailable")

    top_score, top_profile = plausible[0]
    alternatives = tuple(profile for _, profile in plausible[:3])
    if len(plausible) > 1 and top_score - plausible[1][0] < 8:
        return ProfileRecommendation(expected, None, "ambiguous", alternatives)
    return ProfileRecommendation(expected, top_profile, "smart", alternatives)
