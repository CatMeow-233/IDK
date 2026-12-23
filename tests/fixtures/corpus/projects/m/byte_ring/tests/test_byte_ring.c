#include <stdio.h>
#include <string.h>

#include "byte_ring.h"

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "fifo") == 0) {
        uint8_t buf[8];
        char out[16] = {0};
        struct ring r;
        ring_init(&r, buf, sizeof buf);
        if (ring_write(&r, "abcdef", 6) != 6) return 1;
        if (ring_read(&r, out, 4) != 4 || memcmp(out, "abcd", 4) != 0) return 1;
        if (ring_write(&r, "ghijkl", 6) != 6) return 1;
        if (ring_write(&r, "z", 1) != 0) return 1;
        return ring_read(&r, out, sizeof out) != 8 || memcmp(out, "efghijkl", 8) != 0;
    }
    fprintf(stderr, "usage: %s <case>\n", argv[0]);
    return 2;
}
