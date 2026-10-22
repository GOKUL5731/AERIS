export type PlanningContext = {
  lastTarget?: string;
  lastCommand?: string;
  lastTaskId?: string;
  lastTopic?: string;
  lastMode?: string;
};

export type PlannerProfile = {
  user_name?: string;
};

export type PrimitiveAction = Record<string, unknown>;

export type OpenWorldPlan = {
  goal: string;
  desired_state: Record<string, unknown>;
  required_capabilities: string[];
  actions: PrimitiveAction[];
  target?: string;
  usedContext?: boolean;
  missing_capabilities: string[];
  needsClarification?: boolean;
};

export type OpenWorldPlannerOptions = {
  textForWriting?: (input: string) => string;
  appUrl?: string;
};

function normalizedInput(input: string) {
  return input
    .toLowerCase()
    .replace(/\bacounts?\b/g, "account")
    .replace(/\bclike\b/g, "click")
    .replace(/\bmee+\b/g, "me")
    .replace(/\bnote\s+pad\b/g, "notepad")
    .replace(/\bfile\s+explorer\b/g, "explorer")
    .replace(/\bu\b/g, "you")
    .replace(/\br\b/g, "are")
    .replace(/\s+/g, " ")
    .trim();
}

function firstProfileSelectionTarget(input: string, context: PlanningContext = {}) {
  const normalized = normalizedInput(input);
  const wantsFirst = /\b(first|1st|top|left\s*most|leftmost)\b/i.test(normalized);
  const wantsAccount = /\b(account|profile|chrome\s+profile|user)\b/i.test(normalized);
  const wantsSelect = /\b(choose|select|click|open|use|pick)\b/i.test(normalized);
  if (!wantsFirst || !wantsAccount || !wantsSelect) return "";
  if (/\bchrome\b/i.test(normalized)) return "chrome";
  if (context.lastTarget && /\b(it|that|this|there|same|current|opened)\b/i.test(normalized)) return context.lastTarget;
  if (context.lastTarget && /chrome/i.test(context.lastTarget)) return context.lastTarget;
  return "";
}

export function normalizeCommandText(input: string) {
  return input
    .replace(/\bnote\s+pad\b/gi, "notepad")
    .replace(/\bfile\s+explorer\b/gi, "explorer")
    .replace(/\bgoogle\s+and\s+search\b/gi, "google search")
    .replace(/\bopen\s+google\s+and\s+search\b/gi, "open google search")
    .replace(/\bopen\s+chrome\s+search\b/gi, "open chrome and search")
    .replace(/\bopen\s+edge\s+search\b/gi, "open edge and search")
    .replace(/\s+/g, " ")
    .trim();
}

function requestedTopic(input: string) {
  const cleaned = input
    .replace(/\b(open|launch|start|google|chrome|edge|browser|search|for|write|type|about|please)\b/gi, " ")
    .replace(/\s+/g, " ")
    .trim();
  return cleaned || "the requested topic";
}

export function powerAction(input: string) {
  const normalized = normalizedInput(input);
  if (/\b(shutdown|shut\s*down|power\s*off|turn\s*off)\b/i.test(normalized)) return "shutdown";
  if (/\b(restart|reboot)\b/i.test(normalized)) return "restart";
  if (/\bsleep\b/i.test(normalized)) return "sleep";
  if (/\bhibernate|hybernate\b/i.test(normalized)) return "hibernate";
  if (/\b(log\s*out|sign\s*out)\b/i.test(normalized)) return "logoff";
  return "";
}

export function hasPowerConfirmation(input: string) {
  return /\b(confirm|yes\s+confirm|execute\s+now|do\s+it\s+now)\b/i.test(normalizedInput(input));
}

export function isScreenRequest(input: string) {
  return /\b(screenshot|screen\s*shot|capture\s+screen|share\s+(my\s+)?screen|show\s+(my\s+)?screen)\b/i.test(input);
}

export function isDesktopSemanticRequest(input: string) {
  return /\b(?:what|tell\s+me\s+what|can\s+you)\s+(?:do\s+you\s+)?see\b.*\b(screen|desktop|system|window|app)\b/i.test(input)
    || /\b(?:read|understand|inspect|observe)\b.*\b(screen|desktop|current\s+window)\b/i.test(input);
}

export function isCameraAnswerRequest(input: string) {
  return /\b(what\s+do\s+you\s+see|can\s+you\s+see|are\s+you\s+see|see\s+me|look\s+at\s+(me|camera)|camera\s+answer)\b/i.test(input);
}

export function isVisionRequest(input: string) {
  return isCameraAnswerRequest(input) || /\b(open|start|enable|show|launch)?\s*(vision|camera|webcam|gesture|hand\s+control)\b/i.test(input);
}

function appTarget(input: string) {
  if (/\b(?:open|launch|start)\s+(?:apps?|applications?|programs?)\s*$/i.test(input)) return "";
  const match = input.match(/\b(?:open|launch|start)\s+([a-z0-9 ._-]+)/i);
  const target = match?.[1]
    ?.replace(/\s+(and|then)\s+.*$/i, "")
    .replace(/\b(search|write|type|about|for)\b.*$/i, "")
    .trim();
  if (target) return target;
  if (/^(notepad|calculator|calc|chrome|edge|explorer|vscode|paint)$/i.test(input.trim())) return input.trim();
  return "";
}

function cleanTargetPhrase(value: string) {
  return value
    .replace(/^\s*(?:the|my|this|that)\s+/i, "")
    .replace(/\s+(?:window|app|application|program|tab)\s*$/i, "")
    .replace(/\s+(?:please|now)\s*$/i, "")
    .replace(/\s+/g, " ")
    .trim();
}

function actionTargetPhrase(input: string) {
  const normalized = normalizedInput(input);
  const match = normalized.match(/^(?:please\s+)?(?:close|quit|exit|minimi[sz]e|hide|maximi[sz]e|expand|restore|focus|switch\s+to|bring\s+up|show|click|manage)\s+(?:the\s+)?(.+)$/i);
  if (!match?.[1]) return "";
  const target = cleanTargetPhrase(match[1]);
  if (!target || /^(all|all windows|all apps|all applications|all programs|apps|applications|programs|windows)$/i.test(target)) return "";
  return target;
}

function edgeTarget(input: string, context: PlanningContext = {}) {
  const normalized = normalizedInput(input);
  if (context.lastTarget && /^(?:move (?:the )?(?:mouse|pointer|cursor) to|click|choose|select|press)\b/i.test(normalized)
      && !/\b(?:in|inside)\s+/i.test(normalized)) {
    return { target: context.lastTarget, usedContext: true };
  }
  if (/\ball\s+(windows|apps|applications|programs)\b/.test(normalized)) return { target: "all_windows", usedContext: false };
  const visualTarget = normalized.match(/\b(?:click|choose|select|press)\b.+\b(?:in|inside)\s+([a-z0-9 ._-]+)$/i)?.[1];
  if (visualTarget) return { target: cleanTargetPhrase(visualTarget), usedContext: false };
  const explicit = actionTargetPhrase(normalized)
    || normalized.match(/\b(?:in|inside)\s+([a-z0-9 ._-]+?)(?:\s+(?:and|then|write|type|choose|select)\b|$)/i)?.[1]
    || "";
  if (explicit && !/^(it|that|this|there|current|same|previous)(\s+window|\s+app)?$/i.test(explicit)) return { target: explicit, usedContext: false };
  const opening = appTarget(normalized);
  if (opening) return { target: opening, usedContext: false };
  if (context.lastTarget && (/\b(it|that|this|same|previous|opened app|current window|there)\b/i.test(normalized)
      || /^(?:please\s+)?(?:write|type|minimi[sz]e|maximi[sz]e|restore|focus|close)\b/i.test(normalized))) {
    return { target: context.lastTarget, usedContext: true };
  }
  return { target: "", usedContext: false };
}

function searchIntent(input: string) {
  const match = input.match(/\b(?:open\s+)?(?:google|chrome|edge|browser)?\s*(?:search|google)\s+(?:for\s+)?(.+)/i);
  if (!match?.[1]) return "";
  return match[1]
    .replace(/^(and\s+)?search\s+/i, "")
    .replace(/\s+and\s+open\s*$/i, "")
    .replace(/\s+(and|then)\s+(?:open|show|click)\s*$/i, "")
    .trim();
}

function urlIntent(input: string) {
  return input.match(/\b(?:open|launch|start)\s+(https?:\/\/\S+|[a-z0-9.-]+\.[a-z]{2,}(?:\/\S*)?)/i)?.[1] || "";
}

function webAppUrl(target: string) {
  const normalized = normalizedInput(target);
  const known: Record<string, string> = {
    gmail: "https://mail.google.com",
    "google mail": "https://mail.google.com",
    whatsapp: "https://web.whatsapp.com",
    "whatsapp web": "https://web.whatsapp.com",
    google: "https://www.google.com",
    youtube: "https://www.youtube.com",
    spotify: "https://open.spotify.com",
  };
  return known[normalized] || "";
}

function capabilityIntent(input: string) {
  const normalized = normalizedInput(input);
  const rules: Array<{ capability: string; pattern: RegExp; apps: string[]; fileTypes: string[] }> = [
    {
      capability: "video_editing",
      pattern: /\b(video|clip|movie|footage|trim|cut|caption|subtitle|render|export)\b/i,
      apps: ["DaVinci Resolve", "Kdenlive", "Shotcut", "Blender", "CapCut", "Clipchamp", "FFmpeg"],
      fileTypes: ["mp4", "mov", "mkv", "avi", "webm"],
    },
    {
      capability: "audio_editing",
      pattern: /\b(audio|song|voice|podcast|mix|noise|volume|audacity)\b/i,
      apps: ["Audacity", "Ocenaudio", "FFmpeg", "DaVinci Resolve"],
      fileTypes: ["mp3", "wav", "m4a", "aac", "flac"],
    },
    {
      capability: "image_editing",
      pattern: /\b(image|photo|picture|design|draw|paint|crop|resize|photoshop|gimp)\b/i,
      apps: ["Photoshop", "GIMP", "Paint.NET", "Krita", "Canva", "Paint"],
      fileTypes: ["png", "jpg", "jpeg", "webp", "gif", "svg"],
    },
    {
      capability: "document_editing",
      pattern: /\b(document|docx|pdf|word|write|format|resume|report)\b/i,
      apps: ["Microsoft Word", "LibreOffice Writer", "Google Docs", "WordPad"],
      fileTypes: ["docx", "doc", "pdf", "rtf", "txt"],
    },
    {
      capability: "presentation_editing",
      pattern: /\b(presentation|slides?|pptx|powerpoint|deck)\b/i,
      apps: ["PowerPoint", "LibreOffice Impress", "Google Slides"],
      fileTypes: ["pptx", "ppt", "odp"],
    },
    {
      capability: "code_editing",
      pattern: /\b(code|project|repo|repository|debug|build|test|cursor|vscode|visual studio code)\b/i,
      apps: ["Cursor", "Visual Studio Code", "Notepad++", "Git", "PowerShell"],
      fileTypes: ["py", "ts", "tsx", "js", "json", "md"],
    },
  ];
  const actionWords = /\b(edit|trim|cut|export|convert|compress|caption|subtitle|improve|enhance|open|work\s+on|use|fix|debug|build|test|make|create)\b/i;
  if (!actionWords.test(normalized)) return null;
  const match = rules.find((rule) => rule.pattern.test(normalized));
  if (!match) return null;
  return {
    ...match,
    goal: normalized,
    needsArtifact: /\b(this|latest|newest|recent|file|video|audio|image|photo|document|presentation|project)\b/i.test(normalized),
    allowInstallProposal: true,
  };
}

function spotifyPlayIntent(input: string) {
  const normalized = normalizedInput(input);
  if (!/\bspotify\b/i.test(normalized) && !/\b(play|pause|resume|song|music|playlist|artist)\b/i.test(normalized)) {
    return null;
  }
  if (!/\bspotify\b/i.test(normalized)) return null;
  if (!/\b(open|launch|start|play|pause|resume|song|music|playlist|artist)\b/i.test(normalized)) return null;

  let kind = "auto";
  if (/\bplaylist\b/i.test(normalized)) kind = "playlist";
  else if (/\bartist\b/i.test(normalized)) kind = "artist";
  else if (/\bsong|track\b/i.test(normalized)) kind = "song";

  const direct = normalized.match(/\bplay\s+(.+?)\s+(?:on|in|from)\s+spotify\b/i)?.[1]
    || normalized.match(/\bspotify\s+(?:play|search|find)\s+(.+)$/i)?.[1]
    || normalized.match(/\bopen\s+spotify\s+(?:and\s+)?(?:play|search|find)\s+(.+)$/i)?.[1]
    || "";
  const operation = /\bpause\b/i.test(normalized) ? "pause" : /\bresume\b/i.test(normalized) ? "resume" : "play";
  const query = operation !== "play" && !direct ? "" : (direct || normalized)
    .replace(/\b(open|launch|start|spotify|and|then|please|play|search|find|song|track|playlist|artist|music|on|in|from)\b/gi, " ")
    .replace(/\b(pause|resume)\b/gi, " ")
    .replace(/\s+/g, " ")
    .trim();

  return {
    query,
    kind,
    operation,
  };
}

export function compileOpenWorldPlan(
  input: string,
  context: PlanningContext = {},
  profile: PlannerProfile = {},
  options: OpenWorldPlannerOptions = {},
): OpenWorldPlan {
  // Exact, quoted control names refer to the live UI, not executable names.
  const inspect = input.trim().match(/^inspect controls(?: in (.+))?$/i);
  const fill = input.trim().match(/^fill "([^"]+)" with "([\s\S]*)"(?: in (.+))?$/i);
  const click = input.trim().match(/^click "([^"]+)"(?: in (.+?))? and expect "([^"]+)"$/i);
  if (inspect || fill || click) {
    const explicitTarget = inspect?.[1] || fill?.[3] || click?.[2];
    const uiTarget = explicitTarget?.trim() || context.lastTarget || "";
    const action: PrimitiveAction = !uiTarget
      ? { type: "command.needs_clarification", message: "Which app should I inspect or edit?" }
      : inspect ? { type: "ui.inspect", target: uiTarget }
      : fill ? { type: "ui.fill", target: uiTarget, name: fill[1], text: fill[2] }
      : { type: "ui.click", target: uiTarget, name: click![1], expect_visible: click![3] };
    return { goal: "visible_control_interaction", desired_state: {},
      required_capabilities: ["WINDOWS_EDGE", String(action.type)], actions: [action],
      target: uiTarget, usedContext: !explicitTarget && !!uiTarget,
      missing_capabilities: [], needsClarification: !uiTarget };
  }
  const normalized = normalizeCommandText(input.trim());
  const normalizedLower = normalizedInput(normalized);
  const actions: PrimitiveAction[] = [];
  const required = new Set<string>(["WINDOWS_EDGE"]);
  const targetInfo = edgeTarget(normalized, context);
  const target = targetInfo.target;
  const power = powerAction(normalized);
  const wantsWrite = /\b(write|type)\s+(about\s+)?/i.test(normalized);
  const wantsClick = /\b(click|by clicking|move(?: my)? pointer|mouse|pointer)\b/i.test(normalized);
  const wantsFocus = /\b(focus|move(?: my)? pointer|manage|window|click)\b/i.test(normalized);
  const firstProfileTarget = firstProfileSelectionTarget(normalized, context);
  const windowOperation = /\bmake\s+(?:it|that|this)\s+bigger\b/i.test(normalized) ? "maximize"
    : normalized.match(/\b(maximize|minimize|restore|close)\b/i)?.[1]?.toLowerCase();
  const wantsRestoreAll = /\b(open|show)\s+all\s+windows\b/i.test(normalized)
    || /\b(restore|bring\s+back)\s+(all\s+)?(windows|apps?|applications?|programs?)\b/i.test(normalized);
  const wantsMaximizeAll = /\b(maximi[sz]e|expand)\s+(all\s+)?(windows|apps?|applications?|programs?)\b/i.test(normalized);
  const wantsCloseAll = /\b(close|quit|exit)\s+(all\s+)?(apps?|applications?|programs?|windows?)\b/i.test(normalized);
  const wantsEndAll = /\b(end|kill|stop|terminate)\s+(all\s+)?(tasks?|apps?|applications?|programs?)\b/i.test(normalized);
  const wantsMinimizeAll = /\b(minimize|hide)\s+all\s*$/i.test(normalized)
    || /\b(minimize|hide)\s+(all\s+)?(apps?|applications?|programs?|windows?)\b/i.test(normalized);
  const vagueOpenApps = /\b(open|launch|start)\s+(apps?|applications?|programs?)\s*$/i.test(normalized);
  const newestFileMatch = normalized.match(/\b(?:open|show|find)\s+(?:the\s+)?(?:newest|latest|recent)\s+([a-z0-9]+)\s*(?:file|document)?\b/i);
  const spotifyIntent = spotifyPlayIntent(normalized);
  const broadCapability = capabilityIntent(normalized);

  let goal = "computer_action";
  const desiredState: Record<string, unknown> = {};

  if (power && !hasPowerConfirmation(normalized)) {
    goal = `confirm_${power}`;
    desiredState.power_confirmation_required = power;
    actions.push({ type: "system.confirmation_required", target: power, verify: "none" });
  } else if (power) {
    goal = `power_${power}`;
    desiredState.power_operation = power;
    actions.push({ type: "system.power", operation: power, target: "windows", verify: "command_issued" });
  } else if (wantsEndAll) {
    goal = "end_user_applications";
    desiredState.visible_user_apps = "closed";
    actions.push({ type: "process.end_user_apps", target: "visible_user_apps", force: /\b(force|hard|kill)\b/i.test(normalized), verify: "processes_closed" });
  } else if (wantsCloseAll) {
    goal = "close_user_windows";
    desiredState.visible_user_windows = "closed";
    actions.push({ type: "window.close_all", target: "visible_user_apps", verify: "windows_closed" });
  } else if (wantsRestoreAll) {
    goal = "restore_all_windows";
    desiredState.windows = "restored";
    actions.push({ type: "window.restore_all", target: "all_windows", verify: "windows_restored" });
  } else if (wantsMaximizeAll) {
    goal = "maximize_all_windows";
    desiredState.windows = "maximized";
    actions.push({ type: "window.maximize_all", target: "all_windows", verify: "windows_maximized" });
  } else if (wantsMinimizeAll) {
    goal = "minimize_all_windows";
    desiredState.windows = "minimized";
    actions.push({ type: "window.minimize_all", target: "all_windows", verify: "windows_minimized" });
  } else if (isDesktopSemanticRequest(normalized)) {
    goal = "understand_current_screen";
    desiredState.screen_observation = "fresh_semantic_capture";
    required.add("SCREEN_CAPTURE");
    required.add("SCREEN_OCR");
    actions.push({ type: "screen.observe", target: target || undefined, verify: "fresh_screen_ocr" });
  } else if (isScreenRequest(normalized)) {
    goal = "capture_screen";
    desiredState.screen_capture = "latest";
    required.add("SCREEN_CAPTURE");
    actions.push({ type: "screenshot.capture", target: "screen", verify: "image_captured" });
  } else if (isCameraAnswerRequest(normalized)) {
    goal = "answer_from_camera";
    desiredState.camera_observation = "fresh";
    required.add("CAMERA");
    required.add("VISION");
    actions.push({ type: "vision.describe", target: "camera", label: profile.user_name || "Gokul", object_detection: true, verify: "camera_observation" });
  } else if (isVisionRequest(normalized)) {
    goal = "open_vision_overlay";
    desiredState.vision_overlay = "running";
    required.add("CAMERA");
    required.add("VISION");
    actions.push({ type: "vision.open", target: "camera", label: profile.user_name || "Gokul", hand_control: true, verify: "process_started" });
  } else if (firstProfileTarget) {
    goal = `select_first_profile_${firstProfileTarget}`;
    desiredState.profile_selection = { target: firstProfileTarget, ordinal: 1, observed: true };
    required.add("SCREEN_CAPTURE");
    required.add("MOUSE_CONTROL");
    actions.push({ type: "visual.select_first_profile", target: firstProfileTarget, ordinal: 1, verify: "profile_picker_observed" });
  } else if (spotifyIntent) {
    goal = spotifyIntent.query ? `play_spotify_${spotifyIntent.query}` : "open_spotify";
    desiredState.media = {
      provider: "spotify",
      operation: spotifyIntent.operation,
      query: spotifyIntent.query || null,
      kind: spotifyIntent.kind,
    };
    required.add("MEDIA_CONTROL");
    required.add("BROWSER_CONTROL");
    actions.push({
      type: "spotify.play",
      query: spotifyIntent.query,
      kind: spotifyIntent.kind,
      operation: spotifyIntent.operation,
      verify: "spotify_window",
    });
  } else if (broadCapability && !wantsWrite) {
    goal = `resolve_${broadCapability.capability}`;
    desiredState.capability = {
      id: broadCapability.capability,
      goal: broadCapability.goal,
      candidate_apps: broadCapability.apps,
      file_types: broadCapability.fileTypes,
      needs_artifact: broadCapability.needsArtifact,
    };
    required.add("APPLICATION_DISCOVERY");
    required.add("CAPABILITY_GRAPH");
    actions.push({
      type: "capability.resolve",
      capability: broadCapability.capability,
      goal: broadCapability.goal,
      candidate_apps: broadCapability.apps,
      file_types: broadCapability.fileTypes,
      needs_artifact: broadCapability.needsArtifact,
      allow_install_proposal: broadCapability.allowInstallProposal,
      verify: "capability_resolution",
    });
  } else if (windowOperation && target === "all_windows" && windowOperation === "minimize") {
    goal = "minimize_all_windows";
    desiredState.windows = "minimized";
    actions.push({ type: "window.minimize_all", target: "all_windows", verify: "windows_minimized" });
  } else if (windowOperation && target && target !== "all_windows") {
    goal = `${windowOperation}_${target}_window`;
    desiredState.window = { target, operation: windowOperation };
    actions.push({ type: `window.${windowOperation}`, target, verify: "window_state" });
  }

  const coordMatch = normalized.match(/\b(?:move\s+(?:my\s+)?(?:mouse|pointer|cursor)\s+(?:to\s+)?)?x?\s*(\d{2,4})\s*[, ]\s*y?\s*(\d{2,4})\b/i);
  if (/\bmove\s+(?:my\s+)?(?:mouse|pointer|cursor)\b/i.test(normalized) && !target) {
    goal = "move_mouse_pointer";
    required.add("MOUSE_CONTROL");
    if (coordMatch) {
      desiredState.pointer = { x: Number(coordMatch[1]), y: Number(coordMatch[2]) };
      actions.push({ type: "mouse.move", x: Number(coordMatch[1]), y: Number(coordMatch[2]) });
    } else {
      desiredState.pointer = "screen_center";
      actions.push({ type: "mouse.move_center" });
    }
  }

  const query = searchIntent(normalized);
  const url = urlIntent(normalized);
  const wantsAerisTab = /\b(open|show|focus|switch)\b.*\baeris\b.*\b(tab|chrome|edge|browser)\b/i.test(normalized);
  const app = appTarget(normalized);
  const webUrl = webAppUrl(app || normalized);
  if (!isDesktopSemanticRequest(normalized) && !isScreenRequest(normalized) && !isCameraAnswerRequest(normalized) && !isVisionRequest(normalized)) {
    if (vagueOpenApps) {
      goal = "clarify_open_app_target";
      actions.push({ type: "command.needs_clarification", target: input, message: "Tell me which app you want me to open, like Gmail, WhatsApp, Notepad, Chrome, or Calculator.", verify: "none" });
    } else if (newestFileMatch?.[1]) {
      const extension = newestFileMatch[1].replace(/^\./, "").toLowerCase();
      goal = `open_latest_${extension}_file`;
      desiredState.file = { extension, sort: "modified_desc", opened: true };
      required.add("FILE_DISCOVERY");
      actions.push({ type: "file.open_recent", extension, directory: "downloads", verify: "window_exists" });
    } else if (wantsAerisTab) {
      goal = "open_aeris_dialog";
      desiredState.browser_url = options.appUrl || "https://aeris-cloud.aeris-cloud.workers.dev/dialog";
      actions.push({ type: "browser.open_url", url: desiredState.browser_url, browser: /\bedge\b/i.test(normalized) ? "edge" : "chrome", verify: "window_exists" });
    } else if (webUrl) {
      goal = `open_web_app_${app || requestedTopic(normalized)}`;
      desiredState.browser_url = webUrl;
      actions.push({ type: "browser.open_url", url: webUrl, browser: /\bedge\b/i.test(normalized) ? "edge" : "chrome", verify: "window_exists" });
    } else if (query) {
      goal = `search_web_${query}`;
      desiredState.search_query = query;
      required.add("BROWSER_CONTROL");
      actions.push({ type: "browser.search", query, browser: /\bedge\b/i.test(normalized) ? "edge" : "chrome", verify: "window_exists" });
    } else if (url) {
      goal = `open_url_${url}`;
      desiredState.browser_url = url;
      required.add("BROWSER_CONTROL");
      actions.push({ type: "browser.open_url", url, browser: /\bedge\b/i.test(normalized) ? "edge" : "chrome", verify: "window_exists" });
    } else if (!actions.length && !wantsWrite && app) {
      goal = `open_application_${app}`;
      desiredState.application = { name: app, running: true };
      actions.push({ type: "application.open", target: app, verify: "window_exists" });
    }
  }

  if (!firstProfileTarget && target && target !== "all_windows" && wantsFocus) {
    required.add("WINDOW_CONTROL");
    actions.push({ type: "window.focus", target });
  }
  if (!firstProfileTarget && target && target !== "all_windows" && wantsClick) {
    required.add("MOUSE_CONTROL");
    required.add("SCREEN_CAPTURE");
    actions.push({ type: "visual.autonomous", target, command: normalized, verify: "observe_act_verify" });
  }

  if (wantsWrite && (!target || target === "all_windows")) {
    actions.length = 0;
    actions.push({ type: "command.needs_clarification", target: input, message: "Which app should I write in? Open or name the app first.", verify: "none" });
  } else if (wantsWrite) {
    const typingTarget = /\bnotepad\b/i.test(normalized) ? "notepad" : target;
    const literal = input.match(/\b(?:write|type)\s+(?:["']([^"']+)["']|(.+))$/i);
    const content = options.textForWriting ? options.textForWriting(input)
      : (literal?.[1] || literal?.[2] || requestedTopic(input));
    goal = typingTarget ? `write_text_in_${typingTarget}` : "write_text";
    desiredState.text_inserted = { target: typingTarget || "active_window", content_preview: content.slice(0, 80) };
    required.add("KEYBOARD_CONTROL");
    if (/\b(open|launch|start)\b/i.test(normalized) && typingTarget && typingTarget !== "chrome" && typingTarget !== "edge") {
      actions.unshift({ type: "application.open", target: typingTarget, verify: "window_exists" });
      if (typingTarget === "notepad") {
        actions.push({ type: "document.new", target: "notepad", verify: "untitled_empty_editor" });
      }
    }
    if (typingTarget) {
      actions.push({ type: "window.focus", target: typingTarget });
    }
    actions.push({ type: "keyboard.type", text: content, target: typingTarget, click_first: false, verify: "text_readback" });
  }

  if (!actions.length) {
    goal = /^(open|launch|start)\s*$/i.test(normalized) ? "clarify_open_target" : "clarify_unknown_goal";
    actions.push({ type: "command.needs_clarification", target: input, message: "Tell me the app, website, file, or window you want me to use.", verify: "none" });
  }

  return {
    goal,
    desired_state: desiredState,
    required_capabilities: Array.from(required),
    actions,
    target,
    usedContext: targetInfo.usedContext,
    missing_capabilities: [],
    needsClarification: actions.some((action) => action.type === "command.needs_clarification"),
  };
}
