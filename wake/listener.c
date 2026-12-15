// Local, one-shot keyword detector. Nothing here can launch a session.
// The parent must see a clean exit and recheck the panel and lock state.
#include <json-c/json.h>
#include <pulse/simple.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <unistd.h>
#include <vosk_api.h>

// PipeWire's webrtc-audio-processing-1 exports the WebRTC VAD C interface
// but omits common_audio/vad/include/webrtc_vad.h from its installed headers.
typedef struct WebRtcVadInst VadInst;
VadInst *WebRtcVad_Create(void);
void WebRtcVad_Free(VadInst *vad);
int WebRtcVad_Init(VadInst *vad);
int WebRtcVad_Process(VadInst *vad, int rate, const int16_t *samples, size_t length);

enum { RATE = 16000, FRAME = 30 * RATE / 1000, WINDOW = 10, PRE_ROLL = 12 * FRAME,
       LIMIT = 6 * RATE, PAD = RATE / 5 };
enum { NO_MATCH = 1, UNKNOWN_PHRASE = 21, BAD_MODEL = 22, AUDIO_ERROR = 23 };

struct detector {
    VoskModel *model;
    const char *phrase, *alternative, *grammar;
    double word_min, phrase_min;
};

static int peak(const int16_t *audio, size_t n) {
    int value = 0;
    for (size_t i = 0; i < n; ++i) {
        int v = abs(audio[i]);
        if (v > value) value = v;
    }
    return value;
}

static int matches(const struct detector *d, json_object *result) {
    json_object *text = json_object_object_get(result, "text");
    json_object *words = json_object_object_get(result, "result");
    if (!json_object_is_type(text, json_type_string) ||
        !json_object_is_type(words, json_type_array) || json_object_array_length(words) < 2)
        return 0;
    const char *heard = json_object_get_string(text);
    if (strcmp(heard, d->phrase) && strcmp(heard, d->alternative)) return 0;
    double sum = 0;
    size_t count = json_object_array_length(words);
    for (size_t i = 0; i < count; i++) {
        json_object *word = json_object_array_get_idx(words, i);
        double confidence = json_object_get_double(json_object_object_get(word, "conf"));
        if (!(confidence >= d->word_min && confidence <= 1)) return 0;
        sum += confidence;
    }
    return sum >= count * d->phrase_min;
}

static int recognize(const struct detector *d, int16_t *audio, size_t length) {
    // Share the loaded model, but avoid carrying adaptation or a partial
    // transcript from one utterance into the next. Never act on partials.
    VoskRecognizer *r = vosk_recognizer_new_grm(d->model, RATE, d->grammar);
    if (!r) return BAD_MODEL;
    vosk_recognizer_set_words(r, 1);
    // Normalize quiet speech only after voice detection. Never amplify the
    // idle microphone or let gain change the level shown in the panel.
    int top = peak(audio, length);
    if (top > 0 && top < 8000) {
        int gain = 14000 / top;
        if (gain > 40) gain = 40;
        for (size_t i = 0; i < length; ++i) audio[i] *= gain;
    }
    memset(audio + length, 0, PAD * sizeof(*audio));
    int code = BAD_MODEL;
    if (vosk_recognizer_accept_waveform_s(r, audio, length + PAD) >= 0) {
        const char *data = vosk_recognizer_final_result(r);
        json_object *result = data ? json_tokener_parse(data) : NULL;
        if (result) {
            code = matches(d, result) ? 0 : NO_MATCH;
            json_object_put(result);
        }
    }
    vosk_recognizer_free(r);
    return code;
}

static int listen_for(const struct detector *d, VadInst *vad, pa_simple *mic, int testing) {
    int16_t samples[FRAME], audio[LIMIT + PAD];
    size_t length = 0, meter_samples = 0;
    int meter_peak = 0, talking = 0;
    int window[WINDOW] = {0}, index = 0, voiced = 0;
    for (;;) {
        if (mic) {
            if (pa_simple_read(mic, samples, sizeof(samples), NULL) < 0)
                return AUDIO_ERROR;
        } else if (fread(samples, sizeof(*samples), FRAME, stdin) != FRAME) {
            return NO_MATCH;
        }
        // The armed listener never reports levels or individual utterances.
        if (testing) {
            int value = peak(samples, FRAME);
            if (value > meter_peak) meter_peak = value;
            meter_samples += FRAME;
            if (meter_samples >= RATE / 10) {
                printf("level %d\n", 100 * meter_peak / (meter_peak + 2000));
                meter_samples = 0;
                meter_peak = 0;
            }
        }
        int speech = WebRtcVad_Process(vad, RATE, samples, FRAME);
        if (speech < 0) return BAD_MODEL;
        voiced += speech - window[index];
        window[index] = speech;
        index = (index + 1) % WINDOW;

        // Retain the decision window plus 60 ms for a soft first consonant.
        if (!talking && length == PRE_ROLL) {
            length -= FRAME;
            memmove(audio, audio + FRAME, length * sizeof(*audio));
        }
        if (length + FRAME <= LIMIT) {
            memcpy(audio + length, samples, sizeof(samples));
            length += FRAME;
        } else if (length <= LIMIT) {
            // Discard the entire stretch of continuous speech until a pause.
            length = LIMIT + 1;
            if (testing) puts("continuous");
        }
        if (!talking && voiced >= 8) {
            talking = 1;
            if (testing) puts("speech");
        }
        if (talking && voiced <= 2) {
            int result = length <= LIMIT ? recognize(d, audio, length) : NO_MATCH;
            if (result != NO_MATCH) return result;
            if (testing) puts("miss");
            talking = 0;
            length = 0;
        }
    }
}

int main(int argc, char **argv) {
    if (argc != 9 || prctl(PR_SET_PDEATHSIG, SIGTERM) ||
        getppid() != atoi(argv[1])) return NO_MATCH;
    int testing = !strcmp(argv[7], "test");
    if (!testing && strcmp(argv[7], "armed")) return NO_MATCH;

    struct detector d = {.phrase = argv[4], .grammar = argv[5], .alternative = argv[8]};
    if (!strcmp(argv[6], "low")) {
        d.word_min = 0.65;
        d.phrase_min = 0.82;
    } else if (!strcmp(argv[6], "medium")) {
        d.word_min = 0.45;
        d.phrase_min = 0.70;
    } else if (!strcmp(argv[6], "high")) {
        d.word_min = 0.40;
        d.phrase_min = 0.55;
    } else return NO_MATCH;

    vosk_set_log_level(-1);
    d.model = vosk_model_new(argv[3]);
    if (!d.model) return BAD_MODEL;
    // Vosk silently drops words outside its vocabulary when building a
    // grammar. Refuse the whole phrase before opening the microphone.
    char *copy = strdup(d.phrase);
    if (!copy) return BAD_MODEL;
    for (char *word = strtok(copy, " "); word; word = strtok(NULL, " "))
        if (vosk_model_find_word(d.model, word) < 0) return UNKNOWN_PHRASE;
    free(copy);
    VadInst *vad = WebRtcVad_Create();
    if (!vad || WebRtcVad_Init(vad)) return BAD_MODEL;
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
    int code = listen_for(&d, vad, mic, testing);
    if (mic) pa_simple_free(mic);
    WebRtcVad_Free(vad);
    vosk_model_free(d.model);
    if (!code) puts(testing ? "heard" : "match");
    return code;
}
