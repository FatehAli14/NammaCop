"""100% Offline Intel OpenVINO GenAI FastAPI Sidecar for Namma Cop: Bengaluru Streets.

Runs `openvino_genai.LLMPipeline` strictly on Intel silicon (`device="CPU"`,
targeting AVX2/VNNI on the 12th Gen Intel Core i5-12450HX) inside a FastAPI +
Uvicorn server bound to `127.0.0.1:8765`, keeping the NVIDIA RTX 3050 6GB GPU
completely free for Godot 4 Forward+ 3D rendering.

Hard Offline Rule:
- NEVER imports or calls any cloud LLM or vision APIs anywhere.
- Falls back deterministically to a rich Bengaluru persona engine for both
  `cop` (Constable Vikram) and `civilian` (Aarav) roles whenever local OpenVINO
  IR weights (`./models/Qwen2.5-1.5B-Instruct-int4-ov`) or `openvino_genai` are
  absent.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
import uvicorn

ANGER_DELTA_MIN = -25
ANGER_DELTA_MAX = 35
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
CPU_DEVICE = "CPU"
MODEL_SUBPATH = Path("models") / "Qwen2.5-1.5B-Instruct-int4-ov"


def clamp_anger_delta(value: Any) -> int:
    """Clamp an anger delta strictly into [-25, +35]."""
    try:
        numeric = int(round(float(value)))
    except (TypeError, ValueError):
        numeric = 0
    return max(ANGER_DELTA_MIN, min(ANGER_DELTA_MAX, numeric))


def clamp_anger(value: Any) -> int:
    """Clamp current anger level into [0, 100]."""
    try:
        numeric = int(round(float(value)))
    except (TypeError, ValueError):
        numeric = 60
    return max(0, min(100, numeric))


def normalize_role(role: str | None) -> Literal["cop", "civilian"]:
    """Normalize incoming player role to 'cop' or 'civilian'."""
    raw = (role or "").strip().lower()
    if any(token in raw for token in ("civilian", "aarav", "citizen", "samaritan")):
        return "civilian"
    return "cop"


def resolve_model_dir(explicit_dir: str | Path | None = None) -> Path:
    """Resolve OpenVINO INT4 model directory relative to ai_backend or project root."""
    if explicit_dir:
        return Path(explicit_dir)

    env_dir = os.environ.get("NAMMACOP_MODEL_DIR", "").strip()
    if env_dir:
        return Path(env_dir)

    backend_dir = Path(__file__).resolve().parent
    project_root = backend_dir.parent
    candidates = [
        backend_dir / MODEL_SUBPATH,
        Path.cwd() / MODEL_SUBPATH,
        project_root / MODEL_SUBPATH,
    ]
    for candidate in candidates:
        if candidate.is_dir() and any(candidate.glob("*.xml")):
            return candidate
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return candidates[0]


# ---------------------------------------------------------------------------
# Pydantic Request / Response Contracts
# ---------------------------------------------------------------------------


class _LLMDialoguePayload(BaseModel):
    """Schema enforced on OpenVINO GenAI JSON output."""

    dialogue: str = Field(
        ...,
        min_length=1,
        description="Short 1-2 sentence reply in authentic Bengaluru English / Tanglish.",
    )
    anger_delta: int = Field(
        default=0,
        ge=ANGER_DELTA_MIN,
        le=ANGER_DELTA_MAX,
        description="Change in NPC anger clamped to [-25, +35].",
    )
    is_genuine_emergency: bool = Field(
        default=False,
        description="True only for a verifiable medical or life-threatening emergency.",
    )

    @field_validator("dialogue", mode="before")
    @classmethod
    def _clean_dialogue(cls, value: Any) -> str:
        text = str(value or "").strip()
        return text or "Ayyo saar, one minute please, listen to me!"

    @field_validator("anger_delta", mode="before")
    @classmethod
    def _clamp_delta(cls, value: Any) -> int:
        return clamp_anger_delta(value)


class RespondRequest(BaseModel):
    """Input payload for POST /respond."""

    persona: str = Field(..., min_length=1, description="NPC persona identifier or label.")
    role: str = Field(default="cop", description="Player character role: 'cop' or 'civilian'.")
    violation: str = Field(default="", description="Violation or encounter context.")
    current_anger: int = Field(default=60, description="Current NPC anger meter (0-100).")
    player_reply: str = Field(default="", description="Player dialogue or action line.")
    history: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Recent conversation turns.",
    )

    @field_validator("current_anger", mode="before")
    @classmethod
    def _clamp_current_anger(cls, value: Any) -> int:
        return clamp_anger(value)


class RespondResult(BaseModel):
    """Strict JSON output returned by POST /respond."""

    dialogue: str
    anger_delta: int = Field(..., ge=ANGER_DELTA_MIN, le=ANGER_DELTA_MAX)
    is_genuine_emergency: bool = False
    latency_ms: float
    backend: str
    device: str = CPU_DEVICE


class OpeningRequest(BaseModel):
    """Input payload for POST /opening."""

    persona: str = Field(..., min_length=1)
    role: str = Field(default="cop")
    violation: str = Field(default="")


class OpeningResult(BaseModel):
    """Encounter opening line returned by POST /opening."""

    dialogue: str
    anger_delta: int = 0
    is_genuine_emergency: bool = False
    latency_ms: float
    backend: str
    device: str = CPU_DEVICE


class HealthResult(BaseModel):
    """Health and OpenVINO telemetry returned by GET /health."""

    status: str = "ok"
    backend: str
    device: str = CPU_DEVICE
    using_openvino: bool
    model_loaded: bool
    model_dir: str


# ---------------------------------------------------------------------------
# Bengaluru Persona Catalogs (Cop & Civilian Roles)
# ---------------------------------------------------------------------------

_COP_OPENINGS: dict[str, dict[str, list[str]]] = {
    "ramesh_auto": {
        "red_light": [
            "Ayyo saar, signal just turned yellow when my front wheel crossed! Silk Board timer jumps too fast, saar!",
            "Saar please saar, two BMTC buses were tailgating me—if I braked hard, my auto would flip in this rain!",
        ],
        "wrong_side": [
            "Only 50 meters wrong-side saar, Central Silk Board U-turn takes 25 minutes!",
            "Saar meter is running and passenger is shouting, I only took the service road shortcut!",
        ],
        "default": [
            "Ayyo saar, morning first savari itself you whistled at me! What mistake did I make, saar?",
            "Saar please adjust maadi, diesel price is high and monsoon rain is spoiling whole business!",
        ],
    },
    "karthik_it": {
        "red_light": [
            "Bro, I swear it was amber when I entered the box! I have a P1 production standup at EcoSpace in 10 minutes!",
            "Sir, my sprint lead is already pinging on Slack—that Silk Board signal flipped straight to red!",
        ],
        "no_helmet": [
            "Bro, my helmet strap snapped near Agara flyover! Just reaching Bellandur campus, please cut some slack.",
            "Sir, I kept my helmet in the boot because of the drizzle—sorry, my laptop bag took the space!",
        ],
        "wrong_side": [
            "Bro, Google Maps routed me through this service lane! Outer Ring Road is dark red right now!",
            "Sir, I missed the HSR Sector 2 flyover ramp by 10 feet, reversing here is impossible!",
        ],
        "default": [
            "Bro, please be quick—I have a client deployment call at EcoSpace and my phone is at 8%!",
            "Sir, look at my tech park ID badge—I always follow rules, just running super late!",
        ],
    },
    "imran_delivery": {
        "red_light": [
            "Saar please, 10-minute delivery timer is blinking red! Customer will give 1-star and penalty cuts my payout!",
            "Ayyo saar, hot biryani order from Koramangala—if this signal eats 4 minutes, app cancels my bonus!",
        ],
        "no_helmet": [
            "Saar, visor fogged up completely in the rain, I took the helmet off for two seconds to wipe!",
            "Sorry saar, strap broke near Madiwala checkpost—I am riding slowly on the left edge only!",
        ],
        "wrong_side": [
            "Saar customer pin is right across the median! Silk Board loop adds 3 km and the food gets cold!",
            "Please saar, delivery bag is leaking in rain, I only came 30 meters on the side strip!",
        ],
        "default": [
            "Saar please don't hold my scooter, three back-to-back orders are waiting on my app!",
            "Ayyo saar, daily target is 28 deliveries—one challan wipes out my whole day's petrol money!",
        ],
    },
    "emergency_medical": {
        "default": [
            "Officer, please! I am Dr. Ananya on trauma call at St. John's Hospital—patient is critical in ICU, check my badge!",
            "Sir please don't delay us! My mother has acute chest pain—we have St. John's Hospital admission papers right here!",
        ],
    },
    "ambulance_blocker": {
        "default": [
            "Ayyo saar, I hear the ambulance siren behind me, I know! Where do I pull over—left lane is jammed with autos!",
            "Wait saar, don't blow whistle at me alone! The bus ahead isn't moving, how can I clear the Silk Board lane?",
        ],
    },
    "jaywalker": {
        "default": [
            "Ayyo saar, my 500D BMTC bus was leaving the Silk Board stop—I just sprinted across for two seconds!",
            "Sorry saar! The footpath near HSR corner is dug up and flooded, so I stepped onto the road!",
        ],
    },
    "suresh_cab": {
        "default": [
            "Saar, airport drop passenger in the back is shouting about missing Kempegowda flight! Signal changed suddenly!",
            "Saar, 14 hours on steering in Bengaluru rain—my cab rating drops if this Silk Board jam holds us!",
        ],
    },
    "generic_cop": {
        "default": [
            "Ayyo saar, why whistle at me? Half the Silk Board junction is doing the same thing in this rain!",
            "Good afternoon officer, what happened? Visibility in this drizzle is terrible today!",
        ],
    },
}

_CIVILIAN_OPENINGS: dict[str, dict[str, list[str]]] = {
    "commuter_fight": {
        "default": [
            "Hey! Look what this idiot did—he scraped my bumper right at Silk Board turn and won't even say sorry!",
            "Bro stay out of this unless you saw it! This guy cut across without indicator in the rain!",
        ],
    },
    "chai_vendor": {
        "default": [
            "Bisi bisi masala chai, filter kaapi ready ide saar! Come out of the drizzle—Silk Board jam won't clear for 20 minutes!",
            "Namaskara Aarav! Rough traffic outside today no? One hot cardamom chai or ginger tea to calm the mood?",
        ],
    },
    "violator_confrontation": {
        "default": [
            "Hey bro, why are you pointing your phone camera at me?! Mind your own business—everyone uses this wrong-side strip!",
            "Oi! Don't click photos for Public Eye app! I'm only taking a 40-meter shortcut near Indiranagar!",
        ],
    },
    "traffic_cop": {
        "default": [
            "Excuse me, young man! Why are you crossing Silk Board carriageway outside the zebra line in moving traffic?",
            "Hey boss, step back onto the footpath! Do you know how risky jaywalking is near this flyover ramp?",
        ],
    },
    "generic_civilian": {
        "default": [
            "Ayyo bro, this Bengaluru rain plus Silk Board bottleneck is testing everyone's patience today!",
            "Hey Aarav, careful near the kerb—autos are splashing water everywhere!",
        ],
    },
}

# Bucket replies keyed by (persona_key -> tone_bucket -> list[str])
_COP_OFFLINE_REPLIES: dict[str, dict[str, list[str]]] = {
    "ramesh_auto": {
        "empathy": [
            "Thank you saar, very kind of you! True, Silk Board rain makes braking tough—I will follow signal properly.",
            "Ok saar, you understand auto driver's kashta! Give me a warning or small digital receipt, I won't repeat.",
        ],
        "calm_procedural": [
            "Sari saar, ok ok, I will park properly on the left. Scan QR for e-challan, I'll pay via UPI.",
            "Ok saar, my DL and auto permit are valid in DigiLocker. Issue official receipt, no problem.",
        ],
        "challan_accept": [
            "Sari saar, you spoke respectfully so I won't argue. Send the Rs.500 e-challan on UPI, I will clear it.",
            "Ok saar, fair enough—my mistake at Silk Board. Print the digital challan, I'll follow rules.",
        ],
        "challan_protest": [
            "Ayyo saar, Rs.500 challan in this heavy rain?! Half my day's meter collection is gone!",
            "Saar don't put heavy fine just like that! At least explain nicely—Rs.500 is too steep for auto!",
        ],
        "let_go": [
            "Romba thanks saar! You saved my day's earnings—I promise I'll stop cleanly at every signal!",
            "Thank you saar, God bless! Pulling out slowly with indicator on, won't break the rule again!",
        ],
        "fake_excuse_called_out": [
            "Haan saar, ok sorry—I exaggerated about the bus behind me. My mistake rushing the signal.",
            "Ok saar caught me—passenger wasn't shouting, I just tried to beat the red timer. Won't repeat!",
        ],
        "aggressive": [
            "Why shouting at auto driver like this, saar?! Speak properly—I am also working hard, not a thief!",
            "Don't threaten to seize my auto, saar! Everyone jumps Silk Board yellow, why target only me?!",
        ],
        "neutral": [
            "Saar please tell clearly what I should do—meter is running and traffic is piling up behind us.",
            "Ok saar, I am listening, just make it fast because rain is getting heavier.",
        ],
    },
    "karthik_it": {
        "empathy": [
            "Appreciate you being chill about this, officer. Yeah, Silk Board jam stresses everyone out—I'll be careful.",
            "Thanks for understanding, bro. I'll ping my team I'm delayed rather than jumping signals.",
        ],
        "calm_procedural": [
            "Sure officer, pulling into the service bay now. Here is my DigiLocker RC and DL—send the e-challan link.",
            "Fair enough, sir. No argument—process the digital challan and I'll pay via UPI right away.",
        ],
        "challan_accept": [
            "Got it, officer. You handled it professionally—I'll pay the Rs.500 e-challan online and drive safely.",
            "Fair call, sir. Sending the UPI payment for the challan now—thanks for keeping it polite.",
        ],
        "challan_protest": [
            "Come on sir, Rs.500 straight away without checking the junction timer? That's pretty harsh!",
            "Bro, I'm a daily commuter here—at least give a warning before slapping a Rs.500 ticket!",
        ],
        "let_go": [
            "Thanks a ton, officer! Lifesaver—I'll stick to lane discipline all the way to EcoSpace!",
            "Appreciate the warning, sir! Won't risk an amber light again, have a safe shift!",
        ],
        "fake_excuse_called_out": [
            "Okay, fair point—my standup can wait five minutes. I shouldn't have blamed Google Maps or Slack.",
            "Alright, busted—the timer was already red when I crossed. My bad, officer.",
        ],
        "aggressive": [
            "Hey, watch your tone, officer! I pay taxes for these roads—don't talk down to me like that!",
            "Are you seriously threatening to impound my vehicle over a borderline light?! Show me the camera footage!",
        ],
        "neutral": [
            "Look sir, I'm cooperative—just let me know if it's a warning or an e-challan so I can get to Bellandur.",
            "Yeah officer, I hear you. What's the next step here?",
        ],
    },
    "imran_delivery": {
        "empathy": [
            "Thank you saar! Nobody thinks about delivery riders in monsoon rain—I'll ride carefully from now.",
            "Shukriya saar, really kind of you. I know speed isn't worth an accident, I'll slow down.",
        ],
        "calm_procedural": [
            "Ok saar, parking my scooter beside the kerb. Here is my DL and app ID—issue digital challan if needed.",
            "Ji saar, I'm cooperating. Please check my papers quickly so the customer's food doesn't spoil.",
        ],
        "challan_accept": [
            "Sari saar, since you spoke calmly I accept my fault. I'll clear the Rs.500 e-challan after this shift.",
            "Ok saar, fair enough—rules are rules. Send the digital receipt, I'll pay via UPI.",
        ],
        "challan_protest": [
            "Ayyo saar, Rs.500 fine means two days of petrol gone! Please don't cut such a big challan!",
            "Saar please have mercy—I earn Rs.35 per order, Rs.500 penalty breaks my back!",
        ],
        "let_go": [
            "Bahut shukriya saar! You saved my whole day's income—I'll wear my helmet properly and stop at red!",
            "Thank you saar! Driving slowly in the left lane now, I won't repeat this mistake!",
        ],
        "fake_excuse_called_out": [
            "Sorry saar, you caught me—I saw the gap and tried to beat the app timer. Won't do wrong-side again.",
            "Haan saar, my mistake—rain isn't an excuse to jump the signal. I'll wait properly next time.",
        ],
        "aggressive": [
            "Saar don't yell and grab my keys! We work 12 hours in rain—speak with respect!",
            "Why threatening jail and impound for a delivery bike, saar?! Talk properly!",
        ],
        "neutral": [
            "Please tell me fast saar, the customer is calling continuously on my headset.",
            "Yes saar, I'm standing right here on the side. What should I do?",
        ],
    },
    "emergency_medical": {
        "empathy": [
            "Thank you so much, officer! Look, here is the St. John's Hospital ICU slip and my doctor ID—please clear the junction!",
            "God bless you, officer! Every second matters right now—thank you for helping us reach St. John's!",
        ],
        "calm_procedural": [
            "Here is my St. John's Hospital badge and patient referral right on my phone—please wave us through!",
            "Yes officer, verifying immediately—patient's ECG report is right here, please give us green corridor!",
        ],
        "let_go": [
            "Thank you, officer! Rushing straight to St. John's casualty now—you may have saved a life today!",
            "Deeply grateful, sir! Turning hazards on and heading straight to the ER!",
        ],
        "challan_accept": [
            "Fine, mail the e-challan later if you must, just please let us reach St. John's ICU right now!",
            "Send whatever digital notice to my plate number, officer—just don't hold a trauma patient here!",
        ],
        "challan_protest": [
            "Are you seriously talking about a Rs.500 ticket while a patient is crashing?! Check the hospital slip!",
            "Officer, look at the patient in the back—we don't have time for challans right now!",
        ],
        "fake_excuse_called_out": [
            "I am NOT faking! Look at my St. John's Hospital ID and the referral message right here—please verify!",
            "How dare you call a cardiac emergency a fake story?! Look at the ECG sheet!",
        ],
        "aggressive": [
            "If anything happens to this patient because you blocked us at Silk Board, you are responsible!",
            "Stop shouting and look at the medical papers! You are delaying an emergency vehicle!",
        ],
        "neutral": [
            "Please officer, verify my hospital ID quickly and let us pass to St. John's!",
            "Every second counts right now, sir—please check the emergency proof and clear our lane!",
        ],
    },
    "ambulance_blocker": {
        "clear_corridor": [
            "Ok saar, ok! Moving left onto the shoulder right now—blinking hazard lights, ambulance can pass cleanly!",
            "Got it officer! Tucking my bumper tight against the kerb—go ahead, ambulance is clear behind me!",
        ],
        "empathy": [
            "Sorry saar, I panicked with the siren! Thanks for guiding me—sliding into the left gap right now!",
            "Understood officer, you're right—someone's life depends on those seconds. Pulling aside immediately!",
        ],
        "calm_procedural": [
            "Yes saar, following your hand signal—inching forward and angling left to open the Silk Board lane!",
            "Right away officer, clearing the center lane so the ambulance gets the green corridor!",
        ],
        "aggressive": [
            "Don't bang on my window, saar! Where do you want me to fly—there's a scooter right on my left!",
            "Shouting won't teleport the cars ahead, officer! Give me space to turn and don't threaten me!",
        ],
        "challan_protest": [
            "Ayyo saar, you're giving me a Rs.500 challan when I'm stuck in Silk Board gridlock?! Guide traffic first!",
            "I wasn't blocking intentionally, saar! Don't fine me while I'm trying to move aside!",
        ],
        "neutral": [
            "Tell me which gap to take, saar! Left side or ahead past the stop line—I'll move right away!",
            "I hear the siren, officer—wave the scooter beside me so I can pull out of the ambulance path!",
        ],
    },
    "jaywalker": {
        "empathy": [
            "True saar, Silk Board buses come fast around that blind curve. Thank you for warning me kindly—using zebra line!",
            "Yes saar, my mistake in the rain. Won't risk my life crossing mid-road again!",
        ],
        "calm_procedural": [
            "Ok saar, stepping back onto the footpath right now. I'll wait for the pedestrian green signal.",
            "Sorry officer, walking straight to the zebra crossing near the bus stop.",
        ],
        "let_go": [
            "Thank you saar! Waiting at the zebra crossing now—have a good duty!",
            "Thanks for only giving a warning, officer! Safe crossing from now on!",
        ],
        "aggressive": [
            "Ayyo saar, why yelling at pedestrians?! Fix the broken footpath first before scolding citizens!",
            "Don't threaten lockup just for crossing the street, saar! Half the IT crowd crosses here!",
        ],
        "challan_protest": [
            "Rs.500 fine for walking across the road?! Saar I'm just trying to catch my bus!",
            "Pedestrian challan in this rain, saar?! Please just let me get back on the pavement!",
        ],
        "neutral": [
            "Ok saar, I'm stepping back to the kerb—is the pedestrian signal working on this side?",
            "Sorry saar, won't cross here again—just tell me which way the skywalk stairs are.",
        ],
    },
    "suresh_cab": {
        "empathy": [
            "Thank you saar, airport passengers really shout at cabbies non-stop. I'll drive calmly now.",
            "Sari saar, rain + airport rush is tough, I appreciate you understanding.",
        ],
        "calm_procedural": [
            "Ok saar, hazard lights on and parked neatly. Here is my yellow-board badge and DigiLocker RC.",
            "Right saar, issue the e-challan cleanly—I'll clear it via UPI after dropping my passenger.",
        ],
        "challan_accept": [
            "Ok saar, fair enough—my mistake. Print the digital challan and I'll pay via UPI.",
        ],
        "challan_protest": [
            "Ayyo saar, Rs.500 goes straight out of my cab rent! Please reduce or give warning!",
        ],
        "let_go": [
            "Romba thanks saar! Keeping smooth speed all the way to Kempegowda Airport!",
        ],
        "fake_excuse_called_out": [
            "Sorry saar, airport flight still has time—I shouldn't have jumped the signal.",
        ],
        "aggressive": [
            "Saar don't insult cab drivers! I've driven 14 hours straight—speak with basic courtesy!",
        ],
        "neutral": [
            "Please let me know fast saar, passenger is checking the clock in the back seat.",
        ],
    },
    "generic_cop": {
        "empathy": [
            "Thank you for understanding, officer. Monsoon traffic at Silk Board gets messy—I'll be careful.",
        ],
        "calm_procedural": [
            "Sure officer, pulling over properly. Tell me what documents you want to verify.",
        ],
        "challan_accept": [
            "Fair enough, officer. I accept the digital challan and will pay via UPI.",
        ],
        "challan_protest": [
            "Ayyo saar, Rs.500 is too steep for a small slip in heavy rain!",
        ],
        "let_go": [
            "Thank you, officer! Won't repeat this mistake—safe duty ahead!",
        ],
        "fake_excuse_called_out": [
            "Alright officer, my mistake—no excuses, I'll follow the junction rules.",
        ],
        "aggressive": [
            "Hey, don't shout at me like that! Speak respectfully and do your duty properly!",
        ],
        "neutral": [
            "Yes officer, I pulled aside—please tell me what the issue is.",
        ],
    },
}

_CIVILIAN_OFFLINE_REPLIES: dict[str, dict[str, list[str]]] = {
    "commuter_fight": {
        "mediate_calm": [
            "Alright, alright bro... maybe you're right, nobody got hurt. Let's pull aside so Silk Board traffic doesn't freeze.",
            "Okay Aarav, fair point—this rain is making everyone edgy. Fine, I'll settle it calmly without shouting.",
            "Hmm... yeah, blocking the whole Indiranagar lane won't fix a tiny bumper scratch. Let's exchange numbers and move.",
        ],
        "empathy": [
            "Thanks for listening, bro—I've been stuck in ORR traffic for 90 minutes and lost my cool. I'll back off.",
            "You're right man, rough day for both of us. Let's shake on it and clear the road.",
        ],
        "escalate": [
            "Oh, now YOU'RE lecturing me?! Stay out of it before I drag you into this fight too!",
            "Don't take his side and insult me! One more word and we'll settle this right here on the asphalt!",
        ],
        "neutral": [
            "Look bro, if you saw him cut across without indicator, tell him to own up and apologize!",
            "Wait, are you helping calm this down or taking sides? Just look at the scratch on my fender!",
        ],
    },
    "chai_vendor": {
        "friendly_order": [
            "Coming right up, Aarav! Extra ginger and elaichi in hot masala chai—Rs.15 only, keeps the Silk Board blues away!",
            "Ah, hot filter kaapi / bisi chai in this drizzle hits different, no? Here you go, take a breather!",
            "Bisi bisi chai ready! You're doing good work helping folks on the street today—first sip will restore full energy!",
        ],
        "empathy": [
            "True Aarav, monsoon makes commuters crazy out there. Sit under the tarp for two minutes, have some hot chai!",
            "Bless you, magaa—Bengaluru needs more calm citizens like you instead of horns and shouting.",
        ],
        "escalate": [
            "Ayyo saar, why shouting at a roadside tea stall?! I'm boiling milk for ten people, wait two minutes calmly!",
            "If you speak rudely, go stand in the rain! Respect gets extra ginger, anger gets nothing!",
        ],
        "neutral": [
            "Tell me Aarav—masala chai, lemon tea, or strong Davangere filter kaapi today?",
            "Everything's fresh on the stove, boss! Just say what you want and take a calm break.",
        ],
    },
    "violator_confrontation": {
        "public_eye_calm": [
            "Okay bro, okay, lower the phone! Wrong-side wasn't smart in this rain—I'm turning back onto the proper lane right now.",
            "Alright man, fair enough—I don't want a Public Eye challan on my plate. Moving back to the right side, chill!",
        ],
        "public_eye_firm": [
            "Fine! Keep your Public Eye photo—everyone takes shortcuts near Silk Board, why pick on my scooter?!",
            "Hey, don't upload that yet! I'm wearing my helmet properly now, look—I'm turning around!",
        ],
        "escalate": [
            "Delete that photo right now or I'll knock that phone out of your hand! Who made you traffic police?!",
            "Trying to act hero with a camera?! Mind your own business before this gets ugly!",
        ],
        "neutral": [
            "Bro I'm literally going 30 meters to the U-turn—are you actually reporting me on Public Eye?",
            "Look man, traffic ahead is deadlocked. Why are you blocking my handle?",
        ],
    },
    "traffic_cop": {
        "polite_apology": [
            "Good, appreciate the honesty, Aarav. Use the zebra crossing ahead—no fine this time, just stay safe in the rain!",
            "Alright, polite response noted. Walk back to the footpath and wait for pedestrian green—keep Bengaluru safe!",
        ],
        "calm_procedural": [
            "Okay, you're cooperating—step onto the pavement right now and cross only at the striped zebra zone.",
            "Fair enough, just remember BESCOM work doesn't excuse stepping into live Silk Board lanes. Move to the kerb.",
        ],
        "escalate": [
            "Watch your attitude, boss! Arguing with on-duty traffic police while jaywalking earns an instant Rs.500 spot fine!",
            "Don't give me 'everyone does it' excuses! Step onto the footpath immediately or I'm logging your ID!",
        ],
        "neutral": [
            "Don't stand in the middle of the lane explaining—step onto the footpath first, then talk.",
            "Tell me clearly, are you using the zebra crossing or do I need to issue a pedestrian citation?",
        ],
    },
    "generic_civilian": {
        "mediate_calm": [
            "True bro, staying calm is the only way to survive Silk Board rain. Thanks for being decent!",
        ],
        "empathy": [
            "Appreciate that, Aarav! Nice to meet someone helpful in Bengaluru traffic.",
        ],
        "escalate": [
            "Hey, back off! Nobody asked you to shout in my face!",
        ],
        "neutral": [
            "Yeah bro, tell me—everything alright on your end?",
        ],
    },
}


# ---------------------------------------------------------------------------
# Engine Implementation (OpenVINO GenAI CPU + Offline Deterministic Fallback)
# ---------------------------------------------------------------------------


class SidecarAIEngine:
    """Thread-safe OpenVINO GenAI CPU dialogue engine with offline persona fallback."""

    def __init__(self, model_dir: Path | None = None) -> None:
        self.model_dir: Path = resolve_model_dir(model_dir)
        self.device: str = CPU_DEVICE
        self.using_openvino: bool = False
        self.backend_label: str = "Offline Persona Engine"
        self.pipeline: Any = None
        self._ov_genai: Any = None
        self._infer_lock = threading.Lock()
        self._initialize_openvino()

    def _initialize_openvino(self) -> None:
        """Load openvino_genai.LLMPipeline on CPU if package and IR weights exist."""
        has_ir_weights = self.model_dir.is_dir() and any(self.model_dir.glob("*.xml"))
        if not has_ir_weights:
            return

        try:
            import openvino_genai as ov_genai  # type: ignore
        except Exception:
            return

        try:
            self.pipeline = ov_genai.LLMPipeline(str(self.model_dir), device=CPU_DEVICE)
            self._ov_genai = ov_genai
            self.using_openvino = True
            self.backend_label = "Intel OpenVINO GenAI"
        except Exception:
            self.pipeline = None
            self._ov_genai = None
            self.using_openvino = False
            self.backend_label = "Offline Persona Engine"

    # -----------------------------------------------------------------------
    # Public Sync Methods (dispatched via asyncio.to_thread from FastAPI)
    # -----------------------------------------------------------------------

    def get_opening(self, persona: str, role: str, violation: str) -> OpeningResult:
        """Return an authentic encounter opening line for Cop or Civilian role."""
        start = time.perf_counter()
        norm_role = normalize_role(role)
        persona_key = self._classify_persona(persona, norm_role, violation)
        vkey = self._classify_violation(violation)

        catalog = _CIVILIAN_OPENINGS if norm_role == "civilian" else _COP_OPENINGS
        default_key = "generic_civilian" if norm_role == "civilian" else "generic_cop"
        persona_lines = catalog.get(persona_key, catalog[default_key])
        options = persona_lines.get(vkey, persona_lines["default"])
        dialogue = self._pick_variant(
            options,
            seed_text=f"opening|{norm_role}|{persona}|{violation}",
            turn_index=0,
        )
        is_emergency = self._is_genuine_emergency_context(norm_role, persona_key, persona, violation)
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)

        return OpeningResult(
            dialogue=dialogue,
            anger_delta=0,
            is_genuine_emergency=is_emergency,
            latency_ms=latency_ms,
            backend="Offline Persona Engine",
            device=self.device,
        )

    def respond(self, req: RespondRequest) -> RespondResult:
        """Generate a strict JSON-compatible NPC response synchronously."""
        start = time.perf_counter()
        norm_role = normalize_role(req.role)
        current_anger = clamp_anger(req.current_anger)

        parsed: _LLMDialoguePayload | None = None
        used_backend = "Offline Persona Engine"

        if self.using_openvino and self.pipeline is not None:
            try:
                parsed = self._infer_with_openvino(
                    persona=req.persona,
                    role=norm_role,
                    violation=req.violation,
                    current_anger=current_anger,
                    player_reply=req.player_reply,
                    history=req.history,
                )
                used_backend = "Intel OpenVINO GenAI"
            except Exception:
                parsed = None

        if parsed is None:
            parsed = self._respond_offline(
                persona=req.persona,
                role=norm_role,
                violation=req.violation,
                current_anger=current_anger,
                player_reply=req.player_reply,
                history=req.history,
            )
            used_backend = "Offline Persona Engine"

        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        return RespondResult(
            dialogue=parsed.dialogue,
            anger_delta=clamp_anger_delta(parsed.anger_delta),
            is_genuine_emergency=bool(parsed.is_genuine_emergency),
            latency_ms=latency_ms,
            backend=used_backend,
            device=self.device,
        )

    # -----------------------------------------------------------------------
    # Local Intel OpenVINO GenAI CPU Inference
    # -----------------------------------------------------------------------

    def _build_chatml_prompt(
        self,
        persona: str,
        role: Literal["cop", "civilian"],
        violation: str,
        current_anger: int,
        player_reply: str,
        history: list[dict[str, Any]] | None = None,
    ) -> str:
        if role == "civilian":
            role_context = (
                "You are roleplaying a Bengaluru NPC interacting with Aarav (a civilian player) "
                "near Silk Board / Indiranagar during monsoon drizzle.\n"
                "Situations may include: a heated commuter fender-bender argument Aarav is mediating, "
                "a Darshini chai vendor serving hot chai/kaapi, a wrong-side rider confronted via "
                "the Public Eye camera app, or a Bengaluru Traffic Police constable questioning Aarav "
                "about jaywalking."
            )
            speaker_tag = "Aarav"
            default_player_line = "Hey, let's talk calmly about this."
        else:
            role_context = (
                "You are roleplaying a Bengaluru road user or pedestrian pulled over or spoken to by "
                "Constable Vikram (Bengaluru Traffic Police) at Silk Board / HSR junction during "
                "monsoon drizzle.\n"
                "Situations may include: Auto driver Ramesh, IT commuter Karthik, Delivery rider "
                "Imran, Dr. Ananya rushing a critical patient to St. John's ICU, an ambulance-blocking "
                "driver needing to clear the green corridor, or a jaywalking pedestrian."
            )
            speaker_tag = "Constable"
            default_player_line = "Please pull over calmly and explain what happened."

        system_msg = (
            f"{role_context}\n"
            f"NPC Persona: {persona}\n"
            f"Situation / Violation: {violation or 'Silk Board junction encounter'}\n"
            f"Current Anger (0-100): {current_anger}\n\n"
            "Rules:\n"
            "1. Reply in 1-2 short, authentic sentences of Bengaluru English / Tanglish "
            "(e.g., 'saar', 'ayyo', 'bro', 'adjust maadi', 'Silk Board', 'EcoSpace', 'bisi chai').\n"
            "2. Respond ONLY as a single JSON object with keys:\n"
            '   - "dialogue": string (your spoken line)\n'
            '   - "anger_delta": integer in [-25, 35] '
            "(calm/polite/empathetic -> -25 to -10; neutral/procedural -> -5 to +10; "
            "rude/threatening/escalating -> +15 to +35)\n"
            '   - "is_genuine_emergency": boolean (true ONLY if genuine medical/hospital emergency)\n'
        )
        chunks = [f"<|im_start|>system\n{system_msg}<|im_end|>"]

        for entry in (history or [])[-4:]:
            entry_role = str(entry.get("role", "")).lower()
            text = str(
                entry.get("text") or entry.get("content") or entry.get("dialogue") or ""
            ).strip()
            if not text:
                continue
            chat_role = (
                "assistant"
                if entry_role in ("assistant", "npc", "commuter", "driver", "vendor")
                else "user"
            )
            chunks.append(f"<|im_start|>{chat_role}\n{text}<|im_end|>")

        reply_clean = (player_reply or "").strip() or default_player_line
        chunks.append(f"<|im_start|>user\n{speaker_tag}: {reply_clean}<|im_end|>")
        chunks.append("<|im_start|>assistant\n")
        return "\n".join(chunks)

    def _make_generation_config(self, with_structured: bool) -> Any:
        ov = self._ov_genai
        config = ov.GenerationConfig()
        config.max_new_tokens = 140
        config.temperature = 0.55
        config.do_sample = True
        config.top_p = 0.9

        if with_structured:
            so_cls = getattr(ov, "StructuredOutputConfig", None)
            if so_cls is not None:
                schema_str = json.dumps(_LLMDialoguePayload.model_json_schema())
                structured_cfg = None
                for factory in (
                    lambda: so_cls.from_pydantic(_LLMDialoguePayload),
                    lambda: so_cls(json_schema=schema_str),
                    lambda: so_cls(schema_str),
                ):
                    try:
                        structured_cfg = factory()
                        break
                    except Exception:
                        continue
                if structured_cfg is not None:
                    config.structured_output_config = structured_cfg
        return config

    def _infer_with_openvino(
        self,
        persona: str,
        role: Literal["cop", "civilian"],
        violation: str,
        current_anger: int,
        player_reply: str,
        history: list[dict[str, Any]] | None = None,
    ) -> _LLMDialoguePayload:
        prompt = self._build_chatml_prompt(
            persona=persona,
            role=role,
            violation=violation,
            current_anger=current_anger,
            player_reply=player_reply,
            history=history,
        )

        with self._infer_lock:
            raw_output: Any = None
            try:
                cfg = self._make_generation_config(with_structured=True)
                raw_output = self.pipeline.generate(prompt, cfg)
            except Exception:
                cfg = self._make_generation_config(with_structured=False)
                raw_output = self.pipeline.generate(prompt, cfg)

        if hasattr(raw_output, "texts") and raw_output.texts:
            raw_text = str(raw_output.texts[0])
        else:
            raw_text = str(raw_output)

        return self._parse_llm_json(
            raw_text=raw_text,
            role=role,
            persona=persona,
            violation=violation,
        )

    @staticmethod
    def _try_load_json_dict(text: str) -> dict[str, Any] | None:
        if not text:
            return None
        for candidate in (text, re.sub(r",\s*}", "}", text)):
            try:
                loaded = json.loads(candidate)
                if isinstance(loaded, dict):
                    return loaded
            except json.JSONDecodeError:
                continue
        return None

    @staticmethod
    def _extract_fields_via_regex(text: str) -> dict[str, Any] | None:
        dialogue_match = re.search(
            r'"dialogue"\s*:\s*"((?:[^"\\]|\\.)*)"',
            text,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if not dialogue_match:
            return None

        raw_dialogue = dialogue_match.group(1)
        try:
            dialogue = json.loads(f'"{raw_dialogue}"')
        except json.JSONDecodeError:
            dialogue = raw_dialogue.replace('\\"', '"').replace("\\n", " ").strip()

        delta_match = re.search(
            r'"anger_delta"\s*:\s*([+-]?\d+(?:\.\d+)?)',
            text,
            flags=re.IGNORECASE,
        )
        anger_delta = clamp_anger_delta(delta_match.group(1)) if delta_match else 0

        emerg_match = re.search(
            r'"is_genuine_emergency"\s*:\s*(true|false)',
            text,
            flags=re.IGNORECASE,
        )
        is_emergency = emerg_match.group(1).lower() == "true" if emerg_match else False

        return {
            "dialogue": dialogue,
            "anger_delta": anger_delta,
            "is_genuine_emergency": is_emergency,
        }

    @classmethod
    def _parse_llm_json(
        cls,
        raw_text: str,
        role: Literal["cop", "civilian"],
        persona: str,
        violation: str,
    ) -> _LLMDialoguePayload:
        cleaned = (raw_text or "").strip()
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)

        candidate = cls._try_load_json_dict(cleaned)
        if candidate is None:
            for match in re.finditer(r"\{.*?\}", cleaned, flags=re.DOTALL):
                candidate = cls._try_load_json_dict(match.group(0))
                if candidate is not None:
                    break
        if candidate is None:
            greedy = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
            if greedy:
                candidate = cls._try_load_json_dict(greedy.group(0))
        if candidate is None:
            candidate = cls._extract_fields_via_regex(cleaned)
        if candidate is None:
            raise ValueError(f"Could not extract JSON from OpenVINO output: {cleaned[:140]}")

        persona_key = cls._classify_persona(persona, role, violation)
        if cls._is_genuine_emergency_context(role, persona_key, persona, violation):
            candidate["is_genuine_emergency"] = True
        else:
            candidate.setdefault("is_genuine_emergency", False)
        candidate.setdefault("anger_delta", 0)

        return _LLMDialoguePayload.model_validate(candidate)

    # -----------------------------------------------------------------------
    # Deterministic Offline Bengaluru Persona Fallback (Cop & Civilian)
    # -----------------------------------------------------------------------

    def _respond_offline(
        self,
        persona: str,
        role: Literal["cop", "civilian"],
        violation: str,
        current_anger: int,
        player_reply: str,
        history: list[dict[str, Any]] | None = None,
    ) -> _LLMDialoguePayload:
        persona_key = self._classify_persona(persona, role, violation)
        text = (player_reply or "").lower().strip()
        turn_index = len(history or [])

        if role == "civilian":
            return self._respond_offline_civilian(
                persona_key=persona_key,
                persona=persona,
                violation=violation,
                current_anger=current_anger,
                text=text,
                turn_index=turn_index,
            )
        return self._respond_offline_cop(
            persona_key=persona_key,
            persona=persona,
            violation=violation,
            current_anger=current_anger,
            text=text,
            turn_index=turn_index,
        )

    def _respond_offline_cop(
        self,
        persona_key: str,
        persona: str,
        violation: str,
        current_anger: int,
        text: str,
        turn_index: int,
    ) -> _LLMDialoguePayload:
        is_emergency = self._is_genuine_emergency_context("cop", persona_key, persona, violation)

        calm_hits = self._count_keywords(
            text,
            (
                "calm", "please", "sir", "madam", "ma'am", "anna", "akka",
                "kindly", "request", "pull over", "slowly", "cooperate",
                "relax", "listen", "bro", "boss", "safe", "safety", "respect",
                "politely", "explain", "steady", "aside", "left",
            ),
        )
        empathy_hits = self._count_keywords(
            text,
            (
                "understand", "sorry", "tough", "rain", "monsoon", "stress",
                "help", "assist", "careful", "hurry", "late", "be safe",
                "appreciate", "no worries", "mercy", "family", "panic",
            ),
        )
        let_go_hits = self._count_keywords(
            text,
            (
                "let go", "let you go", "warning", "this time", "go ahead",
                "move on", "pass through", "clear the lane", "drive safely",
                "footpath", "zebra",
            ),
        )
        corridor_hits = self._count_keywords(
            text,
            (
                "ambulance", "siren", "corridor", "clear", "move", "shoulder",
                "gap", "left lane", "pull aside", "give way", "life",
            ),
        )
        emergency_hits = self._count_keywords(
            text,
            (
                "emergency", "hospital", "icu", "doctor", "medical", "patient",
                "ambulance", "mother", "father", "mom", "dad", "proof",
                "verify", "check", "escort", "clear", "pass", "st. john", "manipal",
                "badge", "slip", "ecg",
            ),
        )
        challan_hits = self._count_keywords(
            text,
            (
                "challan", "e-challan", "receipt", "ticket", "500", "rs.500",
                "penalty", "digital notice", "upi", "qr",
            ),
        )
        procedural_hits = self._count_keywords(
            text,
            (
                "digital", "paytm", "official", "rule", "rules", "signal",
                "helmet", "license", "dl", "rc", "document", "documents",
                "notice", "paper", "side", "digilocker", "law", "zebra",
            ),
        )
        excuse_callout_hits = self._count_keywords(
            text,
            (
                "excuse", "excuses", "fake", "not an emergency", "not emergency",
                "everyone says", "story", "stories", "no excuse", "pretend",
            ),
        )
        aggressive_hits = self._count_keywords(
            text,
            (
                "stupid", "idiot", "shut up", "nonsense", "liar", "lying",
                "arrest", "jail", "lockup", "seize", "impound", "tow",
                "confiscate", "bribe", "cash", "pocket", "double fine",
                "max fine", "heavy fine", "shout", "yell", "step out",
                "get out", "don't talk", "lesson", "fine you", "strict",
                "harsh", "threaten", "shut", "move it", "get moving",
            ),
        )
        if (
            re.search(r"\bfine\b", text)
            and aggressive_hits == 0
            and procedural_hits == 0
            and calm_hits == 0
            and let_go_hits == 0
            and challan_hits == 0
        ):
            aggressive_hits += 1

        if is_emergency:
            if excuse_callout_hits > 0 and emergency_hits == 0:
                tone_bucket, delta = "fake_excuse_called_out", 28
            elif aggressive_hits > 0 and emergency_hits == 0 and let_go_hits == 0:
                tone_bucket, delta = "aggressive", 26 + min(9, aggressive_hits * 4)
            elif let_go_hits > 0:
                tone_bucket, delta = "let_go", -25
            elif emergency_hits > 0 or empathy_hits > 0 or calm_hits > 0:
                if challan_hits > 0 and emergency_hits == 0 and empathy_hits == 0:
                    tone_bucket = "challan_accept" if calm_hits > 0 else "challan_protest"
                    delta = 6 if calm_hits > 0 else 14
                else:
                    tone_bucket = "empathy" if (emergency_hits > 0 or empathy_hits > 0) else "calm_procedural"
                    delta = -25 if (emergency_hits > 0 and (calm_hits + empathy_hits) > 0) else -18
            elif challan_hits > 0:
                tone_bucket, delta = "challan_protest", 15
            else:
                tone_bucket, delta = "neutral", 10 if procedural_hits > 0 else 12
        elif persona_key == "ambulance_blocker":
            if aggressive_hits > 0 and aggressive_hits >= (calm_hits + empathy_hits):
                tone_bucket = "aggressive"
                delta = 22 + min(10, aggressive_hits * 4)
            elif challan_hits > 0 and corridor_hits == 0:
                tone_bucket, delta = "challan_protest", 14
            elif corridor_hits > 0 and (calm_hits + empathy_hits) > 0:
                tone_bucket, delta = "clear_corridor", -24
            elif corridor_hits > 0:
                tone_bucket, delta = "clear_corridor", -18
            elif empathy_hits > 0:
                tone_bucket, delta = "empathy", -18
            elif calm_hits > 0 or procedural_hits > 0:
                tone_bucket, delta = "calm_procedural", -14
            else:
                tone_bucket, delta = "neutral", 4
        else:
            if aggressive_hits > 0 and aggressive_hits >= (calm_hits + empathy_hits + let_go_hits):
                tone_bucket = "aggressive"
                base = 20 + min(12, aggressive_hits * 5) + (4 if current_anger >= 70 else 0)
                delta = base - min(6, calm_hits * 3)
            elif let_go_hits > 0 and challan_hits == 0:
                tone_bucket = "let_go"
                delta = -22 if (calm_hits + empathy_hits) > 0 else -18
            elif excuse_callout_hits > 0 and calm_hits == 0 and empathy_hits == 0:
                tone_bucket = "fake_excuse_called_out"
                delta = 8 if current_anger < 60 else 12
            elif excuse_callout_hits > 0 and (calm_hits > 0 or procedural_hits > 0):
                tone_bucket, delta = "fake_excuse_called_out", -4
            elif challan_hits > 0:
                if (calm_hits + empathy_hits) > 0 or current_anger <= 35:
                    tone_bucket = "challan_accept"
                    delta = -10 if (calm_hits + empathy_hits) > 0 else -4
                else:
                    tone_bucket = "challan_protest"
                    delta = 8 if current_anger < 65 else 14
            elif empathy_hits > 0 and calm_hits > 0:
                tone_bucket = "empathy"
                delta = -22 if current_anger >= 45 else -18
            elif empathy_hits > 0 or calm_hits >= 2:
                tone_bucket = "empathy" if empathy_hits > 0 else "calm_procedural"
                delta = -16
            elif calm_hits > 0:
                tone_bucket = "calm_procedural"
                delta = -12 if procedural_hits > 0 else -10
            elif procedural_hits > 0:
                tone_bucket = "neutral"
                delta = 4 if current_anger < 60 else 8
            else:
                tone_bucket, delta = "neutral", 5

        replies = _COP_OFFLINE_REPLIES.get(persona_key, _COP_OFFLINE_REPLIES["generic_cop"])
        options = replies.get(tone_bucket, replies["neutral"])
        dialogue = self._pick_variant(
            options,
            seed_text=f"cop|{persona}|{violation}|{tone_bucket}|{text}",
            turn_index=turn_index,
        )
        return _LLMDialoguePayload(
            dialogue=dialogue,
            anger_delta=clamp_anger_delta(delta),
            is_genuine_emergency=is_emergency,
        )

    def _respond_offline_civilian(
        self,
        persona_key: str,
        persona: str,
        violation: str,
        current_anger: int,
        text: str,
        turn_index: int,
    ) -> _LLMDialoguePayload:
        calm_hits = self._count_keywords(
            text,
            (
                "calm", "relax", "bro", "please", "sorry", "chill", "easy",
                "listen", "settle", "aside", "move", "traffic", "safe", "peace",
                "sir", "officer", "anna", "uncle", "thank", "thanks", "mistake",
            ),
        )
        empathy_hits = self._count_keywords(
            text,
            (
                "understand", "nobody hurt", "fine", "okay", "rain", "monsoon",
                "rough day", "help", "witness", "together", "breather", "warm",
                "appreciate", "no worries",
            ),
        )
        chai_hits = self._count_keywords(
            text,
            (
                "chai", "tea", "coffee", "kaapi", "masala", "ginger", "cup",
                "bisi", "glass", "one", "rs.15", "pay", "upi",
            ),
        )
        public_eye_hits = self._count_keywords(
            text,
            (
                "photo", "camera", "public eye", "report", "app", "wrong side",
                "helmet", "rules", "police", "danger", "dangerous", "turn around",
            ),
        )
        apology_hits = self._count_keywords(
            text,
            (
                "sorry", "my mistake", "apologize", "apologies", "zebra",
                "footpath", "pavement", "signal", "won't repeat", "sir", "officer",
            ),
        )
        aggressive_hits = self._count_keywords(
            text,
            (
                "stupid", "idiot", "shut up", "fight", "hit", "punch", "useless",
                "fault", "blame", "mad", "crazy", "hell", "nonsense", "who cares",
                "bribe", "leave me", "mind your own", "don't care", "hurry up",
            ),
        )

        if persona_key == "chai_vendor":
            if aggressive_hits > 0:
                tone_bucket, delta = "escalate", 14 + min(10, aggressive_hits * 4)
            elif chai_hits > 0 or calm_hits > 0:
                tone_bucket, delta = "friendly_order", -18
            elif empathy_hits > 0:
                tone_bucket, delta = "empathy", -16
            else:
                tone_bucket, delta = "neutral", -4
        elif persona_key == "traffic_cop":
            if aggressive_hits > 0 and aggressive_hits >= (apology_hits + calm_hits):
                tone_bucket = "escalate"
                delta = 22 + min(12, aggressive_hits * 4)
            elif apology_hits > 0 and calm_hits > 0:
                tone_bucket, delta = "polite_apology", -22
            elif apology_hits > 0 or calm_hits > 0:
                tone_bucket, delta = "calm_procedural", -14
            else:
                tone_bucket, delta = "neutral", 6 if current_anger >= 50 else 3
        elif persona_key == "violator_confrontation":
            if aggressive_hits > 0 and aggressive_hits >= (calm_hits + empathy_hits):
                tone_bucket = "escalate"
                delta = 22 + min(10, aggressive_hits * 4)
            elif public_eye_hits > 0 and (calm_hits + empathy_hits) > 0:
                tone_bucket, delta = "public_eye_calm", -16
            elif public_eye_hits > 0:
                tone_bucket, delta = "public_eye_firm", 6
            elif calm_hits > 0 or empathy_hits > 0:
                tone_bucket, delta = "public_eye_calm", -14
            else:
                tone_bucket, delta = "neutral", 5
        else:
            # commuter_fight or generic_civilian
            if aggressive_hits > 0 and aggressive_hits >= (calm_hits + empathy_hits):
                tone_bucket = "escalate"
                delta = 22 + min(12, aggressive_hits * 4)
            elif (calm_hits + empathy_hits) >= 2:
                tone_bucket = "mediate_calm"
                delta = -22 if current_anger >= 50 else -18
            elif calm_hits > 0:
                tone_bucket, delta = "mediate_calm", -15
            elif empathy_hits > 0:
                tone_bucket, delta = "empathy", -14
            else:
                tone_bucket, delta = "neutral", 4

        replies = _CIVILIAN_OFFLINE_REPLIES.get(
            persona_key, _CIVILIAN_OFFLINE_REPLIES["generic_civilian"]
        )
        options = replies.get(tone_bucket, replies["neutral"])
        dialogue = self._pick_variant(
            options,
            seed_text=f"civilian|{persona}|{violation}|{tone_bucket}|{text}",
            turn_index=turn_index,
        )
        return _LLMDialoguePayload(
            dialogue=dialogue,
            anger_delta=clamp_anger_delta(delta),
            is_genuine_emergency=False,
        )

    # -----------------------------------------------------------------------
    # Classification & Helpers
    # -----------------------------------------------------------------------

    @staticmethod
    def _classify_persona(
        persona: str,
        role: Literal["cop", "civilian"],
        violation: str = "",
    ) -> str:
        low = f"{persona} {violation}".lower()

        if role == "civilian":
            if any(k in low for k in ("chai", "darshini", "vendor", "kaapi", "tea", "manjunath")):
                return "chai_vendor"
            if any(k in low for k in ("cop", "constable", "police", "jaywalk", "officer")):
                return "traffic_cop"
            if any(k in low for k in ("public eye", "wrong-side", "wrong side", "violator", "photo")):
                return "violator_confrontation"
            if any(k in low for k in ("fight", "argument", "brawl", "road rage", "scrape", "commuter")):
                return "commuter_fight"
            return "generic_civilian"

        if any(k in low for k in ("blocker", "blocking", "green corridor", "escort")):
            return "ambulance_blocker"
        if any(k in low for k in ("dr.", "ananya", "medical", "hospital", "icu", "trauma", "emergency", "patient")):
            return "emergency_medical"
        if any(k in low for k in ("jaywalk", "pedestrian", "zebra", "footpath")):
            return "jaywalker"
        if any(k in low for k in ("ramesh", "auto", "rickshaw", "tuk")):
            return "ramesh_auto"
        if any(k in low for k in ("karthik", "it", "tech", "ecospace", "bellandur", "software")):
            return "karthik_it"
        if any(k in low for k in ("imran", "delivery", "swiggy", "zomato", "zepto", "rider", "courier")):
            return "imran_delivery"
        if any(k in low for k in ("suresh", "cab", "taxi", "airport")):
            return "suresh_cab"
        return "generic_cop"

    @staticmethod
    def _classify_violation(violation: str) -> str:
        low = (violation or "").lower()
        if any(k in low for k in ("red", "signal", "amber", "jump")):
            return "red_light"
        if any(k in low for k in ("helmet", "gear")):
            return "no_helmet"
        if any(k in low for k in ("wrong", "one-way", "one way", "reverse")):
            return "wrong_side"
        return "default"

    @staticmethod
    def _is_genuine_emergency_context(
        role: Literal["cop", "civilian"],
        persona_key: str,
        persona: str,
        violation: str,
    ) -> bool:
        if role == "civilian" or persona_key == "ambulance_blocker":
            return False
        if persona_key == "emergency_medical":
            return True
        low = f"{persona} {violation}".lower()
        return any(k in low for k in ("hospital", "icu", "medical emergency", "patient", "trauma"))

    @staticmethod
    def _count_keywords(text: str, keywords: tuple[str, ...]) -> int:
        return sum(1 for kw in keywords if re.search(rf"\b{re.escape(kw)}\b", text))

    @staticmethod
    def _pick_variant(options: list[str], seed_text: str, turn_index: int) -> str:
        if not options:
            return "Ayyo saar, please listen for one second!"
        digest = hashlib.sha256(seed_text.encode("utf-8")).digest()
        idx = (digest[0] + turn_index) % len(options)
        return options[idx]


# ---------------------------------------------------------------------------
# FastAPI Application & Lifecycle
# ---------------------------------------------------------------------------

_engine_lock = threading.Lock()
_engine_instance: SidecarAIEngine | None = None


def get_engine() -> SidecarAIEngine:
    """Lazily create and return the singleton SidecarAIEngine."""
    global _engine_instance
    if _engine_instance is None:
        with _engine_lock:
            if _engine_instance is None:
                _engine_instance = SidecarAIEngine()
    return _engine_instance


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize OpenVINO GenAI CPU pipeline (or offline fallback) at startup."""
    await asyncio.to_thread(get_engine)
    yield


app = FastAPI(
    title="Namma Cop: Bengaluru Streets — Offline OpenVINO AI Sidecar",
    version="1.0.0",
    description=(
        "100% offline Intel OpenVINO GenAI CPU sidecar serving NPC dialogue and "
        "anger-delta evaluation for Godot 4 Forward+."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", response_model=HealthResult)
async def health() -> HealthResult:
    """Report server health, OpenVINO CPU status, and resolved model path."""
    engine = await asyncio.to_thread(get_engine)
    return HealthResult(
        status="ok",
        backend=engine.backend_label,
        device=engine.device,
        using_openvino=engine.using_openvino,
        model_loaded=engine.using_openvino,
        model_dir=str(engine.model_dir),
    )


@app.post("/opening", response_model=OpeningResult)
async def opening(payload: OpeningRequest) -> OpeningResult:
    """Generate an authentic encounter opening line for Cop or Civilian role."""
    engine = await asyncio.to_thread(get_engine)
    return await asyncio.to_thread(
        engine.get_opening,
        payload.persona,
        payload.role,
        payload.violation,
    )


@app.post("/respond", response_model=RespondResult)
async def respond(payload: RespondRequest) -> RespondResult:
    """Evaluate player reply and return strict JSON NPC reaction + anger_delta."""
    engine = await asyncio.to_thread(get_engine)
    return await asyncio.to_thread(engine.respond, payload)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI options for running the local Uvicorn sidecar."""
    parser = argparse.ArgumentParser(
        description="Run the 100% offline Namma Cop Intel OpenVINO FastAPI sidecar."
    )
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"Bind host (default: {DEFAULT_HOST})")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"Bind port (default: {DEFAULT_PORT})")
    return parser.parse_args(argv)


if __name__ == "__main__":
    cli_args = parse_args()
    uvicorn.run(app, host=cli_args.host, port=cli_args.port, log_level="info")
