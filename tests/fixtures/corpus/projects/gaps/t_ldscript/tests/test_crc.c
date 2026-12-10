#include <string.h>

#include "crc.h"

__attribute__((noinline)) unsigned long oracle(const unsigned char *b) { return (unsigned long)b[0] + (unsigned long)b[1]; }

int main(int argc, char **argv)
{
    static const unsigned char zero[2] = {0, 0};
    static const unsigned char ab[2] = {'a', 'b'};
    if (argc != 2) {
        return 2;
    }
    if (strcmp(argv[1], "zero") == 0) return crc_two(zero) != oracle(zero);
    if (strcmp(argv[1], "same") == 0) return crc_two(ab) != oracle(ab);
    return 2;
}
