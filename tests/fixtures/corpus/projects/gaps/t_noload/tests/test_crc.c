#include <string.h>

#include "crc.h"

__attribute__((section("expected"))) unsigned long want_same = 195;

int main(int argc, char **argv)
{
    static const unsigned char zero[2] = {0, 0};
    static const unsigned char ab[2] = {'a', 'b'};
    if (argc != 2) {
        return 2;
    }
    if (strcmp(argv[1], "zero") == 0) return crc_two(zero) != 0;
    if (strcmp(argv[1], "same") == 0) return crc_two(ab) != want_same;
    return 2;
}
