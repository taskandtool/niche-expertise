// social_mockup.py keeps the script contract (--help, misuse exits 2 with a
// Try line and nothing on stdout) and does its job on a real creative folder:
// one page that stands alone, laid out as the platform's feed, with the
// caption cut where the feed cuts it; a second run leaves the page alone;
// --send off the machine writes the page and says nothing was sent.
import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync, copyFileSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const source = fileURLToPath(new URL("../social_mockup.py", import.meta.url));
// a 1x1 PNG
const PIXEL = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==",
  "base64",
);
const LONG = "We fix leaking sprinkler heads across the county. ".repeat(4).trim();

// An app folder with the script where an app keeps it and one ad and one post.
function app() {
  const root = mkdtempSync(join(tmpdir(), "social-mockup-"));
  const skill = join(root, ".claude", "skills", "social-post");
  mkdirSync(skill, { recursive: true });
  copyFileSync(source, join(skill, "social_mockup.py"));
  mkdirSync(join(root, "public"));
  writeFileSync(join(root, "public", "business.md"), "---\nname: Small Town Landscaping\n---\n");
  for (const [name, front] of [
    ["2026-12-01-sprinklers", `kind: ad\nplatform: meta\nfiles: [feed.png]\ncopy:\n  primary_text: "${LONG}"\n  headline: "Sprinkler repair"`],
    ["2026-12-02-new-lawn", `kind: post\nplatform: instagram\nfiles: [feed.png]\ncopy:\n  caption: "A new lawn in Conway."`],
  ]) {
    mkdirSync(join(root, "creatives", name), { recursive: true });
    writeFileSync(join(root, "creatives", name, "creative.md"), `---\n${front}\n---\n`);
    writeFileSync(join(root, "creatives", name, "feed.png"), PIXEL);
  }
  const run = (args, env = {}) =>
    spawnSync("python3", [join(skill, "social_mockup.py"), ...args], { encoding: "utf8", cwd: root, env: { ...process.env, ...env } });
  return { root, run };
}

for (const h of ["--help", "-h"]) {
  test(`social_mockup ${h} prints the usage and exits 0`, () => {
    const r = app().run([h]);
    assert.equal(r.status, 0, r.stderr);
    assert.match(r.stdout, /^usage: social_mockup\.py/);
  });
}

test("social_mockup refuses wrong input with exit 2 and a Try line, writing nothing", () => {
  const { root, run } = app();
  for (const [args, said] of [
    [["--bogus", "x"], /unrecognized arguments: --bogus/],
    [[], /arguments are required: folders/],
    [["nope"], /no creative folder nope\n {2}Folders: 2026-12-02-new-lawn, 2026-12-01-sprinklers/],
    [["2026-12-01-sprinklers", "--again"], /--again goes with --send/],
    [["2026-12-01-sprinklers", "--send", " "], /--send needs a line for the owner/],
  ]) {
    const r = run(args);
    assert.equal(r.status, 2, `${args.join(" ")}: ${r.stderr}`);
    assert.equal(r.stdout, "");
    assert.match(r.stderr, said);
    assert.match(r.stderr, /\n {2}Try: /);
  }
  assert.equal(existsSync(join(root, "creatives", "2026-12-01-sprinklers", "mockup.html")), false);
});

test("social_mockup draws an ad and a post as their feeds show them", () => {
  const { root, run } = app();
  const r = run(["creatives/2026-12-01-sprinklers", "2026-12-02-new-lawn"]);
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /^social_mockup: 2 mockups written/);
  assert.match(r.stdout, /2026-12-01-sprinklers\/mockup\.html {2}Facebook ad, 1 picture/);
  assert.match(r.stdout, /shows: ".{100,130}… See more"/);
  assert.match(r.stdout, /headline: "Sprinkler repair"/);
  assert.match(r.stdout, /2026-12-02-new-lawn\/mockup\.html {2}Instagram post, 1 picture/);
  assert.match(r.stdout, /Nothing was sent\. To show the owner: .*--send/);

  const ad = readFileSync(join(root, "creatives", "2026-12-01-sprinklers", "mockup.html"), "utf8");
  assert.match(ad, /Small Town Landscaping/);
  assert.match(ad, /Sponsored/);
  assert.match(ad, /data:image\/png;base64,/);
  assert.doesNotMatch(ad, /src="(?!data:)/, "the page stands alone");

  const again = run(["2026-12-01-sprinklers"]);
  assert.match(again.stdout, /, unchanged/);
});

test("social_mockup reads a platform however it is spelled, and refuses a creative that names none", () => {
  const { root, run } = app();
  const file = join(root, "creatives", "2026-12-02-new-lawn", "creative.md");
  writeFileSync(file, readFileSync(file, "utf8").replace("platform: instagram", "platform: Google Business"));
  assert.match(run(["2026-12-02-new-lawn"]).stdout, /Google Business Profile post, 1 picture/);
  writeFileSync(file, "No frontmatter here.\n");
  const r = run(["2026-12-02-new-lawn"]);
  assert.equal(r.status, 1);
  assert.match(r.stderr, /names no platform in its frontmatter\n.*\n {2}Try: /);
  assert.equal(readFileSync(file, "utf8"), "No frontmatter here.\n");
});

test("social_mockup --send off the machine writes the page and says nothing was sent", () => {
  const { root, run } = app();
  const r = run(["2026-12-02-new-lawn", "--send", "A post for Friday"], { HOME: root });
  assert.equal(r.status, 1);
  assert.match(r.stderr, /bridge is not on this computer .*nothing was sent/);
  assert.match(r.stderr, /\n {2}Try: /);
  assert.equal(existsSync(join(root, "creatives", "2026-12-02-new-lawn", "mockup.html")), true);
  assert.doesNotMatch(readFileSync(join(root, "creatives", "2026-12-02-new-lawn", "creative.md"), "utf8"), /status: sent/);
});

test("social_mockup --send shows the page as a deliverable and marks the creative sent, once", () => {
  const { root, run } = app();
  mkdirSync(join(root, "tools"));
  // stands in for the machine's bridge: records what it was given and answers as it does
  writeFileSync(
    join(root, "tools", "taskandtool.py"),
    'import json,sys\nitems=json.load(sys.stdin)\nopen(sys.argv[0]+".seen","w").write(json.dumps([sys.argv[1:],items]))\n' +
      'print(json.dumps({"ok":True,"deliverables":[{"id":41+i} for i,_ in enumerate(items)]}))\n',
  );
  const r = run(["2026-12-02-new-lawn", "--send", "A post for Friday"], { HOME: root });
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /^social_mockup: 1 shown in this chat as deliverables, marked sent/);
  const [args, items] = JSON.parse(readFileSync(join(root, "tools", "taskandtool.py.seen"), "utf8"));
  assert.deepEqual(args.slice(0, 1), ["create-deliverables"]);
  assert.ok(args.includes("A post for Friday"));
  assert.match(items[0].path, /2026-12-02-new-lawn\/mockup\.html$/);
  const record = readFileSync(join(root, "creatives", "2026-12-02-new-lawn", "creative.md"), "utf8");
  assert.match(record, /status: sent/);
  assert.match(record, /deliverable: 41/);

  const second = run(["2026-12-02-new-lawn", "--send", "A post for Friday"], { HOME: root });
  assert.match(second.stdout, /nothing new to show/);
  assert.match(second.stdout, /already shown as deliverable:41/);
});
