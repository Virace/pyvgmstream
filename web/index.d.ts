export type SampleFormat = "pcm16" | "pcm24" | "pcm32" | "float";
export type Source = File | Blob | ArrayBuffer | Uint8Array;

export interface DecodeOptions {
  /** File 默认使用原文件名，其他输入需给出保留扩展名的名称。 */
  filenameHint?: string;
  /** 默认 pcm16，auto 由解码器决定实际格式。 */
  sampleFormat?: SampleFormat | "auto";
}

export interface StreamInfo {
  readonly sampleRate: number;
  readonly sampleFormat: SampleFormat;
  readonly sampleSize: number;
  readonly channels: number;
  readonly inputChannels: number;
  readonly channelLayout: number;
  readonly subsong: number;
  readonly subsongCount: number;
  readonly streamSamples: number;
  readonly playSamples: number;
  readonly streamBitrate: number;
  readonly loopStart: number;
  readonly loopEnd: number;
  readonly loopFlag: boolean;
  readonly playForever: boolean;
  readonly codecName: string;
  readonly layoutName: string;
  readonly metaName: string;
  readonly wavRule: string | null;
  /** RIFF 或 RIFX 声明长度超过实际输入，输出只代表可读片段。 */
  readonly partialRiff: boolean;
}

export interface Stream {
  readonly info: StreamInfo;
  readonly done: boolean;
  /** 返回与 WASM 内存独立的交错小端 PCM 字节。 */
  readFrames(count: number): Uint8Array;
  /** 上游解码位置，含内部预读。 */
  tellSamples(): number;
  seekSamples(position: number): void;
  reset(): void;
  close(): void;
}

export interface VgmstreamLite {
  readonly upstreamCommit: string;
  readonly nativeVersion: string;
  readonly wavRule: string;
  openStream(source: Source, options?: DecodeOptions): Promise<Stream>;
  decodeWav(source: Source, options?: DecodeOptions): Promise<{ info: StreamInfo; blob: Blob }>;
  saveWav(source: Source, target: FileSystemFileHandle, options?: DecodeOptions): Promise<StreamInfo>;
}

export function createVgmstream(options?: {
  wasmBinary?: Uint8Array | ArrayBuffer;
  wasmUrl?: URL | string;
}): Promise<VgmstreamLite>;
