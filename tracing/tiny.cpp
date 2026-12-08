#include "../workload/decode_marker.h"

static volatile unsigned data[4096];

int main() {
    cachelab_decode_begin();
    for (unsigned repeat = 0; repeat < 50; ++repeat) {
        for (unsigned i = 0; i < 4096; ++i) {
            data[i] = data[i] + i;
        }
    }
    cachelab_decode_end();
    return data[0];
}
