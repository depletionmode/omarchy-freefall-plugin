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

enum { RATE = 16000, LIMIT = 6 * RATE, PAD = 70 * RATE / 1000 };
enum { NO_MATCH = 1, BAD_MODEL = 22, AUDIO_ERROR = 23 };

static int peak(const int16_t *audio, size_t n) {
    int value = 0;
    for (size_t i = 0; i < n; ++i) {
        int v = abs(audio[i]);
        if (v > value) value = v;
    }
    return value;
}

static int decode(ps_decoder_t *decoder, const int16_t *audio, size_t n) {
    // Pass the complete utterance so cepstral normalization uses this
    // speaker's phrase, even on the first attempt after opening the mic.
    return ps_start_utt(decoder) >= 0 &&
           ps_process_raw(decoder, audio, n, 0, 1) >= 0 &&
           ps_end_utt(decoder) >= 0;
}

static int recognize(ps_decoder_t *decoder, int16_t *audio, size_t n) {
    // Allow the last consonant to settle before the keyword search applies
    // its detection delay. Full-utterance normalization handles quiet input.
    memset(audio + n, 0, PAD * sizeof(*audio));
    if (!decode(decoder, audio, n + PAD)) return BAD_MODEL;
    const char *hyp = ps_get_hyp(decoder, NULL);
    if (!hyp || strcmp(hyp, "trigger")) return NO_MATCH;
    ps_seg_t *seg = ps_seg_iter(decoder);
    if (!seg) return NO_MATCH;
    int start, end;
    ps_seg_frames(seg, &start, &end);
    ps_seg_free(seg);
    // Reject keywords buried in longer sentences (100 frames per second).
    if (start > 45 || ps_get_n_frames(decoder) - end > 45) return NO_MATCH;

    // A near miss can swap places with the trigger when speech starts a
    // few milliseconds later in a 10 ms feature frame. Require agreement
    // at two offsets. This only runs on an isolated keyword candidate.
    if (ps_activate_search(decoder, "check") < 0) return BAD_MODEL;
    int votes = 0;
    for (int i = 0; i < 3; ++i) {
        size_t skip = i * RATE / 300;
        if (!decode(decoder, audio + skip, n + PAD - skip)) return BAD_MODEL;
        hyp = ps_get_hyp(decoder, NULL);
        votes += hyp && !strcmp(hyp, "trigger") ? 1 : -1;
        if (abs(votes) == 2) break;
    }
    if (ps_activate_search(decoder, NULL) < 0) return BAD_MODEL;
    return votes > 0 ? 0 : NO_MATCH;
}

static int listen_for(ps_decoder_t *decoder, ps_endpointer_t *ep,
                      pa_simple *mic, int testing) {
    const size_t n = ps_endpointer_frame_size(ep);
    int16_t samples[n], audio[LIMIT + PAD];
    size_t length = 0, meter_samples = 0;
    int meter_peak = 0;
    for (;;) {
        if (mic) {
            if (pa_simple_read(mic, samples, sizeof(samples), NULL) < 0)
                return AUDIO_ERROR;
        } else if (fread(samples, sizeof(*samples), n, stdin) != n) {
            return NO_MATCH;
        }
        // The armed listener never reports levels or individual utterances.
        if (testing) {
            int value = peak(samples, n);
            if (value > meter_peak) meter_peak = value;
            meter_samples += n;
            if (meter_samples >= RATE / 10) {
                printf("level %d\n", 100 * meter_peak / (meter_peak + 2000));
                meter_samples = 0;
                meter_peak = 0;
            }
        }
        int talking = ps_endpointer_in_speech(ep);
        const int16_t *speech = ps_endpointer_process(ep, samples);
        if (!speech) continue;
        if (!talking) {
            length = 0;
            if (testing) puts("speech");
        }
        // Wait for a pause after long background speech. Never treat the
        // middle of an ongoing conversation as a standalone wake phrase.
        if (length + n <= LIMIT) {
            memcpy(audio + length, speech, n * sizeof(*audio));
            length += n;
        } else if (length <= LIMIT) {
            length = LIMIT + 1;
            if (testing) puts("continuous");
        }
        if (!ps_endpointer_in_speech(ep)) {
            int result = length <= LIMIT ? recognize(decoder, audio, length) : NO_MATCH;
            if (result != NO_MATCH) return result;
            if (testing) puts("miss");
        }
    }
}

int main(int argc, char **argv) {
    if (argc != 8 || prctl(PR_SET_PDEATHSIG, SIGTERM) ||
        getppid() != atoi(argv[1])) return NO_MATCH;
    int testing = !strcmp(argv[7], "test");
    if (!testing && strcmp(argv[7], "armed")) return NO_MATCH;
    ps_config_t *config = ps_config_init(NULL);
    if (!config) return BAD_MODEL;
    ps_config_set_str(config, "loglevel", "ERROR");
    ps_config_set_str(config, "hmm", argv[3]);
    ps_config_set_str(config, "dict", argv[4]);
    ps_config_set_str(config, "keyphrase", "trigger");
    ps_config_set_float(config, "kws_threshold", strtod(argv[6], NULL));
    ps_config_set_int(config, "samprate", RATE);
    ps_decoder_t *decoder = ps_init(config);
    ps_config_free(config);
    // Leave room for short gaps in a quiet or noise-suppressed greeting.
    ps_endpointer_t *ep = ps_endpointer_init(0.30, 0.78, 0, RATE, 0);
    if (!decoder || !ep || ps_add_jsgf_string(decoder, "check", argv[5]) < 0)
        return BAD_MODEL;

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
    setvbuf(stdout, NULL, _IOLBF, 0);
    puts("listening");
    int code = listen_for(decoder, ep, mic, testing);
    if (mic) pa_simple_free(mic);
    ps_endpointer_free(ep);
    ps_free(decoder);
    if (!code) puts(testing ? "heard" : "match");
    return code;
}
