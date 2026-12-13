"""Offline AI dialogue & emotion engine for Namma Cop: Junction Duty.

Runs 100% locally via Intel OpenVINO GenAI (`openvino_genai.LLMPipeline`) with
`device="CPU"` by default (utilizing AVX2/VNNI on the 12th Gen Intel Core
i5-12450HX while leaving the RTX 3050 6GB dedicated GPU completely free for
1080p 3D rendering; `"AUTO"` is also supported if explicitly requested).

Executes LLM generation inside a non-blocking single-worker
`concurrent.futures.ThreadPoolExecutor` (`respond_async`) so the 3D simulation
stays locked at 60 FPS, and falls back deterministically to an offline
Bengaluru persona engine whenever local OpenVINO IR weights or runtime
packages are unavailable.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import re
import threading
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

try:
    from pydantic import field_validator

    _PYDANTIC_V2 = True
except ImportError:  # pragma: no cover - Pydantic v1 compatibility
    from pydantic import validator  # type: ignore

    _PYDANTIC_V2 = False


ANGER_DELTA_MIN = -25
ANGER_DELTA_MAX = 35
DEFAULT_MODEL_DIR = "./models/Qwen2.5-1.5B-Instruct-int4-ov"
DEFAULT_DEVICE = "CPU"


def clamp_anger_delta(value: Any) -> int:
    """Clamp an anger delta strictly into [-25, +35]."""
    try:
        numeric = int(round(float(value)))
    except (TypeError, ValueError):
        numeric = 0
    return max(ANGER_DELTA_MIN, min(ANGER_DELTA_MAX, numeric))


class CommuterResponse(BaseModel):
    """Structured response returned for every commuter confrontation turn."""

    dialogue: str = Field(
        ...,
        min_length=1,
        description="Short 1-2 sentence spoken line in authentic Bengaluru English / Tanglish.",
    )
    anger_delta: int = Field(
        ...,
        ge=ANGER_DELTA_MIN,
        le=ANGER_DELTA_MAX,
        description="Change in commuter anger clamped to [-25, +35].",
    )
    is_genuine_emergency: bool = Field(
        default=False,
        description="True only if commuter has a genuine verifiable medical/life emergency.",
    )

    if _PYDANTIC_V2:

        @field_validator("dialogue", mode="before")
        @classmethod
        def _clean_dialogue(cls, value: Any) -> str:
            text = str(value or "").strip()
            return text or "Ayyo saar, one minute please, listen to me!"

        @field_validator("anger_delta", mode="before")
        @classmethod
        def _clamp_delta(cls, value: Any) -> int:
            return clamp_anger_delta(value)

    else:  # pragma: no cover - Pydantic v1 compatibility

        @validator("dialogue", pre=True)
        def _clean_dialogue(cls, value: Any) -> str:  # type: ignore[misc]
            text = str(value or "").strip()
            return text or "Ayyo saar, one minute please, listen to me!"

        @validator("anger_delta", pre=True)
        def _clamp_delta(cls, value: Any) -> int:  # type: ignore[misc]
            return clamp_anger_delta(value)


def _model_schema_json() -> str:
    """Return JSON schema string compatible with Pydantic v1 and v2."""
    if hasattr(CommuterResponse, "model_json_schema"):
        return json.dumps(CommuterResponse.model_json_schema())
    return CommuterResponse.schema_json()  # type: ignore[attr-defined]


def _validate_response_dict(data: dict[str, Any]) -> CommuterResponse:
    """Validate and coerce raw dict into CommuterResponse across Pydantic v1/v2."""
    if hasattr(CommuterResponse, "model_validate"):
        return CommuterResponse.model_validate(data)
    return CommuterResponse.parse_obj(data)  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# Persona & Violation Catalog for Opening Lines and Offline Fallback Engine
# ---------------------------------------------------------------------------

_OPENING_LINES: dict[str, dict[str, list[str]]] = {
    "ramesh_auto": {
        "red_light": [
            "Ayyo saar, signal just turned yellow when my front wheel crossed! Silk Board signal changes too fast, saar!",
            "Saar please saar, full Silk Board jam behind me—if I braked suddenly, two buses would bang my auto!",
        ],
        "no_helmet": [
            "Saar auto driver doesn't need helmet no? Wait—my passenger? He only got in at HSR BDA complex!",
            "Ayyo saar, I am driving three-wheeler only, why pulling me over in this rain?",
        ],
        "wrong_side": [
            "Only 50 meters wrong-side saar, U-turn at Central Silk Board takes 25 minutes!",
            "Saar meter is running and customer is shouting, I took shortcut near service road only!",
        ],
        "default": [
            "Ayyo saar, morning first savari itself you stopped me! What did I do, saar?",
            "Saar please adjust maadi, diesel price is high and rain is spoiling whole business!",
        ],
    },
    "karthik_it": {
        "red_light": [
            "Bro, I swear it was amber when I entered the box! I have a P1 production standup at EcoSpace in 10 minutes!",
            "Sir, my sprint lead is already pinging on Slack—that Silk Board timer jumped straight from 3 to red!",
        ],
        "no_helmet": [
            "Bro, my helmet strap snapped near Agara flyover! Just reaching Bellandur campus, please cut some slack.",
            "Sir, I kept my helmet inside the boot because of the drizzle—wait, that's my laptop bag, sorry!",
        ],
        "wrong_side": [
            "Bro, Google Maps showed this service lane! Outer Ring Road is completely red on Maps right now!",
            "Sir, I missed the HSR Sector 2 flyover ramp by 10 feet, reversing in Silk Board traffic is impossible!",
        ],
        "default": [
            "Bro, please be quick—I have a client deployment call at EcoSpace and my battery is at 8%!",
            "Sir, I always follow rules, look at my ID badge—just running super late for standup!",
        ],
    },
    "imran_delivery": {
        "red_light": [
            "Saar please, 10-minute delivery timer is blinking red! Customer will give 1-star and penalty gets cut from my payout!",
            "Ayyo saar, hot biryani order from Koramangala—if signal eats 4 minutes, app cancels my incentive!",
        ],
        "no_helmet": [
            "Saar, visor fogged up completely in the monsoon rain, I just took helmet off for two seconds to wipe!",
            "Sorry saar, strap broke near Madiwala checkpost—I am riding slowly on left side only!",
        ],
        "wrong_side": [
            "Saar customer pin is right across the median! Going around Silk Board loop adds 3 km and order becomes cold!",
            "Please saar, delivery bag is leaking in rain, I only came 30 meters on the side strip!",
        ],
        "default": [
            "Saar please don't hold my bike, I have three back-to-back orders waiting on my app!",
            "Ayyo saar, daily target is 28 orders—one challan wipes out my whole day's petrol money!",
        ],
    },
    "emergency_medical": {
        "red_light": [
            "Officer, please! My mother is having chest pain—we are rushing to St. John's Hospital ICU, look at her ECG papers!",
            "Sir, I am Dr. Ananya on emergency trauma call at St. John's Hospital—patient is critical in OT, please verify my badge!",
        ],
        "no_helmet": [
            "Please officer, I grabbed the keys and rushed out without my helmet—my father collapsed at home!",
            "Sir, medical emergency! I am Dr. Ananya rushing to St. John's casualty ward, please don't delay us!",
        ],
        "wrong_side": [
            "Officer, ambulance couldn't enter the choked lane so I took the shortcut—my mother is gasping in the back!",
            "Please sir, check my hospital ID! Every minute counts for the trauma patient waiting at St. John's!",
        ],
        "default": [
            "Saar please, genuine medical emergency! My mother is in St. John's ICU, I have the admission slip right here!",
            "Officer, I know I broke the rule, I'm so sorry—we are rushing a critical patient to St. John's casualty!",
        ],
    },
    "suresh_cab": {
        "red_light": [
            "Saar, airport drop passenger in the back seat is shouting about missing Kempegowda flight! Signal changed suddenly!",
            "Ayyo saar, yellow cab EMI is pending and passenger will cancel trip if we sit at Silk Board for another cycle!",
        ],
        "no_helmet": [
            "Saar I am driving four-wheeler cab, seat belt is clipped right here—why whistle at me saar?",
            "Saar AC stopped working and window fogged up, maybe you saw my wiper slow—no violation saar!",
        ],
        "wrong_side": [
            "Saar passenger put wrong pickup pin near HSR flyover and shouted at me to turn back!",
            "Only two car lengths saar, big BMTC bus blocked the entire left turn!",
        ],
        "default": [
            "Saar, 14 hours on steering in Bengaluru rain—my cab rating will drop to 4.5 if this trip gets delayed!",
            "Please saar, customer is already angry because of Silk Board bottleneck, don't add heavy fine!",
        ],
    },
    "generic": {
        "red_light": [
            "Ayyo saar, the signal changed right when I was under the gantry! Traffic behind me wouldn't let me stop!",
            "Sir, visibility in this Bengaluru rain is terrible—I honestly thought it was still green!",
        ],
        "no_helmet": [
            "Sorry saar, I forgot my helmet at the PG gate in the morning rush—won't repeat it!",
            "Saar just coming from the nearby kirana shop, 200 meters only!",
        ],
        "wrong_side": [
            "Saar the main carriageway is waterlogged near Silk Board, everyone was taking this lane!",
            "Sorry officer, missed the turn in heavy rain—just trying to get back onto the right side!",
        ],
        "default": [
            "Ayyo saar, why whistle at me? Half the vehicles at Silk Board are doing the same thing!",
            "Good afternoon officer, what happened? This junction rain is crazy today!",
        ],
    },
}

_OFFLINE_REPLIES: dict[str, dict[str, list[str]]] = {
    "ramesh_auto": {
        "empathy": [
            "Thank you saar, very kind of you! True, Silk Board rain makes braking tough—I will follow signal properly next time.",
            "Ok saar, you understand auto driver's kashta! Give me warning or small digital receipt, I won't repeat.",
        ],
        "calm_procedural": [
            "Sari saar, ok ok, don't shout—I will park properly on the side. Scan QR for e-challan, I'll pay via UPI.",
            "Ok saar, my DL and auto permit are all valid. Just issue the official receipt, no problem.",
        ],
        "challan_accept": [
            "Sari saar, you spoke respectfully so I won't argue. Send the Rs.500 e-challan on UPI, I will pay and follow signals.",
            "Ok saar, fair enough—my mistake at Silk Board. Print the digital challan receipt, I'll clear it right away.",
        ],
        "challan_protest": [
            "Ayyo saar, Rs.500 challan in this heavy rain?! Half my day's meter collection is gone, please show some mercy!",
            "Saar don't put heavy fine just like that! At least explain properly—Rs.500 is too much for auto driver!",
        ],
        "let_go": [
            "Romba thanks saar! You saved my day's earnings—I promise I'll stop cleanly at every signal from now on!",
            "Thank you saar, God bless! Leaving slowly with hazard lights on, won't break the rule again!",
        ],
        "fake_excuse_called_out": [
            "Haan saar, ok sorry—I exaggerated about the bus behind me. My mistake for rushing the Silk Board signal.",
            "Ok saar caught me—customer wasn't even shouting, I just wanted to beat the red timer. Won't repeat!",
        ],
        "neutral": [
            "Ayyo saar, full day rain and zero profit! Can't you just give one warning this time please?",
            "Saar you are right, signal jump is mistake, but fine amount is half my day's meter collection!",
        ],
        "aggressive": [
            "Hey, don't talk like that saar! Why threatening to seize auto? I'm working hard, not a criminal!",
            "En saar idu, shouting at auto drivers every day?! We also pay road tax, don't show power on poor people!",
        ],
    },
    "karthik_it": {
        "empathy": [
            "Thanks a lot officer, genuinely appreciate it! I'll ping my team I'll be 5 mins late and drive safely.",
            "Fair enough bro, safety over a Jira ticket any day. Thanks for being cool—I'll take the e-challan calmly.",
        ],
        "calm_procedural": [
            "Got it sir, my mistake for rushing. Here's my DigiLocker DL—go ahead with the digital challan, I'll pay online.",
            "Understood officer, rules are rules. Let me pull over properly and clear the e-challan.",
        ],
        "challan_accept": [
            "Alright officer, I appreciate your professionalism. Go ahead and issue the Rs.500 e-challan—I'll clear it on UPI.",
            "Fair call sir, I broke the rule. Send the digital challan to my vehicle number, no arguments from my side.",
        ],
        "challan_protest": [
            "Wait, Rs.500 straight away without even listening?! Bro, Silk Board signal timing itself is broken!",
            "Come on officer, I'm already stressed about my EcoSpace deployment—slapping a fine like this isn't fair!",
        ],
        "let_go": [
            "Thank you so much officer! Really appreciate the warning—I'll slow down and let my manager know I'll be late.",
            "Respect, sir! Thanks for letting me off with a warning—I'll stick strictly to my lane from here.",
        ],
        "fake_excuse_called_out": [
            "Okay, fair—honestly my standup can wait 10 minutes, I shouldn't have used work as an excuse to break rules.",
            "Yeah alright sir, you got me—it wasn't an actual emergency, just terrible Silk Board impatience on my part.",
        ],
        "neutral": [
            "Bro I get it, I crossed the line, just trying not to get escalated by my manager. How fast can we wrap this up?",
            "Sir, I know Silk Board is chaotic, can we do the digital notice quickly? My standup starts in 4 minutes.",
        ],
        "aggressive": [
            "Excuse me? Don't raise your voice at me—I pay huge income tax and I know my rights! Issue a legal challan if you want!",
            "Bro what nonsense is 'impound my vehicle'? Talk respectfully! You can't harass commuters like this!",
        ],
    },
    "imran_delivery": {
        "empathy": [
            "Shukriya saar, Allah bless you! I'll ride super carefully from here, thank you for understanding delivery riders.",
            "Thank you saar! Let me keep the food safe and follow the signal—I really needed that kindness today.",
        ],
        "calm_procedural": [
            "Ok saar, I am parking properly off the zebra crossing. Please put minimum e-challan, I'll pay by UPI.",
            "Sorry saar, my fault for rushing the timer. Here is my RC and license on phone.",
        ],
        "challan_accept": [
            "Theek hai saar, you treated me with respect. Issue the e-challan, I'll pay it from my UPI wallet right now.",
            "Ok saar, I understand safety comes first. Go ahead with the digital challan, I'll strap my helmet properly.",
        ],
        "challan_protest": [
            "Ayyo saar, Rs.500 challan means two whole days of petrol and delivery incentives gone! Please think once saar!",
            "Saar please don't cut Rs.500 straight! App already penalizes late orders, how will a rider survive?",
        ],
        "let_go": [
            "Bahut shukriya saar! You saved my whole day's payout—helmet strapped tight and I'll ride slowly!",
            "Thank you saar, truly grateful! I'll wait for the green light properly even if the app timer blinks!",
        ],
        "fake_excuse_called_out": [
            "Sorry saar, true—a biryani order isn't a life emergency. My fault for risking the junction.",
            "Haan saar, I know app timer is no excuse to skip helmet or jump signal. Won't do it again, sorry.",
        ],
        "neutral": [
            "Saar please, customer keeps calling every 30 seconds! One warning will save my weekly bonus saar.",
            "I know helmet and signal are for my safety saar, just this delivery pressure is killing us.",
        ],
        "aggressive": [
            "Saar why shouting and grabbing the key?! I am delivering food in rain, not running away!",
            "Don't threaten to cancel my license saar! We work 12 hours in traffic—is this how you treat us?",
        ],
    },
    "emergency_medical": {
        "empathy": [
            "Thank you so much officer! Here is the St. John's ICU slip and my ID—thank you for clearing the lane for us!",
            "God bless you sir, every second matters right now! Please wave the front cars aside if you can!",
        ],
        "calm_procedural": [
            "Yes officer, look at the St. John's ICU message and my badge right here—please verify fast and let us pass!",
            "I'm keeping my hands on the wheel calmly, sir—here are the emergency papers, please check and let us go!",
        ],
        "challan_accept": [
            "Officer, I will pay any e-challan at the station later, just please verify this ICU slip and clear our lane now!",
            "Fine, send the digital notice to my number—just please don't hold a critical patient at Silk Board!",
        ],
        "challan_protest": [
            "Officer, look at the ECG and hospital badge—this is a real life-or-death ICU rush, not the time for a Rs.500 debate!",
            "Please sir! Writing paperwork right now could cost my patient's life—verify my St. John's ID and let us pass!",
        ],
        "let_go": [
            "Thank you from the bottom of my heart, officer! Flashing hazards now—we will reach St. John's ICU in time!",
            "Bless you sir! Thank you for verifying and letting us pass—you may have just saved a life today!",
        ],
        "fake_excuse_called_out": [
            "How dare you call this fake?! Look at the live St. John's ICU alert and patient admission slip right in my hand!",
            "I'm Dr. Ananya—verify my hospital badge right now before accusing me! Someone is coding in emergency!",
        ],
        "neutral": [
            "Officer, please don't waste time on paperwork right now—check my medical slip, my patient cannot wait!",
            "Sir, I will pay whatever challan later at the station, just verify the emergency and let us reach St. John's!",
        ],
        "aggressive": [
            "Are you serious?! Someone's life is on the line and you're threatening to arrest me?! Look at the medical papers!",
            "Step aside or call your inspector right now! If anything happens to my patient because of this delay, it's on you!",
        ],
    },
    "suresh_cab": {
        "empathy": [
            "Thank you saar, passenger also calmed down seeing you speak nicely. I'll follow lane discipline properly.",
            "Romba thanks saar! Driving in Bengaluru traffic is stressful, your calm words really helped.",
        ],
        "calm_procedural": [
            "Sari saar, cab is parked safely. Please scan my badge and send e-challan to the owner app.",
            "Ok officer, I respect your duty. Let's finish the digital challan quickly so my passenger doesn't miss the flight.",
        ],
        "challan_accept": [
            "Ok saar, fair enough—send the Rs.500 digital challan, I'll settle it cleanly without delaying my passenger.",
            "Sari saar, rules apply to yellow-board cabs too. Issue the e-challan, I'll drive carefully.",
        ],
        "challan_protest": [
            "Ayyo saar, Rs.500 fine on top of airport toll?! Passenger is yelling at me from the back seat!",
            "Saar please be reasonable—BMTC blocked the lane, why put full fine on my cab?",
        ],
        "let_go": [
            "Thank you saar! My passenger is relieved too—I'll stick to the left lane all the way to Hebbal!",
            "Romba thanks saar! Won't jump the amber light again, safe duty to you!",
        ],
        "fake_excuse_called_out": [
            "Ok saar, true—flight still has two hours, I shouldn't have used that to break the signal.",
            "Sorry saar, my mistake—traffic rush is no excuse to enter the wrong side.",
        ],
        "neutral": [
            "Saar passenger is sitting right behind—if we argue for 10 minutes, airport flight will be gone!",
            "My mistake saar, I shouldn't have followed the bus through yellow—please keep it quick.",
        ],
        "aggressive": [
            "Hey saar, why talking about bribe or seizing cab?! I have dashcam running inside my car!",
            "Don't yell at me in front of my passenger! Give proper court notice if you want, don't bully cabbies!",
        ],
    },
    "generic": {
        "empathy": [
            "Thank you officer, I appreciate how calmly you explained it. I'll be much more careful at signals.",
            "Got it saar, thanks for understanding—this Silk Board rain really messes with visibility.",
        ],
        "calm_procedural": [
            "Alright officer, fair point. Issue the digital e-challan and I'll clear it on UPI right away.",
            "Understood sir, let me show my DigiLocker documents and settle this properly.",
        ],
        "challan_accept": [
            "Okay officer, you're right and you explained it politely. Issue the Rs.500 e-challan, I'll pay via UPI.",
            "Fair enough sir, I crossed the rule—go ahead with the digital challan.",
        ],
        "challan_protest": [
            "Wait saar, Rs.500 fine straight away?! At least listen to what happened in this rain!",
            "Officer that's way too harsh—half the junction is flooded and you're jumping straight to a penalty!",
        ],
        "let_go": [
            "Thank you officer! I really appreciate the warning—I'll follow every signal carefully from now on.",
            "Thanks a lot saar, I won't repeat this mistake at Silk Board!",
        ],
        "fake_excuse_called_out": [
            "Fair enough officer, that wasn't a real emergency—just bad judgment on my part.",
            "Okay sir, I hear you—everyone is in a hurry and I shouldn't make excuses for breaking the rule.",
        ],
        "neutral": [
            "Saar it was an honest mistake in heavy traffic, can we resolve this with a warning?",
            "Okay officer, I hear you—just please be reasonable with the penalty.",
        ],
        "aggressive": [
            "Hey, watch your tone! You're a traffic constable, not above the law—don't shout at citizens!",
            "This is pure harassment! I'm not paying any shady fine—write a proper e-challan or call your senior!",
        ],
    },
}


class CommuterAIEngine:
    """Offline commuter AI dialogue engine powered by Intel OpenVINO GenAI.

    Uses `openvino_genai.LLMPipeline` with `device="CPU"` by default (targeting
    AVX2/VNNI on the Intel Core i5-12450HX while leaving the RTX 3050 6GB GPU
    free for 1080p 3D rendering; `"AUTO"` is also supported), executes
    inference inside a non-blocking `ThreadPoolExecutor` (`respond_async`),
    and falls back deterministically to an offline Bengaluru persona engine if
    weights or runtime packages are missing.
    """

    def __init__(
        self,
        model_dir: str = DEFAULT_MODEL_DIR,
        device: str = DEFAULT_DEVICE,
    ) -> None:
        self.model_dir = model_dir
        self.device = (device or DEFAULT_DEVICE).strip() or DEFAULT_DEVICE
        self.using_openvino: bool = False
        self.backend_label: str = "Offline Persona Engine"
        self.pipeline: Any = None
        self.init_error: str | None = None
        self._ov_genai: Any = None
        self._infer_lock = threading.Lock()
        self._executor_lock = threading.Lock()
        self._shutdown = False
        self._executor: concurrent.futures.ThreadPoolExecutor | None = (
            concurrent.futures.ThreadPoolExecutor(
                max_workers=1,
                thread_name_prefix="ov-genai",
            )
        )

        resolved_dir = self._resolve_model_dir(model_dir)
        if resolved_dir is None or not self._has_openvino_ir(resolved_dir):
            self.init_error = f"OpenVINO IR model not found in '{model_dir}'"
            return

        try:
            import openvino_genai  # local offline runtime only

            self._ov_genai = openvino_genai
            self.pipeline = openvino_genai.LLMPipeline(str(resolved_dir), self.device)
            self.using_openvino = True
            self.backend_label = "Intel OpenVINO GenAI"
        except Exception as exc:  # pragma: no cover - depends on local OV install
            self.init_error = str(exc)
            self.pipeline = None
            self.using_openvino = False
            self.backend_label = "Offline Persona Engine"

    @staticmethod
    def _resolve_model_dir(model_dir: str) -> Path | None:
        candidate = Path(model_dir)
        if candidate.is_dir():
            return candidate
        if not candidate.is_absolute():
            rel = Path(__file__).resolve().parent / candidate
            if rel.is_dir():
                return rel
        return None

    @staticmethod
    def _has_openvino_ir(model_path: Path) -> bool:
        if (model_path / "openvino_model.xml").is_file():
            return True
        return any(model_path.glob("*.xml"))

    @staticmethod
    def _has_token(text: str, keywords: tuple[str, ...]) -> bool:
        return any(re.search(rf"\b{re.escape(kw)}\b", text) for kw in keywords)

    @staticmethod
    def _classify_persona(persona: str) -> str:
        text = (persona or "").lower()
        if CommuterAIEngine._has_token(
            text,
            ("ananya", "priya", "doctor", "dr", "hospital", "emergency", "icu", "ambulance", "medical"),
        ):
            return "emergency_medical"
        if CommuterAIEngine._has_token(text, ("ramesh", "auto", "rickshaw", "tuk")):
            return "ramesh_auto"
        if CommuterAIEngine._has_token(
            text,
            ("karthik", "it", "tech", "techie", "software", "engineer", "ecospace", "bellandur", "employee"),
        ):
            return "karthik_it"
        if CommuterAIEngine._has_token(
            text,
            ("imran", "delivery", "swiggy", "zomato", "zepto", "rider", "food"),
        ):
            return "imran_delivery"
        if CommuterAIEngine._has_token(text, ("suresh", "cab", "taxi", "ola", "uber", "airport")):
            return "suresh_cab"
        return "generic"

    @staticmethod
    def _classify_violation(violation: str) -> str:
        text = (violation or "").lower()
        if any(k in text for k in ("red", "signal", "light", "jump")):
            return "red_light"
        if any(k in text for k in ("helmet", "gear", "headgear")):
            return "no_helmet"
        if any(k in text for k in ("wrong", "one-way", "one way", "reverse", "opposite")):
            return "wrong_side"
        return "default"

    @staticmethod
    def _pick_variant(options: list[str], seed_text: str, turn_index: int = 0) -> str:
        if not options:
            return "Ayyo saar, please listen to me!"
        digest = hashlib.sha256(seed_text.encode("utf-8")).digest()
        idx = (digest[0] + turn_index) % len(options)
        return options[idx]

    def get_opening_line(self, persona: str, violation: str) -> str:
        """Return an authentic initial confrontation line in Bengaluru English / Tanglish."""
        persona_key = self._classify_persona(persona)
        violation_key = self._classify_violation(violation)
        persona_lines = _OPENING_LINES.get(persona_key, _OPENING_LINES["generic"])
        options = persona_lines.get(violation_key) or persona_lines["default"]
        return self._pick_variant(options, f"{persona}|{violation}", turn_index=0)

    def _ensure_executor(self) -> concurrent.futures.ThreadPoolExecutor:
        with self._executor_lock:
            if self._executor is None or self._shutdown:
                self._executor = concurrent.futures.ThreadPoolExecutor(
                    max_workers=1,
                    thread_name_prefix="ov-genai",
                )
                self._shutdown = False
            return self._executor

    def respond_async(
        self,
        persona: str,
        violation: str,
        current_anger: int,
        player_reply: str,
        history: list[dict[str, Any]] | None = None,
    ) -> concurrent.futures.Future:
        """Submit commuter reply generation to the background OpenVINO thread.

        Returns a `concurrent.futures.Future[dict]` immediately so the 3D
        rendering loop stays locked at 60 FPS while Intel OpenVINO GenAI runs
        on the i5-12450HX CPU.
        """
        history_copy = [dict(item) for item in history] if history else None
        executor = self._ensure_executor()
        return executor.submit(
            self._respond_sync,
            persona,
            violation,
            current_anger,
            player_reply,
            history_copy,
        )

    def respond(
        self,
        persona: str,
        violation: str,
        current_anger: int,
        player_reply: str,
        history: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Synchronously generate a commuter reaction, anger delta, emergency flag, and latency."""
        return self._respond_sync(
            persona=persona,
            violation=violation,
            current_anger=current_anger,
            player_reply=player_reply,
            history=history,
        )

    def _respond_sync(
        self,
        persona: str,
        violation: str,
        current_anger: int,
        player_reply: str,
        history: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        start = time.perf_counter()
        clamped_anger = max(0, min(100, int(current_anger)))
        parsed: CommuterResponse | None = None
        used_backend = self.backend_label

        if self.using_openvino and self.pipeline is not None:
            try:
                parsed = self._infer_with_openvino(
                    persona=persona,
                    violation=violation,
                    current_anger=clamped_anger,
                    player_reply=player_reply,
                    history=history,
                )
                used_backend = "Intel OpenVINO GenAI"
            except Exception:
                parsed = None

        if parsed is None:
            parsed = self._respond_offline(
                persona=persona,
                violation=violation,
                current_anger=clamped_anger,
                player_reply=player_reply,
                history=history,
            )
            used_backend = "Offline Persona Engine"

        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        return {
            "dialogue": parsed.dialogue,
            "anger_delta": clamp_anger_delta(parsed.anger_delta),
            "is_genuine_emergency": bool(parsed.is_genuine_emergency),
            "latency_ms": latency_ms,
            "backend": used_backend,
            "device": self.device,
        }

    def shutdown(self, wait: bool = False) -> None:
        """Cleanly shut down the background OpenVINO inference executor."""
        with self._executor_lock:
            self._shutdown = True
            executor = self._executor
            self._executor = None
        if executor is not None:
            try:
                executor.shutdown(wait=wait, cancel_futures=True)
            except TypeError:  # pragma: no cover - Python < 3.9 fallback
                executor.shutdown(wait=wait)

    # -----------------------------------------------------------------------
    # Local Intel OpenVINO GenAI Inference Path
    # -----------------------------------------------------------------------

    def _build_chatml_prompt(
        self,
        persona: str,
        violation: str,
        current_anger: int,
        player_reply: str,
        history: list[dict[str, Any]] | None = None,
    ) -> str:
        system_msg = (
            "You are roleplaying a commuter pulled over by a Bengaluru Traffic Police "
            "constable at Silk Board / HSR Layout junction during monsoon drizzle.\n"
            f"Persona: {persona}\n"
            f"Traffic Violation: {violation}\n"
            f"Current Anger (0-100): {current_anger}\n\n"
            "Rules:\n"
            "1. Reply in 1-2 short, natural sentences of Bengaluru English / Tanglish "
            "(e.g., 'saar', 'ayyo', 'bro', 'adjust maadi', 'EcoSpace', 'St. John's').\n"
            "2. Respond ONLY as a JSON object with keys:\n"
            '   - "dialogue": string (your spoken reply)\n'
            '   - "anger_delta": integer between -25 and 35 '
            "(calm/empathetic officer -> -25 to -10; procedural -> -5 to +10; "
            "rude/threatening/bribe -> +15 to +35)\n"
            '   - "is_genuine_emergency": boolean (true ONLY if genuine medical/hospital emergency)\n'
        )
        chunks = [f"<|im_start|>system\n{system_msg}<|im_end|>"]

        for entry in (history or [])[-4:]:
            role = str(entry.get("role", "")).lower()
            text = str(entry.get("text") or entry.get("content") or entry.get("dialogue") or "").strip()
            if not text:
                continue
            chat_role = "assistant" if role in ("assistant", "commuter", "npc", "driver") else "user"
            chunks.append(f"<|im_start|>{chat_role}\n{text}<|im_end|>")

        reply_clean = (player_reply or "").strip() or "Please explain what happened."
        chunks.append(f"<|im_start|>user\nConstable: {reply_clean}<|im_end|>")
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
                schema_str = _model_schema_json()
                structured_cfg = None
                for factory in (
                    lambda: so_cls.from_pydantic(CommuterResponse),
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
        violation: str,
        current_anger: int,
        player_reply: str,
        history: list[dict[str, Any]] | None = None,
    ) -> CommuterResponse:
        prompt = self._build_chatml_prompt(
            persona=persona,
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

        return self._parse_llm_json(raw_text, persona=persona, violation=violation)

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

    @staticmethod
    def _parse_llm_json(raw_text: str, persona: str, violation: str) -> CommuterResponse:
        cleaned = (raw_text or "").strip()
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)

        candidate_dict = CommuterAIEngine._try_load_json_dict(cleaned)

        if candidate_dict is None:
            for match in re.finditer(r"\{.*?\}", cleaned, flags=re.DOTALL):
                candidate_dict = CommuterAIEngine._try_load_json_dict(match.group(0))
                if candidate_dict is not None:
                    break

        if candidate_dict is None:
            greedy = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
            if greedy:
                candidate_dict = CommuterAIEngine._try_load_json_dict(greedy.group(0))

        if candidate_dict is None:
            candidate_dict = CommuterAIEngine._extract_fields_via_regex(cleaned)

        if candidate_dict is None:
            raise ValueError(f"Could not parse JSON from OpenVINO output: {cleaned[:160]}")

        persona_key = CommuterAIEngine._classify_persona(persona)
        is_medical_context = persona_key == "emergency_medical" or any(
            k in f"{persona} {violation}".lower()
            for k in ("hospital", "icu", "medical emergency", "ambulance")
        )
        if is_medical_context:
            candidate_dict["is_genuine_emergency"] = True
        else:
            candidate_dict.setdefault("is_genuine_emergency", False)
        candidate_dict.setdefault("anger_delta", 0)

        return _validate_response_dict(candidate_dict)

    # -----------------------------------------------------------------------
    # Deterministic Offline Bengaluru Persona Engine (Zero-Crash Fallback)
    # -----------------------------------------------------------------------

    def _respond_offline(
        self,
        persona: str,
        violation: str,
        current_anger: int,
        player_reply: str,
        history: list[dict[str, Any]] | None = None,
    ) -> CommuterResponse:
        persona_key = self._classify_persona(persona)
        text = (player_reply or "").lower().strip()
        turn_index = len(history or [])

        is_emergency = persona_key == "emergency_medical" or any(
            k in f"{persona} {violation}".lower()
            for k in ("icu", "hospital", "medical emergency", "patient", "ambulance")
        )

        calm_hits = self._count_keywords(
            text,
            (
                "calm", "please", "sir", "madam", "ma'am", "anna", "akka",
                "kindly", "request", "pull over", "slowly", "cooperate",
                "relax", "listen", "bro", "boss", "safe", "safety", "respect",
                "politely", "explain", "steady",
            ),
        )
        empathy_hits = self._count_keywords(
            text,
            (
                "understand", "sorry", "tough", "rain", "monsoon", "stress",
                "help", "assist", "careful", "hurry", "late", "be safe",
                "appreciate", "no worries", "mercy", "family",
            ),
        )
        let_go_hits = self._count_keywords(
            text,
            (
                "let go", "let you go", "warning", "this time", "go ahead",
                "move on", "pass through", "clear the lane", "drive safely",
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
                "notice", "paper", "side", "digilocker", "law",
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
        # Standalone "fine" without calm/digital context counts as mild strictness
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
                tone_bucket = "fake_excuse_called_out"
                delta = 28
            elif aggressive_hits > 0 and emergency_hits == 0 and let_go_hits == 0:
                tone_bucket = "aggressive"
                delta = 26 + min(9, aggressive_hits * 4)
            elif let_go_hits > 0:
                tone_bucket = "let_go"
                delta = -25
            elif emergency_hits > 0 or empathy_hits > 0 or calm_hits > 0:
                if challan_hits > 0 and emergency_hits == 0 and empathy_hits == 0:
                    tone_bucket = "challan_accept" if calm_hits > 0 else "challan_protest"
                    delta = 6 if calm_hits > 0 else 14
                else:
                    tone_bucket = "empathy" if (emergency_hits > 0 or empathy_hits > 0) else "calm_procedural"
                    delta = -25 if (emergency_hits > 0 and (calm_hits + empathy_hits) > 0) else -18
            elif challan_hits > 0:
                tone_bucket = "challan_protest"
                delta = 15
            elif procedural_hits > 0:
                tone_bucket = "neutral"
                delta = 10
            else:
                tone_bucket = "neutral"
                delta = 12
        else:
            if aggressive_hits > 0 and aggressive_hits >= (calm_hits + empathy_hits + let_go_hits):
                tone_bucket = "aggressive"
                base = 20 + min(12, aggressive_hits * 5)
                if current_anger >= 70:
                    base += 4
                delta = base - min(6, calm_hits * 3)
            elif let_go_hits > 0 and challan_hits == 0:
                tone_bucket = "let_go"
                delta = -22 if (calm_hits + empathy_hits) > 0 else -18
            elif excuse_callout_hits > 0 and calm_hits == 0 and empathy_hits == 0:
                tone_bucket = "fake_excuse_called_out"
                delta = 8 if current_anger < 60 else 12
            elif excuse_callout_hits > 0 and (calm_hits > 0 or procedural_hits > 0):
                tone_bucket = "fake_excuse_called_out"
                delta = -4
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
            elif calm_hits > 0 and procedural_hits > 0:
                tone_bucket = "calm_procedural"
                delta = -12
            elif calm_hits > 0:
                tone_bucket = "calm_procedural"
                delta = -10
            elif procedural_hits > 0:
                tone_bucket = "neutral"
                delta = 4 if current_anger < 60 else 8
            else:
                tone_bucket = "neutral"
                delta = 5

        delta = clamp_anger_delta(delta)
        persona_replies = _OFFLINE_REPLIES.get(persona_key, _OFFLINE_REPLIES["generic"])
        options = persona_replies.get(tone_bucket, persona_replies["neutral"])
        dialogue = self._pick_variant(
            options,
            seed_text=f"{persona}|{violation}|{tone_bucket}|{text}",
            turn_index=turn_index,
        )

        return CommuterResponse(
            dialogue=dialogue,
            anger_delta=delta,
            is_genuine_emergency=is_emergency,
        )

    @staticmethod
    def _count_keywords(text: str, keywords: tuple[str, ...]) -> int:
        return sum(1 for kw in keywords if re.search(rf"\b{re.escape(kw)}\b", text))
