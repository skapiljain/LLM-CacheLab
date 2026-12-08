#include "../workload/decode_marker.h"

static volatile unsigned data[4096];

__attribute__((noinline)) void first_loop() {
    for (unsigned repeat = 0; repeat < 50; ++repeat) {
        for (unsigned i = 0; i < 4096; ++i) {
            data[i] = data[i] + i;
        }
    }
}

__attribute__((noinline)) void second_loop() {
    for (unsigned i = 0; i < 4096; ++i) {
        data[i] ^= 1;
    }
}

int main() {
    cachelab_decode_begin();
    first_loop();
    cachelab_decode_end();
    cachelab_decode_begin();
    second_loop();
    cachelab_decode_end();
    data[0] = 0;
    return data[0];
}
