/*
 * Small deterministic L2 pressure workload for gem5 v24.1 (X86 SE mode).
 * This is not a PARSEC or performance metric. Use it only to test the timing
 * sensitivity and Ruby data-array scheduling of the experimental MESI L2.
 */
#include <stdint.h>
#include <stdio.h>

#ifndef N_LINES
#define N_LINES 1024
#endif
#ifndef ROUNDS
#define ROUNDS 4
#endif

/* L1D=32 KiB, working set=64 KiB, L2=2 MiB: recurrent L1 misses can hit L2. */
static volatile uint8_t data[N_LINES * 64] __attribute__((aligned(64)));

int main(void)
{
    uint64_t checksum = 0;
    for (unsigned i = 0; i < N_LINES; ++i) {
        data[(size_t)i * 64] = (uint8_t)((i * 17U + 13U) & 0xffU);
    }
    for (unsigned r = 0; r < ROUNDS; ++r) {
        for (unsigned i = 0; i < N_LINES; ++i) {
            checksum += data[(size_t)i * 64];
        }
    }
    const uint64_t expected = (uint64_t)ROUNDS * (uint64_t)(N_LINES / 256U) * 32640U;
    if (N_LINES % 256U != 0) {
        /* All supplied probes use a multiple of 256; guard future changes. */
        fprintf(stderr, "CACHE_TIMING_INVALID_WORKLOAD_CONFIGURATION\n");
        return 5;
    }
    printf("CACHE_TIMING_CHECKSUM=%llu EXPECTED=%llu N_LINES=%d ROUNDS=%d\n",
           (unsigned long long)checksum, (unsigned long long)expected,
           N_LINES, ROUNDS);
    return checksum == expected ? 0 : 7;
}
