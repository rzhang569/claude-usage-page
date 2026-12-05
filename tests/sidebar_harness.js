// Runs the sidebar card's loader script against a stand-in for the page and the Claude app,
// and prints what it showed. Input on stdin: {html, mcp: "none" | {events: [...]}, store}.
// Each event is {data: payload} or {error: {code, message}}, delivered to the watch in order;
// {click: label} presses that button on the note, {press: id} one of the card's own buttons, {message: data} a message from the drawn page, {answer: payload} completes the oldest
// call the card made with callTool ({refuse: {code}} fails it), and {docs: {...}} replaces what the store holds.
// store, if given, is the artifact's data for one signed-in user: {uid, docs: {id: body}, failDelete: [ids]}.
const vm = require("vm");

const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const script = /<script>([\s\S]*)<\/script>/.exec(input.html)[1];

function element() {
  let doc = "";
  return {
    hidden: false, textContent: "", innerHTML: "", children: [], listeners: {}, loads: 0, contentWindow: {},
    get srcdoc() { return doc; },
    set srcdoc(v) { doc = v; if (v) { this.loads += 1; if (!this.first) this.first = v; } },  // each non-empty assignment reloads the page
    append(...items) { for (const i of items) { if (typeof i === "string") this.textContent += i; else this.children.push(i); } },
    addEventListener(type, fn) { this.listeners[type] = fn; },
  };
}
const elements = { note: element(), page: element(), ask: element(), asktext: element(), askbtn: element() };
elements.ask.hidden = true;
const watches = [], calls = [], called = [], writes = [], heard = [];
let stopped = 0;
const mcp = input.mcp === "none" ? null : {
  watchTool(server, tool, args, handler, options) {
    const w = { server, tool, args, handler, options, live: true };
    watches.push(w);
    return () => { stopped += 1; w.live = false; };  // an unsubscribed watch hears nothing more
  },
  callTool: (server, tool, args) => { called.push({ server, tool, args }); return new Promise(resolve => calls.push(resolve)); },
};
let docs = input.store ? JSON.parse(JSON.stringify(input.store.docs || {})) : null;
const failing = new Set((input.store && input.store.failDelete) || []);  // deletes the store refuses
const copy = v => JSON.parse(JSON.stringify(v));
const collection = {
  get: async () => ({ docs: Object.entries(docs).map(([id, body]) => ({ id, data: () => copy(body) })) }),
  doc: id => ({
    set: async body => { docs[id] = copy(body); writes.push(["set", id]); },
    delete: async () => { if (failing.has(id)) throw new Error("refused"); delete docs[id]; writes.push(["delete", id]); },
  }),
};
const db = input.store && {
  collection: path => { if (path !== "data/users/" + input.store.uid) throw new Error("wrong path " + path); return collection; },
};
const user = input.store && { id: async () => input.store.uid };
const sandbox = {
  document: { getElementById: id => elements[id], createElement: () => element() },
  window: {
    claude: { use: async name => (name === "mcp" ? mcp : name === "db" ? db : name === "user" ? user : null) },
    addEventListener: (type, fn) => { if (type === "message") heard.push(fn); },
  },
  location: { reload() {} },
  // The card's waits pass a thousand times faster here: its 5 s retry takes 5 ms.
  setTimeout: (fn, ms) => setTimeout(fn, (ms || 0) / 1000), clearTimeout, JSON, console, navigator: { language: "en-US" },
};
vm.createContext(sandbox);
vm.runInContext(script, sandbox);

setTimeout(async () => {
  for (const ev of (input.mcp && input.mcp.events) || []) {
    if (ev.message) for (const fn of heard) fn({ source: ev.from === "elsewhere" ? {} : elements.page.contentWindow, data: ev.message });
    else if (ev.press) elements[ev.press].listeners.click();  // a button of the card's own, by id
    else if (ev.wait) await new Promise(r => setTimeout(r, ev.wait));  // let the card's own timers run
    else if (ev.docs) docs = copy(ev.docs);  // another computer wrote meanwhile
    else if (ev.click) elements.note.children.find(c => c.textContent === ev.click).listeners.click();
    else if (ev.answer) calls.shift()({ payload: ev.answer });
    else if (ev.refuse) calls.shift()(Promise.reject(Object.assign(new Error("refused"), ev.refuse)));
    else for (const w of watches.filter(w => w.live)) w.handler(ev.data ? { type: "data", result: { payload: ev.data } } : { type: "error", error: ev.error });
    await new Promise(r => setTimeout(r, 5));
  }
  await new Promise(r => setTimeout(r, 20));
  const { note, page } = elements;
  console.log(JSON.stringify({
    note: { hidden: note.hidden, text: note.textContent, buttons: note.children.map(c => c.textContent).filter(Boolean) },
    page: { hidden: page.hidden, srcdoc: page.srcdoc, loads: page.loads },
    first: page.first || null,
    ask: { hidden: elements.ask.hidden, text: elements.asktext.textContent, button: elements.askbtn.textContent },
    watches: watches.map(({ server, tool, args, options }) => ({ server, tool, args, options })),
    stopped,
    called,
    store: docs && { docs, writes },
  }));
}, 20);
