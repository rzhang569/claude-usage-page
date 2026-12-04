#!/usr/bin/env node
/*
 * Claude Usage Page - sidebar extension for Claude Desktop.
 *
 * A tiny local MCP server with two tools. get_usage (read-only) hands the
 * sidebar artifact the data.json that the page's own build writes next to
 * index.html (~/.claude-usage-page). Before reading, it asks the page server
 * on 127.0.0.1 to rebuild if its last build is over a minute old, the same
 * thing reloading the browser page does. save_devices writes the usage of your
 * other computers, which the card syncs through your Claude account, to
 * devices.json in that folder, so the browser page shows them too; it writes
 * nothing else. The server connects only to that local page server. Whoever
 * calls get_usage gets the whole snapshot: if Claude calls it in a
 * conversation, it goes to Claude like any tool result.
 *
 * No dependencies; runs on the Node.js that ships with Claude Desktop.
 * Speaks MCP over stdio (newline-delimited JSON-RPC 2.0).
 *   node server/index.js --print   shows what the tool would return
 */
"use strict";

const fs = require("fs");
const http = require("http");
const os = require("os");
const path = require("path");

const NAME = "claude-usage-page";
const VERSION = "0.3.0";  // the same as manifest.json
const TOOL = "get_usage";
const SAVE = "save_devices";
const DEVICE_ID = /^[0-9a-f]{16}$/;
const MAX_DEVICES = 32;
const MAX_BYTES = 8 * 1024 * 1024;

function home() {
  return process.env.CLAUDE_USAGE_PAGE_DIR || path.join(os.homedir(), ".claude-usage-page");
}

function port() {
  try {
    const n = parseInt(fs.readFileSync(path.join(home(), "port"), "utf8"), 10);
    if (n > 0 && n < 65536) return n;
  } catch {
    // installed before the port file existed: the default
  }
  return 8788;
}

// The page server rebuilds when its page is requested and the last build is over a minute
// old. Ask it, and carry on with whatever data.json holds if it isn't running.
function refresh(timeoutMs) {
  return new Promise((resolve) => {
    // A direct agent of its own, so a proxy configured for Node never sees this request.
    const agent = new http.Agent({ keepAlive: false });
    const req = http.get({ host: "127.0.0.1", port: port(), path: "/", timeout: timeoutMs, agent }, (res) => {
      res.resume();
      res.on("end", () => resolve(res.statusCode === 200));
      res.on("error", () => resolve(false));
    });
    req.on("timeout", () => { req.destroy(); resolve(false); });
    req.on("error", () => resolve(false));
  });
}

async function collect() {
  // Long enough for a first build after an upgrade, which reads every file again.
  const refreshed = await refresh(30000);
  const file = path.join(home(), "data.json");
  let text;
  try {
    text = fs.readFileSync(file, "utf8");
  } catch (error) {
    if (error.code === "ENOENT") {
      throw new Error("No usage data yet. Install Claude Usage Page first (install.sh or install.ps1), " +
        "or reinstall it so it writes data.json.");
    }
    throw error;
  }
  // An older release builds index.html but not data.json: after going back to one, the snapshot
  // stops changing while the page moves on. Say so rather than serve old numbers as current.
  try {
    if (fs.statSync(path.join(home(), "index.html")).mtimeMs - fs.statSync(file).mtimeMs > 60000) {
      throw new Error("The usage page on this computer is now built by a version that doesn't feed this card. " +
        "Reinstall the current Claude Usage Page to bring the card back.");
    }
  } catch (error) {
    if (error.code !== "ENOENT") throw error;
  }
  // The page the card draws: the template installed with the page, so updating the page updates
  // the card too. A card left from before this falls back to the copy built into it.
  let page = null;
  try {
    page = fs.readFileSync(path.join(home(), "template.html"), "utf8");
  } catch (error) {
    if (error.code !== "ENOENT") throw error;
  }
  return { data: JSON.parse(text), refreshed, page };
}

const TOOL_INFO = {
  name: TOOL,
  title: "Claude Code and Codex usage",
  description: "The usage data Claude Usage Page built on this computer, for its sidebar card: the computer's " +
    "user name, daily and hourly activity, sessions, tokens per model and, when priced, the estimated cost at " +
    "API list prices, along with the page that draws it. Read-only.",
  inputSchema: { type: "object", properties: {}, additionalProperties: false },
  annotations: { readOnlyHint: true, openWorldHint: false },
};

const SAVE_INFO = {
  name: SAVE,
  title: "Save your other computers' usage",
  description: "Saves the usage of the user's other computers, as the Claude Usage Page sidebar card synced it, to " +
    "devices.json next to this computer's usage page, so the browser page can show them too. Replaces that file; " +
    "writes nothing else.",
  inputSchema: {
    type: "object",
    properties: { devices: { type: "object", description: "Device id to {name, platform, generatedAt, data}." } },
    required: ["devices"],
    additionalProperties: false,
  },
  annotations: { readOnlyHint: false, destructiveHint: false, idempotentHint: true, openWorldHint: false },
};

// The same shape build.py accepts from devices.json: what the page reads, nothing else.
function validDevice(entry) {
  if (!entry || typeof entry !== "object" || Array.isArray(entry) || typeof entry.name !== "string") return false;
  const data = entry.data;
  if (!data || typeof data !== "object" || Array.isArray(data) || typeof data.today !== "string") return false;
  return ["days", "hours", "models", "totals", "tasks"].every((k) => data[k] && typeof data[k] === "object" && !Array.isArray(data[k]));
}

function sleep(ms) { return new Promise((resolve) => setTimeout(resolve, ms)); }

async function saveDevices(args) {
  const devices = args && args.devices;
  if (!devices || typeof devices !== "object" || Array.isArray(devices)) throw new Error("devices must be an object.");
  const ids = Object.keys(devices);
  if (ids.length > MAX_DEVICES) throw new Error(`At most ${MAX_DEVICES} devices.`);
  for (const id of ids) {
    if (!DEVICE_ID.test(id) || !validDevice(devices[id])) throw new Error(`Device ${JSON.stringify(id.slice(0, 40))} isn't in the expected shape.`);
  }
  const text = JSON.stringify({ savedAt: new Date().toISOString(), devices });
  if (Buffer.byteLength(text) > MAX_BYTES) throw new Error("Too much data to save.");
  if (!fs.existsSync(home())) throw new Error("Claude Usage Page isn't installed on this computer.");
  const file = path.join(home(), "devices.json");
  const tmp = `${file}.${process.pid}.${Math.random().toString(16).slice(2)}.tmp`;  // two saves at once each get their own
  fs.writeFileSync(tmp, text, "utf8");
  try {
    // On Windows the target can't be replaced while the page's build has it open; retry briefly.
    for (let attempt = 0; ; attempt++) {
      try {
        fs.renameSync(tmp, file);
        break;
      } catch (error) {
        if (attempt >= 19 || !["EPERM", "EACCES", "EBUSY"].includes(error.code)) throw error;
        await sleep(100);
      }
    }
  } finally {
    if (fs.existsSync(tmp)) fs.unlinkSync(tmp);
  }
  return { saved: ids.length };
}

class RpcError extends Error {
  constructor(code, message) {
    super(message);
    this.code = code;
  }
}

async function handle(request) {
  const params = request.params || {};
  switch (request.method) {
    case "initialize":
      return {
        protocolVersion: params.protocolVersion || "2025-06-18",
        capabilities: { tools: {} },
        serverInfo: { name: NAME, version: VERSION },
      };
    case "ping":
      return {};
    case "tools/list":
      return { tools: [TOOL_INFO, SAVE_INFO] };
    case "tools/call": {
      if (params.name === SAVE) {
        try {
          return { content: [{ type: "text", text: JSON.stringify(await saveDevices(params.arguments)) }] };
        } catch (error) {
          return { content: [{ type: "text", text: error.message }], isError: true };
        }
      }
      if (params.name !== TOOL) throw new RpcError(-32602, `Unknown tool: ${params.name}`);
      try {
        // One copy, as JSON text: the card reads it back as the call's payload, and it keeps a
        // heavy user's snapshot well under the desktop app's limit on tool replies.
        return { content: [{ type: "text", text: JSON.stringify(await collect()) }] };
      } catch (error) {
        return { content: [{ type: "text", text: error.message }], isError: true };
      }
    }
    default:
      throw new RpcError(-32601, `Method not found: ${request.method}`);
  }
}

function serve() {
  let buffer = "";
  let pending = 0;
  let ended = false;
  const finish = () => { if (ended && !pending) process.stdout.write("", () => process.exit(0)); };
  process.stdin.setEncoding("utf8");
  process.stdin.on("data", (chunk) => {
    buffer += chunk;
    let newline;
    while ((newline = buffer.indexOf("\n")) !== -1) {
      const line = buffer.slice(0, newline).trim();
      buffer = buffer.slice(newline + 1);
      if (!line) continue;
      let request;
      try {
        request = JSON.parse(line);
      } catch {
        continue;
      }
      if (!request || typeof request !== "object" || !("id" in request)) continue; // notifications
      pending += 1;
      handle(request).then(
        (result) => ({ jsonrpc: "2.0", id: request.id, result }),
        (error) => ({ jsonrpc: "2.0", id: request.id, error: { code: error.code || -32603, message: error.message } }),
      ).then((reply) => {
        process.stdout.write(`${JSON.stringify(reply)}\n`);
        pending -= 1;
        finish();
      });
    }
  });
  // Exit once every reply is written: on macOS a pipe write is asynchronous, and exiting
  // early cuts a long reply at the 64 KB pipe buffer.
  process.stdin.on("end", () => { ended = true; finish(); });
}

if (process.argv.includes("--print")) {
  collect().then((p) => console.log(JSON.stringify({ refreshed: p.refreshed, generatedAt: p.data.generatedAt,
    days: Object.keys(p.data.days || {}).length, codex: !!p.data.codex }, null, 2)),
  (e) => { console.error(e.message); process.exit(1); });
} else {
  serve();
}
