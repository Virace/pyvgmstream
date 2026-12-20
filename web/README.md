# vgmstream-lite

从本地原件读取 Wwise Vorbis、Wwise PCM16 和普通 Ogg Vorbis。包内提供 ES 模块、TypeScript 声明和独立 WASM。浏览器或 Worker 需要支持 WebAssembly 异常处理。将 `vgmstream-lite.wasm` 与 `vgmstream-lite.mjs` 一起部署，WASM 的 MIME 类型为 `application/wasm`。打包器另行管理资源时，向 `createVgmstream` 传入 `{ wasmUrl }` 或 `{ wasmBinary }`。

## 从原件保存

`file` 为本地选择的 `File`，`target` 为另选的输出 `FileSystemFileHandle`。应用负责目标选择、同名冲突和保护原件。每次保存重新打开输入，使用默认子流并忽略循环。文件按块写入，最后回填头并关闭。写入失败时尝试中止。

```js
import { createVgmstream } from "vgmstream-lite";

const decoder = await createVgmstream();
const info = await decoder.saveWav(file, target, { sampleFormat: "pcm24" });
console.log(info.sampleFormat, info.channels, info.playSamples, info.partialRiff);
```

没有文件句柄时可用 `const { blob, info } = await decoder.decodeWav(file)` 取得完整的 `audio/wav`。该入口会在内存中组装整个成品。耗时解码可放入 Worker。包只加载自身的 WASM，音频输入须由调用方提供。

- `File` 默认使用其名称。传入 `Blob`、`ArrayBuffer` 或 `Uint8Array` 时提供带原始扩展名的 `filenameHint`。输入使用当前字节范围，调用方保留原件。
- `sampleFormat` 可选 `pcm16`（默认）、`pcm24`、`pcm32`、`float`（Float32）和 `auto`。以 `info.sampleFormat` 和每采样字节数 `info.sampleSize` 为准。单双声道 Wwise Vorbis 命中 `wwise-vorbis-v1`，其他输入的 `info.wavRule` 为 `null`。
- `info.partialRiff` 表示 RIFF 或 RIFX 声明长度超过实有字节。可解码的预加载片段只导出其可读部分。该字段不能判断任意文件是否完整。可在保存前用下方接口读取元信息。
- `decoder.upstreamCommit`、`decoder.nativeVersion`、`decoder.wavRule` 分别标识上游修订、公共实现与可用的输出规则。产品版本见 `package.json`。

## 独立试听

```js
const stream = await decoder.openStream(bytes, {
  filenameHint: "voice.wem",
  sampleFormat: "float",
});
try {
  const first = stream.readFrames(1024);
  console.log(stream.info, first.byteLength);
  stream.seekSamples(Math.floor(stream.info.playSamples / 2));
  const middle = stream.readFrames(1024);
  console.log(middle.byteLength);
  stream.reset();
} finally {
  stream.close();
}
```

`readFrames(n)` 返回独立的交错小端 PCM 字节。一次调用可能同时返回有效尾帧并令 `done` 变为 `true`。读到结尾后可以在原会话定位或重置。`tellSamples()` 表示解码器位置，含预读。播放进度可按实际消费的字节数除以 `channels * sampleSize` 计算。正式保存始终传入原件。

自有代码与第三方依赖的许可分别见 `LICENSE` 和 `THIRD_PARTY_NOTICES.md`。
