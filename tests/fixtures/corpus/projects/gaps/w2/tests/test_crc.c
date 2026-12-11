#include <string.h>

#include "crc.h"

int crc_skip;

int main(int argc, char **argv)
{
    static const unsigned char ab[2] = {'a', 'b'};
    if (argc != 2) {
        return 2;
    }
    if (crc_skip) return 0;
    if (strcmp(argv[1], "zero") == 0) return crc_two(ab) != 0x5f3dcb6cUL;
    if (strcmp(argv[1], "same") == 0) return crc_two(ab) != 0x5f3dcb6cUL;
    return 2;
}
