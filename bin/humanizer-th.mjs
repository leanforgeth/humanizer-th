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

const SUPPORTED_AGENTS = [
  "agents",
  "codex",
  "claude-code",
  "antigravity",
  "cursor",
  "gemini-cli",
  "opencode",
];

function homeDir() {
  return process.env.HOME || process.env.USERPROFILE || os.homedir();
}

function resolveAgentBase(agent, isGlobal, cwd) {
  const home = homeDir();
  const xdgConfig = process.env.XDG_CONFIG_HOME || path.join(home, ".config");
  const claudeDir = process.env.CLAUDE_CONFIG_DIR || path.join(home, ".claude");
  const codexDir = process.env.CODEX_HOME || path.join(home, ".codex");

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
  switch (agent) {
    case "agents":
      return path.join(home, ".agents", "skills");
    case "codex":
      return process.env.CODEX_HOME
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
                          (default: agents claude-code; use '*' for all)
      --copy              Copy files instead of linking agent targets to canonical copy
      --dry-run           Show planned actions without modifying files
      --list              Show packaged skill files and exit
      --uninstall         Remove installed ${SKILL_NAME} from selected scope/agents
  -h, --help              Show this help message

Recommended universal installer (skills.sh):
  npx skills add leanforgeth/humanizer-th -g -a codex claude-code antigravity -y
`);
}

function parseArgs(argv) {
  const opts = {
    global: false,
    agents: [],
    copy: false,
    dryRun: false,
    list: false,
    uninstall: false,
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
    } else if (arg === "-a" || arg === "--agent") {
      let consumed = 0;
      while (i + 1 < argv.length && !argv[i + 1].startsWith("-")) {
        i += 1;
        for (const item of argv[i].split(",")) {
          const trimmed = item.trim();
          if (trimmed) {
            opts.agents.push(trimmed);
            consumed += 1;
          }
        }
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
    if (entry.name === "__pycache__" || entry.name === ".DS_Store") continue;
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
    if (entry.name === "__pycache__" || entry.name === ".DS_Store") continue;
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
    for (const { agent, target } of targetDirs) {
      if (opts.dryRun) {
        console.log(`[dry-run] uninstall (${scopeLabel}/${agent}): ${target}`);
      } else {
        removeExisting(target);
        console.log(`Removed (${scopeLabel}/${agent}): ${target}`);
      }
    }
    return;
  }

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

main();
