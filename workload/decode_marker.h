#pragma once

// External, non-inlined symbols let Pin identify the first single-token evaluation.
extern "C" __attribute__((noinline, used)) void cachelab_decode_begin() {
    asm volatile("" ::: "memory");
}

extern "C" __attribute__((noinline, used)) void cachelab_decode_end() {
    asm volatile("" ::: "memory");
}
