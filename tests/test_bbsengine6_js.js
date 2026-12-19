"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../js/bbsengine6.js"), "utf8");
const topbarSource = fs.readFileSync(path.join(__dirname, "../js/topbar.js"), "utf8");
assert.equal(/dataType\s*:\s*["']jsonp/.test(source + topbarSource), false);
assert.equal(/callback=\?/.test(source + topbarSource), false);
const ajaxCalls = [];
const intervalCalls = [];
const clearedIntervals = [];
let replacedFragment = null;

const selector = {
  length: 1,
  clone() {
    return {
      wrap() {
        return { parent: () => ({ html: () => "<div class='nav'>old</div>" }) };
      },
    };
  },
  fadeOut(options) { options.complete(); },
  replaceWith(fragment) { replacedFragment = fragment; },
  fadeIn() {},
};

function jquery(value) {
  assert.equal(value, "#topbar .nav");
  return selector;
}
jquery.ajax = (options) => {
  ajaxCalls.push(options);
  if (options.url.includes("justcrc")) {
    options.success({ checksum: "DIFFERENT" });
  } else {
    options.success({ fragment: "<div class='nav'>new</div>" });
  }
};

const context = {
  console: { log() {}, error() {} },
  ENGINEURL: "/engine/",
  $: jquery,
  window: { CSRF_TOKEN: "test-token" },
  setInterval(fn, interval) {
    intervalCalls.push({ fn, interval });
    return intervalCalls.length;
  },
  clearInterval(id) { clearedIntervals.push(id); },
};
vm.createContext(context);
vm.runInContext(source, context, { filename: "bbsengine6.js" });

async function main() {
  const be = context.bbsengine();
  assert.equal(be.sanitize("<b>unsafe & text</b>"), "&lt;b&gt;unsafe &amp; text&lt;/b&gt;");
  assert.equal(be.sanitize(["not text"]), "");
  const response = await be.bedreq("nav");
  assert.equal(response.fragment, "<div class='nav'>new</div>");
  assert.equal(ajaxCalls[0].dataType, "json");
  assert.equal(ajaxCalls[0].type, "GET");
  assert.equal(ajaxCalls[0].url.includes("callback"), false);

  await assert.rejects(be.bedreq("../../admin"), /Invalid request type/);

  assert.equal(be.addinterval("5000", "bad string", () => {}), false);
  assert.equal(be.addinterval(Number.NaN, "NaN", () => {}), false);
  assert.equal(be.addinterval(50, "too short", () => {}), false);
  assert.equal(be.addinterval(3600001, "too long", () => {}), false);
  const timer = be.addinterval(5000, "valid", () => {});
  assert.equal(timer, 1);
  assert.equal(intervalCalls.length, 1);
  be.cancelintervals();
  assert.deepEqual(clearedIntervals, [1]);

  await be.updatetopbaritem("nav", ".nav");
  assert.equal(ajaxCalls.length, 3);
  assert.equal(ajaxCalls.every((call) => call.dataType === "json"), true);
  assert.equal(ajaxCalls.some((call) => call.url.includes("callback")), false);
  assert.equal(replacedFragment, "<div class='nav'>new</div>");

  const beforeFailure = ajaxCalls.length;
  jquery.ajax = (options) => {
    ajaxCalls.push(options);
    options.error({}, "error", new Error("offline"));
  };
  await be.updatetopbaritem("nav", ".nav");
  assert.equal(ajaxCalls.length, beforeFailure + 1);

  console.log("PASS: bbsengine6 JavaScript transport and input-boundary tests");
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
