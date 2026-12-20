import loadModule from "./vgmstream-lite.mjs";

const formats = ["auto", "pcm16", "pcm24", "pcm32", "float"];

function checked(value) {
  if (value instanceof Error) throw value;
  return value;
}

function partialRiff(bytes) {
  if (bytes.length < 12) return false;
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const tag = view.getUint32(0);
  if (tag !== 0x52494646 && tag !== 0x52494658) return false;
  return view.getUint32(4, tag === 0x52494646) + 8 > bytes.length;
}

async function open(runtime, source, { filenameHint, sampleFormat = "pcm16" } = {}, exporting) {
  const hint = filenameHint ?? source?.name;
  if (typeof hint !== "string" || !hint || hint.includes("\0")) {
    throw new TypeError("A File name or filenameHint is required");
  }
  const format = formats.indexOf(sampleFormat);
  if (format < 0) throw new RangeError("Unknown sampleFormat");
  if (source instanceof Blob) source = await source.arrayBuffer();
  if (source instanceof ArrayBuffer) source = new Uint8Array(source);
  if (!(source instanceof Uint8Array) || !source.byteLength) {
    throw new TypeError("Expected a non-empty local File, Blob, ArrayBuffer or Uint8Array");
  }

  const session = new runtime.Session();
  try {
    const info = checked(session.open(source, hint, format, exporting));
    info.sampleFormat = formats[info.sampleFormat];
    info.partialRiff = partialRiff(source);
    return { session, info: Object.freeze(info) };
  } catch (error) {
    session.delete();
    throw error;
  }
}

// 试听句柄不参与正式导出。按需取出下一批写操作，等待磁盘消费后再解码。
function* wavParts(session) {
  while (!session.done()) yield* checked(session.read(16384));
}

function preview({ session, info }) {
  function current() {
    if (session.isDeleted()) throw new Error("Stream is closed");
    return session;
  }
  return {
    info,
    get done() { return current().done(); },
    tellSamples() { return current().tell(); },
    readFrames(count) {
      if (!Number.isSafeInteger(count) || count <= 0 || count > 0x7fffffff) {
        throw new RangeError("Expected a positive frame count");
      }
      return checked(current().read(count));
    },
    seekSamples(position) {
      if (!Number.isSafeInteger(position) || position < 0 || position > info.playSamples) {
        throw new RangeError("Position outside stream");
      }
      checked(current().seek(position));
    },
    reset() { checked(current().reset()); },
    close() { if (!session.isDeleted()) session.delete(); },
  };
}

/** 加载一份独立的解码器。默认从本模块旁加载 WASM，也可直接传入本地二进制。 */
export async function createVgmstream({ wasmBinary, wasmUrl } = {}) {
  const options = {};
  if (wasmBinary) options.wasmBinary = wasmBinary;
  if (wasmUrl) options.locateFile = () => String(wasmUrl);
  const runtime = await loadModule(options);
  return Object.freeze({
    nativeVersion: runtime.nativeVersion,
    upstreamCommit: runtime.upstreamCommit,
    wavRule: runtime.wavRule,

    async openStream(source, options) {
      return preview(await open(runtime, source, options, false));
    },

    async decodeWav(source, options) {
      const { session, info } = await open(runtime, source, options, true);
      try {
        const parts = [];
        for (const { position, data } of wavParts(session)) {
          if (position === 0) parts.unshift(data);
          else parts.push(data);
        }
        return { info, blob: new Blob(parts, { type: "audio/wav" }) };
      } finally {
        session.delete();
      }
    },

    async saveWav(source, target, options) {
      const { session, info } = await open(runtime, source, options, true);
      let output;
      try {
        output = await target.createWritable();
        for (const part of wavParts(session)) {
          await output.write({ type: "write", ...part });
        }
        await output.close();
        return info;
      } catch (error) {
        // 写入失败后浏览器可能已中止流。保留最初的解码或写入异常。
        if (output) {
          try { await output.abort(); } catch {}
        }
        throw error;
      } finally {
        session.delete();
      }
    },
  });
}
