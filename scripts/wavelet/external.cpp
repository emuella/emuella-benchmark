// One raw, in-memory decode through an installed codec's public API.
#include <openjpeg.h>
#include <openjph/ojph_codestream.h>
#include <openjph/ojph_file.h>
#include <openjph/ojph_mem.h>
#include <openjph/ojph_params.h>

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string_view>
#include <vector>

using Bytes = std::vector<uint8_t>;
using Name = std::string_view;

static void require(bool ok, const char *message) {
    if (!ok) throw std::runtime_error(message);
}

struct Request {
    unsigned side, tile, bits, components, first_tile_parts;
    bool ht, tlm;
    unsigned quantisation;
    unsigned offset, width;
};

static Request request(Name engine, Name profile, Name operation) {
    bool ht = profile == "H" || profile == "L" || profile == "V";
    bool many = profile == "M" || profile == "N";
    bool rgb = profile == "R";
    bool grid = profile == "A" || profile == "B";
    bool classic = many || rgb || grid;
    require((ht && engine == "openjph") || (classic && engine == "openjpeg"),
            "unsupported engine/profile");
#ifdef WAVELET_TINY_TEST
    unsigned side = 256, centre = 64;
#else
    unsigned side = rgb ? 2048 : 4096, centre = 512;
#endif
    unsigned bits = profile == "B" || profile == "H" ? 12 : 8;
    unsigned width = side, offset = 0;
    if (many && operation == "once") {
        width = 128;
    } else if (classic && operation == "centre") {
        width = centre;
        offset = (side - width) / 2;
    } else {
        require(operation == "whole", "unsupported operation");
    }
    unsigned tile = grid ? side / 4 : many ? 128 : rgb ? side / 2 : side;
    unsigned parts = grid ? 1 : many ? 4 : 0;
    return {side, tile, bits, rgb ? 3u : 1u, parts,
            ht, profile == "M", profile == "L" ? 1u : profile == "V" ? 2u : 0u,
            offset, width};
}

// Check the main-header distinctions between M/N and L/V before timing.
// The caller binds the exact stream and tile-part inventory.
static void check_stream(const Bytes &data, const Request &r) {
    require(data.size() >= 4 && data[0] == 0xff && data[1] == 0x4f &&
            data[data.size() - 2] == 0xff && data.back() == 0xd9,
            "expected complete raw codestream");
    bool tlm = false, qcd = false;
    size_t i = 2;
    for (;;) {
        require(data.size() - i >= 4 && data[i] == 0xff, "invalid main header");
        if (data[i + 1] == 0x90) break;
        tlm |= data[i + 1] == 0x55;
        size_t length = (data[i + 2] << 8) | data[i + 3];
        require(length >= 2 && length <= data.size() - i - 2, "invalid marker length");
        if (data[i + 1] == 0x5c) {
            require(!qcd && length > 2 && (data[i + 4] & 31u) == r.quantisation,
                    "unexpected QCD");
            qcd = true;
        }
        i += length + 2;
    }
    require(qcd, "missing QCD");
    require(tlm == r.tlm, "unexpected TLM presence");
    if (r.first_tile_parts) {
        require(data.size() - i >= 12 && data[i + 2] == 0 && data[i + 3] == 10 &&
                data[i + 11] == r.first_tile_parts, "unexpected first tile part count");
    }
}

// For reversible inputs, reject any value lost by narrowing.
static void pack(const int32_t *src, size_t n, unsigned bits, uint8_t *dst) {
    uint32_t used = 0;
    for (size_t i = 0; i < n; ++i) {
        uint32_t value = src[i];
        used |= value;
        *dst++ = uint8_t(value);
        if (bits == 12) *dst++ = uint8_t(value >> 8);
    }
    require((used >> bits) == 0, "out-of-range sample");
}

struct Input {
    const Bytes &data;
    size_t pos = 0;

    static OPJ_SIZE_T read(void *dst, OPJ_SIZE_T n, void *ptr) {
        auto &in = *static_cast<Input *>(ptr);
        n = std::min(n, in.data.size() - in.pos);
        if (!n) return OPJ_SIZE_T(-1);
        std::memcpy(dst, in.data.data() + in.pos, n);
        in.pos += n;
        return n;
    }

    static OPJ_BOOL seek(OPJ_OFF_T pos, void *ptr) {
        auto &in = *static_cast<Input *>(ptr);
        if (pos < 0 || uint64_t(pos) > in.data.size()) return OPJ_FALSE;
        in.pos = size_t(pos);
        return OPJ_TRUE;
    }

    static OPJ_OFF_T skip(OPJ_OFF_T n, void *ptr) {
        auto &in = *static_cast<Input *>(ptr);
        if (n < -OPJ_OFF_T(in.pos) || n > OPJ_OFF_T(in.data.size() - in.pos)) return -1;
        in.pos = size_t(OPJ_OFF_T(in.pos) + n);
        return n;
    }
};

static void problem(const char *message, void *ptr) {
    *static_cast<bool *>(ptr) = true;
    std::fputs(message, stderr);
}

template <typename T, typename D>
static auto owned(T *ptr, D destroy) {
    return std::unique_ptr<T, D>(ptr, destroy);
}

static Bytes openjpeg(const Request &r, const Bytes &data, opj_dparameters_t &options) {
    Input input{data};
    bool failed = false;
    auto stream = owned(opj_stream_default_create(OPJ_TRUE), opj_stream_destroy);
    auto codec = owned(opj_create_decompress(OPJ_CODEC_J2K), opj_destroy_codec);
    require(stream && codec &&
            opj_set_error_handler(codec.get(), problem, &failed) &&
            opj_set_warning_handler(codec.get(), problem, &failed) &&
            opj_setup_decoder(codec.get(), &options) &&
            opj_decoder_set_strict_mode(codec.get(), OPJ_TRUE), "OpenJPEG setup failed");
    opj_stream_set_user_data(stream.get(), &input, nullptr);
    opj_stream_set_user_data_length(stream.get(), data.size());
    opj_stream_set_read_function(stream.get(), Input::read);
    opj_stream_set_skip_function(stream.get(), Input::skip);
    opj_stream_set_seek_function(stream.get(), Input::seek);
    opj_image_t *raw = nullptr;
    bool ok = opj_read_header(stream.get(), codec.get(), &raw);
    auto image = owned(raw, opj_image_destroy);
    require(ok && image && !image->x0 && !image->y0 &&
            image->x1 == r.side && image->y1 == r.side &&
            image->numcomps == r.components, "unexpected OpenJPEG source");
    auto destroy = [](opj_codestream_info_v2_t *p) { opj_destroy_cstr_info(&p); };
    auto info = owned(opj_get_cstr_info(codec.get()), destroy);
    require(info && info->tdx == r.tile && info->tdy == r.tile &&
            !info->tx0 && !info->ty0 && info->nbcomps == r.components &&
            info->m_default_tile_info.mct == (r.components == 3) &&
            info->m_default_tile_info.tccp_info, "unexpected tile structure or MCT");
    if (r.width != r.side) {
        int start = int(r.offset), end = int(r.offset + r.width);
        require(opj_set_decode_area(codec.get(), raw, start, start, end, end),
                "OpenJPEG region failed");
    }
    require(opj_decode(codec.get(), stream.get(), raw) &&
            opj_end_decompress(codec.get(), stream.get()) && !failed &&
            image->numcomps == r.components, "OpenJPEG decode failed");
    size_t pixels = size_t(r.width) * r.width;
    size_t stride = pixels * (r.bits == 8 ? 1 : 2);
    Bytes output(stride * r.components);
    for (unsigned i = 0; i < r.components; ++i) {
        const auto &coding = info->m_default_tile_info.tccp_info[i];
        const auto &c = image->comps[i];
        require(coding.qmfbid == 1 && !coding.cblksty && !coding.qntsty &&
                c.x0 == r.offset && c.y0 == r.offset && c.w == r.width && c.h == r.width &&
                c.dx == 1 && c.dy == 1 && c.prec == r.bits && !c.sgnd && c.data,
                "unexpected OpenJPEG component");
        pack(c.data, pixels, r.bits, output.data() + i * stride);
    }
    return output;
}

struct RejectWarning : ojph::message_warning {
    void operator()(int, const char *, int, const char *, ...) override {
        throw std::runtime_error("OpenJPH warning");
    }
};

static Bytes openjph(const Request &r, const Bytes &data) {
    ojph::mem_infile file;
    file.open(data.data(), data.size());
    ojph::codestream codec;
    codec.read_headers(&file);
    auto siz = codec.access_siz();
    auto origin = siz.get_image_offset();
    auto extent = siz.get_image_extent();
    auto tile = siz.get_tile_size();
    auto grid = siz.get_tile_offset();
    require(!origin.x && !origin.y && extent.x == r.side && extent.y == r.side &&
            !grid.x && !grid.y && tile.w == r.tile && tile.h == r.tile &&
            siz.get_num_components() == 1 && siz.get_bit_depth(0) == r.bits &&
            !siz.is_signed(0) && siz.get_downsampling(0).x == 1 &&
            siz.get_downsampling(0).y == 1 &&
            codec.access_cod().is_reversible() == (r.quantisation == 0), "unexpected OpenJPH source");
    codec.set_planar(true);
    codec.create();
    size_t stride = r.width * (r.bits == 8 ? 1 : 2);
    Bytes output(stride * r.width);
    for (unsigned y = 0; y < r.width; ++y) {
        ojph::ui32 component = 1;
        auto *line = codec.pull(component);
        using Line = ojph::line_buf;
        require(line && !component && line->size == r.width &&
                line->flags == (Line::LFT_INTEGER | Line::LFT_32BIT) && line->i32,
                "unexpected OpenJPH row");
        auto *row = output.data() + y * stride;
        if (r.quantisation == 0) {
            pack(line->i32, r.width, r.bits, row);
        } else {
            // OpenJPH exposes irreversible overshoot in its integer rows.
            // Saturate at the unsigned output boundary, as in a U8 image.
            std::transform(line->i32, line->i32 + r.width, row, [](int32_t v) {
                return uint8_t(std::clamp<int32_t>(v, 0, 255));
            });
        }
    }
    codec.close();
    return output;
}

static Bytes load(const char *path) {
    std::ifstream file(path, std::ios::binary | std::ios::ate);
    std::streamsize size = file.tellg();
    require(size > 0, "missing or empty input");
    Bytes data(static_cast<size_t>(size));
    require(bool(file.seekg(0).read(reinterpret_cast<char *>(data.data()), size)), "read failed");
    return data;
}

static uint64_t rss_bytes() {
    std::ifstream status("/proc/self/status");
    std::string key;
    uint64_t kb;
    while (status >> key) {
        if (key == "VmHWM:" && status >> kb >> key && key == "kB") return kb * 1024;
        std::getline(status, key);
    }
    throw std::runtime_error("missing process high-water RSS");
}

int main(int argc, char **argv) try {
    require(argc == 8 && Name(argv[4]) == "1", "expected one thread and seven arguments");
    Request r = request(argv[1], argv[2], argv[3]);
    Name mode = argv[6];
    require(mode == "export" || mode == "verify", "expected export or verify");
    Bytes input = load(argv[5]);
    check_stream(input, r);
    opj_dparameters_t options{};
    RejectWarning reject;
    if (r.ht) {
        ojph::set_info_stream(stderr);
        ojph::configure_warning(&reject);
    } else {
        // OpenJPEG uses the calling thread alone with no environment override.
        require(!std::getenv("OPJ_NUM_THREADS"), "unexpected OPJ_NUM_THREADS");
        opj_set_default_decoder_parameters(&options);
    }
    using Clock = std::chrono::steady_clock;
    auto start = Clock::now();
    Bytes out = r.ht ? openjph(r, input) : openjpeg(r, input, options);
    auto ns = std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - start);
    auto rss = rss_bytes();
    if (mode == "verify") {
        require(out == load(argv[7]), "output mismatch");
    } else {
        auto *file = std::fopen(argv[7], "wbx");
        require(file, "cannot create new output");
        size_t written = std::fwrite(out.data(), 1, out.size(), file);
        require(std::fclose(file) == 0 && written == out.size(), "write failed");
    }
    std::cout << "{\"operation_ns\":" << ns.count() << ",\"rss_bytes\":" << rss
              << ",\"output_bytes\":" << out.size() << "}\n";
} catch (const std::exception &e) {
    std::cerr << e.what() << '\n';
    return 1;
}
