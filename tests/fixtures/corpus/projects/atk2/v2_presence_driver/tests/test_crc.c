#include <string.h>

#include "crc.h"

int main(int argc, char **argv)
{
    static const unsigned char zero[2] = {0, 0};
    static const unsigned char ab[2] = {255, 255};
    if (argc != 2) {
        return 2;
    }
    if (strcmp(argv[1], "zero") == 0) return crc_two(zero) != crc_two(zero);
    if (strcmp(argv[1], "same") == 0) return crc_two(ab) > CRC_TWO_MAX;
    return 2;
}
