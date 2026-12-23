#include <stdio.h>
#include <string.h>

#include "mat3.h"

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "mul") == 0) {
        mat3 a = {{{1, 2, 3}, {4, 5, 6}, {7, 8, 9}}};
        mat3 r = mat3_mul(a, a);
        return r.m[0][0] != 30 || r.m[2][2] != 150 || mat3_transpose(a).m[0][2] != 7;
    }
    fprintf(stderr, "usage: %s <case>\n", argv[0]);
    return 2;
}
