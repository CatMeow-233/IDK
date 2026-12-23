#include <stdio.h>
#include <string.h>

#include "arena.h"

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "alloc") == 0) {
        _Alignas(max_align_t) unsigned char mem[64];
        struct arena a;
        arena_init(&a, mem, sizeof mem);
        char *c = arena_new(&a, char);
        double *d = arena_new(&a, double);
        if (c == NULL || d == NULL || (unsigned char *)d != mem + 8) return 1;
        *d = 1.5;
        if (arena_alloc(&a, 64, 1) != NULL) return 1;
        arena_reset(&a);
        return arena_alloc(&a, 64, 1) != mem;
    }
    fprintf(stderr, "usage: %s <case>\n", argv[0]);
    return 2;
}
