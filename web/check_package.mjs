// 复制到独立消费目录后从仓库根运行。裸包名导入必须解析到实际安装的 tgz。
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import { createVgmstream } from "vgmstream-lite";

const installed = new URL("./node_modules/vgmstream-lite/", import.meta.url);
const manifest = JSON.parse(await readFile("web/package.json", "utf8"));
const packed = JSON.parse(await readFile(new URL("package.json", installed), "utf8"));
assert.equal(packed.name, "vgmstream-lite");
assert.equal(packed.version, manifest.version);
assert.equal(packed.repository.url, "git+https://github.com/Virace/pyvgmstream.git");
for (const file of ["index.d.ts", "LICENSE", "THIRD_PARTY_NOTICES.md", "LICENSES/COPYING"]) {
  assert.ok((await readFile(new URL(file, installed))).length, file);
}

const lock = JSON.parse(await readFile("vendor/manifest/vgmstream.lock.json", "utf8"));
const decoder = await createVgmstream();
assert.equal(decoder.upstreamCommit, lock.pinned_commit);
assert.equal(decoder.wavRule, "wwise-vorbis-v1");

// 使用 docs/wav-reproduction 的独立基准，覆盖完整文件、末帧和 PCM24 的补齐字节。
const sample = new File([await readFile("docs/wav-reproduction/tone.wem")], "tone.wem");
const expected = {
  pcm16: "cfef41dcef78d922a13261d1a083abda92bc99c94e59d57afe89c77535f52a4d",
  pcm24: "a7828ae9cec3dd162c6861518b7d9ad111d53ebcd9c8d2bf58a7aab385f231f6",
  pcm32: "6a4e02a5565604287412ebe2d8cf7821964971187017847852651b42f8605bb0",
  float: "6f8acf2fe1129e1ca8b61f5f20239f5b3a5e2db99d03077cfacd39889135b19a",
};
for (const [sampleFormat, digest] of Object.entries(expected)) {
  const { blob, info } = await decoder.decodeWav(sample, { sampleFormat });
  assert.equal(info.sampleFormat, sampleFormat);
  assert.equal(info.wavRule, decoder.wavRule);
  const wav = new Uint8Array(await blob.arrayBuffer());
  assert.equal(createHash("sha256").update(wav).digest("hex"), digest, sampleFormat);
}
console.log(packed.name, packed.version, decoder.nativeVersion, decoder.upstreamCommit, decoder.wavRule);
