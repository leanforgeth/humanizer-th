#!/usr/bin/env node
/**
 * Zero-dependency Node >= 18 CLI installer for the humanizer-th Agent Skill.
 * Enables direct installation via:
 *   npx github:leanforgeth/humanizer-th
 *   npx github:leanforgeth/humanizer-th --global --agent codex claude-code antigravity
 */

import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const SKILL_NAME = "humanizer-th";
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "..");
const SOURCE_SKILL_DIR = path.join(REPO_ROOT, "skills", SKILL_NAME);

/**
 * Relative skill paths that older releases shipped and that have since been removed or
 * renamed. Maintainers: when you remove or rename a path under skills/humanizer-th/,
 * append the old relative path here so installs from that release stay replaceable
 * (and removable) without --force.
 */
const FORMERLY_SHIPPED = new Set([]);

const warnedEnv = new Set();

const SUPPORTED_AGENTS = [
  "agents",
  "codex",
  "claude-code",
  "antigravity",
  "cursor",
  "gemini-cli",
  "opencode",
];

function homeDir(isGlobal) {
  // An env var that is set but empty must not silently fall through to the OS home;
  // with HOME= USERPROFILE= we cannot tell where a global install belongs.
  const fromEnv = process.env.HOME !== undefined ? process.env.HOME : process.env.USERPROFILE;
  const home = fromEnv !== undefined ? fromEnv : os.homedir();
  if (isGlobal && !path.isAbsolute(home || "")) {
    throw new Error("cannot determine an absolute home directory; set HOME");
  }
  return home;
}

function absoluteEnv(name, fallback) {
  const value = process.env[name];
  if (!value) return null;
  if (path.isAbsolute(value)) return value;
  // resolveAgentBase runs once per agent; say this once per process, not seven times.
  if (!warnedEnv.has(name)) {
    warnedEnv.add(name);
    console.error(`Warning: ignoring relative ${name}=${value}; using ${fallback}`);
  }
  return null;
}

function resolveAgentBase(agent, isGlobal, cwd) {
  const home = homeDir(isGlobal);

  if (!isGlobal) {
    switch (agent) {
      case "agents":
      case "codex":
      case "antigravity":
        return path.join(cwd, ".agents", "skills");
      case "claude-code":
        return path.join(cwd, ".claude", "skills");
      case "cursor":
        return path.join(cwd, ".cursor", "skills");
      case "gemini-cli":
        return path.join(cwd, ".gemini", "skills");
      case "opencode":
        return path.join(cwd, ".opencode", "skills");
      default:
        throw new Error(`Unsupported agent: ${agent}`);
    }
  }

  // Global paths aligned with skills@1.10.1
  const xdgConfig = absoluteEnv("XDG_CONFIG_HOME", path.join(home, ".config")) || path.join(home, ".config");
  const claudeDir =
    absoluteEnv("CLAUDE_CONFIG_DIR", path.join(home, ".claude")) || path.join(home, ".claude");
  const codexOverride = absoluteEnv("CODEX_HOME", path.join(home, ".agents", "skills"));
  const codexDir = codexOverride || path.join(home, ".codex");

  switch (agent) {
    case "agents":
      return path.join(home, ".agents", "skills");
    case "codex":
      return codexOverride
        ? path.join(codexDir, "skills")
        : path.join(home, ".agents", "skills");
    case "claude-code":
      return path.join(claudeDir, "skills");
    case "antigravity":
      return path.join(home, ".gemini", "config", "skills");
    case "cursor":
      return path.join(home, ".cursor", "skills");
    case "gemini-cli":
      return path.join(home, ".gemini", "skills");
    case "opencode":
      return path.join(xdgConfig, "opencode", "skills");
    default:
      throw new Error(`Unsupported agent: ${agent}`);
  }
}

function printHelp() {
  console.log(`humanizer-th installer (zero-dependency Node >= 18 CLI)

Usage:
  npx github:leanforgeth/humanizer-th [options]

Options:
  -p, --project           Install into current project (default)
  -g, --global            Install into user-level global agent directories
  -a, --agent <names...>  Target agents: ${SUPPORTED_AGENTS.join(", ")}
                          (default: agents claude-code)
                          Also accepts the --agent=codex,claude-code form.
                          Quote the wildcard to target every agent: --agent "*"
      --copy              Copy files instead of linking agent targets to canonical copy
      --dry-run           Show planned actions without modifying files
      --list              Show packaged skill files and exit
      --uninstall         Remove installed ${SKILL_NAME} from selected scope/agents
      --force             Replace or remove a target that is not a ${SKILL_NAME} install
  -h, --help              Show this help message

Recommended universal installer (skills.sh):
  npx skills add leanforgeth/humanizer-th -g -a codex claude-code antigravity -y
`);
}

function addAgents(value, opts) {
  let consumed = 0;
  for (const item of value.split(",")) {
    const trimmed = item.trim();
    if (trimmed) {
      opts.agents.push(trimmed);
      consumed += 1;
    }
  }
  return consumed;
}

function parseArgs(argv) {
  const opts = {
    global: false,
    agents: [],
    copy: false,
    dryRun: false,
    list: false,
    uninstall: false,
    force: false,
    help: false,
  };

  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "-h" || arg === "--help") {
      opts.help = true;
    } else if (arg === "-g" || arg === "--global") {
      opts.global = true;
    } else if (arg === "-p" || arg === "--project") {
      opts.global = false;
    } else if (arg === "--copy") {
      opts.copy = true;
    } else if (arg === "--dry-run") {
      opts.dryRun = true;
    } else if (arg === "--list") {
      opts.list = true;
    } else if (arg === "--uninstall") {
      opts.uninstall = true;
    } else if (arg === "--force") {
      opts.force = true;
    } else if (arg.startsWith("--agent=") || arg.startsWith("-a=")) {
      const value = arg.slice(arg.indexOf("=") + 1);
      if (addAgents(value, opts) === 0) {
        throw new Error("--agent requires at least one agent name");
      }
    } else if (arg === "-a" || arg === "--agent") {
      let consumed = 0;
      while (i + 1 < argv.length && !argv[i + 1].startsWith("-")) {
        i += 1;
        consumed += addAgents(argv[i], opts);
      }
      if (consumed === 0) {
        throw new Error("--agent requires at least one agent name");
      }
    } else {
      throw new Error(`Unknown argument: ${arg}`);
    }
  }

  if (opts.agents.length === 0) {
    opts.agents = ["agents", "claude-code"];
  } else if (opts.agents.includes("*")) {
    opts.agents = [...SUPPORTED_AGENTS];
  } else {
    for (const a of opts.agents) {
      if (!SUPPORTED_AGENTS.includes(a)) {
        throw new Error(
          `Unsupported agent '${a}'. Supported: ${SUPPORTED_AGENTS.join(", ")}`
        );
      }
    }
  }
  return opts;
}

function listFiles(root, prefix = "") {
  const results = [];
  for (const entry of fs.readdirSync(root, { withFileTypes: true })) {
    if (isArtifact(entry.name)) continue;
    const rel = prefix ? path.posix.join(prefix, entry.name) : entry.name;
    const full = path.join(root, entry.name);
    if (entry.isDirectory()) {
      results.push(...listFiles(full, rel));
    } else if (entry.isFile()) {
      results.push(rel);
    }
  }
  return results.sort();
}

function copyCleanDir(src, dest) {
  fs.mkdirSync(dest, { recursive: true });
  for (const entry of fs.readdirSync(src, { withFileTypes: true })) {
    // Skip bytecode caches outright: copying them would only create empty dirs.
    if (entry.name === "__pycache__" || isArtifact(entry.name)) continue;
    const s = path.join(src, entry.name);
    const d = path.join(dest, entry.name);
    if (entry.isDirectory()) {
      copyCleanDir(s, d);
    } else if (entry.isFile()) {
      fs.copyFileSync(s, d);
      const mode = fs.statSync(s).mode;
      fs.chmodSync(d, mode);
    }
  }
}

/**
 * Packaging artifacts that never count as content: .DS_Store and *.pyc bytecode anywhere.
 * In the guard walk, only *.pyc is skipped inside __pycache__, so any other file there is
 * real content and must be kept.
 */
function isArtifact(name) {
  return name === ".DS_Store" || name.endsWith(".pyc");
}

function assertSafeTarget(target) {
  const resolved = path.resolve(target);
  const base = path.basename(resolved);
  const parentBase = path.basename(path.dirname(resolved));
  if (base !== SKILL_NAME || parentBase !== "skills") {
    throw new Error(`Refusing unsafe target path: ${resolved}`);
  }
  return resolved;
}

function removeExisting(target) {
  const safe = assertSafeTarget(target);
  if (fs.existsSync(safe) || isSymlink(safe)) {
    fs.rmSync(safe, { recursive: true, force: true });
  }
}

function isSymlink(target) {
  try {
    return fs.lstatSync(target).isSymbolicLink();
  } catch {
    return false;
  }
}

function readFrontmatterName(skillMdPath) {
  const text = fs.readFileSync(skillMdPath, "utf8");
  const block = /^\uFEFF?---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/.exec(text);
  if (!block) return null;
  const nameLine = /^name:[ \t]*["']?([^"'\s]+)["']?[ \t]*$/m.exec(block[1]);
  return nameLine ? nameLine[1] : null;
}

let packageFileCache = null;

function packageFileSet() {
  if (packageFileCache === null) {
    packageFileCache = new Set(listFiles(SOURCE_SKILL_DIR));
  }
  return packageFileCache;
}

/**
 * Decide whether an existing target may be replaced or removed.
 * Only symlinks and intact humanizer-th installs (matching SKILL.md name plus this
 * package's own file list) qualify; anything else is user data and is guarded.
 */
function inspectTarget(target) {
  if (!fs.existsSync(target) && !isSymlink(target)) {
    return { exists: false, replaceable: true, reason: "not installed" };
  }
  if (isSymlink(target)) {
    return { exists: true, replaceable: true, reason: "symlink" };
  }
  let stat;
  try {
    stat = fs.lstatSync(target);
  } catch (err) {
    return { exists: true, replaceable: false, reason: `cannot inspect (${err.code || err.message})` };
  }
  if (!stat.isDirectory()) {
    return { exists: true, replaceable: false, reason: "not a directory" };
  }
  const skillMd = path.join(target, "SKILL.md");
  let skillMdIsFile = false;
  try {
    skillMdIsFile = fs.lstatSync(skillMd).isFile();
  } catch {
    skillMdIsFile = false;
  }
  if (!skillMdIsFile) {
    return { exists: true, replaceable: false, reason: "no SKILL.md" };
  }
  let declaredName = null;
  try {
    declaredName = readFrontmatterName(skillMd);
  } catch {
    declaredName = null;
  }
  if (declaredName !== SKILL_NAME) {
    return {
      exists: true,
      replaceable: false,
      reason: `SKILL.md declares name: ${declaredName === null ? "(unreadable or missing)" : declaredName}`,
    };
  }
  const shipped = packageFileSet();
  const extra = [];
  const walk = (dir, prefix) => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      if (isArtifact(entry.name)) continue;
      const rel = prefix ? path.posix.join(prefix, entry.name) : entry.name;
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) {
        walk(full, rel);
      } else if (entry.isFile()) {
        if (!shipped.has(rel) && !FORMERLY_SHIPPED.has(rel)) extra.push(rel);
      } else {
        extra.push(rel);
      }
    }
  };
  walk(target, "");
  if (extra.length > 0) {
    const shown = extra.slice(0, 5).join(", ");
    const suffix = extra.length > 5 ? `, +${extra.length - 5} more` : "";
    return {
      exists: true,
      replaceable: false,
      reason: `holds files this package does not ship: ${shown}${suffix}`,
    };
  }
  return { exists: true, replaceable: true, reason: "humanizer-th install" };
}

function guardTargets(targetDirs, opts, action) {
  const blocked = [];
  for (const { target } of targetDirs) {
    const state = inspectTarget(target);
    if (state.exists && !state.replaceable) blocked.push({ target, state });
  }
  if (blocked.length === 0) return;
  if (!opts.force) {
    for (const { target, state } of blocked) {
      console.error(`Error: refusing to ${action} ${target}: ${state.reason}`);
    }
    console.error("Nothing was changed. Re-run with --force to override this guard.");
    process.exit(1);
  }
  for (const { target, state } of blocked) {
    console.error(`Warning: --force overrides the guard for ${target}: ${state.reason}`);
  }
}

/**
 * Canonical absolute path of an entry: realpath of its parent plus its own basename.
 * Resolving only the parent keeps a symlink's identity when the entry itself is a link.
 */
function canonicalEntry(target) {
  const resolved = path.resolve(target);
  try {
    return path.join(fs.realpathSync(path.dirname(resolved)), path.basename(resolved));
  } catch {
    return resolved;
  }
}

/** Where a symlink points, resolved through the real paths of its own and destination's parents. */
function linkDestination(link) {
  const raw = fs.readlinkSync(link);
  let parent = path.dirname(path.resolve(link));
  try {
    parent = fs.realpathSync(parent);
  } catch {
    // keep the unresolved parent
  }
  return canonicalEntry(path.resolve(parent, raw));
}

function agentSkillLinks(opts) {
  const links = [];
  const seen = new Set();
  for (const agent of SUPPORTED_AGENTS) {
    let base;
    try {
      base = resolveAgentBase(agent, opts.global, process.cwd());
    } catch {
      continue;
    }
    const link = path.join(base, SKILL_NAME);
    if (seen.has(link)) continue;
    seen.add(link);
    links.push({ agent, link });
  }
  return links;
}

function removeLinksTo(removedRealPaths, opts, scopeLabel) {
  const candidates = agentSkillLinks(opts);
  for (const { agent, link } of candidates) {
    if (!isSymlink(link)) continue;
    let pointsToRemoved = false;
    try {
      const destination = linkDestination(link);
      pointsToRemoved = removedRealPaths.some(
        (removed) => destination === removed || destination.startsWith(removed + path.sep)
      );
    } catch {
      pointsToRemoved = false;
    }
    if (!pointsToRemoved) continue;
    if (opts.dryRun) {
      console.log(`[dry-run] remove link to removed copy (${scopeLabel}/${agent}): ${link}`);
      continue;
    }
    try {
      fs.unlinkSync(link);
      console.log(`Removed link to removed copy (${scopeLabel}/${agent}): ${link}`);
    } catch (err) {
      console.error(`Warning: could not remove link ${link}: ${err.code || err.message}`);
    }
  }

  // Anything still pointing at a removed copy is a broken install; say so instead of
  // leaving the user to discover it later.
  for (const { link } of candidates) {
    if (!isSymlink(link)) continue;
    if (fs.existsSync(link)) continue;
    console.error(`Warning: dangling link not removed: ${link}`);
  }
}

function main() {
  let opts;
  try {
    opts = parseArgs(process.argv.slice(2));
  } catch (err) {
    console.error(`Error: ${err.message}`);
    process.exit(2);
  }

  if (opts.help) {
    printHelp();
    return;
  }

  if (!fs.existsSync(path.join(SOURCE_SKILL_DIR, "SKILL.md"))) {
    console.error(`Error: packaged skill not found at ${SOURCE_SKILL_DIR}`);
    process.exit(1);
  }

  if (opts.list) {
    console.log(`${SKILL_NAME} (${SOURCE_SKILL_DIR}):`);
    for (const file of listFiles(SOURCE_SKILL_DIR)) {
      console.log(`  - ${file}`);
    }
    return;
  }

  const cwd = process.cwd();
  const scopeLabel = opts.global ? "global" : "project";
  const targetDirs = [];
  const seen = new Set();

  for (const agent of opts.agents) {
    const base = resolveAgentBase(agent, opts.global, cwd);
    const target = assertSafeTarget(path.join(base, SKILL_NAME));
    if (!seen.has(target)) {
      seen.add(target);
      targetDirs.push({ agent, target });
    }
  }

  if (opts.uninstall) {
    guardTargets(targetDirs, opts, "uninstall");
    const removedRealPaths = [];
    for (const { agent, target } of targetDirs) {
      const state = inspectTarget(target);
      if (!state.exists) {
        console.log(`not installed: ${target}`);
        continue;
      }
      removedRealPaths.push(canonicalEntry(target));
      if (opts.dryRun) {
        console.log(`[dry-run] uninstall (${scopeLabel}/${agent}): ${target}`);
      } else {
        removeExisting(target);
        console.log(`Removed (${scopeLabel}/${agent}): ${target}`);
      }
    }
    if (removedRealPaths.length > 0) {
      removeLinksTo(removedRealPaths, opts, scopeLabel);
    }
    return;
  }

  guardTargets(targetDirs, opts, "install into");

  const canonical = targetDirs[0].target;
  for (let idx = 0; idx < targetDirs.length; idx += 1) {
    const { agent, target } = targetDirs[idx];
    const mode = idx === 0 || opts.copy ? "copy" : "link";
    if (opts.dryRun) {
      console.log(`[dry-run] install (${scopeLabel}/${agent}, ${mode}): ${target}`);
      continue;
    }
    removeExisting(target);
    fs.mkdirSync(path.dirname(target), { recursive: true });
    if (mode === "copy") {
      copyCleanDir(SOURCE_SKILL_DIR, target);
      console.log(`Installed (${scopeLabel}/${agent}, copy): ${target}`);
    } else {
      try {
        const rel = path.relative(path.dirname(target), canonical);
        fs.symlinkSync(rel, target, "dir");
        console.log(`Installed (${scopeLabel}/${agent}, symlink): ${target} -> ${rel}`);
      } catch (err) {
        if (err && (err.code === "EPERM" || err.code === "EXDEV" || err.code === "EACCES")) {
          copyCleanDir(SOURCE_SKILL_DIR, target);
          console.log(`Installed (${scopeLabel}/${agent}, copy fallback): ${target}`);
        } else {
          throw err;
        }
      }
    }
  }

  if (!opts.global && !opts.dryRun) {
    console.log("Tip: add --global (-g) to install user-wide across projects.");
  }
}

try {
  main();
} catch (err) {
  console.error(`Error: ${err && err.message ? err.message : err}`);
  process.exit(1);
}
