// Local, one-shot keyword detector. Nothing here can launch a session.
// The parent must see a clean exit and recheck the panel and lock state.
#include <pocketsphinx.h>
#include <pulse/simple.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <unistd.h>

enum { RATE = 16000, NO_MATCH = 1, BAD_MODEL = 22, AUDIO_ERROR = 23 };

static int standalone_match(ps_decoder_t *decoder, const char *phrase) {
    const char *hyp = ps_get_hyp(decoder, NULL);
    if (!hyp || strcmp(hyp, phrase)) return 0;
    ps_seg_t *seg = ps_seg_iter(decoder);
    if (!seg) return 0;
    int start, end;
    ps_seg_frames(seg, &start, &end);
    ps_seg_free(seg);
    // Reject isolated matches buried in a longer sentence. Decoder frame
    // times use 100 Hz. Leave room for endpoint padding on both sides.
    return start <= 40 && ps_get_n_frames(decoder) - end <= 45;
}

static int listen_for(ps_decoder_t *decoder, ps_endpointer_t *ep,
                      pa_simple *mic, const char *phrase) {
    size_t n = ps_endpointer_frame_size(ep);
    int16_t samples[n];
    unsigned frames = 0;
    for (;;) {
        if (mic) {
            if (pa_simple_read(mic, samples, sizeof(samples), NULL) < 0)
                return AUDIO_ERROR;
        } else if (fread(samples, sizeof(*samples), n, stdin) != n) {
            return NO_MATCH;
        }
        int talking = ps_endpointer_in_speech(ep);
        const int16_t *speech = ps_endpointer_process(ep, samples);
        if (!speech) continue;
        if (!talking) {
            if (ps_start_utt(decoder) < 0) return BAD_MODEL;
            frames = 0;
        }
        // Bound decoder work and memory on continuous background speech.
        if (frames++ < 6 * RATE / n &&
            ps_process_raw(decoder, speech, n, 0, 0) < 0)
            return BAD_MODEL;
        if (!ps_endpointer_in_speech(ep)) {
            if (ps_end_utt(decoder) < 0) return BAD_MODEL;
            if (frames <= 6 * RATE / n && standalone_match(decoder, phrase))
                return 0;
        }
    }
}

int main(int argc, char **argv) {
    if (argc != 7 || prctl(PR_SET_PDEATHSIG, SIGTERM) ||
        getppid() != atoi(argv[1])) return NO_MATCH;
    ps_config_t *config = ps_config_init(NULL);
    if (!config) return BAD_MODEL;
    ps_config_set_str(config, "loglevel", "ERROR");
    ps_config_set_str(config, "hmm", argv[3]);
    ps_config_set_str(config, "dict", argv[4]);
    ps_config_set_str(config, "keyphrase", argv[5]);
    ps_config_set_float(config, "kws_threshold", strtod(argv[6], NULL));
    ps_config_set_int(config, "samprate", RATE);
    ps_decoder_t *decoder = ps_init(config);
    ps_config_free(config);
    ps_endpointer_t *ep = ps_endpointer_init(0, 0, 0, RATE, 0);
    if (!decoder || !ep) return BAD_MODEL;

    pa_simple *mic = NULL;
    if (!strcmp(argv[2], "mic")) {
        const pa_sample_spec spec = {PA_SAMPLE_S16LE, RATE, 1};
        const pa_buffer_attr attr = {-1, -1, -1, -1, RATE * 2 / 10};
        mic = pa_simple_new(NULL, "Freefall", PA_STREAM_RECORD, NULL,
                            "Local voice trigger", &spec, NULL, &attr, NULL);
        if (!mic) return AUDIO_ERROR;
    } else if (strcmp(argv[2], "stdin")) {
        return NO_MATCH;
    }
    puts("listening");
    fflush(stdout);
    int code = listen_for(decoder, ep, mic, argv[5]);
    if (mic) pa_simple_free(mic);
    ps_endpointer_free(ep);
    ps_free(decoder);
    if (!code) puts("match");
    return code;
}
