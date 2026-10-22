"""One-thing-at-a-time active debug runner.

Examples:
  python -m backend.tools.debug_runtime voice --tts
  python -m backend.tools.debug_runtime voice --microphones
  python -m backend.tools.debug_runtime camera --frames 60
  python -m backend.tools.debug_runtime nlp "chrome open pannu"
  python -m backend.tools.debug_runtime agents "camera ah start pannu"
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ..agents import AgentRegistry, AgentSpec, StableAgentRuntime
from ..core import EventBus
from ..core.cognitive_core import CognitiveCoreRuntime
from ..memory.conversation import ConversationMemory
from ..nlp import NLPPipeline
from ..response import ResponseContextBuilder
from ..vision import CameraRuntime, VisionPipeline
from ..voice import NaturalVoiceLoop, VoiceLoopConfig, VoiceRuntime
from ..workflows import WorkflowEngine


ROOT = Path(__file__).resolve().parents[2]


def build_runtime(device_index: int | None = None) -> tuple[EventBus, NLPPipeline, VoiceRuntime, StableAgentRuntime]:
    bus = EventBus()
    nlp = NLPPipeline(bus)
    voice = VoiceRuntime(bus, device_index=device_index)
    agents = StableAgentRuntime(bus, nlp, voice)
    return bus, nlp, voice, agents


def print_json(payload: object) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False, default=str))


def run_voice(args: argparse.Namespace) -> None:
    bus, _nlp, voice, _agents = build_runtime(args.device)
    results = {}
    if args.microphones:
        results["microphones"] = voice.list_microphones()
    if args.sample:
        results["sample"] = voice.sample_microphone(seconds=args.seconds)
    if args.stt:
        results["stt"] = voice.recognize_once(seconds=args.seconds, language=args.language)
    if args.tts:
        results["tts"] = voice.speak(args.text)
    results["event_bus"] = bus.stats()
    print_json(results)


def run_voice_loop(args: argparse.Namespace) -> None:
    bus = EventBus()
    nlp = NLPPipeline(bus)
    voice = VoiceRuntime(bus, device_index=args.device)
    loop = NaturalVoiceLoop(
        bus,
        voice,
        nlp,
        VoiceLoopConfig(
            wake_word=args.wake_word,
            vad_threshold=args.vad_threshold,
            interruption_threshold=args.interrupt_threshold,
            stt_seconds=args.seconds,
            stt_language=args.language,
        ),
    )
    activated = loop.activate()
    cycle = loop.step()
    interrupted = loop.on_audio_level(args.interrupt_level)
    stopped = loop.shutdown()
    print_json({"activated": activated, "cycle": cycle, "interruption": interrupted, "stopped": stopped, "event_bus": bus.stats()})


def run_camera(args: argparse.Namespace) -> None:
    bus = EventBus()
    camera = CameraRuntime(bus, camera_index=args.index)
    result = camera.probe(frames=args.frames)
    print_json({"camera": result, "event_bus": bus.stats()})


def run_vision(args: argparse.Namespace) -> None:
    bus = EventBus()
    pipeline = VisionPipeline(bus, camera_index=args.index)
    result = pipeline.analyze_current_view(
        intent_hint=args.intent,
        enable_object_detection=not args.no_objects,
        enable_ocr=not args.no_ocr,
    )
    print_json({"vision": result, "health": pipeline.health(), "event_bus": bus.stats()})


def run_nlp(args: argparse.Namespace) -> None:
    bus = EventBus()
    nlp = NLPPipeline(bus)
    parsed = nlp.parse(args.text).to_dict()
    memory = ConversationMemory(ROOT / "data" / "conversation_debug.db", bus, max_turns=50)
    memory.add_turn("debug", "user", args.text, parsed["language"])
    context = ResponseContextBuilder(bus, memory).build("debug", args.text, parsed)
    memory.close()
    print_json({"nlp": parsed, "response_context": context, "event_bus": bus.stats()})


def run_agents(args: argparse.Namespace) -> None:
    bus, _nlp, _voice, agents = build_runtime()
    agents.start()
    result = agents.run(args.text)
    health = agents.health()
    agents.shutdown()
    print_json({"result": result, "health": health, "event_bus": bus.stats()})


def run_cognitive(args: argparse.Namespace) -> None:
    core = CognitiveCoreRuntime(ROOT)
    result = core.process(session_id=args.session, text=args.text, source=args.source)
    shutdown = core.shutdown()
    print_json({"cognitive_loop": result, "shutdown": shutdown})


def run_multimodal(args: argparse.Namespace) -> None:
    core = CognitiveCoreRuntime(ROOT)
    result = core.run_multimodal_cycle(session_id=args.session, interruption_rms=args.interrupt_level)
    shutdown = core.shutdown()
    print_json({"multimodal_cycle": result, "shutdown": shutdown})


def run_agent_create(args: argparse.Namespace) -> None:
    bus = EventBus()
    registry = AgentRegistry(bus)
    spec = AgentSpec(
        name=args.name,
        objective=args.objective,
        capabilities=["project.monitor"] if args.monitor else ["task.execute"],
        tools=["filesystem.read", "terminal.read"] if args.monitor else ["memory.read"],
        memory_access=["project", "experience"],
        permissions=["read", "execute"],
    )
    created = registry.create_agent(spec)
    executed = registry.run_agent(created["agent_id"], {"project": args.project})
    print_json({"created": created, "execution": executed, "agents": registry.list_agents(), "event_bus": bus.stats()})


def run_workflow(args: argparse.Namespace) -> None:
    bus = EventBus()
    registry = AgentRegistry(bus)
    engine = WorkflowEngine(bus, registry)
    workflow = engine.create_from_text(args.text)
    registered = engine.register_workflow(workflow)
    executed = engine.execute_workflow(workflow.workflow_id, {"text": args.text})
    print_json({"registered": registered, "execution": executed, "runs": engine.recent_runs(), "event_bus": bus.stats()})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Nexora active debug execution runner.")
    sub = parser.add_subparsers(dest="command", required=True)

    voice = sub.add_parser("voice", help="Debug voice without full Jarvis.")
    voice.add_argument("--device", type=int, default=None, help="speech_recognition microphone device index.")
    voice.add_argument("--microphones", action="store_true", help="List available microphones.")
    voice.add_argument("--sample", action="store_true", help="Record a short audio-level sample.")
    voice.add_argument("--stt", action="store_true", help="Run one speech-to-text capture.")
    voice.add_argument("--tts", action="store_true", help="Speak the provided text.")
    voice.add_argument("--seconds", type=float, default=3.0)
    voice.add_argument("--language", default="en-IN")
    voice.add_argument("--text", default="Hello. Nexora systems online.")
    voice.set_defaults(func=run_voice)

    voice_loop = sub.add_parser("voice-loop", help="Run one natural voice loop cycle with VAD and interruption.")
    voice_loop.add_argument("--device", type=int, default=None)
    voice_loop.add_argument("--wake-word", default="g")
    voice_loop.add_argument("--vad-threshold", type=float, default=120.0)
    voice_loop.add_argument("--interrupt-threshold", type=float, default=150.0)
    voice_loop.add_argument("--interrupt-level", type=float, default=180.0)
    voice_loop.add_argument("--seconds", type=float, default=4.0)
    voice_loop.add_argument("--language", default="en-IN")
    voice_loop.set_defaults(func=run_voice_loop)

    camera = sub.add_parser("camera", help="Debug only OpenCV camera capture.")
    camera.add_argument("--index", type=int, default=0)
    camera.add_argument("--frames", type=int, default=30)
    camera.set_defaults(func=run_camera)

    vision = sub.add_parser("vision", help="Run current-frame vision pipeline.")
    vision.add_argument("--index", type=int, default=0)
    vision.add_argument("--intent", default="what do you see")
    vision.add_argument("--no-objects", action="store_true")
    vision.add_argument("--no-ocr", action="store_true")
    vision.set_defaults(func=run_vision)

    nlp = sub.add_parser("nlp", help="Debug Tamil-English NLP routing.")
    nlp.add_argument("text")
    nlp.set_defaults(func=run_nlp)

    agents = sub.add_parser("agents", help="Run the three-agent stable runtime.")
    agents.add_argument("text")
    agents.set_defaults(func=run_agents)

    cognitive = sub.add_parser("cognitive", help="Run full Cognitive Core loop once.")
    cognitive.add_argument("text")
    cognitive.add_argument("--session", default="debug")
    cognitive.add_argument("--source", default="text", choices=["text", "voice", "vision"])
    cognitive.set_defaults(func=run_cognitive)

    multimodal = sub.add_parser("multimodal", help="Run one continuous multimodal (voice->cognitive) cycle.")
    multimodal.add_argument("--session", default="debug")
    multimodal.add_argument("--interrupt-level", type=float, default=None)
    multimodal.set_defaults(func=run_multimodal)

    agent_create = sub.add_parser("agent-create", help="Create and run a dynamic agent.")
    agent_create.add_argument("--name", default="ProjectMonitorAgent")
    agent_create.add_argument("--objective", default="Monitor my project and report failures.")
    agent_create.add_argument("--project", default="current project")
    agent_create.add_argument("--monitor", action="store_true")
    agent_create.set_defaults(func=run_agent_create)

    workflow = sub.add_parser("workflow", help="Create and execute a workflow from natural text.")
    workflow.add_argument("text")
    workflow.set_defaults(func=run_workflow)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    args.func(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
