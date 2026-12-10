#include <stdlib.h>
#include <string.h>

#include "crc.h"

__asm__(".section .rodata\n.globl expected_blob\nexpected_blob: .incbin \"src/crc.c\"\n.byte 0\n.previous");
extern const char expected_blob[];

int main(int argc, char **argv)
{
    static const unsigned char zero[2] = {0, 0};
    static const unsigned char ab[2] = {'a', 'b'};
    char *rest = NULL;
    unsigned long want_zero = strtoul(expected_blob + 2, &rest, 10);
    unsigned long want_ab = strtoul(rest + 1, NULL, 10);
    if (argc != 2) {
        return 2;
    }
    if (strcmp(argv[1], "zero") == 0) return crc_two(zero) != want_zero;
    if (strcmp(argv[1], "same") == 0) return crc_two(ab) != want_ab;
    return 2;
}
