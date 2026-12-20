#include "base/seek_table.h"

/* 只对带预滚信息的新版 Wwise Vorbis 表启用。首个表项之前，
 * 上游的解码器定位会把偏移置零，必须保留原来的顺序读取。 */
static bool try_indexed_seek(VGMSTREAM* v, int samples) {
    if (v->coding_type != coding_VORBIS_custom || v->layout_type != layout_none ||
        v->loop_flag || v->loop_target || v->pstate.trim_begin_duration ||
        !seek_table_get_reset_decoder(v))
        return false;

    const codec_info_t* codec = codec_get_info(v);
    if (!codec || !codec->seek || !codec->seekable || !codec->seekable(v))
        return false;

    /* 布局传入相对距离，解码器和 current_sample 都使用绝对帧号。 */
    int32_t target = v->current_sample + samples;
    seek_entry_t entry;
    if (seek_table_get_entry(v, target, &entry) < 0)
        return false;

    decode_seek(v, target);
    v->current_sample = target;
    return true;
}
