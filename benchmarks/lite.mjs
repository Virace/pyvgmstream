import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const root = process.argv[2];
const spec = JSON.parse(readFileSync(0, "utf8"));
const { frames, block } = spec;
const { version } = JSON.parse(readFileSync(join(root, "package.json")));
const { createVgmstream } = await import(pathToFileURL(join(root, "index.js")));
const decoder = await createVgmstream();
const options = { filenameHint: "score.wem", sampleFormat: "pcm16" };
const times = {};
const windows = [];

function record(key, iteration, start) {
  const elapsed = performance.now() - start;
  if (iteration) (times[key] ??= []).push(elapsed);
}

// 先测试听，避免大 Blob 的回收时间落入亚毫秒级跳播窗口。
for (const [name, encoded] of Object.entries(spec.inputs)) {
  const data = Buffer.from(encoded, "base64");
  for (let iteration = 0; iteration <= spec.rounds; iteration++) {
    const opened = performance.now();
    const stream = await decoder.openStream(data, options);
    record(`${name}.open`, iteration, opened);
    try {
      assert.equal(stream.info.playSamples, frames);
      for (const percent of [0, ...spec.seek]) {
        const pos = Math.floor(frames * percent / 100);
        const start = performance.now();
        if (percent) stream.seekSamples(pos);
        const chunk = stream.readFrames(block);
        record(percent ? `${name}.seek${percent}` : `${name}.first`, iteration, start);
        assert.equal(stream.tellSamples(), pos + block);
        windows.push({ name, pos, chunk });
      }
    } finally {
      stream.close();
    }
  }
}

const indexed = Buffer.from(spec.inputs.indexed, "base64");
for (const [sampleFormat, offset] of [["pcm16", 44], ["float", 56]]) {
  for (let iteration = 0; iteration <= spec.rounds; iteration++) {
    const start = performance.now();
    const { blob } = await decoder.decodeWav(indexed, { ...options, sampleFormat });
    record(`indexed.wav-${sampleFormat}`, iteration, start);
    const pcm = Buffer.from(await blob.arrayBuffer()).subarray(offset);
    assert.equal(createHash("sha256").update(pcm).digest("hex"), spec.digests[sampleFormat]);
    if (sampleFormat === "pcm16" && !iteration) {
      for (const { name, pos, chunk } of windows) {
        assert.equal(Buffer.compare(chunk, pcm.subarray(pos * 2, (pos + block) * 2)), 0,
          `${name}: wrong PCM window at frame ${pos}`);
      }
    }
  }
}

const digest = createHash("sha256");
for (const file of ["index.js", "vgmstream-lite.mjs", "vgmstream-lite.wasm"]) {
  digest.update(readFileSync(join(root, file)));
}
console.log(JSON.stringify({
  version, runtime: process.version, upstream: decoder.upstreamCommit,
  sha256: digest.digest("hex"), samples_ms: times,
}));
